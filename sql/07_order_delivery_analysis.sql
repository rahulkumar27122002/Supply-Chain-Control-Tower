USE supply_chain_db;

-- 1. Which warehouse and customer-region lanes account for the most delay days?
-- These are shipping proxies. Conditional severity excludes on-time orders.
SELECT Warehouse, `Customer Region` AS region, COUNT(*) AS shipments,
       SUM(`Delivery Delay (Days)` > 0) AS late_orders,
       ROUND(100 * AVG(`Delivery Delay (Days)` > 0), 2) AS late_pct,
       SUM(`Delivery Delay (Days)`) AS delay_days,
       ROUND(AVG(NULLIF(`Delivery Delay (Days)`, 0)), 2) AS avg_days_when_late,
       ROUND(SUM(`Transportation Cost`) / NULLIF(SUM(`Sales Quantity`), 0), 3) AS transport_per_unit
FROM fact_orders WHERE `Order Status` <> 'Cancelled'
GROUP BY Warehouse, `Customer Region` ORDER BY delay_days DESC, Warehouse, region;

-- 2. How long does delivery take for the slowest tail by warehouse?
-- Nearest-rank p95 is the first observed lead time reaching 95% cumulative coverage.
WITH transit AS (
    SELECT Warehouse, DATEDIFF(`Delivery Date`, `Order Date`) AS days_in_transit
    FROM fact_orders WHERE `Order Status` <> 'Cancelled' AND `Delivery Date` IS NOT NULL
), distribution AS (
    SELECT Warehouse, days_in_transit,
           CUME_DIST() OVER (PARTITION BY Warehouse ORDER BY days_in_transit) AS coverage
    FROM transit
)
SELECT Warehouse, COUNT(*) AS shipments, ROUND(AVG(days_in_transit), 2) AS avg_days,
       MIN(CASE WHEN coverage >= 0.95 THEN days_in_transit END) AS p95_days,
       MAX(days_in_transit) AS max_days
FROM distribution GROUP BY Warehouse ORDER BY p95_days DESC, Warehouse;

-- 3. How much of each order month's workload carries into the next month or later?
-- Group by order month so deliveries after the order-history cutoff remain included.
SELECT d.`YearMonth` AS order_month, COUNT(*) AS shipments,
       SUM(f.`Delivery Date` >= LAST_DAY(d.`Date`) + INTERVAL 1 DAY) AS delivered_later,
       ROUND(100 * AVG(f.`Delivery Date` >= LAST_DAY(d.`Date`) + INTERVAL 1 DAY), 2) AS carryover_pct,
       SUM(f.`Delivery Date` >= LAST_DAY(d.`Date`) + INTERVAL 1 DAY
           AND f.`Delivery Delay (Days)` > 0) AS late_carryovers
FROM fact_orders f JOIN dim_date d ON d.`Date` = DATE(f.`Order Date`)
WHERE f.`Order Status` <> 'Cancelled' AND f.`Delivery Date` IS NOT NULL
GROUP BY d.`YearMonth` ORDER BY order_month;
