# CSV reference and manual Power Query setup

For the existing PBIP project, [configure DataFolder](POWER_QUERY_M_IMPLEMENTATION.md)
and use the table below to check source types. The remaining steps describe
the transformations for a manual rebuild. Do not repeat them on loaded tables.

## 1. Connect to the CSV folder

In Power BI Desktop choose **Transform data → Manage Parameters → New Parameter**.
Create `DataFolder` as Text, pointing to the absolute `data/powerbi` directory without
a trailing separator. Use the current exports, never the backup directory.
Disable automatic date/time and relationship detection for this file.

Create a blank query named `ReadCsv`. In Advanced Editor paste the following function.
It uses comma-separated UTF-8, including the single-column dimensions.

```powerquery
(file as text) as table =>
let
    Source = Csv.Document(File.Contents(DataFolder & "/" & file),
        [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Blanks = Table.ReplaceValue(Headers, "", null, Replacer.ReplaceValue,
        Table.ColumnNames(Headers))
in
    Blanks
```

For each row below create a blank query named exactly as the file stem and use
`= ReadCsv("fact_orders.csv")` in the formula bar, substituting the filename.
Alternatively use **Get data → Text/CSV → Transform Data** for each file and remove
automatic Changed Type steps. Confirm the preview and headers before applying types.

## 2. Assign source types

Use **Change Type → Using Locale → English (United States)** for dot decimals and
ISO timestamps. Set unlisted fields to **Text** including all IDs, categories,
statuses, split names, tier labels and YYYY-MM fields. Keep leading zeros.
Use **Whole** for Whole Number, **Decimal** for Decimal Number, **Fixed** for
Fixed Decimal Number and **Logical** for True/False. Row counts precede transformations.

| File | Rows | Non-text fields |
|---|---:|---|
| `fact_orders.csv` | 9000 | Date/Time: Order Date, Delivery Date. Whole: Inventory Quantity, Reorder Level, Lead Time, Delivery Delay (Days), Sales Quantity. Fixed: Transportation Cost, Sales Revenue, Purchase Cost, Profit Margin. Logical: Is On-Time, Is Stockout Risk |
| `dim_date.csv` | 1127 | Date: Date. Whole: Year, Month, Quarter |
| `dim_product.csv` | 60 | Whole: Reorder Level |
| `dim_supplier.csv` | 17 | Supplier is Text |
| `dim_warehouse.csv` | 5 | Warehouse is Text |
| `kpi_monthly_summary.csv` | 36 | Fixed: Revenue. Whole: Units_Sold, Stockout_Risk_Orders. Decimal: Avg_Profit_Margin, On_Time_Rate, Avg_Transportation_Cost |
| `kpi_supplier_performance.csv` | 17 | Whole: Orders. Fixed: Total_Purchase_Cost. Decimal: On_Time_Rate, Avg_Lead_Time, Cancelled_Rate, Avg_Transportation_Cost |
| `forecast_demand.csv` | 234 | Whole: Units |
| `forecast_metrics.csv` | 102 | Decimal: MAE, RMSE, WAPE. Logical: Selected_Model |
| `forecast_backtest.csv` | 234 | Whole: Horizon, Actual_Units, Predicted_Units, Absolute_Error |
| `stockout_risk_scores.csv` | 60 | Whole: Reorder_Level. Decimal: Avg_Lead_Time, Avg_Sales_Qty, Avg_Inventory, Stockout_Risk_Score. Selected_Model is Text |
| `stockout_model_metrics.csv` | 5 | Whole: Observations, Positives, TN, FP, FN, TP. Decimal: Prevalence, Threshold, High_Threshold, Precision, Recall, F1, Average_Precision, Brier_Score. Logical: Selected_Model |
| `stockout_backtest.csv` | 2071 | Whole: Actual_Breach, Predicted_Breach, Training_Rows. Decimal: Score, Threshold. Date/Time: Last_Delivery, Latest_Training_Delivery |
| `stockout_feature_importance.csv` | 17 | Decimal: Importance. Retain negative coefficients |
| `supplier_clusters.csv` | 17 | Whole: Orders, Cluster. Fixed: Total_Purchase_Cost. Decimal: On_Time_Rate, Avg_Lead_Time, Cancelled_Rate, Avg_Transportation_Cost, Lead_Time_SD, Avg_Late_Delay |
| `supplier_clustering_metrics.csv` | 4 | Whole: K, Min_Size, Negative_Silhouettes, Seed, Initializations. Logical: Selected. Text: Cluster_Sizes, Features. Decimal: Silhouette, Davies_Bouldin, Calinski_Harabasz and all eight ARI fields |
| `supplier_cluster_profiles.csv` | 2 | Whole: Cluster, Supplier_Count, Orders. Fixed: Total_Purchase_Cost. Decimal: On_Time_Rate, Avg_Lead_Time, Cancelled_Rate, Avg_Transportation_Cost, Pooled_Lead_Time_SD, Avg_Late_Delay, Mean_Supplier_Lead_Time_SD, Spend_Pct |

