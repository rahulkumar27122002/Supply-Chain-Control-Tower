"""Generate 9,000 synthetic orders for 2023–2025, one product per order."""

import numpy as np
import pandas as pd
from datetime import timedelta

RNG = np.random.default_rng(42)
N_ORDERS = 9000
START_DATE = pd.Timestamp("2023-01-01")
END_DATE = pd.Timestamp("2025-12-31")

# Product, supplier and warehouse attributes
CATEGORIES = ["Electronics", "Automotive Parts", "Industrial Equipment",
              "Consumer Goods", "Packaging Materials", "Raw Materials"]

WAREHOUSES = pd.DataFrame({
    "Warehouse": ["WH-North", "WH-South", "WH-East", "WH-West", "WH-Central"],
    "Capacity": [50000, 35000, 42000, 38000, 60000],
})

REGIONS = ["North America", "Europe", "Asia Pacific", "Latin America",
           "Middle East & Africa", "Australia & Oceania"]

N_SUPPLIERS = 18
suppliers = pd.DataFrame({
    "Supplier": [f"Supplier-{i:02d}" for i in range(1, N_SUPPLIERS + 1)],
    "BaseReliability": RNG.beta(6, 2, N_SUPPLIERS),
    "BaseLeadTimeDays": RNG.integers(5, 30, N_SUPPLIERS),
    "CostFactor": RNG.normal(1.0, 0.12, N_SUPPLIERS).round(3),
})

N_PRODUCTS = 60
products = pd.DataFrame({
    "Product ID": [f"PRD-{i:04d}" for i in range(1, N_PRODUCTS + 1)],
    "Product Category": RNG.choice(CATEGORIES, N_PRODUCTS),
    "UnitCost": RNG.uniform(5, 400, N_PRODUCTS).round(2),
})
category_margin_boost = {
    "Electronics": 0.15, "Automotive Parts": 0.05, "Industrial Equipment": 0.08,
    "Consumer Goods": 0.20, "Packaging Materials": 0.10, "Raw Materials": 0.02,
}
products["BaseMarginPct"] = products["Product Category"].map(category_margin_boost) \
    + RNG.uniform(0.05, 0.25, N_PRODUCTS)
products["Supplier"] = RNG.choice(suppliers["Supplier"], N_PRODUCTS)
products["ReorderLevel"] = RNG.integers(50, 500, N_PRODUCTS)

