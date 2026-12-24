# Power Query configuration and refresh

## Configure the existing Power BI project

1. From the repository root, run `(Resolve-Path .\data\powerbi).Path` in PowerShell.
   Copy the absolute folder path without quotes or a trailing slash. The folder
   should contain all 17 CSVs, including the model evaluation files.
2. Open [ControlTower.pbip](ControlTower.pbip) in Power BI Desktop. Before refreshing, choose
   **Home → Transform data → Manage Parameters**. Select the existing required
   Text parameter `DataFolder`. Set **Current Value** to the copied path even if
   a previous checkout's path is already filled in. The placeholder
   `SET_DATA_FOLDER` intentionally raises a setup message until replaced.
3. Choose **OK → Close & Apply**, then **Home → Refresh**. Check the row counts
   in the table below. Repeat this setup if you move the checkout or restore the placeholder.
   The existing project needs no new queries or relationships.

Saving the project writes the local value to
[expressions.tmdl](ControlTower.SemanticModel/definition/expressions.tmdl). Before sharing changes,
close Desktop and restore only the quoted value of `DataFolder` to
`"SET_DATA_FOLDER"`. Keep the parameter metadata and other edits intact.

## Optional rebuild in a blank report

Use [POWER_QUERY_M.pq](POWER_QUERY_M.pq) as one Advanced Editor expression.
It implements the [source guide](POWER_QUERY_GUIDE.md) using local functions
and a record of tables. Skip the guide's manual query creation and type changes
when using this version. Repeating the percentage transformations would rescale the values twice.

1. Open a blank report. Disable automatic date/time and automatic relationship
   detection for this file. Open **Transform data**.
2. Under **Manage Parameters**, create a required Text parameter named
   `DataFolder`. Set its current value to the absolute path of the current
   `data/powerbi` folder as described above.
3. Create a blank query named `ControlTower`. Replace the entire Advanced Editor
   contents with the .pq file, without a leading equals sign. Select **Done**.
   Confirm the result is a record. Keep load disabled for this helper.
4. For each row below create a separate blank query. Rename it exactly as shown
   and replace its Advanced Editor contents with the expression in column two.
   In the formula bar instead, prefix the expression with `= `. Right-click the
   query to set **Enable load**. Keep the original helper intact.

| Query | Advanced Editor expression | Rows | Load |
|---|---|---:|---|
| `dim_date` | `ControlTower[dim_date]` | 1461 | On |
| `dim_product` | `ControlTower[dim_product]` | 60 | On |
| `dim_supplier` | `ControlTower[dim_supplier]` | 17 | On |
| `dim_warehouse` | `ControlTower[dim_warehouse]` | 5 | On |
| `fact_orders` | `ControlTower[fact_orders]` | 9000 | On |
| `forecast_backtest` | `ControlTower[forecast_backtest]` | 234 | On |
| `forecast_demand` | `ControlTower[forecast_demand]` | 234 | On |
| `forecast_metrics` | `ControlTower[forecast_metrics]` | 102 | On |
| `kpi_monthly_summary` | `ControlTower[kpi_monthly_summary]` | 36 | Off |
| `kpi_supplier_performance` | `ControlTower[kpi_supplier_performance]` | 17 | Off |
| `stockout_backtest` | `ControlTower[stockout_backtest]` | 2071 | On |
| `stockout_feature_importance` | `ControlTower[stockout_feature_importance]` | 17 | On |
| `stockout_model_metrics` | `ControlTower[stockout_model_metrics]` | 5 | On |
| `supplier_cluster_profiles` | `ControlTower[supplier_cluster_profiles]` | 2 | On |
| `supplier_clustering_metrics` | `ControlTower[supplier_clustering_metrics]` | 4 | On |
| `DimCategory` | `ControlTower[DimCategory]` | 6 | On |
| `DimMonth` | `ControlTower[DimMonth]` | 48 | On |

## Refresh checks

- Refresh each table preview including both audit queries. Record fields evaluate
  on demand. Viewing the helper alone does not run every check. Use column profiling
  over the entire dataset and investigate errors before applying. Header order,
  source counts and unique keys are pinned to the current snapshot. Review these
  contracts in `Read` calls when intentionally replacing the exports.
- Check 9,000 unique orders. Compare both date keys with the original Date/Time
  fields. Only cancelled orders should have blank delivery keys (263). Keep
  these blanks. The calendar checks 1,127 original dates and regenerates daily
  attributes for 1 January 2023 through 31 December 2026.
- Confirm 60 distinct products with risk scores and 17 distinct suppliers with
  cluster labels. The two lookup CSVs are internal inputs. Never load them again.
  Check six categories and 48 distinct month starts.
- Check 216 actual and 18 forecast rows. Backtests retain model and period detail.
  Compare 18 Final Test forecast rows separately from validation rows.
  Use the source guide for individual field types. Fixed decimal removes
  insignificant export residue such as monthly revenue 1784745.8800000001
  while retaining four decimal places. Show freight with three decimal places.
- Select **Close & Apply**. Confirm the loaded counts above in Table view.
  Mark `dim_date` using `Date`. Sort MonthName by Month in the daily table
  and YearMonth by MonthStart in both calendars. Format WAPE and Spend_Pct
  as percentages. Leave risk scores decimal. Disable aggregation of identifiers.
- Verify the 13 single-direction relationships in [DATA_MODEL.md](DATA_MODEL.md).
  Create them only if rebuilding from a blank report.
  Only DeliveryDateKey is inactive. Keep DimMonth independent of dim_date.
  Run the filter tests there. M checks key coverage but cannot configure
  model relationships, sort properties or measure formatting.

