"""One-month product risk of an observed reorder-threshold breach.

Target: at least one noncancelled order placed next month with inventory below
its reorder level, conditional on observing orders. This is not a confirmed
physical stockout. Missing order months are unlabelled. Sales and category are
known at order time (pre-dispatch cancellations excluded). Synthetic inventory
depends on realized lead time, so inventory and lead time enter only after
delivery. A product-month label matures when the month ends and all its orders
are complete. December test outcomes may be evaluated retrospectively but are
never fed back from January deliveries into the December refit.

Selection: pooled expanding validation Average Precision (stepwise PR area),
then Brier loss. Medium starts at the validation F1 optimum. High starts at
the upper quartile of validation alerts. Scores are uncalibrated estimates.
Run python src/models/stockout_risk_model.py from the project environment.
"""

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score, brier_score_loss, confusion_matrix, f1_score,
    precision_recall_curve, precision_score, recall_score,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


DATA = Path(__file__).resolve().parents[2] / "data" / "powerbi"
PID, CAT = "Product ID", "Product Category"
MONTH = "Prediction_Month"
HISTORY = "Historical_Monthly_Breach_Rate"
TARGET = "Any observed noncancelled order below reorder level next month (not physical stockout)"
MODELS = ("Dummy", "Historical breach rate", "Logistic Regression", "Random Forest")
SEED = 42
TEST = pd.Period("2025-10", "M")
NEXT = pd.Period("2026-01", "M")
FEATURES = [
    "Lag_Sales", "Mean_Sales_3m", "Sales_SD_3m", "Mean_Orders_3m",
    HISTORY, "Order_Breach_Rate", "Inventory_Ratio", "Avg_Lead_Time",
    "Reorder_Level", "Month_Sin", "Month_Cos", CAT,
]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_orders():
    cols = [PID, CAT, "Order Date", "Delivery Date", "Order Status", "Lead Time",
            "Sales Quantity", "Inventory Quantity", "Reorder Level"]
    orders = pd.read_csv(DATA / "fact_orders.csv", usecols=cols,
                         parse_dates=["Order Date", "Delivery Date"])
    orders = orders.loc[orders["Order Status"] != "Cancelled"].copy()
    require(not orders.isna().any().any() and (orders["Reorder Level"] > 0).all()
            and (orders["Delivery Date"] >= orders["Order Date"]).all(), "Invalid orders")
    orders[MONTH] = orders["Order Date"].dt.to_period("M")
    orders["Breach"] = (orders["Inventory Quantity"] < orders["Reorder Level"]).astype(int)
    return orders


def outcomes(orders):
    # No rows for unobserved product-months. Never equate missing with negative.
    return orders.groupby([PID, MONTH]).agg(
        Actual_Breach=("Breach", "max"), Last_Delivery=("Delivery Date", "max")
    ).reset_index()


def snapshot(orders, month):
    cutoff = month.start_time
    past = orders.loc[orders["Order Date"] < cutoff]
    completed = past.loc[past["Delivery Date"] < cutoff]
    products = past.groupby(PID).agg(
        category=(CAT, "first"), Reorder_Level=("Reorder Level", "first"),
        Avg_Sales_Qty=("Sales Quantity", "mean"),
    ).rename(columns={"category": CAT})
    stats = completed.groupby(PID).agg(
        Avg_Lead_Time=("Lead Time", "mean"), Avg_Inventory=("Inventory Quantity", "mean"),
        Order_Breach_Rate=("Breach", "mean"),
    )
    frame = products.join(stats)
    frame["Inventory_Ratio"] = frame["Avg_Inventory"] / frame["Reorder_Level"]
    prior = outcomes(past)
    settled = prior.loc[prior["Last_Delivery"] < cutoff]
    frame[HISTORY] = settled.groupby(PID)["Actual_Breach"].mean()
    # Cold starts use only the settled historical population at this cutoff.
    frame[HISTORY] = frame[HISTORY].fillna(settled["Actual_Breach"].mean())
    window = pd.period_range(month - 3, periods=3, freq="M")
    recent = past.loc[past[MONTH].isin(window)].groupby([PID, MONTH])["Sales Quantity"]
    sales = recent.sum().unstack().reindex(index=frame.index, columns=window).fillna(0)
    frame["Lag_Sales"] = sales.iloc[:, -1]
    frame["Mean_Sales_3m"] = sales.mean(axis=1)
    frame["Sales_SD_3m"] = sales.std(axis=1, ddof=0)
    frame["Mean_Orders_3m"] = recent.size().groupby(level=0).sum().reindex(frame.index, fill_value=0) / 3
    angle = 2 * np.pi * (month.month - 1) / 12
    frame["Month_Sin"], frame["Month_Cos"] = np.sin(angle), np.cos(angle)
    frame[MONTH] = month
    frame["Prediction_Origin"] = month - 1
    require(not frame.isna().any().any(), f"Insufficient feature history for {month}")
    return frame.reset_index()


