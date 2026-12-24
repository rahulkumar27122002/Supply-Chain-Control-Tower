# Supply Chain Control Tower

A portfolio case study in sales, procurement and delivery performance using **9,000 synthetic orders** placed from January 2023 through December 2025. The analysis connects financial results to supplier lead times, delivery delays and inventory observations. It also tests how much confidence a planner should put in a three-month sales forecast.

**[Run the project](docs/STEP_BY_STEP_GUIDE.md) · [Dashboard screenshots](#dashboard-screenshots) · [Explore the Power BI report](powerbi/POWER_BI_GUIDE.md) · [Read the findings](docs/BUSINESS_INSIGHTS.md)**

## Operating results

| Question | Result | Definition |
|---|---:|---|
| How much did customers buy? | 165,859 units | Noncancelled sales quantity |
| What was the revenue? | 47,457,034.76 | Sum of sales revenue |
| What remained after purchase costs? | 12,296,735.11 | Revenue less 35,160,299.65 in procurement spend |
| What was the gross margin? | 25.91% | Total gross profit divided by total revenue |
| How often did orders arrive on time? | 56.47% | 4,934 on time out of 8,737 noncancelled orders |
| How often were orders cancelled? | 2.92% | 263 out of 9,000 orders |

Amounts use the dataset's unspecified currency units. Gross profit excludes freight and other operating expenses. The source distinguishes 4,934 `Delivered` orders with zero delay from 3,803 `Delayed` orders with positive delay. Both groups belong in the delivery denominator.

## Run with the supplied exports

From the repository root, use Python 3.13 in an isolated environment. Run these commands with that environment active.

```sh
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app/app.py
```

Streamlit reads the supplied CSVs directly. No database, model training or API key is required. Its five tabs cover executive results, orders and delivery, inventory risk, supplier performance and demand forecasting. Category filters apply to forecasts and risk scores. Year, warehouse, region and supplier filters narrow historical orders.

For Power BI Desktop on Windows, open [ControlTower.pbip](powerbi/ControlTower.pbip). Under **Transform data → Manage Parameters**, set `DataFolder` to the absolute path of this checkout's `data/powerbi` folder before refresh. Choose **Close & Apply**, then **Refresh**. [Parameter setup and checks](powerbi/POWER_QUERY_M_IMPLEMENTATION.md) explain how to move the project between machines.

## How the data flows

```text
data/supply_chain_orders.csv
  ├── Python ETL → orders, dimensions and KPI summaries
  │                 ├── product risk scoring
  │                 └── supplier clustering
  └── monthly category sales → demand forecasting

data/powerbi/ → Power Query → semantic model → Power BI report
              → pandas → Streamlit and Plotly
raw orders + core ETL exports → MySQL → quality checks and analytical SQL
```

The dashboards use files, so refreshing MySQL alone does not update them. Python uses pandas and NumPy for preparation and scikit-learn for modeling. MySQL 8.0.32 provides a separate way to audit the transformations and reproduce the analysis with SQL.

| Location | Contents |
|---|---|
| [data/](data/) | Raw orders and [17 reporting CSVs](data/powerbi/) |
| [src/etl/](src/etl/) | Synthetic generator and star-schema preparation |
| [src/models/](src/models/) | Three modeling scripts that export predictions, diagnostics and evaluation results |
| [sql/](sql/) | Schema, population queries, Python import utilities and six analysis scripts |
| [powerbi/](powerbi/) | PBIP entry point, [PBIR report](powerbi/ControlTower.Report/), [TMDL model](powerbi/ControlTower.SemanticModel/), theme, M and DAX references |
| [streamlit_app/app.py](streamlit_app/app.py) | Interactive analysis with an optional monthly summary assistant |
| [docs/](docs/) | Setup, [repository conventions](docs/GITHUB_ARCHITECTURE.md) and analytical findings |
| [docs/images/](docs/images/) | Screenshots of the five Power BI pages and two Streamlit views |
| [requirements.txt](requirements.txt) | Python dependencies with minimum versions |

## Data preparation

Each raw row represents one order with one product. `fact_orders.csv` keeps the same unique order IDs and adds two flags to the 19 source columns. The dimensions cover 60 products in six categories, 17 suppliers, five warehouses and 1,127 calendar days through January 2026. The [CSV reference](powerbi/POWER_QUERY_GUIDE.md) lists each file's row count and types.

The generator uses seed 42, includes December 31, 2025 in the eligible order dates and assigns one region per customer. Cancellations occur before dispatch. The ETL keeps their delivery dates empty and freight at zero. It fills 148 missing freight values using each warehouse's noncancelled median, reconstructs 87 missing delivery timestamps from order date plus lead time, and resolves 49 missing regions using the customer's most frequent observed region.

The two KPI summaries are audit inputs. Their on-time rate includes cancellations and their row-level margin averages cannot reproduce weighted gross margin. Interactive operating metrics use the fact table.

## MySQL analysis

For a fresh database, run section 1 of [01_database_setup.sql](sql/01_database_setup.sql), import the six supporting tables and two order staging tables following section 2, execute the conversion statements once, then run section 3. Follow the [Workbench instructions](docs/STEP_BY_STEP_GUIDE.md) before choosing an alternative population method.

Run these read-only scripts in order against `supply_chain_db`.

| Script | Analysis |
|---|---|
| [02_data_quality.sql](sql/02_data_quality.sql) | Match order IDs, audit imputations and check both date keys |
| [03_executive_analysis.sql](sql/03_executive_analysis.sql) | Reconcile profit, regional shares and top-customer concentration |
| [04_inventory_analysis.sql](sql/04_inventory_analysis.sql) | Compare breach frequency, depth and age of the latest snapshot |
| [05_demand_analysis.sql](sql/05_demand_analysis.sql) | Compare monthly sales using a calendar spine and lagged periods |
| [06_supplier_analysis.sql](sql/06_supplier_analysis.sql) | Rank sourcing concentration and compare service year over year |
| [07_order_delivery_analysis.sql](sql/07_order_delivery_analysis.sql) | Measure delay days, 95th-percentile transit time and month-end carryover |

## Model results

### Demand forecasting

[Demand forecasting](src/models/demand_forecasting.py) compares naive, seasonal naive, three-month moving average and Gradient Boosting forecasts separately for each category. Expanding training windows end in December 2024, March 2025 and June 2025. Each forecast covers three months recursively. Later steps use previous predictions without seeing held-out sales.

Selection uses pooled validation WAPE, with MAE and RMSE as tie-breakers. The winners were evaluated on October–December 2025. Across 18 category-months, total absolute error was 2,456 units against 16,087 actual units. **WAPE was 15.27%, MAE 136.44 units and RMSE 179.23 units.** Refitting through December produced a January–March 2026 forecast of **12,808 units**.

Recorded sales are a demand proxy. Unmet demand is unknown. Raw Materials had **65.07%** test WAPE, so its forecast warrants a separate purchasing review.

### Reorder-threshold risk

[Product risk scoring](src/models/stockout_risk_model.py) asks whether a product will have at least one noncancelled order below its reorder level next month. Months without observations are unlabelled. Training uses completed labels, lagged sales, historical breaches, inventory ratios, lead time, category and seasonal features.

Expanding validation compared a dummy classifier, historical breach rates, logistic regression and a random forest. Average precision determined selection, with Brier loss breaking ties. Validation F1 set the alert threshold. The upper quartile of validation alerts set the high-risk cutoff.

Logistic regression achieved **58.49% precision, 68.89% recall, 63.27% F1 and 57.81% average precision** on 179 final-test product-months. Brier loss was 0.2423. January 2026 has **8 high, 20 medium and 32 low** scores. These uncalibrated estimates flag observed threshold exposure. Physical stockouts cannot be confirmed from the records.

### Supplier segmentation

[Supplier clustering](src/models/supplier_performance_clustering.py) standardizes supplier on-time rate, mean lead time and within-supplier lead-time variability. K-Means compares two through five clusters using 40 initializations, separation measures and stability checks. The selected two groups contain eight and nine suppliers.

The silhouette score of **0.311** indicates modest separation. Assignments were stable across seeds but sensitive to feature removal. Use the groups to frame service reviews and check individual suppliers before making procurement decisions.

## Power BI model and report

Power Query imports the exports into 15 model tables. It merges product scores and supplier segments into their dimensions, preserves timestamps and builds date-only keys. The daily calendar extends through December 2026. A separate 48-month dimension keeps future forecasts visible. The [model](powerbi/DATA_MODEL.md) has 13 relationships and [41 DAX measures](powerbi/DAX_MEASURES.dax). Order date is active. Delivery-date measures use `USERELATIONSHIP`.

| Page | Decision supported |
|---|---|
| Executive Overview | Identify changes in revenue, margin and service by region or category |
| Inventory Analysis | Compare historical breaches with next-month product alerts |
| Demand Forecasting | Review forecast quantities alongside held-out errors |
| Supplier Performance | Compare service reliability with procurement exposure |
| Order & Delivery Analysis | Investigate late orders by warehouse, region and delivery month |

## Dashboard Screenshots

### Power BI Dashboard

**Executive Overview** compares monthly revenue and gross profit, regional sales, category shares and the ten largest customers by revenue.

[![Executive dashboard showing 9,000 orders and a 25.91% gross margin](docs/images/powerbi-executive.png)](docs/images/powerbi-executive.png)

**Inventory Analysis** separates historical reorder-threshold breaches by warehouse from January 2026 product risk scores.

[![Inventory dashboard showing eight high-risk products and a ranked list of scores](docs/images/powerbi-inventory.png)](docs/images/powerbi-inventory.png)

**Demand Forecasting** pairs the January–March 2026 forecast with each category’s selected model and final-test error.

[![Forecast dashboard showing 12,808 forecast units and category WAPE ranging from 5.09% to 65.07%](docs/images/powerbi-forecast.png)](docs/images/powerbi-forecast.png)

**Supplier Performance** compares lead times, on-time delivery, cancellations and spend across 17 suppliers.

[![Supplier scorecard, service scatterplot and two descriptive cluster profiles](docs/images/powerbi-suppliers.png)](docs/images/powerbi-suppliers.png)

**Order & Delivery Analysis** compares service by order month and delivery month, with a warehouse-region matrix and individual late orders.

[![Delivery dashboard showing order status, delay duration and transport cost per unit](docs/images/powerbi-delivery.png)](docs/images/powerbi-delivery.png)

### Streamlit Application

**Executive Overview** shows the unfiltered sales and service totals alongside the sidebar controls for narrowing the order history.

[![Streamlit overview with monthly revenue and profit trends and sales breakdowns](docs/images/streamlit-overview.png)](docs/images/streamlit-overview.png)

**Demand Forecasting** shows where historical sales end and the three-month forecast begins, with monthly unit estimates for each category.

[![Streamlit sales trend and forecast table for January, February and March 2026](docs/images/streamlit-forecast.png)](docs/images/streamlit-forecast.png)

## Priorities for review

- **Delivery:** WH-East to North America accumulated 421 delay days, the largest warehouse-region total. Check shipment volume and severity before assigning a cause. These pairs approximate shipping lanes. Actual routes are unavailable.
- **Inventory:** 1,377 noncancelled orders were below threshold. Start with the eight high-risk products and check current balances and inbound supply before reordering.
- **Procurement:** The longer-lead group accounts for 51.05% of spend. Review the suppliers within that group against their individual delivery commitments.

These are findings from a simulation. The data cannot establish inventory turnover, fill rate or savings from route changes. See the [analysis notes](docs/BUSINESS_INSIGHTS.md) for the comparison bases.

## Reproduction and next steps

The [runbook](docs/STEP_BY_STEP_GUIDE.md) covers environment versions and MySQL loading. To reproduce the snapshot in a separate working copy, run the following commands from the repository root. They **overwrite CSVs**. Skip the first line to keep the supplied raw orders. The last three scripts train and evaluate the models.

```sh
python src/etl/generate_dataset.py
python src/etl/build_powerbi_tables.py
python src/models/demand_forecasting.py
python src/models/stockout_risk_model.py
python src/models/supplier_performance_clustering.py
```

Useful extensions include automated reconciliation tests, longer rolling forecast evaluation and calibration checks on additional product-months. Actual inventory movements and delivery commitments would be needed to extend the analysis beyond order snapshots.
