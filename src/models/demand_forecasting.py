"""Forecast monthly sales units by product category as a demand proxy.

Sales do not measure unmet demand. Run python src/models/demand_forecasting.py
to refresh forecast_demand.csv, forecast_metrics.csv and forecast_backtest.csv
in data/powerbi. Forecast_Origin is the last observed month. WAPE is percent.
Validation Overall pools nine predictions per candidate; do not average split
percentages. Selected_Model marks the validation winner for the category.
"""

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor


DATA = Path(__file__).resolve().parents[2] / "data"
CATEGORY = "Product Category"
MONTHS = pd.period_range("2023-01", "2025-12", freq="M")
VALIDATION = ("2024-12", "2025-03", "2025-06")
TEST_ORIGIN = "2025-09"
HORIZON = 3
LAGS = (1, 2, 3, 6, 12)
MODELS = ("Naive", "Seasonal naive", "Three-month moving average", "Gradient Boosting")


def load_sales():
    orders = pd.read_csv(DATA / "supply_chain_orders.csv",
                         usecols=[CATEGORY, "Order Date", "Sales Quantity", "Order Status"])
    if orders.isna().any().any() or (orders["Sales Quantity"] < 0).any():
        raise ValueError("Missing inputs or negative sales")
    sales = orders.loc[orders["Order Status"] != "Cancelled"]
    months = pd.to_datetime(sales["Order Date"]).dt.to_period("M")
    monthly = sales.groupby([months, CATEGORY])["Sales Quantity"].sum().unstack().sort_index()
    if (not monthly.index.equals(MONTHS) or len(monthly.columns) != 6
            or monthly.isna().any().any() or monthly.sum().sum() != 165859):
        raise ValueError("Expected 36 complete months, six categories and 165859 units")
    return monthly


def features(history, month):
    """Only data available before the target month may enter this vector."""
    return [history[-lag] for lag in LAGS] + [month.month, np.mean(history[-3:])]


def forecast(train, model):
    """Fit at this origin and recursively extend a private history without actuals."""
    history = train.to_list()
    if model == "Gradient Boosting":
        start = max(LAGS)
        X = [features(history[:i], train.index[i]) for i in range(start, len(history))]
        estimator = GradientBoostingRegressor(
            n_estimators=40, max_depth=2, min_samples_leaf=3,
            learning_rate=0.05, random_state=42,
        )
        estimator.fit(X, history[start:])

    future = pd.period_range(train.index[-1] + 1, periods=HORIZON, freq="M")
    for month in future:
        if model == "Naive":
            prediction = history[-1]
        elif model == "Seasonal naive":
            prediction = history[-12]
        elif model == "Three-month moving average":
            prediction = np.mean(history[-3:])
        elif model == "Gradient Boosting":
            prediction = estimator.predict([features(history, month)])[0]
        else:
            raise ValueError(f"Unknown model: {model}")
        if not np.isfinite(prediction):
            raise ValueError(f"Non-finite forecast for {train.name}, {month}")
        history.append(max(0.0, float(prediction)))
    # Retain precision throughout recursion. Score the same whole units we publish.
    return pd.Series(np.rint(history[-HORIZON:]).astype(int), index=future)


def backtest(series, model, origin, split):
    train = series.loc[:origin]
    predicted = forecast(train, model)
    actual = series.loc[predicted.index]
    return pd.DataFrame({
        CATEGORY: series.name, "Forecast_Origin": str(train.index[-1]),
        "YearMonth": predicted.index.astype(str), "Horizon": range(1, HORIZON + 1),
        "Model": model, "Actual_Units": actual.values, "Predicted_Units": predicted.values,
        "Absolute_Error": (actual - predicted).abs().values, "Evaluation_Split": split,
    })


def score(records, split):
    absolute = records["Absolute_Error"].to_numpy(dtype=float)
    total = records["Actual_Units"].sum()
    return {
        CATEGORY: records[CATEGORY].iloc[0], "Model": records["Model"].iloc[0],
        "Evaluation_Split": split, "MAE": absolute.mean(),
        "RMSE": np.sqrt(np.mean(absolute ** 2)),
        "WAPE": 100 * absolute.sum() / total if total else np.nan,
    }


def evaluate(series):
    # Only validation history reaches the candidate comparison.
    development = series.loc[:TEST_ORIGIN]
    trials, metrics, ranking = [], [], {}
    for model in MODELS:
        folds = []
        for n, origin in enumerate(VALIDATION, 1):
            split = f"Validation {n}"
            fold = backtest(development, model, origin, split)
            folds.append(fold)
            metrics.append(score(fold, split))
        pooled = pd.concat(folds, ignore_index=True)
        overall = score(pooled, "Validation Overall")
        if not np.isfinite(overall["WAPE"]):
            raise ValueError(f"Undefined validation WAPE for {series.name}")
        # Equal scores retain candidate order, favoring simpler methods.
        ranking[model] = (overall["WAPE"], overall["MAE"], overall["RMSE"])
        metrics.append(overall)
        trials.append(pooled)

    winner = min(ranking, key=ranking.get)
    test = backtest(series, winner, TEST_ORIGIN, "Final Test")
    metrics.append(score(test, "Final Test"))
    for row in metrics:
        row["Selected_Model"] = row["Model"] == winner
    trials.append(test)
    return winner, metrics, trials


def main():
    monthly = load_sales()
    demand, metrics, trials = [], [], []
    for category, series in monthly.items():
        winner, scores, predictions = evaluate(series)
        metrics.extend(scores)
        trials.extend(predictions)
        # Refit the frozen choice through December 2025, including the test months.
        future = forecast(series, winner)
        for kind, values in (("Actual", series), ("Forecast", future)):
            demand.extend((category, str(month), units, kind) for month, units in values.items())

    outputs = {
        "forecast_demand": pd.DataFrame(demand, columns=[CATEGORY, "YearMonth", "Units", "Type"]),
        "forecast_metrics": pd.DataFrame(metrics),
        "forecast_backtest": pd.concat(trials, ignore_index=True),
    }
    for name, frame in outputs.items():
        frame.to_csv(DATA / "powerbi" / f"{name}.csv", index=False, lineterminator="\n")
        print(f"{name}: {len(frame)} rows")


if __name__ == "__main__":
    main()
