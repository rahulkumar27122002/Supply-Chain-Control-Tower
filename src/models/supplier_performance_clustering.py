"""Describe suppliers from fact_orders.csv. Run with Python from the project environment.

One supplier gets one vote in K-Means. Cluster profiles instead pool underlying
orders for operational reporting. Rates are fractions; Spend_Pct is 0-100.
Performance_Tier retains its dashboard name but is a descriptive segment,
not a ranking. With 17 suppliers, use the individual KPIs as the scorecard.
"""

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import (
    adjusted_rand_score, calinski_harabasz_score, davies_bouldin_score, silhouette_samples,
)
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits


DATA = Path(__file__).resolve().parents[2] / "data" / "powerbi"
SEED = 42
N_INIT = 40
SEEDS = range(43, 53)
VARIABLES = ["On_Time_Rate", "Avg_Lead_Time", "Lead_Time_SD",
             "Avg_Late_Delay", "Avg_Transportation_Cost", "Cancelled_Rate"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_orders():
    fields = ["Order ID", "Supplier", "Order Status", "Is On-Time", "Lead Time",
              "Delivery Delay (Days)", "Transportation Cost", "Purchase Cost"]
    orders = pd.read_csv(DATA / "fact_orders.csv", usecols=fields)
    require(orders["Order ID"].is_unique and not orders.isna().any().any(),
            "Duplicate orders or missing supplier KPI inputs")
    require(orders["Supplier"].nunique() == 17 and orders["Supplier"].str.strip().ne("").all(),
            "Expected 17 named suppliers")
    delay = orders["Delivery Delay (Days)"]
    status = orders["Order Status"]
    require(status.isin(["Cancelled", "Delivered", "Delayed"]).all()
            and (status.eq("Delayed") == (status.ne("Cancelled") & delay.gt(0))).all()
            and orders["Is On-Time"].eq(status.eq("Delivered") & delay.eq(0)).all(),
            "Inconsistent delivery flags")
    require((orders[["Lead Time", "Delivery Delay (Days)", "Transportation Cost",
                     "Purchase Cost"]] >= 0).all().all(), "Negative KPI inputs")
    return orders


def aggregate(orders, key):
    all_orders = orders.groupby(key)
    active = orders.loc[orders["Order Status"].ne("Cancelled")]
    served = active.groupby(key)
    late = active.loc[active["Delivery Delay (Days)"].gt(0)].groupby(key)
    result = pd.DataFrame({
        "Orders": all_orders.size(),
        "On_Time_Rate": served["Is On-Time"].mean(),
        "Avg_Lead_Time": served["Lead Time"].mean(),
        "Cancelled_Rate": orders["Order Status"].eq("Cancelled").groupby(orders[key]).mean(),
        "Total_Purchase_Cost": served["Purchase Cost"].sum().round(2),
        "Avg_Transportation_Cost": served["Transportation Cost"].mean(),
        "Lead_Time_SD": served["Lead Time"].std(ddof=1),
        "Avg_Late_Delay": late["Delivery Delay (Days)"].mean(),
    })
    require(np.isfinite(result.to_numpy()).all(), "Missing or undefined supplier KPIs")
    return result


def select_features(kpis):
    candidates = kpis[VARIABLES]
    print("Supplier KPI distributions:\n", candidates.describe().round(4).to_string())
    constant = candidates.columns[candidates.nunique() < 2].tolist()
    require(not constant, f"Constant KPIs: {constant}")
    corr = candidates.corr()
    print("Pearson correlations:\n", corr.round(3).to_string())
    # Prioritize service, speed and consistency. Delay severity and transport
    # cost duplicate these signals here. Cancellations are random in the generator.
    features = candidates[["On_Time_Rate", "Avg_Lead_Time", "Lead_Time_SD"]]
    require(all(abs(corr.loc[a, b]) < 0.9 for a in features for b in features if a != b),
            "Review redundant clustering features")
    return features


def fit(x, k, seed=SEED):
    scaled = StandardScaler().fit_transform(x)
    labels = KMeans(n_clusters=k, n_init=N_INIT, random_state=seed).fit_predict(scaled)
    require(len(np.unique(labels)) == k, "Degenerate K-Means result")
    return scaled, labels


def evaluate(x, k):
    scaled, labels = fit(x, k)
    sizes = np.bincount(labels)
    silhouette = silhouette_samples(scaled, labels)
    seeds = [adjusted_rand_score(labels, fit(x, k, seed)[1]) for seed in SEEDS]
    # Exhaustive leave-one-supplier-out resampling. Refit the scaler each time
    # and compare assignments only for suppliers in both samples.
    resampled = [
        adjusted_rand_score(np.delete(labels, i), fit(x.drop(index=supplier), k)[1])
        for i, supplier in enumerate(x.index)
    ]
    removed = {
        "ARI_Without_" + col: adjusted_rand_score(labels, fit(x.drop(columns=col), k)[1])
        for col in x
    }
    return labels, {
        "K": k, "Silhouette": silhouette.mean(),
        "Davies_Bouldin": davies_bouldin_score(scaled, labels),
        "Calinski_Harabasz": calinski_harabasz_score(scaled, labels),
        "Cluster_Sizes": " / ".join(map(str, sorted(sizes))),
        "Min_Size": sizes.min(), "Negative_Silhouettes": int((silhouette < 0).sum()),
        "Seed_ARI_Mean": np.mean(seeds), "Seed_ARI_Min": min(seeds),
        "Resample_ARI_Mean": np.mean(resampled), "Resample_ARI_Min": min(resampled),
        "Feature_Removal_ARI_Mean": np.mean(list(removed.values())), **removed,
    }


@threadpool_limits.wrap(limits=1)
def compare(features):
    assignments, rows = {}, []
    for k in range(2, 6):
        assignments[k], row = evaluate(features, k)
        rows.append(row)
    return assignments, pd.DataFrame(rows).set_index("K")


def choose(metrics):
    # Reject very small groups and unstable solutions before comparing separation.
    eligible = metrics.loc[(metrics["Min_Size"] >= 3)
                           & (metrics["Seed_ARI_Mean"] >= 0.9)
                           & (metrics["Resample_ARI_Mean"] >= 0.8)
                           & (metrics["Silhouette"] > 0)]
    require(not eligible.empty, "No defensible segments. Use the supplier KPI scorecard.")
    return eligible.sort_values(
        ["Silhouette", "Resample_ARI_Mean", "Davies_Bouldin", "Calinski_Harabasz"],
        ascending=[False, False, True, False],
    ).index[0]


def describe(kpis):
    # Compare equal-weight supplier averages to the portfolio, never cluster IDs.
    columns = ["Avg_Lead_Time", "Lead_Time_SD", "On_Time_Rate"]
    centers = kpis.groupby("Cluster")[columns].mean()
    relative = centers.gt(kpis[columns].mean())
    labels = {}
    for group, (longer, variable, higher) in zip(
            relative.index, relative.to_numpy(), strict=True):
        speed = "Longer" if longer else "Shorter"
        variation = "higher variability" if variable else "lower variability"
        service = "higher on-time rate" if higher else "lower on-time rate"
        labels[group] = f"{speed} lead times, {variation} within suppliers, {service}"
    require(len(set(labels.values())) == len(labels), "Review overlapping segment descriptions")
    return labels


def main():
    orders = load_orders()
    kpis = aggregate(orders, "Supplier")
    features = select_features(kpis)
    assignments, metrics = compare(features)
    selected = choose(metrics)
    metrics["Selected"] = metrics.index == selected
    metrics["Features"] = ", ".join(features.columns)
    metrics["Seed"] = SEED
    metrics["Initializations"] = N_INIT
    print(metrics.to_string())
    if metrics.loc[selected, "Silhouette"] < 0.5:
        print("Limited separation. Use supplier KPIs for decisions, not cluster rankings.")

    kpis["Cluster"] = assignments[selected]
    labels = describe(kpis)
    kpis["Performance_Tier"] = kpis["Cluster"].map(labels)
    orders["Cluster"] = orders["Supplier"].map(kpis["Cluster"])
    profiles = aggregate(orders, "Cluster").rename(columns={"Lead_Time_SD": "Pooled_Lead_Time_SD"})
    profiles.insert(0, "Performance_Tier", profiles.index.map(labels))
    groups = kpis.groupby("Cluster")
    profiles.insert(1, "Supplier_Count", groups.size())
    # Pooled SD includes between-supplier differences. Show within-supplier variability too.
    profiles["Mean_Supplier_Lead_Time_SD"] = groups["Lead_Time_SD"].mean()
    profiles["Spend_Pct"] = 100 * profiles["Total_Purchase_Cost"] / profiles["Total_Purchase_Cost"].sum()
    require(len(kpis) == kpis.index.nunique() == profiles["Supplier_Count"].sum() == 17,
            "Supplier coverage mismatch")
    require(profiles["Orders"].sum() == len(orders) and np.isclose(profiles["Spend_Pct"].sum(), 100),
            "Profile totals do not reconcile")

    # Preserve the original dashboard fields and append the two diagnostic KPIs.
    columns = ["Orders", "On_Time_Rate", "Avg_Lead_Time", "Cancelled_Rate",
               "Total_Purchase_Cost", "Avg_Transportation_Cost", "Cluster",
               "Performance_Tier", "Lead_Time_SD", "Avg_Late_Delay"]
    kpis[columns].sort_values("On_Time_Rate", ascending=False).to_csv(
        DATA / "supplier_clusters.csv", lineterminator="\n")
    metrics.to_csv(DATA / "supplier_clustering_metrics.csv", lineterminator="\n")
    profiles.to_csv(DATA / "supplier_cluster_profiles.csv", lineterminator="\n")
    print(profiles.to_string())


if __name__ == "__main__":
    main()
