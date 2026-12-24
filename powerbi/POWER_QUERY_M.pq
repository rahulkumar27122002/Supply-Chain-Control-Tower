let
    Folder = if DataFolder = "SET_DATA_FOLDER" or Text.Trim(DataFolder) = "" then
        error "Set DataFolder to the absolute path of data/powerbi in Manage Parameters."
        else DataFolder,
    // Validate the full snapshot, including composite evaluation keys.
    Check = (t as table, label as text, n as number, keys as list) as table =>
        let
            b = Table.Buffer(t),
            ids = Table.SelectColumns(b, keys)
        in
            if Table.RowCount(b) <> n then error (label & " row count differs from " & Text.From(n))
            else if not Table.IsEmpty(Table.SelectRowsWithErrors(b)) then error (label & " conversion failed")
            else if List.AnyTrue(List.Transform(keys, each List.NonNullCount(Table.Column(ids, _)) <> n))
                then error (label & " null key")
            else if Table.RowCount(Table.Distinct(ids)) <> n then error (label & " duplicate key")
            else b,

    Read = (name as text, n as number, keys as list, schema as list) as table =>
        let
            raw = Csv.Document(File.Contents(Folder & "/" & name & ".csv"),
                [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
            headers = Table.PromoteHeaders(raw, [PromoteAllScalars=true]),
            names = List.Transform(schema, each _{0}),
            clean = if Table.ColumnNames(headers) <> names then error (name & " header mismatch")
                else Table.ReplaceValue(headers, "", null, Replacer.ReplaceValue, names),
            typed = Table.TransformColumnTypes(clean, schema, "en-US")
        in Check(typed, name, n, keys),

    MonthKey = (t as table, source as text, target as text) as table =>
        Table.AddColumn(t, target, each Date.FromText(Record.Field(_, source) & "-01",
            [Format="yyyy-MM-dd", Culture="en-US"]), type date),
    PredictionKeys = (t as table) as table =>
        MonthKey(MonthKey(t, "Prediction_Month", "PredictionMonthStart"),
            "Prediction_Origin", "PredictionOriginStart"),

    // Reject uncovered foreign keys. Only null delivery dates can skip a match.
    RequireKeys = (t as table, fk as text, parent as table, pk as text) as table =>
        let
            values = List.Distinct(Table.Column(t, fk)),
            required = if fk = "DeliveryDateKey" then List.RemoveNulls(values) else values
        in
            if List.IsEmpty(List.Difference(required, Table.Column(parent, pk))) then t
            else error ("Unmatched values in " & fk),

    MergeOne = (base as table, lookup as table, key as text, fields as list) as table =>
        let
            valid = RequireKeys(base, key, lookup, key),
            joined = Table.NestedJoin(valid, {key}, lookup, {key}, "Lookup", JoinKind.LeftOuter),
            expanded = Table.ExpandTableColumn(joined, "Lookup", fields, fields)
        in Check(expanded, key & " merge", Table.RowCount(base), {key}),

    // Source contracts in CSV header order. Fixed decimals retain up to four places.
    src_dim_date = Read("dim_date", 1127, {"Date"}, {
        {"Date", type date},
        {"Year", Int64.Type},
        {"Month", Int64.Type},
        {"MonthName", type text},
        {"Quarter", Int64.Type},
        {"YearMonth", type text}
    }),
    src_dim_product = Read("dim_product", 60, {"Product ID"}, {
        {"Product ID", type text},
        {"Product Category", type text},
        {"Reorder Level", Int64.Type}
    }),
    src_dim_supplier = Read("dim_supplier", 17, {"Supplier"}, {
        {"Supplier", type text}
    }),
    src_dim_warehouse = Read("dim_warehouse", 5, {"Warehouse"}, {
        {"Warehouse", type text}
    }),
    src_fact_orders = Read("fact_orders", 9000, {"Order ID"}, {
        {"Order ID", type text},
        {"Order Date", type datetime},
        {"Product ID", type text},
        {"Product Category", type text},
        {"Supplier", type text},
        {"Warehouse", type text},
        {"Inventory Quantity", Int64.Type},
        {"Reorder Level", Int64.Type},
        {"Lead Time", Int64.Type},
        {"Transportation Cost", Currency.Type},
        {"Delivery Date", type datetime},
        {"Delivery Delay (Days)", Int64.Type},
        {"Sales Quantity", Int64.Type},
        {"Sales Revenue", Currency.Type},
        {"Customer Region", type text},
        {"Customer ID", type text},
        {"Order Status", type text},
        {"Purchase Cost", Currency.Type},
        {"Profit Margin", Currency.Type},
        {"Is On-Time", type logical},
        {"Is Stockout Risk", type logical}
    }),
    src_forecast_backtest = Read("forecast_backtest", 234, {"Product Category", "Model", "Forecast_Origin", "Horizon"}, {
        {"Product Category", type text},
        {"Forecast_Origin", type text},
        {"YearMonth", type text},
        {"Horizon", Int64.Type},
        {"Model", type text},
        {"Actual_Units", Int64.Type},
        {"Predicted_Units", Int64.Type},
        {"Absolute_Error", Int64.Type},
        {"Evaluation_Split", type text}
    }),
    src_forecast_demand = Read("forecast_demand", 234, {"Product Category", "YearMonth"}, {
        {"Product Category", type text},
        {"YearMonth", type text},
        {"Units", Int64.Type},
        {"Type", type text}
    }),
    src_forecast_metrics = Read("forecast_metrics", 102, {"Product Category", "Model", "Evaluation_Split"}, {
        {"Product Category", type text},
        {"Model", type text},
        {"Evaluation_Split", type text},
        {"MAE", type number},
        {"RMSE", type number},
        {"WAPE", type number},
        {"Selected_Model", type logical}
    }),
    src_kpi_monthly_summary = Read("kpi_monthly_summary", 36, {"YearMonth"}, {
        {"YearMonth", type text},
        {"Revenue", Currency.Type},
        {"Units_Sold", Int64.Type},
        {"Avg_Profit_Margin", type number},
        {"On_Time_Rate", type number},
        {"Stockout_Risk_Orders", Int64.Type},
        {"Avg_Transportation_Cost", type number}
    }),
    src_kpi_supplier_performance = Read("kpi_supplier_performance", 17, {"Supplier"}, {
        {"Supplier", type text},
        {"Orders", Int64.Type},
        {"On_Time_Rate", type number},
        {"Avg_Lead_Time", type number},
        {"Cancelled_Rate", type number},
        {"Total_Purchase_Cost", Currency.Type},
        {"Avg_Transportation_Cost", type number}
    }),
    src_stockout_backtest = Read("stockout_backtest", 2071, {"Product ID", "Model", "Prediction_Month"}, {
        {"Product ID", type text},
        {"Product Category", type text},
        {"Prediction_Origin", type text},
        {"Prediction_Month", type text},
        {"Actual_Breach", Int64.Type},
        {"Last_Delivery", type datetime},
        {"Model", type text},
        {"Evaluation_Split", type text},
        {"Score", type number},
        {"Training_Rows", Int64.Type},
        {"Latest_Training_Delivery", type datetime},
        {"Threshold", type number},
        {"Predicted_Breach", Int64.Type}
    }),
    src_stockout_feature_importance = Read("stockout_feature_importance", 17, {"Model", "Feature"}, {
        {"Model", type text},
        {"Feature", type text},
        {"Importance", type number},
        {"Method", type text}
    }),
    src_stockout_model_metrics = Read("stockout_model_metrics", 5, {"Model", "Evaluation_Split"}, {
        {"Model", type text},
        {"Evaluation_Split", type text},
        {"Observations", Int64.Type},
        {"Positives", Int64.Type},
        {"Prevalence", type number},
        {"Threshold", type number},
        {"High_Threshold", type number},
        {"Precision", type number},
        {"Recall", type number},
        {"F1", type number},
        {"Average_Precision", type number},
        {"Brier_Score", type number},
        {"TN", Int64.Type},
        {"FP", Int64.Type},
        {"FN", Int64.Type},
        {"TP", Int64.Type},
        {"Selected_Model", type logical}
    }),
    src_stockout_risk_scores = Read("stockout_risk_scores", 60, {"Product ID"}, {
        {"Product ID", type text},
        {"Product Category", type text},
        {"Avg_Lead_Time", type number},
        {"Avg_Sales_Qty", type number},
        {"Reorder_Level", Int64.Type},
        {"Avg_Inventory", type number},
        {"Stockout_Risk_Score", type number},
        {"Risk_Tier", type text},
        {"Prediction_Origin", type text},
        {"Prediction_Month", type text},
        {"Selected_Model", type text},
        {"Risk_Definition", type text}
    }),
    src_supplier_cluster_profiles = Read("supplier_cluster_profiles", 2, {"Cluster"}, {
        {"Cluster", Int64.Type},
        {"Performance_Tier", type text},
        {"Supplier_Count", Int64.Type},
        {"Orders", Int64.Type},
        {"On_Time_Rate", type number},
        {"Avg_Lead_Time", type number},
        {"Cancelled_Rate", type number},
        {"Total_Purchase_Cost", Currency.Type},
        {"Avg_Transportation_Cost", type number},
        {"Pooled_Lead_Time_SD", type number},
        {"Avg_Late_Delay", type number},
        {"Mean_Supplier_Lead_Time_SD", type number},
        {"Spend_Pct", type number}
    }),
    src_supplier_clustering_metrics = Read("supplier_clustering_metrics", 4, {"K"}, {
        {"K", Int64.Type},
        {"Silhouette", type number},
        {"Davies_Bouldin", type number},
        {"Calinski_Harabasz", type number},
        {"Cluster_Sizes", type text},
        {"Min_Size", Int64.Type},
        {"Negative_Silhouettes", Int64.Type},
        {"Seed_ARI_Mean", type number},
        {"Seed_ARI_Min", type number},
        {"Resample_ARI_Mean", type number},
        {"Resample_ARI_Min", type number},
        {"Feature_Removal_ARI_Mean", type number},
        {"ARI_Without_On_Time_Rate", type number},
        {"ARI_Without_Avg_Lead_Time", type number},
        {"ARI_Without_Lead_Time_SD", type number},
        {"Selected", type logical},
        {"Features", type text},
        {"Seed", Int64.Type},
        {"Initializations", Int64.Type}
    }),
    src_supplier_clusters = Read("supplier_clusters", 17, {"Supplier"}, {
        {"Supplier", type text},
        {"Orders", Int64.Type},
        {"On_Time_Rate", type number},
        {"Avg_Lead_Time", type number},
        {"Cancelled_Rate", type number},
        {"Total_Purchase_Cost", Currency.Type},
        {"Avg_Transportation_Cost", type number},
        {"Cluster", Int64.Type},
        {"Performance_Tier", type text},
        {"Lead_Time_SD", type number},
        {"Avg_Late_Delay", type number}
    }),

    // Rebuild daily attributes consistently across the original and extended span.
    startDate = #date(2023, 1, 1),
    days = List.Dates(startDate, Duration.Days(#date(2026, 12, 31) - startDate) + 1, #duration(1,0,0,0)),
    calendar = Table.FromColumns({days}, type table [Date=date]),
    verified = RequireKeys(src_dim_date, "Date", calendar, "Date"),
    y = if Table.RowCount(verified) = 1127 then Table.AddColumn(calendar, "Year", each Date.Year([Date]), Int64.Type)
        else error "Invalid calendar source",
    m = Table.AddColumn(y, "Month", each Date.Month([Date]), Int64.Type),
    mn = Table.AddColumn(m, "MonthName", each Date.ToText([Date], "MMM", "en-US"), type text),
    q = Table.AddColumn(mn, "Quarter", each Date.QuarterOfYear([Date]), Int64.Type),
    ym = Table.AddColumn(q, "YearMonth", each Date.ToText([Date], "yyyy-MM", "en-US"), type text),
    dates = Check(Table.AddColumn(ym, "MonthStart", each Date.StartOfMonth([Date]), type date),
        "dim_date", 1461, {"Date"}),
    months = Check(Table.Distinct(Table.SelectColumns(dates, {"MonthStart", "YearMonth"})),
        "DimMonth", 48, {"MonthStart"}),

    // Snapshot lookups are validated before expansion. Keep only new attributes.
    products = MergeOne(src_dim_product, PredictionKeys(src_stockout_risk_scores), "Product ID",
        {"Stockout_Risk_Score", "Risk_Tier", "PredictionMonthStart", "PredictionOriginStart",
         "Selected_Model", "Risk_Definition"}),
    suppliers = MergeOne(src_dim_supplier, src_supplier_clusters, "Supplier", {"Cluster", "Performance_Tier"}),
    categories = Check(Table.Distinct(Table.SelectColumns(products, {"Product Category"})),
        "DimCategory", 6, {"Product Category"}),
    ByCategory = (t as table) as table => RequireKeys(t, "Product Category", categories, "Product Category"),
    ByMonth = (t as table) as table => RequireKeys(t, "MonthStart", months, "MonthStart"),

    // Keep original timestamps alongside nullable delivery and required order keys.
    placed = Table.AddColumn(src_fact_orders, "OrderDateKey", each Date.From([Order Date]), type date),
    delivered = Table.AddColumn(placed, "DeliveryDateKey", each Date.From([Delivery Date]), type nullable date),
    validDates = if List.NonNullCount(delivered[DeliveryDateKey]) <> 8737 or
        not Table.IsEmpty(Table.SelectRows(delivered, each ([Order Status] = "Cancelled") <> ([DeliveryDateKey] = null)))
        then error "Unexpected delivery nulls" else delivered,
    orderDates = RequireKeys(validDates, "OrderDateKey", dates, "Date"),
    deliveryDates = RequireKeys(orderDates, "DeliveryDateKey", dates, "Date"),
    withProducts = RequireKeys(deliveryDates, "Product ID", products, "Product ID"),
    withSuppliers = RequireKeys(withProducts, "Supplier", suppliers, "Supplier"),
    orders = RequireKeys(withSuppliers, "Warehouse", src_dim_warehouse, "Warehouse"),

    // Keep every evaluation row. Only these two percentages arrive on a 0-100 scale.
    demand = ByMonth(ByCategory(MonthKey(src_forecast_demand, "YearMonth", "MonthStart"))),
    forecastTest = ByMonth(ByCategory(MonthKey(MonthKey(src_forecast_backtest,
        "YearMonth", "MonthStart"), "Forecast_Origin", "ForecastOriginStart"))),
    metrics = ByCategory(Table.TransformColumns(src_forecast_metrics, {{"WAPE", each _ / 100, type number}})),
    profiles = Table.TransformColumns(src_supplier_cluster_profiles, {{"Spend_Pct", each _ / 100, type number}}),
    riskTest = RequireKeys(RequireKeys(PredictionKeys(src_stockout_backtest), "Product ID",
        products, "Product ID"), "PredictionMonthStart", months, "MonthStart")
in
    [
        fact_orders = orders,
        dim_date = dates,
        dim_product = products,
        dim_supplier = suppliers,
        dim_warehouse = src_dim_warehouse,
        DimCategory = categories,
        DimMonth = months,
        forecast_demand = demand,
        forecast_metrics = metrics,
        forecast_backtest = forecastTest,
        stockout_backtest = riskTest,
        stockout_model_metrics = src_stockout_model_metrics,
        stockout_feature_importance = src_stockout_feature_importance,
        supplier_clustering_metrics = src_supplier_clustering_metrics,
        supplier_cluster_profiles = profiles,
        // Audit only. Refresh these previews explicitly when reconciling.
        kpi_monthly_summary = ByMonth(MonthKey(src_kpi_monthly_summary, "YearMonth", "MonthStart")),
        kpi_supplier_performance = RequireKeys(src_kpi_supplier_performance, "Supplier", suppliers, "Supplier")
    ]