# The upper bound is exclusive, so add a day to include December 31.
order_dates = pd.to_datetime(
    RNG.integers(START_DATE.value // 10**9,
                 (END_DATE + pd.Timedelta(days=1)).value // 10**9, N_ORDERS),
    unit="s"
)
# Give September through December more weight when resampling order dates.
month_weight = {1: .8, 2: .8, 3: .9, 4: .95, 5: 1.0, 6: .9,
                7: .85, 8: .9, 9: 1.1, 10: 1.25, 11: 1.35, 12: 1.2}
weights = order_dates.month.map(month_weight).to_numpy()
weights = weights / weights.sum()
order_dates = pd.Series(RNG.choice(order_dates, size=N_ORDERS, p=weights, replace=True))

prod_idx = RNG.integers(0, N_PRODUCTS, N_ORDERS)
picked_products = products.iloc[prod_idx].reset_index(drop=True)
sup_lookup = suppliers.set_index("Supplier")

df = pd.DataFrame({
    "Order ID": [f"ORD-{100000+i}" for i in range(N_ORDERS)],
    "Order Date": order_dates.values,
    "Product ID": picked_products["Product ID"],
    "Product Category": picked_products["Product Category"],
    "Supplier": picked_products["Supplier"],
    "Warehouse": RNG.choice(WAREHOUSES["Warehouse"], N_ORDERS),
})

reliability = df["Supplier"].map(sup_lookup["BaseReliability"])
base_lead = df["Supplier"].map(sup_lookup["BaseLeadTimeDays"])
cost_factor = df["Supplier"].map(sup_lookup["CostFactor"])

# Lower reliability increases the spread around the supplier's base lead time.
lead_noise = RNG.normal(0, 1, N_ORDERS) * (1.5 + (1 - reliability) * 6)
df["Lead Time"] = np.clip((base_lead + lead_noise).round(), 1, 60).astype(int)

# Only days beyond the supplier's promised lead time count as delay.
promised_lead = base_lead.round().astype(int)
delay_days = np.clip(df["Lead Time"] - promised_lead, 0, None)
df["Delivery Date"] = df["Order Date"] + pd.to_timedelta(df["Lead Time"], unit="D")
df["Delivery Delay (Days)"] = delay_days

# Cancellation takes precedence over the simulated delay.
status_roll = RNG.uniform(0, 1, N_ORDERS)
cancel_thresh = 0.03
df["Order Status"] = np.select(
    [status_roll < cancel_thresh, delay_days > 0],
    ["Cancelled", "Delayed"],
    default="Delivered"
)

unit_cost = picked_products["UnitCost"].to_numpy()
reorder_level = picked_products["ReorderLevel"].to_numpy()
df["Reorder Level"] = reorder_level

df["Sales Quantity"] = np.clip(
    RNG.poisson(lam=np.clip(reorder_level / 15, 1, None)), 1, None
).astype(int)
df.loc[df["Order Status"] == "Cancelled", "Sales Quantity"] = 0

# Each order has its own inventory snapshot. Estimated sales during lead time
# reduce starting stock, with no balance carried over from earlier orders.
daily_velocity = df["Sales Quantity"] / RNG.uniform(3, 10, N_ORDERS)  # days between similar orders
starting_stock = reorder_level * RNG.uniform(1.1, 1.9, N_ORDERS)
depletion = daily_velocity * df["Lead Time"]
noise = RNG.normal(0, reorder_level * 0.08, N_ORDERS)
df["Inventory Quantity"] = np.clip(starting_stock - depletion + noise, 0, None).round().astype(int)

df["Purchase Cost"] = (unit_cost * cost_factor.to_numpy() * df["Sales Quantity"]).round(2)
margin_pct = picked_products["BaseMarginPct"].to_numpy() + RNG.normal(0, 0.03, N_ORDERS)
margin_pct = np.clip(margin_pct, 0.02, 0.6)
df["Sales Revenue"] = (df["Purchase Cost"] / (1 - margin_pct)).round(2)
df.loc[df["Order Status"] == "Cancelled", ["Purchase Cost", "Sales Revenue"]] = 0.0
df["Profit Margin"] = np.where(
    df["Sales Revenue"] > 0,
    ((df["Sales Revenue"] - df["Purchase Cost"]) / df["Sales Revenue"]).round(4),
    0.0
)

df["Transportation Cost"] = (
    (df["Lead Time"] * RNG.uniform(8, 22, N_ORDERS)) +
    (df["Sales Quantity"] * RNG.uniform(0.3, 1.2, N_ORDERS))
).round(2)

# Assign a single region to each customer across repeat orders.
N_CUSTOMERS = 1400
df["Customer ID"] = RNG.integers(1, N_CUSTOMERS + 1, N_ORDERS)
df["Customer ID"] = df["Customer ID"].apply(lambda x: f"CUST-{x:05d}")
customer_ids = df["Customer ID"].unique()
customer_regions = dict(zip(customer_ids, RNG.choice(REGIONS, len(customer_ids))))
df["Customer Region"] = df["Customer ID"].map(customer_regions)

# Keep the raw CSV columns in the order expected by the MySQL importer.
cols = ["Order ID", "Order Date", "Product ID", "Product Category", "Supplier",
        "Warehouse", "Inventory Quantity", "Reorder Level", "Lead Time",
        "Transportation Cost", "Delivery Date", "Delivery Delay (Days)",
        "Sales Quantity", "Sales Revenue", "Customer Region", "Customer ID",
        "Order Status", "Purchase Cost", "Profit Margin"]
df = df[cols].sort_values("Order Date").reset_index(drop=True)

# Simulate missing source values before applying the pre-dispatch cancellation rules.
for col, frac in [("Transportation Cost", 0.015), ("Delivery Date", 0.01),
                   ("Customer Region", 0.005)]:
    mask = RNG.random(len(df)) < frac
    df.loc[mask, col] = np.nan

cancelled = df["Order Status"].eq("Cancelled")
df.loc[cancelled, "Delivery Date"] = pd.NaT
df.loc[cancelled, "Transportation Cost"] = 0.0

out_path = "data/supply_chain_orders.csv"
df.to_csv(out_path, index=False)
print(f"Saved {len(df):,} rows -> {out_path}")
print(df.isna().sum()[df.isna().sum() > 0])