In Data view set identifiers, Cluster, K, month numbers and precomputed rates/scores
to **Don't summarize**. Format Profit Margin and fractional rates as percentages.
Divide `forecast_metrics[WAPE]` and `supplier_cluster_profiles[Spend_Pct]` by 100
once in Power Query before applying percentage formatting. Leave DAX WAPE as a ratio.
Keep risk scores and Brier scores as decimals. Preserve three decimal places on
transport cost and four on source margin. No currency code is supplied.

## 3. Create keys and extend the calendar

In `fact_orders` use **Add Column → Custom Column** for both keys. Assign Date type.

- `OrderDateKey` uses `Date.From([Order Date])`.
- `DeliveryDateKey` uses `if [Delivery Date] = null then null else Date.From([Delivery Date])`.

Retain both timestamps. All 263 empty delivery dates belong to cancellations.
Never replace them with zero or a sentinel date. Flag missing noncancelled dates,
nonunique order IDs or unexpected conversion errors before refresh.

For `dim_date` rename the typed import to `CalendarSource` and disable its load.
Create a new blank query named `dim_date` with the following Advanced Editor code.
It preserves the original dates, appends missing future days and builds English labels.

```powerquery
let
    Last = List.Max(CalendarSource[Date]),
    End = #date(2026, 12, 31),
    Extra = List.Dates(Date.AddDays(Last, 1), List.Max({0, Duration.Days(End - Last)}),
        #duration(1, 0, 0, 0)),
    Dates = Table.FromColumns({List.Combine({CalendarSource[Date], Extra})}, type table [Date=date]),
    Y = Table.AddColumn(Dates, "Year", each Date.Year([Date]), Int64.Type),
    M = Table.AddColumn(Y, "Month", each Date.Month([Date]), Int64.Type),
    N = Table.AddColumn(M, "MonthName", each Date.ToText([Date], "MMM", "en-US"), type text),
    Q = Table.AddColumn(N, "Quarter", each Date.QuarterOfYear([Date]), Int64.Type),
    YM = Table.AddColumn(Q, "YearMonth", each Date.ToText([Date], "yyyy-MM", "en-US"), type text),
    Result = Table.AddColumn(YM, "MonthStart", each Date.StartOfMonth([Date]), type date)
in
    Result
```

Create two more blank queries with these formula-bar expressions.

- `DimMonth` — `= Table.Distinct(Table.SelectColumns(dim_date, {"MonthStart", "YearMonth"}))`
- `DimCategory` — `= Table.Distinct(Table.SelectColumns(dim_product, {"Product Category"}))`

Verify 1,461 unique daily dates from January 2023 through December 2026, 48 months
and six categories. Sort MonthName by Month and YearMonth by MonthStart within
each calendar table. Use a year-qualified month label for multi-year visuals.

## 4. Convert monthly keys without losing original labels

Create a blank function query named `ToMonth`.

```powerquery
(value as text) as date =>
    Date.FromText(value & "-01", [Format="yyyy-MM-dd", Culture="en-US"])
```

Use **Add Column → Custom Column** with the following expressions, all Date type.

| Queries | New field | Expression |
|---|---|---|
| `forecast_demand`, `forecast_backtest`, `kpi_monthly_summary` | MonthStart | `ToMonth([YearMonth])` |
| `forecast_backtest` | ForecastOriginStart | `ToMonth([Forecast_Origin])` |
| `stockout_risk_scores`, `stockout_backtest` | PredictionMonthStart | `ToMonth([Prediction_Month])` |
| `stockout_risk_scores`, `stockout_backtest` | PredictionOriginStart | `ToMonth([Prediction_Origin])` |

## 5. Enrich the dimensions

Check lookup key uniqueness first with column profiling over the **entire dataset**.
Reject duplicates or missing keys. Use **Merge Queries → Left Outer** on each
dimension and clear **Use original column name as prefix** when expanding.

1. Merge `stockout_risk_scores` into `dim_product` on `Product ID`. Expand
   `Stockout_Risk_Score`, `Risk_Tier`, `PredictionMonthStart`, `PredictionOriginStart`,
   `Selected_Model` and `Risk_Definition`. Keep exactly 60 matched rows.
2. Merge `supplier_clusters` into `dim_supplier` on `Supplier`. Expand `Cluster`
   and `Performance_Tier`. Keep exactly 17 matched rows. Calculate dynamic KPIs from orders.
3. Disable load for both merge inputs and both `kpi_` helper queries. Keep
   the remaining report tables enabled. Use **Close & Apply**, then follow
   [DATA_MODEL.md](DATA_MODEL.md). On refresh check the source paths and repeat
   the count and key checks. Never append historical model files to current snapshots.
