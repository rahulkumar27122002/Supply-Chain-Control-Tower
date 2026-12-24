# Control Tower semantic model

The [semantic model](ControlTower.SemanticModel/definition/) uses Import mode.
The relationship list below is a reference for checking the existing project.
For a blank rebuild, use the [query names](POWER_QUERY_M_IMPLEMENTATION.md)
and disable automatic relationship detection to avoid duplicate paths.
A key on the one side must be unique and nonblank. Repeated values on the many side are expected.

## Relationship list

Set every relationship below to one-to-many, single direction from the left to the right.
Only the delivery relationship is inactive. Use the many-side setting for supporting
tables even when the current extract happens to contain one row per key.

| One side | Many side | Purpose |
|---|---|---|
| `dim_date[Date]` | `fact_orders[OrderDateKey]` | Active calendar for orders, revenue and service |
| `dim_date[Date]` | `fact_orders[DeliveryDateKey]` | **Inactive** delivery calendar |
| `dim_product[Product ID]` | `fact_orders[Product ID]` | Product and static risk attributes |
| `dim_supplier[Supplier]` | `fact_orders[Supplier]` | Supplier and static segment |
| `dim_warehouse[Warehouse]` | `fact_orders[Warehouse]` | Warehouse |
| `DimCategory[Product Category]` | `dim_product[Product Category]` | Single path from category to orders |
| `DimCategory[Product Category]` | `forecast_demand[Product Category]` | Category sales and forecast |
| `DimCategory[Product Category]` | `forecast_metrics[Product Category]` | Model comparison |
| `DimCategory[Product Category]` | `forecast_backtest[Product Category]` | Historical evaluation |
| `DimMonth[MonthStart]` | `forecast_demand[MonthStart]` | Actual or forecast month |
| `DimMonth[MonthStart]` | `forecast_backtest[MonthStart]` | Evaluated target month |
| `dim_product[Product ID]` | `stockout_backtest[Product ID]` | Product-level evaluation |
| `DimMonth[MonthStart]` | `stockout_backtest[PredictionMonthStart]` | Prediction target month |

Mark `dim_date` as the date table using `Date`. Use `USERELATIONSHIP` in the two
delivery-date measures only. Preserve null delivery keys for cancellations. Leave
`DimMonth` independent of `dim_date` so a historical order-date filter cannot hide
future months. Label the two slicers clearly and avoid syncing them across contexts.

## Grain and keys

- `fact_orders` has one row per `Order ID`. `Customer ID` and `Customer Region` are
  order attributes. Hide duplicated product category and foreign keys in report view.
  Use dimension fields for slicers. Never join facts directly to one another.
- `forecast_demand` is unique by category and month in this snapshot. `Type`
  distinguishes actual and forecast units. Category is repeated on both sides of
  a direct product-to-forecast join, so that join must not exist.
- `forecast_metrics` is unique by category, model and evaluation split.
  `forecast_backtest` is unique by category, model, origin and horizon.
  `stockout_backtest` is unique by product, model and prediction month in this extract.
  These composite keys describe row grain only. Use the listed dimensions for links.
- `stockout_risk_scores` and `supplier_clusters` are single-snapshot lookups.
  Merge once into their respective dimensions by `Product ID` and `Supplier`.
  Disable load on the lookup queries. Check row counts before and after expansion.
  If future exports hold multiple snapshots, stop the merge and model separate
  snapshot facts keyed by entity and month instead.
- Keep `stockout_model_metrics` (model and split), `stockout_feature_importance`
  (model and feature), `supplier_clustering_metrics` (K) and `supplier_cluster_profiles`
  (cluster) disconnected. Use them as explicitly labelled fixed evaluation tables.
  Do not link different model families by `Model` or join profiles to orders.
- `kpi_monthly_summary` (YearMonth) and `kpi_supplier_performance` (Supplier)
  are audit-only queries with load disabled. No model relationships.

## Filter tests

1. Select one category. Orders and category forecasts change through separate paths.
   A product-only selection cannot disaggregate a category forecast.
2. Filter a supplier and warehouse. Order measures change. The January risk snapshot
   and full-history cluster profiles stay fixed. Disable misleading visual interactions.
3. On a date axis compare orders placed with orders delivered. January 2026 can
   have deliveries from December orders. With no filters, both operational counts
   should equal 8,737. Hide the blank date member from delivery charts.
4. Use `DimMonth` for the forecast through March 2026. The trend month slicer
   should leave the Q4 2025 test cards unchanged. A model filter from a disconnected
   table never filters other visuals unless explicitly implemented.
