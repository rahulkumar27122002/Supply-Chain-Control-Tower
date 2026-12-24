# Operating review | January 2023 to December 2025

The figures below come from synthetic orders and model exports. They illustrate how a planner could prioritize follow-up. They do not measure the outcome of an intervention.

## Sales and delivery

North America led regional revenue at **8,526,165.89**. The WH-East and North America combination also recorded the largest cumulative delay, **421 days** across late shipments. A high-volume pair can accumulate more delay days even with a typical late rate. Compare shipment count, late percentage and average days when late before investigating dispatch times or carrier commitments.

[Executive SQL](../sql/03_executive_analysis.sql) separates gross profit from the contribution after freight. [Delivery SQL](../sql/07_order_delivery_analysis.sql) compares warehouse-region pairs, transit-time tails and orders that cross month-end. Transport cost per unit is 2,565,266.300 divided by 165,859 units, or **15.467**. Averaging order-level cost ratios would give small orders disproportionate weight.

## Replenishment

WH-North had 286 breaches in 1,770 eligible orders (16.16%). WH-Central had 268 in 1,798 (14.91%). These are historical snapshots. Review the observation dates and product mix in the [inventory analysis](../sql/04_inventory_analysis.sql) before changing reorder levels.

The January 2026 [risk snapshot](../data/powerbi/stockout_risk_scores.csv) contains eight high, 20 medium and 32 low alerts. The model estimates whether at least one observed order for a product will fall below its threshold in a month. A product-month with no orders has no observed label.

The [final test](../data/powerbi/stockout_model_metrics.csv) had 62 true positives, 44 false positives, 28 missed events and 45 true negatives. The binary alert includes medium and high scores. Its 58.49% precision is **not** a precision estimate for the high tier alone. Verify inventory on hand and expected receipts before releasing purchase orders.

## Forecast reliability

[Final-test results](../data/powerbi/forecast_metrics.csv) cover October through December 2025. Each category contributed three monthly errors.

| Category | Selected model | WAPE |
|---|---|---:|
| Automotive Parts | Gradient Boosting | 5.09% |
| Consumer Goods | Seasonal naive | 17.01% |
| Electronics | Gradient Boosting | 9.93% |
| Industrial Equipment | Three-month moving average | 24.24% |
| Packaging Materials | Naive | 13.39% |
| Raw Materials | Seasonal naive | 65.07% |

The pooled 15.27% WAPE weights categories by actual units. Raw Materials recorded 367 units of absolute error against 564 actual units. December alone accounted for 307 of those errors, when the model forecast 378 units and sales were 71. Review that month's [backtest](../data/powerbi/forecast_backtest.csv) and check outstanding orders before making purchasing commitments. The 12,808-unit forecast covers all six categories. There are no observed 2026 sales in the supplied series to score it against.

## Supplier review

| Full-history group | Suppliers | On time | Mean lead time | Mean supplier SD | Spend share |
|---|---:|---:|---:|---:|---:|
| Longer lead times, higher variability | 8 | 54.34% | 21.04 days | 3.27 days | 51.05% |
| Shorter lead times, lower variability | 9 | 58.50% | 16.44 days | 2.38 days | 48.95% |

The [profiles](../data/powerbi/supplier_cluster_profiles.csv) pool eligible orders for service and mean lead time. Variability here averages the suppliers' individual sample standard deviations. Pooling all lead times also captures differences between supplier means and can reverse the comparison.

The [clustering diagnostics](../data/powerbi/supplier_clustering_metrics.csv) show strong agreement across seeds but a mean adjusted Rand index of 0.749 across feature-removal checks. Start with the larger spend group, then compare individual suppliers on volumes, cancellations and delays. The data does not establish spare capacity at an alternative supplier.
