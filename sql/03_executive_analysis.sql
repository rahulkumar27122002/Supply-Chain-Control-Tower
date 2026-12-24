USE supply_chain_db;

-- 1. What did orders earn before and after transport? Other operating expenses are unavailable.
SELECT COUNT(*) AS orders_placed, SUM(`Order Status` <> 'Cancelled') AS active_orders,
       ROUND(100 * AVG(`Order Status` = 'Cancelled'), 2) AS cancelled_pct,
       SUM(`Sales Revenue`) AS revenue, SUM(`Sales Revenue` - `Purchase Cost`) AS gross_profit,
       ROUND(100 * SUM(`Sales Revenue` - `Purchase Cost`) / NULLIF(SUM(`Sales Revenue`), 0), 2) AS gross_margin_pct,
       SUM(`Sales Revenue` - `Purchase Cost` - `Transportation Cost`) AS profit_after_transport,
       ROUND(100 * SUM(`Is On-Time`) / NULLIF(SUM(`Order Status` <> 'Cancelled'), 0), 2) AS on_time_pct
FROM fact_orders;

-- 2. Which regions contribute the most revenue, and how profitable are they?
WITH regions AS (
    SELECT `Customer Region` AS region, COUNT(DISTINCT `Customer ID`) AS buyers,
           SUM(`Sales Revenue`) AS revenue, SUM(`Sales Revenue` - `Purchase Cost`) AS gross_profit
    FROM fact_orders WHERE `Order Status` <> 'Cancelled'
    GROUP BY `Customer Region`
)
SELECT region, buyers, revenue, gross_profit,
       ROUND(100 * revenue / NULLIF(SUM(revenue) OVER (), 0), 2) AS revenue_share_pct,
       ROUND(100 * gross_profit / NULLIF(revenue, 0), 2) AS gross_margin_pct
FROM regions ORDER BY revenue DESC, region;

-- 3. How much revenue depends on the ten largest buyers? Shares use all buyers.
WITH buyers AS (
    SELECT `Customer ID` AS customer_id, COUNT(*) AS purchases,
           SUM(`Sales Revenue`) AS revenue, MAX(DATE(`Order Date`)) AS last_purchase
    FROM fact_orders WHERE `Order Status` <> 'Cancelled'
    GROUP BY `Customer ID`
)
SELECT customer_id, purchases, last_purchase, revenue,
       ROUND(100 * SUM(revenue) OVER (ORDER BY revenue DESC, customer_id ROWS UNBOUNDED PRECEDING)
             / NULLIF(SUM(revenue) OVER (), 0), 2) AS cumulative_revenue_pct
FROM buyers ORDER BY revenue DESC, customer_id LIMIT 10;
