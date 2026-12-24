# Power BI report guide

Open [ControlTower.pbip](ControlTower.pbip) in Power BI Desktop on Windows. Keep [ControlTower.Report](ControlTower.Report/) and [ControlTower.SemanticModel](ControlTower.SemanticModel/) beside it. The five pages are defined in PBIR. The TMDL model already contains the queries, relationships and measures.

## First refresh

1. Follow [DataFolder setup](POWER_QUERY_M_IMPLEMENTATION.md) to point the existing parameter at the local [CSV folder](../data/powerbi/). Replace any saved path from a different checkout.
2. Apply changes, refresh and check the table counts. If a query fails, inspect its error details before changing the model. A working preview of one table does not verify the other partitions.
3. Clear slicers and compare the report against the totals below. Test one category and one warehouse separately to check filter scope. Taller pages use vertical scrolling.

## Reading the five pages

| Page | What to inspect | Filter check |
|---|---|---|
| Executive Overview | Revenue, gross profit, weighted margin, orders, on-time service and cancellations. Use the monthly trend, regional and category breakdowns and top ten customers to explain a change. | Year, customer region and category should affect the headline totals. |
| Inventory Analysis | Compare historical average inventory with reorder levels, inspect warehouse breaches and review January 2026 risk tiers, top ten products and the final-test summary. | Warehouse changes historical observations. The product score is fixed at the December cutoff. The tier selector narrows product detail without redefining the tier distribution. |
| Demand Forecasting | Compare historical sales with January–March forecasts. Review category models, monthly backtest and category WAPE. | Category changes the analytical results. The month selector applies only to the trend, preserving the full forecast and test windows. |
| Supplier Performance | Compare spend, cancellations, lead-time dispersion and on-time rates. Each scatter point represents a supplier. | Supplier and cluster selections narrow the operating scorecard. Full-history profiles remain fixed for comparison. |
| Order & Delivery Analysis | Compare status counts, the two service trends, warehouse delays, transport per unit and lead-time distribution. Use the region matrix to investigate late orders. | Year filters the two series by their respective dates. Warehouse and region narrow the orders. |

## Calculation checks

- Gross margin divides total gross profit by total revenue. Purchase cost is deducted once. The separate `Profit After Transport` measure also deducts freight. The dataset supplies no currency code.
- `Delivered` and `Delayed` are mutually exclusive. Both contribute to operational counts. Cancellations remain in total orders and the cancellation denominator. Their delivery timestamps are intentionally blank.
- `Average Delay Days` includes eligible zero delays. `Average Days When Late` measures severity only among delayed orders. `Transport per Unit` divides eligible freight by eligible sales quantity.
- `Is Stockout Risk` is the historical inventory-below-reorder flag. Count only noncancelled observations. Product risk scores are uncalibrated estimates of a future observed breach. Do not sum them or treat them as confirmed stockouts.
- Filter the forecast evaluation to `Final Test`. Sum absolute errors across the selected category-months before dividing by their total actual units. Never combine validation folds with their pooled summary.
- The supplier profiles use `Mean_Supplier_Lead_Time_SD` for within-supplier variability. `Pooled_Lead_Time_SD` includes between-supplier differences. The cluster descriptions are comparative, not performance grades.

## Unfiltered reference values

| Check | Expected |
|---|---:|
| Orders / operational / cancelled | 9,000 / 8,737 / 263 |
| Delivered / delayed | 4,934 / 3,803 |
| Revenue / gross profit | 47,457,034.76 / 12,296,735.11 |
| Gross margin / on-time / cancellation rates | 25.91% / 56.47% / 2.92% |
| Noncancelled breach orders / high-risk products | 1,377 / 8 |
| Historical / forecast units | 165,859 / 12,808 |
| Final-test MAE / RMSE / WAPE | 136.44 / 179.23 / 15.27% |
| Suppliers / purchase spend | 17 / 35,160,299.65 |

If on-time performance is 54.82%, check whether the denominator includes cancelled orders. The audit-only summaries use all 9,000 orders. The operating measure uses 8,737.

## Maintaining the report

- [Model relationships](DATA_MODEL.md) documents the 15 loaded tables and 13 links. Keep the order-date relationship active and the delivery-date relationship inactive.
- [Power Query reference](POWER_QUERY_GUIDE.md) covers types and manual transformations. [POWER_QUERY_M.pq](POWER_QUERY_M.pq) is the shared expression for a manual rebuild. Avoid duplicating the existing queries.
- [DAX_MEASURES.dax](DAX_MEASURES.dax) lists the 41 measures in dependency order. For a blank rebuild, add them one at a time under `fact_orders` using **Modeling → New measure**. Apply percentage formatting to rates and three decimals to freight.
- The report already references the Atlantic theme. For a blank rebuild, import [THEME.json](THEME.json) through **View → Themes → Browse for themes**.

Before sharing a saved project, check the parameter value and local files using the [repository checklist](../docs/GITHUB_ARCHITECTURE.md).
