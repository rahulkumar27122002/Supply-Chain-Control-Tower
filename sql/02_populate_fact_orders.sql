-- MySQL 8.0.32. Read-only projection shared by preview and authorized INSERT.
-- populate_fact_orders.py supplies the destination column list and transaction.
WITH ranked_costs AS (
    SELECT `Warehouse`, `Transportation Cost` AS cost,
           ROW_NUMBER() OVER (
               PARTITION BY `Warehouse` ORDER BY `Transportation Cost`, `Order ID`
           ) AS pos_in_group,
           COUNT(*) OVER (PARTITION BY `Warehouse`) AS group_size
    FROM supply_chain_orders
    WHERE `Order Status` <> 'Cancelled' AND `Transportation Cost` IS NOT NULL
),
warehouse_medians AS (
    SELECT `Warehouse`, AVG(cost) AS median_cost
    FROM ranked_costs
    WHERE pos_in_group IN ((group_size + 1) DIV 2, (group_size + 2) DIV 2)
    GROUP BY `Warehouse`
),
region_counts AS (
    SELECT `Customer ID`,
           `Customer Region` COLLATE utf8mb4_0900_bin AS region_name,
           COUNT(*) AS frequency_count
    FROM supply_chain_orders
    WHERE `Customer Region` IS NOT NULL
    GROUP BY `Customer ID`, `Customer Region` COLLATE utf8mb4_0900_bin
),
ranked_regions AS (
    -- Binary Unicode order selects the first sorted mode on frequency ties.
    SELECT `Customer ID`, region_name,
           ROW_NUMBER() OVER (
               PARTITION BY `Customer ID`
               ORDER BY frequency_count DESC, region_name COLLATE utf8mb4_0900_bin
           ) AS region_rank
    FROM region_counts
)
SELECT o.`Order ID` AS `Order ID`,
       o.`Order Date` AS `Order Date`,
       o.`Product ID` AS `Product ID`,
       o.`Product Category` AS `Product Category`,
       o.`Supplier` AS `Supplier`,
       o.`Warehouse` AS `Warehouse`,
       o.`Inventory Quantity` AS `Inventory Quantity`,
       o.`Reorder Level` AS `Reorder Level`,
       o.`Lead Time` AS `Lead Time`,
       CAST(CASE WHEN o.`Order Status` = 'Cancelled' THEN 0
                 ELSE COALESCE(o.`Transportation Cost`, w.median_cost)
            END AS DECIMAL(14,3)) AS `Transportation Cost`,
       CASE WHEN o.`Order Status` = 'Cancelled' THEN NULL
            ELSE COALESCE(o.`Delivery Date`,
                          DATE_ADD(o.`Order Date`, INTERVAL o.`Lead Time` DAY))
       END AS `Delivery Date`,
       o.`Delivery Delay (Days)` AS `Delivery Delay (Days)`,
       o.`Sales Quantity` AS `Sales Quantity`,
       o.`Sales Revenue` AS `Sales Revenue`,
       COALESCE(r.region_name, 'Unknown') AS `Customer Region`,
       o.`Customer ID` AS `Customer ID`,
       o.`Order Status` AS `Order Status`,
       o.`Purchase Cost` AS `Purchase Cost`,
       o.`Profit Margin` AS `Profit Margin`,
       (o.`Order Status` = 'Delivered' AND o.`Delivery Delay (Days)` = 0) AS `Is On-Time`,
       (o.`Inventory Quantity` < o.`Reorder Level`) AS `Is Stockout Risk`
FROM supply_chain_orders AS o
LEFT JOIN warehouse_medians AS w ON w.`Warehouse` = o.`Warehouse`
LEFT JOIN ranked_regions AS r ON r.`Customer ID` = o.`Customer ID` AND r.region_rank = 1;