def training(panel, month):
    eligible = (panel[MONTH] < month) & (panel["Last_Delivery"] < month.start_time)
    train = panel.loc[eligible]
    require(train["Actual_Breach"].nunique() == 2, "Both classes required")
    return train


def fit(name, train):
    if name == MODELS[1]:
        return None  # This baseline is recomputed directly in each snapshot.
    # scikit-learn 1.10 introduced alpha = 1/C. Support the project's older versions.
    regularization = {"alpha": 2.0} if "alpha" in LogisticRegression().get_params() else {"C": 0.5}
    estimators = {
        MODELS[0]: DummyClassifier(strategy="prior", random_state=SEED),
        MODELS[2]: LogisticRegression(**regularization, max_iter=1000, random_state=SEED),
        MODELS[3]: RandomForestClassifier(n_estimators=100, max_depth=5,
                                         min_samples_leaf=12, random_state=SEED),
    }
    prep = ColumnTransformer([
        ("numeric", StandardScaler(), FEATURES[:-1]),
        ("category", OneHotEncoder(handle_unknown="ignore", sparse_output=False), [CAT]),
    ], verbose_feature_names_out=False)
    return make_pipeline(prep, estimators[name]).fit(train[FEATURES], train["Actual_Breach"])


def predict(model, frame):
    values = (frame[HISTORY].to_numpy() if model is None
              else model.predict_proba(frame[FEATURES])[:, 1])
    require(np.isfinite(values).all() and ((0 <= values) & (values <= 1)).all(), "Invalid scores")
    return values


def record(name, model, frame, split, train):
    result = frame[[PID, CAT, "Prediction_Origin", MONTH, "Actual_Breach", "Last_Delivery"]].copy()
    result["Model"] = name
    result["Evaluation_Split"] = split
    result["Score"] = predict(model, frame)
    result["Training_Rows"] = len(train)
    result["Latest_Training_Delivery"] = train["Last_Delivery"].max()
    return result


def thresholds(validation):
    precision, recall, cutoffs = precision_recall_curve(validation["Actual_Breach"], validation["Score"])
    f1 = 2 * precision[:-1] * recall[:-1] / np.maximum(precision[:-1] + recall[:-1], 1e-15)
    alert = cutoffs[np.flatnonzero(f1 == f1.max())[-1]]
    high = validation.loc[validation["Score"] >= alert, "Score"].quantile(0.75)
    return alert, high


def evaluate(records, alert, high):
    y, scores = records["Actual_Breach"], records["Score"]
    pred = (scores >= alert).astype(int)
    records["Threshold"] = alert
    records["Predicted_Breach"] = pred
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {
        "Model": records["Model"].iloc[0], "Evaluation_Split": records["Evaluation_Split"].iloc[0],
        "Observations": len(y), "Positives": int(y.sum()), "Prevalence": y.mean(),
        "Threshold": alert, "High_Threshold": high,
        "Precision": precision_score(y, pred, zero_division=0),
        "Recall": recall_score(y, pred, zero_division=0),
        "F1": f1_score(y, pred, zero_division=0),
        "Average_Precision": average_precision_score(y, scores),
        "Brier_Score": brier_score_loss(y, scores), "TN": tn, "FP": fp, "FN": fn, "TP": tp,
    }


