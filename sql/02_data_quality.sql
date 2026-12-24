USE supply_chain_db;

-- 1. Did the load preserve one row per order in both directions?
SELECT 'raw' AS dataset, COUNT(*) AS row_count, COUNT(DISTINCT r.`Order ID`) AS unique_ids,
       COUNT(*) - COUNT(DISTINCT r.`Order ID`) AS duplicate_ids,
       SUM(f.`Order ID` IS NULL) AS missing_in_other
FROM supply_chain_orders r LEFT JOIN fact_orders f USING (`Order ID`)
UNION ALL
SELECT 'fact', COUNT(*), COUNT(DISTINCT f.`Order ID`),
       COUNT(*) - COUNT(DISTINCT f.`Order ID`), SUM(r.`Order ID` IS NULL)
FROM fact_orders f LEFT JOIN supply_chain_orders r USING (`Order ID`);

-- 2. Which gaps were filled? Missing delivery dates on cancellations are intentional.
SELECT r.`Order Status` AS order_status, COUNT(*) AS orders_total,
       SUM(r.`Transportation Cost` IS NULL AND f.`Transportation Cost` IS NOT NULL) AS costs_filled,
       SUM(r.`Delivery Date` IS NULL AND f.`Delivery Date` IS NOT NULL) AS dates_filled,
       SUM(r.`Customer Region` IS NULL AND f.`Customer Region` IS NOT NULL) AS regions_filled,
       SUM(f.`Delivery Date` IS NULL) AS remaining_null_dates,
       SUM(f.`Customer Region` IN ('', 'Unknown')) AS unresolved_regions
FROM supply_chain_orders r JOIN fact_orders f USING (`Order ID`)
GROUP BY r.`Order Status`
ORDER BY order_status;

-- 3. Do business rules, dimension attributes and both calendar keys agree? Expect zero errors.
SELECT SUM(f.`Order Status` NOT IN ('Cancelled','Delivered','Delayed')
           OR (f.`Order Status` = 'Cancelled' AND (f.`Delivery Date` IS NOT NULL
               OR f.`Transportation Cost` <> 0 OR f.`Sales Quantity` <> 0
               OR f.`Sales Revenue` <> 0 OR f.`Purchase Cost` <> 0))
           OR (f.`Order Status` <> 'Cancelled' AND (f.`Delivery Date` IS NULL
               OR (f.`Order Status` = 'Delayed') <> (f.`Delivery Delay (Days)` > 0)
               OR f.`Delivery Date` <> DATE_ADD(f.`Order Date`, INTERVAL f.`Lead Time` DAY)))) AS lifecycle_errors,
       SUM(f.`Is On-Time` <> (f.`Order Status` = 'Delivered' AND f.`Delivery Delay (Days)` = 0)
           OR f.`Is Stockout Risk` <> (f.`Inventory Quantity` < f.`Reorder Level`)) AS flag_errors,
       SUM(p.`Product ID` IS NULL OR s.Supplier IS NULL OR w.Warehouse IS NULL
           OR p.`Product Category` <> f.`Product Category` OR p.`Reorder Level` <> f.`Reorder Level`) AS dimension_errors,
       SUM(o.`Date` IS NULL OR (f.`Delivery Date` IS NOT NULL AND d.`Date` IS NULL)) AS calendar_errors,
       SUM(ABS(f.`Profit Margin` - COALESCE((f.`Sales Revenue` - f.`Purchase Cost`)
           / NULLIF(f.`Sales Revenue`, 0), 0)) > 0.00005) AS margin_errors
FROM fact_orders f
LEFT JOIN dim_product p USING (`Product ID`)
LEFT JOIN dim_supplier s USING (Supplier)
LEFT JOIN dim_warehouse w USING (Warehouse)
LEFT JOIN dim_date o ON o.`Date` = DATE(f.`Order Date`)
LEFT JOIN dim_date d ON d.`Date` = DATE(f.`Delivery Date`);
