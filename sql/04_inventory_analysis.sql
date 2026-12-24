USE supply_chain_db;

-- 1. Where are reorder breaches frequent or deep? Each row is an order snapshot.
-- Breach depth is conditional on a breach. These snapshots cannot measure inventory turnover.
SELECT w.Warehouse, COUNT(*) AS observations, SUM(f.`Is Stockout Risk`) AS breaches,
       ROUND(100 * AVG(f.`Is Stockout Risk`), 2) AS breach_pct,
       ROUND(AVG(CASE WHEN f.`Is Stockout Risk` = 1
                      THEN f.`Reorder Level` - f.`Inventory Quantity` END), 2) AS avg_gap_units
FROM fact_orders f JOIN dim_warehouse w USING (Warehouse)
WHERE f.`Order Status` <> 'Cancelled'
GROUP BY w.Warehouse ORDER BY breach_pct DESC, w.Warehouse;

-- 2. Which three products per category most often fall below their thresholds?
-- Use unrounded rates to rank. Break ties by observation count, then product ID.
WITH products AS (
    SELECT p.`Product Category` AS category, p.`Product ID` AS product_id,
           COUNT(*) AS observations, SUM(f.`Is Stockout Risk`) AS breaches,
           AVG(CAST(f.`Is Stockout Risk` AS DECIMAL(12,8))) AS breach_rate
    FROM fact_orders f JOIN dim_product p USING (`Product ID`)
    WHERE f.`Order Status` <> 'Cancelled'
    GROUP BY p.`Product Category`, p.`Product ID`
), ranked AS (
    SELECT products.*, ROW_NUMBER() OVER (
        PARTITION BY category ORDER BY breach_rate DESC, observations DESC, product_id
    ) AS position_in_category
    FROM products
)
SELECT category, position_in_category, product_id, observations, breaches,
       ROUND(100 * breach_rate, 2) AS breach_pct
FROM ranked WHERE position_in_category <= 3 ORDER BY category, position_in_category;

-- 3. Which product/warehouse pairs need review based on their latest observation?
-- Show snapshot age at the dataset cutoff because these are not live balances.
WITH snapshots AS (
    SELECT `Product ID` AS product_id, Warehouse, `Order Date` AS observed_at,
           `Inventory Quantity` AS inventory_units, `Reorder Level` AS reorder_units,
           MAX(`Order Date`) OVER () AS cutoff_at,
           ROW_NUMBER() OVER (PARTITION BY `Product ID`, Warehouse
                              ORDER BY `Order Date` DESC, `Order ID` DESC) AS recency
    FROM fact_orders WHERE `Order Status` <> 'Cancelled'
)
SELECT product_id, Warehouse, observed_at, DATEDIFF(cutoff_at, observed_at) AS age_days,
       inventory_units, reorder_units, reorder_units - inventory_units AS gap_units
FROM snapshots WHERE recency = 1 AND inventory_units < reorder_units
ORDER BY gap_units DESC, product_id, Warehouse;
