USE supply_chain_db;

-- Sales units proxy observed demand. Unmet demand is unavailable.
-- 1. How are monthly sales changing against last month and the same month last year?
-- Build a calendar spine within the order history only. First comparisons stay NULL.
WITH months AS (
    SELECT DISTINCT d.`YearMonth` AS ym
    FROM dim_date d
    WHERE d.`Date` BETWEEN (SELECT MIN(DATE(`Order Date`)) FROM fact_orders)
                       AND (SELECT MAX(DATE(`Order Date`)) FROM fact_orders)
), sales AS (
    SELECT d.`YearMonth` AS ym, SUM(f.`Sales Quantity`) AS units
    FROM fact_orders f JOIN dim_date d ON d.`Date` = DATE(f.`Order Date`)
    WHERE f.`Order Status` <> 'Cancelled' GROUP BY d.`YearMonth`
), series AS (
    SELECT ym, COALESCE(units, 0) AS units FROM months LEFT JOIN sales USING (ym)
), trends AS (
    SELECT ym, units, LAG(units) OVER (ORDER BY ym) AS prev_month,
           LAG(units, 12) OVER (ORDER BY ym) AS prev_year,
           AVG(units) OVER (ORDER BY ym ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS trailing_avg
    FROM series
)
SELECT ym, units, ROUND(trailing_avg, 2) AS avg_units_up_to_3m,
       ROUND(100.000000 * (units - prev_month) / NULLIF(prev_month, 0), 2) AS mom_pct,
       ROUND(100.000000 * (units - prev_year) / NULLIF(prev_year, 0), 2) AS yoy_pct
FROM trends ORDER BY ym;

-- 2. Which categories drive the change in units between consecutive calendar years?
WITH annual AS (
    SELECT YEAR(`Order Date`) AS sales_year, `Product Category` AS category,
           SUM(`Sales Quantity`) AS units
    FROM fact_orders WHERE `Order Status` <> 'Cancelled'
    GROUP BY YEAR(`Order Date`), `Product Category`
)
SELECT a.sales_year, a.category, a.units, b.units AS prior_units,
       a.units - b.units AS change_units,
       ROUND(100.000000 * (a.units - b.units) / NULLIF(b.units, 0), 2) AS growth_pct
FROM annual a JOIN annual b ON b.category = a.category AND b.sales_year = a.sales_year - 1
ORDER BY a.sales_year, change_units DESC, a.category;

-- 3. Which calendar months run above the average month's unit sales?
-- Use years with all twelve months represented. An index of 100 equals the yearly monthly mean.
WITH monthly AS (
    SELECT YEAR(`Order Date`) AS yr, MONTH(`Order Date`) AS mo, SUM(`Sales Quantity`) AS units
    FROM fact_orders WHERE `Order Status` <> 'Cancelled'
    GROUP BY YEAR(`Order Date`), MONTH(`Order Date`)
), indexed_months AS (
    SELECT mo, units, COUNT(*) OVER (PARTITION BY yr) AS months_observed,
           1200.000000 * units / NULLIF(SUM(units) OVER (PARTITION BY yr), 0) AS demand_index
    FROM monthly
)
SELECT mo, COUNT(*) AS years_observed, ROUND(AVG(demand_index), 2) AS mean_demand_index,
       ROUND(AVG(units), 2) AS avg_units
FROM indexed_months
WHERE months_observed = 12 GROUP BY mo ORDER BY mo;
