# Setup and reproduction

Run shell commands from the repository root. Choose the workflow you need. Streamlit and Power BI can both use the supplied files without MySQL or model training.

## 1. Python environment

The reference environment uses Python 3.13.18, pandas 3.1.2, NumPy 2.5.5, scikit-learn 1.10.0, threadpoolctl 3.8.0, Streamlit 1.69.0, Plotly 7.2.0, mysql-connector-python 26.10.0 and anthropic 2.24.0. [requirements.txt](../requirements.txt) specifies minimum versions. Installing today can resolve different versions.

With Conda, create a dedicated environment or activate an existing compatible one. Skip the first line if the environment already exists.

```sh
conda create -n supply-chain python=3.13
conda activate supply-chain
python -m pip install -r requirements.txt
python -m pip check
```

## 2. Run Streamlit with the supplied data

```sh
python -m streamlit run streamlit_app/app.py
```

Open the local address printed by Streamlit. With no filters, check 9,000 orders and 56.47% on-time delivery. Select a warehouse and confirm the historical results change while the January product scores and category forecast stay fixed. A missing input should identify the affected file.

The app reads `fact_orders.csv`, `stockout_risk_scores.csv`, `supplier_clusters.csv` and the three `forecast_` exports in [data/powerbi](../data/powerbi/). It does not connect to MySQL.

The optional assistant needs both `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` in the environment or local Streamlit secrets. The [example](../.streamlit/secrets.toml.example) covers the key only. Supply a model available to your account. Submitting a question sends it and filtered monthly aggregates to Anthropic. Leave these settings unset to run locally without external requests from the assistant.

## 3. Open Power BI

Open [ControlTower.pbip](../powerbi/ControlTower.pbip) in Power BI Desktop on Windows. The project uses PBIR report definitions and TMDL model definitions. Set `DataFolder` to the local absolute path of `data/powerbi` before applying changes. Follow the [parameter instructions](../powerbi/POWER_QUERY_M_IMPLEMENTATION.md) and [report checks](../powerbi/POWER_BI_GUIDE.md). Python is unnecessary for this workflow.

## 4. Regenerate the data only when needed

**These commands overwrite CSV files.** Use a separate working copy if you want to keep the supplied snapshot for comparison. To rebuild the reporting tables from existing raw orders, run only the second command.

```sh
python src/etl/generate_dataset.py
python src/etl/build_powerbi_tables.py
```

The generator writes [supply_chain_orders.csv](../data/supply_chain_orders.csv). The ETL writes the fact table, four dimensions and two audit summaries. Check 9,000 distinct order IDs in both order files, 263 intentional blank delivery timestamps, zero cancelled freight and complete dimension matches. The source calendar ends on January 31, 2026 because some deliveries occur after year-end.

## 5. Train and evaluate the models

Run after rebuilding the inputs. Each command replaces its own outputs under `data/powerbi`. A refreshed fact table with stale scores can still look plausible. Keep the exports together.

```sh
python src/models/demand_forecasting.py
python src/models/stockout_risk_model.py
python src/models/supplier_performance_clustering.py
```

| Input | Output files | Check |
|---|---|---|
| Raw orders | `forecast_demand.csv`, `forecast_metrics.csv`, `forecast_backtest.csv` | 216 actual and 18 future rows, six selected final-test models, 18 test predictions |
| Fact orders | `stockout_risk_scores.csv`, `stockout_model_metrics.csv`, `stockout_backtest.csv`, `stockout_feature_importance.csv` | 60 product scores and 179 held-out product-months |
| Fact orders | `supplier_clusters.csv`, `supplier_clustering_metrics.csv`, `supplier_cluster_profiles.csv` | 17 unique suppliers, four candidate solutions, two selected profiles |

The scripts target this snapshot and use fixed evaluation cutoffs. Seeds control stochastic steps, but package versions and CSV serialization can affect exact values or file hashes. Compare against the [analysis notes](BUSINESS_INSIGHTS.md) before refreshing the dashboards.

## 6. Populate a fresh MySQL database

Use MySQL 8.0.32 and Workbench. Start with an empty `supply_chain_db` or a server where the schema does not yet exist. The setup script does not migrate existing tables. Stop if a target already has rows or the wizard reports skipped records.

1. Execute **section 1 only** of [01_database_setup.sql](../sql/01_database_setup.sql). It creates the database and eight InnoDB tables.
2. Follow section 2A. In the Table Data Import Wizard, choose the existing tables. Import the matching CSVs in this order: `dim_date`, `dim_product`, `dim_supplier`, `dim_warehouse`, `kpi_monthly_summary`, `kpi_supplier_performance`. Use UTF-8, comma delimiters, double-quoted fields and headers. Check the column mappings and decimal separator.
3. Follow section 2B. Load `data/supply_chain_orders.csv` into a new `stage_supply_chain_orders` table and `data/powerbi/fact_orders.csv` into `stage_fact_orders`. Set **every staging column to TEXT** and retain the exact headers. Check 9,000 rows in each stage.
4. In the commented SQL block in section 2B, select the statements **inside** the comment delimiters. Run the database selection, raw insert and fact insert in that order, once each. The projections convert blanks to SQL NULL and text flags to 1 or 0. Keep strict mode and foreign keys enabled. If a statement fails, inspect both target counts before doing anything else.
5. Run section 3. Expect 9,000 rows in each order table, 1,127 dates, 60 products, 17 suppliers, five warehouses, 36 monthly summaries and 17 supplier summaries. Expect zero order exceptions.
6. Run the six read-only scripts in [README order](../README.md#mysql-analysis), starting with `02_data_quality.sql` and ending with `07_order_delivery_analysis.sql`. Investigate any quality exceptions before interpreting the results.

### Alternative: derive facts in SQL

Choose this **instead of** importing the fact CSV. Load supporting tables and raw orders as above, skipping the fact staging table and fact insert. Keep `fact_orders` empty. The fact CSV is still required as a reference.

[02_populate_fact_orders.sql](../sql/02_populate_fact_orders.sql) is a SELECT. [populate_fact_orders.py](../sql/populate_fact_orders.py) uses it for both preview and insertion. For a local server on port 3306, replace `YOUR_USER` with an authorized account. The password is prompted interactively.

```sh
python sql/populate_fact_orders.py --host localhost --port 3306 --user YOUR_USER
```

The default preview checks source and SQL hashes, dimensions, schema, trigger visibility and all 189,000 expected fields. Only after a successful preview, append `--populate-fact-orders` to authorize the transaction. Check the reported commit outcome before running section 3. If commit status is uncertain, reconcile the database read-only before retrying. Changed file hashes require investigation.

[import_csv.py](../sql/import_csv.py) is a recovery utility for one specific partial raw import. It expects 677 existing orders, including two known region corrections. It is unsuitable for an empty or fully loaded table.
