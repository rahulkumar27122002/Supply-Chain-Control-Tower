"""Clean raw orders and export the fact table, four dimensions and two audit summaries."""

import os
import numpy as np
import pandas as pd

RAW_PATH = "data/supply_chain_orders.csv"
OUT_DIR = "data/powerbi"
os.makedirs(OUT_DIR, exist_ok=True)

df = pd.read_csv(RAW_PATH, parse_dates=["Order Date", "Delivery Date"])

missing_before = df.isna().sum()

# Pre-dispatch cancellations have no delivery date or freight charge.
cancelled = df["Order Status"].eq("Cancelled")
df.loc[cancelled, "Delivery Date"] = pd.NaT
df.loc[cancelled, "Transportation Cost"] = 0.0

# Only dispatched orders contribute to warehouse medians.
df.loc[~cancelled, "Transportation Cost"] = df.loc[~cancelled].groupby("Warehouse")["Transportation Cost"] \
    .transform(lambda s: s.fillna(s.median()))

missing_delivery = ~cancelled & df["Delivery Date"].isna()
df.loc[missing_delivery, "Delivery Date"] = (
    df.loc[missing_delivery, "Order Date"] +
    pd.to_timedelta(df.loc[missing_delivery, "Lead Time"], unit="D")
)

# Use the most frequent region per customer, taking the first mode on ties.
region_by_customer = df.groupby("Customer ID")["Customer Region"] \
    .agg(lambda s: s.mode().get(0, "Unknown"))
df["Customer Region"] = df["Customer ID"].map(region_by_customer)

missing_after = df.isna().sum()
missing_after["Delivery Date"] = df.loc[~cancelled, "Delivery Date"].isna().sum()
print("Missing values BEFORE cleaning:\n", missing_before[missing_before > 0])
print("\nMissing values AFTER cleaning:\n", missing_after[missing_after > 0] if missing_after.sum() else "None")

# Dimension tables
dim_product = df[["Product ID", "Product Category", "Reorder Level"]].drop_duplicates("Product ID")
dim_supplier = df[["Supplier"]].drop_duplicates().reset_index(drop=True)
dim_warehouse = df[["Warehouse"]].drop_duplicates().reset_index(drop=True)

# Deliveries can fall after the last order date.
end_date = df[["Order Date", "Delivery Date"]].max().max().normalize()
date_range = pd.date_range(df["Order Date"].min().normalize(), end_date)
dim_date = pd.DataFrame({"Date": date_range})
dim_date["Year"] = dim_date["Date"].dt.year
dim_date["Month"] = dim_date["Date"].dt.month
dim_date["MonthName"] = dim_date["Date"].dt.strftime("%b")
dim_date["Quarter"] = dim_date["Date"].dt.quarter
dim_date["YearMonth"] = dim_date["Date"].dt.strftime("%Y-%m")

# One row per order
fact_orders = df.copy()
fact_orders["Is On-Time"] = (
    fact_orders["Order Status"].eq("Delivered")
    & fact_orders["Delivery Delay (Days)"].eq(0)
)
# This flag records a reorder-threshold breach at the time of observation.
fact_orders["Is Stockout Risk"] = fact_orders["Inventory Quantity"] < fact_orders["Reorder Level"]

# These audit summaries include cancellations. Dashboard service rates exclude them.
kpi_supplier = fact_orders.groupby("Supplier").agg(
    Orders=("Order ID", "count"),
    On_Time_Rate=("Is On-Time", "mean"),
    Avg_Lead_Time=("Lead Time", "mean"),
    Cancelled_Rate=("Order Status", lambda s: (s == "Cancelled").mean()),
    Total_Purchase_Cost=("Purchase Cost", "sum"),
    Avg_Transportation_Cost=("Transportation Cost", "mean"),
).reset_index()
kpi_supplier["On_Time_Rate"] = kpi_supplier["On_Time_Rate"].round(3)
kpi_supplier["Cancelled_Rate"] = kpi_supplier["Cancelled_Rate"].round(3)

kpi_monthly = fact_orders.copy()
kpi_monthly["YearMonth"] = kpi_monthly["Order Date"].dt.strftime("%Y-%m")
kpi_monthly = kpi_monthly.groupby("YearMonth").agg(
    Revenue=("Sales Revenue", "sum"),
    Units_Sold=("Sales Quantity", "sum"),
    Avg_Profit_Margin=("Profit Margin", "mean"),
    On_Time_Rate=("Is On-Time", "mean"),
    Stockout_Risk_Orders=("Is Stockout Risk", "sum"),
    Avg_Transportation_Cost=("Transportation Cost", "mean"),
).reset_index()

fact_orders.to_csv(f"{OUT_DIR}/fact_orders.csv", index=False)
dim_product.to_csv(f"{OUT_DIR}/dim_product.csv", index=False)
dim_supplier.to_csv(f"{OUT_DIR}/dim_supplier.csv", index=False)
dim_warehouse.to_csv(f"{OUT_DIR}/dim_warehouse.csv", index=False)
dim_date.to_csv(f"{OUT_DIR}/dim_date.csv", index=False)
kpi_supplier.to_csv(f"{OUT_DIR}/kpi_supplier_performance.csv", index=False)
kpi_monthly.to_csv(f"{OUT_DIR}/kpi_monthly_summary.csv", index=False)

print(f"\nWrote star-schema tables to {OUT_DIR}/")
for f in os.listdir(OUT_DIR):
    print(" -", f)
