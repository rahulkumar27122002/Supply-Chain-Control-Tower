"""Streamlit companion for the synthetic Supply Chain Control Tower exports."""

import os
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Supply Chain Control Tower", layout="wide")
DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "powerbi"
CAT, PID, REGION = "Product Category", "Product ID", "Customer Region"
STATUS, DELAY, COST = "Order Status", "Delivery Delay (Days)", "Transportation Cost"
SCORE, TIER = "Stockout_Risk_Score", "Risk_Tier"
COLORS = ["#15558A", "#08796D", "#AC580A", "#76529C", "#B83F50", "#46708A"]
RISK = {"High": "#B82F43", "Medium": "#AC580A", "Low": "#08796D"}
px.defaults.color_discrete_sequence = COLORS

# Required columns grouped by type. Only cancelled orders may lack delivery timestamps.
SCHEMAS = {
    "fact_orders": {
        "text": ["Order ID", STATUS, PID, CAT, REGION, "Warehouse", "Supplier", "Customer ID"],
        "date": ["Order Date", "Delivery Date"],
        "number": ["Sales Revenue", "Purchase Cost", COST],
        "whole": ["Lead Time", DELAY, "Sales Quantity", "Inventory Quantity", "Reorder Level"],
        "bool": ["Is On-Time", "Is Stockout Risk"],
    },
    "supplier_clusters": {"text": ["Supplier", "Performance_Tier"], "whole": ["Cluster"]},
    "stockout_risk_scores": {
        "text": [PID, CAT, TIER, "Selected_Model"], "month": ["Prediction_Month"],
        "number": [SCORE],
    },
    "forecast_demand": {"text": [CAT, "Type"], "month": ["YearMonth"], "whole": ["Units"]},
    "forecast_metrics": {
        "text": [CAT, "Model", "Evaluation_Split"], "bool": ["Selected_Model"],
        "number": ["MAE", "RMSE", "WAPE"],
    },
    "forecast_backtest": {
        "text": [CAT, "Model", "Evaluation_Split"], "month": ["YearMonth", "Forecast_Origin"],
        "whole": ["Actual_Units", "Predicted_Units", "Absolute_Error", "Horizon"],
    },
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


@st.cache_data(show_spinner=False, max_entries=18)
def load_data(name, schema, modified_ns, size):
    """File metadata in the cache key invalidates replaced exports."""
    frame = pd.read_csv(DATA_DIR / f"{name}.csv", dtype="string")
    require(not frame.empty, "no records")
    for kind, columns in schema.items():
        for col in columns:
            require(col in frame, f"missing column {col}")
            s = frame[col].str.strip()
            if col != "Delivery Date":
                require(not s.isna().any() and not s.eq("").any(), f"blank {col}")
            if kind in ("number", "whole"):
                s = pd.to_numeric(s, errors="coerce")
                require(s.notna().all() and np.isfinite(s).all() and s.ge(0).all(),
                        f"invalid {col}")
                if kind == "whole":
                    require(s.mod(1).eq(0).all(), f"fractional {col}")
                    s = s.astype("int64")
                else:
                    s = s.astype(float)
            elif kind == "bool":
                s = s.str.lower().map({"true": True, "false": False})
                require(s.notna().all(), f"invalid {col}")
            elif kind in ("date", "month"):
                parsed = pd.to_datetime(s, format="%Y-%m" if kind == "month" else "ISO8601",
                                        errors="coerce")
                require(parsed.isna().equals(s.isna()), f"invalid {col}")
                s = parsed
            frame[col] = s
    return frame


def read(name):
    try:
        info = (DATA_DIR / f"{name}.csv").stat()
        return load_data(name, SCHEMAS[name], info.st_mtime_ns, info.st_size)
    except OSError as exc:
        raise ValueError(f"{name}.csv: missing or unreadable file") from exc
    except (ValueError, OverflowError) as exc:
        raise ValueError(f"{name}.csv: {exc}") from exc


def orders():
    f = read("fact_orders")
    cancelled = f[STATUS].eq("Cancelled")
    require(f["Order ID"].is_unique and f[STATUS].isin(["Delivered", "Delayed", "Cancelled"]).all(),
            "fact_orders.csv: duplicate order ID or unknown status")
    require((f["Delivery Date"].isna() == cancelled).all() and f.loc[cancelled, COST].eq(0).all()
            and not (f["Delivery Date"] < f["Order Date"]).any(),
            "fact_orders.csv: inconsistent delivery dates or cancellation costs")
    require((f["Is On-Time"] == f[STATUS].eq("Delivered")).all()
            and (f[STATUS].eq("Delayed") == (~cancelled & f[DELAY].gt(0))).all()
            and (f["Is Stockout Risk"] == (f["Inventory Quantity"] < f["Reorder Level"])).all(),
            "fact_orders.csv: inconsistent service or inventory flags")
    f["Month"] = f["Order Date"].dt.to_period("M").dt.to_timestamp()
    f["Gross profit"] = f["Sales Revenue"] - f["Purchase Cost"]
    return f


def metrics(items):
    for col, (label, value) in zip(st.columns(len(items)), items):
        col.metric(label, value)


def pct(value):
    return f"{value:.2%}" if pd.notna(value) else "N/A"


def chart(fig, percent=False):
    fig.update_layout(height=340, margin=dict(t=54, b=12, l=10, r=12),
                      legend=dict(orientation="h", title_text=""), title_font_size=17)
    if percent:
        fig.update_yaxes(tickformat=".0%")
    st.plotly_chart(fig, use_container_width=True, config={"displaylogo": False})


def table(frame):
    st.dataframe(frame, hide_index=True, use_container_width=True)


def overview(f, active):
    revenue, profit = f["Sales Revenue"].sum(), f["Gross profit"].sum()
    metrics([("Revenue", f"{revenue:,.2f}"), ("Gross profit", f"{profit:,.2f}"),
             ("Gross margin", pct(profit / revenue if revenue else None)),
             ("Orders", f"{len(f):,}"), ("On-time delivery", pct(active["Is On-Time"].mean()))])
    monthly = f.groupby("Month", as_index=False)[["Sales Revenue", "Gross profit"]].sum()
    chart(px.line(monthly, x="Month", y=["Sales Revenue", "Gross profit"], markers=True,
                  title="Monthly revenue and gross profit", labels={"value": "Amount"}))
    for col, key in zip(st.columns(2), [REGION, CAT]):
        with col:
            sales = f.groupby(key, as_index=False)["Sales Revenue"].sum().sort_values("Sales Revenue")
            chart(px.bar(sales, x="Sales Revenue", y=key, orientation="h",
                         title=f"Revenue by {key.lower()}"))


def delivery(f, active):
    st.caption("Service rates use noncancelled orders by order month. Cancelled orders have no delivery date.")
    left, right = st.columns(2)
    with left:
        counts = f.groupby(STATUS).size().reset_index(name="Orders")
        chart(px.bar(counts, x=STATUS, y="Orders", text="Orders", title="Orders by status"))
    if active.empty:
        st.info("No noncancelled orders in this selection.")
        return
    with right:
        trend = active.groupby("Month", as_index=False)["Is On-Time"].mean()
        chart(px.line(trend, x="Month", y="Is On-Time", markers=True,
                      labels={"Is On-Time": "On-time rate"}, title="Monthly delivery performance"), True)
    lanes = active.pivot_table(index="Warehouse", columns=REGION, values="Is On-Time", aggfunc="mean")
    chart(px.imshow(lanes, text_auto=".1%", aspect="auto", color_continuous_scale="Teal",
                    labels={"color": "On-time share"}, title="On-time delivery by warehouse and region"))
    st.subheader("Late orders")
    minimum = st.number_input("Minimum delay in days", min_value=1, value=1, step=1)
    late = active.loc[active[DELAY] >= minimum].sort_values(DELAY, ascending=False)
    st.caption(f"{len(late):,} matching orders")
    table(late[["Order ID", DELAY, "Order Date", "Delivery Date", "Warehouse", REGION,
                "Supplier", PID, "Customer ID", COST]])


def inventory(active, categories):
    scores = read("stockout_risk_scores")
    require(scores[PID].is_unique and scores[SCORE].between(0, 1).all()
            and scores[TIER].isin(RISK).all() and scores["Prediction_Month"].eq("2026-01-01").all()
            and set(zip(scores[PID], scores[CAT])) == set(zip(raw[PID], raw[CAT])),
            "stockout_risk_scores.csv: invalid January snapshot, products, tiers or scores")
    st.subheader("January 2026 | predicted reorder breaches")
    st.caption("Only category filters this snapshot. Scores are uncalibrated estimates of a product "
               "having an observed noncancelled order below its reorder level next month. "
               "A threshold breach does not establish a physical stockout.")
    scores = scores[scores[CAT].isin(categories)].sort_values(SCORE, ascending=False)
    counts = scores[TIER].value_counts().reindex(list(RISK), fill_value=0)
    metrics([(f"{tier} risk", int(value)) for tier, value in counts.items()])
    chart(px.bar(scores.head(10), x=PID, y=SCORE, color=TIER, color_discrete_map=RISK,
                 hover_data=[CAT], labels={SCORE: "Risk score", TIER: "Tier"},
                 title="Highest risk scores", range_y=[0, 1]).update_xaxes(categoryorder="total descending"))
    st.subheader("Historical observations")
    if active.empty:
        st.info("No eligible orders for the historical filters.")
        return
    observed = active.groupby(["Warehouse", CAT], as_index=False).agg(
        Orders=(PID, "size"), Breaches=("Is Stockout Risk", "sum"))
    observed["Breach rate"] = (observed.Breaches / observed.Orders).map(pct)
    table(observed)


def suppliers(f, active):
    clusters = read("supplier_clusters")
    require(clusters.Supplier.is_unique and set(clusters.Supplier) == set(raw.Supplier),
            "supplier_clusters.csv: supplier keys do not match orders")
    st.caption("Cluster labels describe full-history patterns across 17 synthetic suppliers. "
               "They are sensitive to feature choice and are not performance rankings. "
               "The scorecard reflects your filters. Cancellations use all orders.")
    all_orders = f.groupby("Supplier")
    served = active.groupby("Supplier")
    kpis = pd.DataFrame({
        "Orders": all_orders.size(),
        "On time": served["Is On-Time"].mean(),
        "Lead days": served["Lead Time"].mean(),
        "Lead SD": served["Lead Time"].std(),
        "Cancelled": f[STATUS].eq("Cancelled").groupby(f.Supplier).mean(),
        "Avg freight": served[COST].mean(),
        "Spend": served["Purchase Cost"].sum(),
    }).reset_index().merge(clusters[["Supplier", "Cluster"]], on="Supplier", validate="one_to_one")
    kpis["Cluster"] = kpis["Cluster"].astype(str)
    for row in clusters.drop_duplicates("Cluster").sort_values("Cluster").itertuples():
        st.write(f"**Cluster {row.Cluster}** | {row.Performance_Tier}")
    if not active.empty:
        chart(px.scatter(kpis.dropna(subset=["Lead days"]), x="Lead days", y="On time",
                         color="Cluster", hover_name="Supplier", hover_data=["Spend", "Avg freight"],
                         title="Supplier service and lead time").update_traces(marker_size=12), True)
    for col in ["On time", "Cancelled"]:
        kpis[col] = kpis[col].map(pct)
    st.caption("Freight is the average transportation cost per noncancelled order. "
               "Lead SD is sample standard deviation in days and requires two orders.")
    table(kpis.sort_values("Spend", ascending=False).round({"Lead days": 2, "Lead SD": 2,
                                                           "Avg freight": 3, "Spend": 2}))


def forecasting(categories):
    demand = read("forecast_demand")
    scores = read("forecast_metrics")
    tests = read("forecast_backtest")
    selected = scores[scores["Selected_Model"] & scores.Evaluation_Split.eq("Final Test")]
    test = tests[tests.Evaluation_Split.eq("Final Test")]
    groups = set(raw[CAT])
    require(selected[CAT].is_unique and set(selected[CAT]) == groups,
            "forecast_metrics.csv: expected one final model per category")
    for frame, start, periods, name in [
        (demand, "2023-01", 39, "forecast_demand"),
        (test, "2025-10", 3, "forecast_backtest"),
    ]:
        expected = pd.MultiIndex.from_product([list(groups), pd.date_range(start, periods=periods, freq="MS")])
        actual = pd.MultiIndex.from_frame(frame[[CAT, "YearMonth"]])
        require(actual.is_unique and actual.symmetric_difference(expected).empty,
                f"{name}.csv: incomplete or duplicate category months")
    require((demand.Type == np.where(demand.YearMonth.dt.year == 2026, "Forecast", "Actual")).all(),
            "forecast_demand.csv: unexpected actual or forecast period")
    actuals = demand[demand.Type.eq("Actual")].set_index([CAT, "YearMonth"]).Units
    test_index = pd.MultiIndex.from_frame(test[[CAT, "YearMonth"]])
    require((test.Model == test[CAT].map(selected.set_index(CAT).Model)).all()
            and (test.Absolute_Error == (test.Actual_Units - test.Predicted_Units).abs()).all()
            and (test.Actual_Units.to_numpy() == actuals.reindex(test_index).to_numpy()).all(),
            "forecast_backtest.csv: inconsistent models, actuals or errors")
    demand = demand[demand[CAT].isin(categories)]
    test = test[test[CAT].isin(categories)]
    future = demand[demand.Type.eq("Forecast")]
    err = test.Absolute_Error
    units = test.Actual_Units.sum()
    st.caption("Category filter only. Sales units proxy demand and do not capture lost sales. "
               "Three recursive months are forecast from 36 months of synthetic history.")
    metrics([("Historical units", f"{demand.Units.sum() - future.Units.sum():,}"),
             ("Jan-Mar 2026 forecast", f"{future.Units.sum():,}"),
             ("Test WAPE", pct(err.sum() / units if units else None)),
             ("Test MAE", f"{err.mean():,.2f}"), ("Test RMSE", f"{np.sqrt((err**2).mean()):,.2f}")])
    monthly = demand.groupby(["YearMonth", "Type"], as_index=False).Units.sum()
    chart(px.line(monthly, x="YearMonth", y="Units", color="Type", line_dash="Type",
                  markers=True, labels={"YearMonth": "Month"}, title="Monthly sales and forecast"))
    plan = future.pivot(index=CAT, columns="YearMonth", values="Units")
    plan.columns = plan.columns.strftime("%b %Y")
    table(plan.reset_index())
    st.subheader("Final test | October-December 2025")
    st.caption("Selected models only. Pooled WAPE divides total absolute error by total actual units. "
               "MAE and RMSE are in units per category-month. A single test quarter limits generalization.")
    monthly = test.groupby("YearMonth", as_index=False)[["Actual_Units", "Predicted_Units"]].sum()
    chart(px.bar(monthly.rename(columns={"Actual_Units": "Actual", "Predicted_Units": "Predicted"}),
                 x="YearMonth", y=["Actual", "Predicted"], barmode="group",
                 labels={"YearMonth": "Month", "value": "Units"}, title="Backtest by month"))
    summary = selected.loc[selected[CAT].isin(categories), [CAT, "Model", "MAE", "RMSE", "WAPE"]].copy()
    summary["WAPE"] = summary.WAPE.map(lambda x: f"{x:.2f}%")
    table(summary.round(2))
    with st.expander("Category backtest details"):
        table(test[[CAT, "Model", "YearMonth", "Actual_Units", "Predicted_Units", "Absolute_Error"]])


def setting(name):
    if os.getenv(name):
        return os.getenv(name)
    try:
        return st.secrets.get(name)
    except (FileNotFoundError, KeyError):
        return None


def assistant(f, active):
    key = setting("ANTHROPIC_API_KEY")
    model = setting("ANTHROPIC_MODEL")
    if not key or not model:
        st.caption("Optional assistant disabled. All dashboards work without credentials.")
        return
    st.caption("Submitting sends your question and filtered monthly sales and service totals to Anthropic.")
    prompt = st.text_input("Ask about the filtered monthly results")
    if st.button("Ask assistant") and prompt.strip():
        summary = f.groupby("Month").agg(orders=("Order ID", "size"), revenue=("Sales Revenue", "sum"),
                                           profit=("Gross profit", "sum"))
        summary["noncancelled_on_time_rate"] = active.groupby("Month")["Is On-Time"].mean()
        try:
            import anthropic

            with st.spinner("Analyzing monthly results..."):
                response = anthropic.Anthropic(api_key=key, timeout=20, max_retries=0).messages.create(
                    model=model, max_tokens=500,
                    system="Answer only from the synthetic monthly totals. Currency is unspecified.",
                    messages=[{"role": "user", "content": summary.to_string() + "\n" + prompt}],
                )
                st.text(response.content[0].text)
        except Exception:
            # Never expose SDK exception text, request headers or credentials.
            st.warning("Assistant unavailable. Check the model and access settings or try again later.")


st.title("Supply Chain Control Tower")
st.caption("Synthetic data  /  Orders from January 2023 to December 2025  /  "
           "Amounts in dataset currency units")
try:
    raw = orders()
except ValueError as exc:
    st.error(f"Check data/powerbi/{exc}")
    st.stop()

st.sidebar.title("Control Tower")
st.sidebar.caption("Empty selections include all values.")
categories = st.sidebar.multiselect("Product category", sorted(raw[CAT].unique())) or sorted(raw[CAT].unique())
filtered = raw[raw[CAT].isin(categories)]
st.sidebar.subheader("Historical orders")
st.sidebar.caption("These filters do not change the prediction snapshot or forecasts.")
years = st.sidebar.multiselect("Order year", sorted(raw["Order Date"].dt.year.unique()))
if years:
    filtered = filtered[filtered["Order Date"].dt.year.isin(years)]
for col in ["Warehouse", REGION, "Supplier"]:
    values = st.sidebar.multiselect(col, sorted(raw[col].unique()))
    if values:
        filtered = filtered[filtered[col].isin(values)]
active = filtered[filtered[STATUS].ne("Cancelled")]
st.sidebar.metric("Matching orders", f"{len(filtered):,}")
if filtered.empty:
    st.warning("No historical orders match. Clear a filter to broaden your selection.")

sections = {
    "Executive Overview": (overview, (filtered, active)),
    "Orders & Delivery": (delivery, (filtered, active)),
    "Inventory Risk": (inventory, (active, categories)),
    "Supplier Performance": (suppliers, (filtered, active)),
    "Demand Forecasting": (forecasting, (categories,)),
}
for tab, (render, args) in zip(st.tabs(list(sections)), sections.values()):
    with tab:
        if filtered.empty and render in (overview, delivery, suppliers):
            st.info("No matching orders.")
            continue
        try:
            render(*args)
        except ValueError as exc:
            st.error(f"Unable to display this section. Check data/powerbi/ exports. {exc}")

with st.expander("Optional monthly sales assistant"):
    assistant(filtered, active)
