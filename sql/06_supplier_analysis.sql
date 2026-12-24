USE supply_chain_db;

-- 1. Which suppliers combine high spend with poor service?
-- Cancellation rates use all orders. Service and lead time use noncancelled orders.
SELECT s.Supplier, COUNT(*) AS orders_placed,
       SUM(f.`Order Status` <> 'Cancelled') AS active_orders,
       ROUND(100 * AVG(f.`Order Status` = 'Cancelled'), 2) AS cancelled_pct,
       ROUND(100 * SUM(f.`Is On-Time`) / NULLIF(SUM(f.`Order Status` <> 'Cancelled'), 0), 2) AS on_time_pct,
       ROUND(AVG(CASE WHEN f.`Order Status` <> 'Cancelled' THEN f.`Lead Time` END), 2) AS avg_lead_days,
       SUM(f.`Purchase Cost`) AS spend
FROM dim_supplier s JOIN fact_orders f USING (Supplier)
GROUP BY s.Supplier ORDER BY spend DESC, s.Supplier;

-- 2. How concentrated is purchasing within each category?
-- Supplier counts reflect observed purchases, not alternative sourcing capacity.
WITH spend AS (
    SELECT `Product Category` AS category, Supplier, SUM(`Purchase Cost`) AS amount
    FROM fact_orders WHERE `Order Status` <> 'Cancelled'
    GROUP BY `Product Category`, Supplier
), shares AS (
    SELECT category, Supplier, amount, COUNT(*) OVER (PARTITION BY category) AS supplier_count,
           SUM(amount) OVER (PARTITION BY category) AS category_spend,
           ROW_NUMBER() OVER (PARTITION BY category ORDER BY amount DESC, Supplier) AS spend_rank
    FROM spend
)
SELECT category, supplier_count, Supplier AS leading_supplier, amount, category_spend,
       ROUND(100 * amount / NULLIF(category_spend, 0), 2) AS leading_share_pct
FROM shares WHERE spend_rank = 1 ORDER BY leading_share_pct DESC, category;

-- 3. Where has on-time performance deteriorated year over year?
-- Show order counts for both years to reveal small comparison bases.
WITH annual AS (
    SELECT Supplier, YEAR(`Order Date`) AS yr, COUNT(*) AS orders_served,
           AVG(CAST(`Is On-Time` AS DECIMAL(12,8))) AS service_rate
    FROM fact_orders WHERE `Order Status` <> 'Cancelled'
    GROUP BY Supplier, YEAR(`Order Date`)
)
SELECT a.yr, a.Supplier, b.orders_served AS prior_orders, a.orders_served,
       ROUND(100 * b.service_rate, 2) AS prior_pct, ROUND(100 * a.service_rate, 2) AS current_pct,
       ROUND(100 * (a.service_rate - b.service_rate), 2) AS change_pp
FROM annual a JOIN annual b ON b.Supplier = a.Supplier AND b.yr = a.yr - 1
WHERE a.service_rate < b.service_rate
ORDER BY a.yr, change_pp, a.Supplier;
