-- Supply Chain Control Tower | MySQL 8.0.32
-- Run section 1 first. Section 2 is manual. Run section 3 after import.
-- Use an empty schema. IF NOT EXISTS does not migrate existing tables.

-- 1. Schema
CREATE DATABASE IF NOT EXISTS supply_chain_db
    CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE supply_chain_db;

CREATE TABLE IF NOT EXISTS dim_date (
    `Date` DATE NOT NULL,
    `Year` SMALLINT UNSIGNED NOT NULL,
    `Month` TINYINT UNSIGNED NOT NULL,
    `MonthName` CHAR(3) NOT NULL,
    `Quarter` TINYINT UNSIGNED NOT NULL,
    `YearMonth` CHAR(7) NOT NULL,
    PRIMARY KEY (`Date`)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS dim_product (
    `Product ID` VARCHAR(16) NOT NULL,
    `Product Category` VARCHAR(64) NOT NULL,
    `Reorder Level` INT UNSIGNED NOT NULL,
    PRIMARY KEY (`Product ID`)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS dim_supplier (
    `Supplier` VARCHAR(32) NOT NULL PRIMARY KEY
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS dim_warehouse (
    `Warehouse` VARCHAR(32) NOT NULL PRIMARY KEY
) ENGINE=InnoDB;

-- Keep raw orders independent of derived tables and retain original missing values.
CREATE TABLE IF NOT EXISTS supply_chain_orders (
    `Order ID` VARCHAR(16) NOT NULL,
    `Order Date` DATETIME NOT NULL,
    `Product ID` VARCHAR(16) NOT NULL,
    `Product Category` VARCHAR(64) NOT NULL,
    `Supplier` VARCHAR(32) NOT NULL,
    `Warehouse` VARCHAR(32) NOT NULL,
    `Inventory Quantity` INT UNSIGNED NOT NULL,
    `Reorder Level` INT UNSIGNED NOT NULL,
    `Lead Time` SMALLINT UNSIGNED NOT NULL,
    `Transportation Cost` DECIMAL(14,3) NULL,
    `Delivery Date` DATETIME NULL,
    `Delivery Delay (Days)` SMALLINT UNSIGNED NOT NULL,
    `Sales Quantity` INT UNSIGNED NOT NULL,
    `Sales Revenue` DECIMAL(14,2) NOT NULL,
    `Customer Region` VARCHAR(64) NULL,
    `Customer ID` VARCHAR(16) NOT NULL,
    `Order Status` VARCHAR(16) NOT NULL,
    `Purchase Cost` DECIMAL(14,2) NOT NULL,
    `Profit Margin` DECIMAL(6,4) NOT NULL,
    PRIMARY KEY (`Order ID`)
) ENGINE=InnoDB;

-- Preserve timestamps. Calendar coverage is checked using DATE() in section 3.
CREATE TABLE IF NOT EXISTS fact_orders (
    `Order ID` VARCHAR(16) NOT NULL,
    `Order Date` DATETIME NOT NULL,
    `Product ID` VARCHAR(16) NOT NULL,
    `Product Category` VARCHAR(64) NOT NULL,
    `Supplier` VARCHAR(32) NOT NULL,
    `Warehouse` VARCHAR(32) NOT NULL,
    `Inventory Quantity` INT UNSIGNED NOT NULL,
    `Reorder Level` INT UNSIGNED NOT NULL,
    `Lead Time` SMALLINT UNSIGNED NOT NULL,
    `Transportation Cost` DECIMAL(14,3) NOT NULL,
    `Delivery Date` DATETIME NULL,
    `Delivery Delay (Days)` SMALLINT UNSIGNED NOT NULL,
    `Sales Quantity` INT UNSIGNED NOT NULL,
    `Sales Revenue` DECIMAL(14,2) NOT NULL,
    `Customer Region` VARCHAR(64) NOT NULL,
    `Customer ID` VARCHAR(16) NOT NULL,
    `Order Status` VARCHAR(16) NOT NULL,
    `Purchase Cost` DECIMAL(14,2) NOT NULL,
    `Profit Margin` DECIMAL(6,4) NOT NULL,
    `Is On-Time` BOOLEAN NOT NULL,
    `Is Stockout Risk` BOOLEAN NOT NULL,
    PRIMARY KEY (`Order ID`),
    FOREIGN KEY (`Product ID`) REFERENCES dim_product (`Product ID`),
    FOREIGN KEY (`Supplier`) REFERENCES dim_supplier (`Supplier`),
    FOREIGN KEY (`Warehouse`) REFERENCES dim_warehouse (`Warehouse`)
) ENGINE=InnoDB;

-- YearMonth repeats in dim_date and cannot identify a single day.
CREATE TABLE IF NOT EXISTS kpi_monthly_summary (
    `YearMonth` CHAR(7) NOT NULL,
    `Revenue` DECIMAL(24,10) NOT NULL,
    `Units_Sold` INT UNSIGNED NOT NULL,
    `Avg_Profit_Margin` DECIMAL(19,17) NOT NULL,
    `On_Time_Rate` DECIMAL(19,17) NOT NULL,
    `Stockout_Risk_Orders` INT UNSIGNED NOT NULL,
    `Avg_Transportation_Cost` DECIMAL(24,16) NOT NULL,
    PRIMARY KEY (`YearMonth`)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS kpi_supplier_performance (
    `Supplier` VARCHAR(32) NOT NULL,
    `Orders` INT UNSIGNED NOT NULL,
    `On_Time_Rate` DECIMAL(5,3) NOT NULL,
    `Avg_Lead_Time` DECIMAL(22,16) NOT NULL,
    `Cancelled_Rate` DECIMAL(5,3) NOT NULL,
    `Total_Purchase_Cost` DECIMAL(16,2) NOT NULL,
    `Avg_Transportation_Cost` DECIMAL(24,16) NOT NULL,
    PRIMARY KEY (`Supplier`),
    FOREIGN KEY (`Supplier`) REFERENCES dim_supplier (`Supplier`)
) ENGINE=InnoDB;

-- 2. MySQL Workbench import (no LOCAL INFILE required)
-- Refresh SCHEMAS. Right-click supply_chain_db > Table Data Import Wizard.
-- Repeat for each CSV. Select UTF-8, comma separator, double-quote enclosure,
-- first row as headers. Check exact column mappings and the preview before import.
-- Use YYYY-MM-DD for Date and keep YearMonth as text. Check the import log
-- after every file. Stop on errors or skipped rows. Do not truncate or reimport.
--
-- A. From data/powerbi/, use existing tables with matching file stems in order:
--    dim_date.csv, dim_product.csv, dim_supplier.csv, dim_warehouse.csv,
--    kpi_monthly_summary.csv, kpi_supplier_performance.csv.
--    Keep decimal values at full precision and do not map them to FLOAT.
--
-- B. For the two order files choose Create new table in supply_chain_db.
--    Set ALL staging columns to TEXT, preserving the exact headers and blanks.
--    data/supply_chain_orders.csv   -> stage_supply_chain_orders
--    data/powerbi/fact_orders.csv   -> stage_fact_orders
--    Confirm 9,000 imported rows per stage. In the SQL editor select only
--    the statements INSIDE the block below and execute once. They convert
--    empty fields to SQL NULL and textual flags to 1/0. Keep strict mode on.
--    The wizard-created staging tables remain available for troubleshooting.
/*
USE supply_chain_db;
INSERT INTO supply_chain_orders (
    `Order ID`, `Order Date`, `Product ID`,
    `Product Category`, `Supplier`, `Warehouse`,
    `Inventory Quantity`, `Reorder Level`, `Lead Time`,
    `Transportation Cost`, `Delivery Date`, `Delivery Delay (Days)`,
    `Sales Quantity`, `Sales Revenue`, `Customer Region`,
    `Customer ID`, `Order Status`, `Purchase Cost`,
    `Profit Margin`
)
SELECT
    `Order ID`, `Order Date`, `Product ID`,
    `Product Category`, `Supplier`, `Warehouse`,
    `Inventory Quantity`, `Reorder Level`, `Lead Time`,
    NULLIF(TRIM(`Transportation Cost`), ''), NULLIF(TRIM(`Delivery Date`), ''), `Delivery Delay (Days)`,
    `Sales Quantity`, `Sales Revenue`, NULLIF(TRIM(`Customer Region`), ''),
    `Customer ID`, `Order Status`, `Purchase Cost`,
    `Profit Margin`
FROM stage_supply_chain_orders;

INSERT INTO fact_orders (
    `Order ID`, `Order Date`, `Product ID`,
    `Product Category`, `Supplier`, `Warehouse`,
    `Inventory Quantity`, `Reorder Level`, `Lead Time`,
    `Transportation Cost`, `Delivery Date`, `Delivery Delay (Days)`,
    `Sales Quantity`, `Sales Revenue`, `Customer Region`,
    `Customer ID`, `Order Status`, `Purchase Cost`,
    `Profit Margin`, `Is On-Time`, `Is Stockout Risk`
)
SELECT
    `Order ID`, `Order Date`, `Product ID`,
    `Product Category`, `Supplier`, `Warehouse`,
    `Inventory Quantity`, `Reorder Level`, `Lead Time`,
    NULLIF(TRIM(`Transportation Cost`), ''), NULLIF(TRIM(`Delivery Date`), ''), `Delivery Delay (Days)`,
    `Sales Quantity`, `Sales Revenue`, NULLIF(TRIM(`Customer Region`), ''),
    `Customer ID`, `Order Status`, `Purchase Cost`,
    `Profit Margin`, CASE TRIM(`Is On-Time`) WHEN 'True' THEN 1 WHEN 'False' THEN 0 END, CASE TRIM(`Is Stockout Risk`) WHEN 'True' THEN 1 WHEN 'False' THEN 0 END
FROM stage_fact_orders;
*/

-- 3. Run after import. Expected counts refer to the regenerated snapshot.
SELECT 'supply_chain_orders' AS table_name, COUNT(*) AS actual_rows, 9000 AS expected_rows FROM supply_chain_orders
UNION ALL SELECT 'fact_orders', COUNT(*), 9000 FROM fact_orders
UNION ALL SELECT 'dim_date', COUNT(*), 1127 FROM dim_date
UNION ALL SELECT 'dim_product', COUNT(*), 60 FROM dim_product
UNION ALL SELECT 'dim_supplier', COUNT(*), 17 FROM dim_supplier
UNION ALL SELECT 'dim_warehouse', COUNT(*), 5 FROM dim_warehouse
UNION ALL SELECT 'kpi_monthly_summary', COUNT(*), 36 FROM kpi_monthly_summary
UNION ALL SELECT 'kpi_supplier_performance', COUNT(*), 17 FROM kpi_supplier_performance;

-- Expect zero exceptions.
SELECT COUNT(*) AS order_exceptions
FROM fact_orders AS f
LEFT JOIN supply_chain_orders AS r ON r.`Order ID` = f.`Order ID`
LEFT JOIN dim_date AS o ON o.`Date` = DATE(f.`Order Date`)
LEFT JOIN dim_date AS d ON d.`Date` = DATE(f.`Delivery Date`)
WHERE r.`Order ID` IS NULL OR o.`Date` IS NULL
   OR (f.`Order Status` <> 'Cancelled' AND d.`Date` IS NULL)
   OR (f.`Order Status` = 'Cancelled'
       AND (f.`Delivery Date` IS NOT NULL OR f.`Transportation Cost` <> 0));