def importance(name, model):
    if model is None:
        values, method = {HISTORY: 1.0}, "Sole baseline input"
    elif name == MODELS[0]:
        values, method = {"Class prior": 0.0}, "Constant score; no feature effects"
    else:
        estimator = model[-1]
        if name == MODELS[2]:
            weights, method = estimator.coef_[0], "Log-odds coefficient (scaled numeric, binary category)"
        else:
            weights, method = estimator.feature_importances_, "Impurity decrease"
        values = dict(zip(model[0].get_feature_names_out(), weights, strict=True))
    return pd.DataFrame({"Model": name, "Feature": list(values), "Importance": list(values.values()),
                         "Method": method}).sort_values("Importance", key=abs, ascending=False)


def build(orders):
    # Start after three complete calendar months. Attach outcomes only after features.
    months = pd.period_range("2023-04", NEXT - 1, freq="M")
    snapshots = pd.concat([snapshot(orders, month) for month in months], ignore_index=True)
    panel = snapshots.merge(outcomes(orders), on=[PID, MONTH], validate="one_to_one")
    require(panel[MONTH].max() == NEXT - 1, "Missing final test month")

    # Freeze selection at September close. Pending September labels cannot be used.
    validation = panel.loc[(panel[MONTH] >= pd.Period("2025-01", "M"))
                           & (panel[MONTH] < TEST) & (panel["Last_Delivery"] < TEST.start_time)]
    metrics, backtests = [], []
    for name in MODELS:
        folds = []
        for month, observed in validation.groupby(MONTH):
            train = training(panel, month)
            folds.append(record(name, fit(name, train), observed, "Validation", train))
        pooled = pd.concat(folds, ignore_index=True)
        metrics.append(evaluate(pooled, *thresholds(pooled)))
        backtests.append(pooled)

    winner = min(metrics, key=lambda m: (-m["Average_Precision"], m["Brier_Score"]))
    name = winner["Model"]
    alert, high = winner["Threshold"], winner["High_Threshold"]
    # Freeze fitted parameters for Q4. Each one-month prediction uses only that
    # month's opening snapshot. The test labels never affect selection or tuning.
    train = training(panel, TEST)
    test = record(name, fit(name, train), panel.loc[panel[MONTH] >= TEST], "Final Test", train)
    metrics.append(evaluate(test, alert, high))
    backtests.append(test)
    report = pd.DataFrame(metrics)
    report["Selected_Model"] = report["Model"] == name

    final_train = training(panel, NEXT)
    final_model = fit(name, final_train)
    latest = snapshot(orders, NEXT)
    scores = latest[[PID, CAT, "Avg_Lead_Time", "Avg_Sales_Qty", "Reorder_Level", "Avg_Inventory"]].copy()
    risk = predict(final_model, latest)
    scores["Stockout_Risk_Score"] = risk
    scores["Risk_Tier"] = np.select([risk >= high, risk >= alert], ["High", "Medium"], default="Low")
    scores["Prediction_Origin"] = str(NEXT - 1)
    scores[MONTH] = str(NEXT)
    scores["Selected_Model"] = name
    scores["Risk_Definition"] = TARGET
    require(len(scores) == scores[PID].nunique() == 60, "Expected 60 unique products")
    outputs = {
        "stockout_risk_scores": scores.sort_values(["Stockout_Risk_Score", PID], ascending=[False, True]),
        "stockout_model_metrics": report,
        "stockout_backtest": pd.concat(backtests, ignore_index=True),
        "stockout_feature_importance": importance(name, final_model),
    }
    for key, frame in outputs.items():
        require(not frame.isna().any().any(), f"Missing values in {key}")
    print(f"January scoring: {name}, {len(final_train)} settled training rows")
    return outputs


if __name__ == "__main__":
    for filename, output in build(load_orders()).items():
        output.to_csv(DATA / f"{filename}.csv", index=False, lineterminator="\n")
        print(f"{filename}: {len(output)} rows")
