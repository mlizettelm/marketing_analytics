"""Build reusable Tableau marts from validated executed and business plan facts.

Amounts are stored in integer USD cents; rates are fractions. The operational
mart is additive at year/month/execution grain. Strategic period rows overlap:
filter to exactly one period before aggregating or displaying scores.
"""
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .business_planning import achievement, validate_business_plans
from .dimensions import ROOT, KEYS, CHANNELS
from .historical import METRICS, load_inputs
from .validation import require

BASE = ["actual_spend_cents", *METRICS, "source_rows"]
DENOMINATORS = ["paid_impressions", "paid_clicks", "paid_conversions",
                "social_impressions", "session_eligible_spend_cents",
                "session_eligible_clicks", "session_eligible_conversions",
                "paid_social_spend_cents", "paid_social_interactions"]
ADDITIVE = [*BASE, "interactions", *DENOMINATORS]
PLAN_COUNTS = ["impressions", "clicks", "conversions", "video_views",
               "video_completions", "interactions", "paid_impressions",
               "paid_clicks", "paid_conversions", "social_impressions"]

# Each ratio must be computed after summing its additive components. Rates
# remain fractions for percent formatting, not percentages multiplied by 100.
RATIOS = {
    "CTR": ("clicks", "impressions", 1),
    "CPM": ("actual_spend_cents", "paid_impressions", 10),
    "CPC": ("actual_spend_cents", "paid_clicks", .01),
    "CPA": ("actual_spend_cents", "paid_conversions", .01),
    "CVR": ("conversions", "clicks", 1),
    "Video Completion Rate": ("video_completions", "video_views", 1),
    "Social Engagement Rate": ("interactions", "social_impressions", 1),
    "CPE": ("paid_social_spend_cents", "paid_social_interactions", .01),
    "Viewability Rate": ("viewable_impressions", "measurable_impressions", 1),
    "Session Engagement Rate": ("engaged_sessions", "attributed_sessions", 1),
    "Cost per Session": ("session_eligible_spend_cents", "attributed_sessions", .01),
    "Click to Session Rate": ("attributed_sessions", "session_eligible_clicks", 1),
}
DIRECT = {"Spend": "actual_spend_cents", "Impressions": "impressions",
          "Clicks": "clicks", "Conversions": "conversions",
          "Video Views": "video_views", "Interactions": "interactions",
          "Attributed Sessions": "attributed_sessions", "Engaged Sessions": "engaged_sessions",
          "Likes": "likes", "Comments": "comments", "Shares": "shares",
          "Video Completions": "video_completions"}
PLAN_METRICS = {
    "Impressions": ("impressions", None, 1),
    "Clicks": ("clicks", None, 1),
    "Conversions": ("conversions", None, 1),
    "Interactions": ("interactions", None, 1),
    "CPM": ("planned_budget_cents", "paid_impressions", 10),
    "CPA": ("planned_budget_cents", "paid_conversions", .01),
    "CVR": ("conversions", "clicks", 1),
    "Social Engagement Rate": ("interactions", "social_impressions", 1),
}


def safe_divide(numerator, denominator, scale=1):
    if pd.isna(numerator) or pd.isna(denominator) or denominator <= 0:
        return np.nan
    return float(numerator) / float(denominator) * scale


def kpi(row, name):
    """Scalar KPI for a *summed* row. Organic-only costs are unavailable."""
    if name in DIRECT:
        value = row[DIRECT[name]]
        return (float(value) / (100 if name == "Spend" else 1)
                if not pd.isna(value) else np.nan)
    num, den, factor = RATIOS[name]
    return safe_divide(row[num], row[den], factor)


def yoy(current, prior):
    """Absolute and relative YoY changes; do not fabricate a zero baseline."""
    if pd.isna(current) or pd.isna(prior):
        return np.nan, np.nan
    return float(current) - float(prior), (safe_divide(current, prior) - 1)


def sum_rows(frame, columns):
    return frame[columns].sum(min_count=1)


def rollup(frame, keys):
    return frame.groupby(keys, dropna=False, observed=True)[ADDITIVE].sum(min_count=1).reset_index()


def aggregate_facts(path, year, execution, dims):
    """Read the daily partition in bounded batches; preserve exact sums and nulls."""
    columns = ["date_id", "execution_id", *KEYS, "actual_spend", *METRICS]
    catalog = execution.set_index("execution_id")
    groups = []
    for batch in pq.ParquetFile(path).iter_batches(batch_size=131072, columns=columns):
        table = pa.Table.from_batches([batch])
        cents = pc.cast(pc.multiply(table["actual_spend"], pa.scalar(100, type=pa.int64())), pa.int64())
        part = table.drop(["actual_spend"]).to_pandas()
        part["actual_spend_cents"] = cents.to_numpy()
        require(part.date_id.floordiv(10000).eq(year).all(), "Unexpected fact year")
        require(part.execution_id.isin(catalog.index).all(), "Invalid execution ID")
        for key in KEYS:
            require(part[key].eq(part.execution_id.map(catalog[key])).all(), f"Fact/catalog mismatch: {key}")
        for col in METRICS:
            part[col] = part[col].astype("Int64")
        part["month"] = (part.date_id // 100) % 100
        part["source_rows"] = 1
        part["interactions"] = part[["likes", "comments", "shares"]].sum(axis=1, min_count=1).astype("Int64")
        paid = part.channel_id.map(dims["dim_channel"].set_index("channel_id").media_type).eq("Paid")
        social = part.channel_id.map(dims["dim_channel"].set_index("channel_id").subchannel).isin(
            ["Paid Social", "Organic Social"])
        paid_social = part.channel_id.map(dims["dim_channel"].set_index("channel_id").subchannel).eq("Paid Social")
        sessions = part.attributed_sessions.notna()
        for name in ("impressions", "clicks", "conversions"):
            part[f"paid_{name}"] = part[name].where(paid, 0)
        part["social_impressions"] = part.impressions.where(social, 0)
        part["paid_social_spend_cents"] = part.actual_spend_cents.where(paid_social, pd.NA).astype("Int64")
        part["paid_social_interactions"] = part.interactions.where(paid_social, pd.NA).astype("Int64")
        for source, target in (("actual_spend_cents", "session_eligible_spend_cents"),
                               ("clicks", "session_eligible_clicks"),
                               ("conversions", "session_eligible_conversions")):
            part[target] = part[source].where(sessions, pd.NA).astype("Int64")
        groups.append(part.groupby(["month", "execution_id"])[ADDITIVE].sum(min_count=1))
    require(bool(groups), "Empty executed partition")
    result = pd.concat(groups).groupby(level=[0, 1])[ADDITIVE].sum(min_count=1).reset_index()
    result.insert(0, "year", year)
    require(result.source_rows.sum() == pq.ParquetFile(path).metadata.num_rows, "Lost source rows")
    return result


def enrich(monthly, execution, dims):
    """Denormalize once, keeping annual IDs and stable year-neutral filter labels."""
    data = monthly.merge(execution[["execution_id", *KEYS]], on="execution_id", validate="many_to_one")
    fields = {
        "dim_channel": ["channel_id", "channel", "subchannel", "media_type"],
        "dim_data_source": ["source_id", "source_name", "provider", "source_type"],
        "dim_region": ["region_id", "region_name", "country_name", "country_code"],
        "dim_campaign": ["campaign_id", "family_id", "campaign_name", "campaign_family",
                         "campaign_type", "product_category", "objective_id", "year"],
        "dim_ad_set": ["ad_set_id", "ad_set_name", "audience_segment", "targeting_type", "age_group"],
        "dim_ad_format": ["format_id", "format_name", "is_video"],
        "dim_device": ["device_id", "device_type"],
        "dim_objective": ["objective_id", "objective_name"],
    }
    for name, cols in fields.items():
        keys = [cols[0], "year"] if name == "dim_campaign" else cols[0]
        data = data.merge(dims[name][cols], on=keys, how="left", validate="many_to_one")
        require(data[cols].notna().all().all(), f"Missing dimension labels: {name}")
    # Year-specific campaign and ad-set IDs remain available for audit.
    # For paired-period filters use campaign_family and the stable scoped label.
    data["ad_set_filter"] = (data.campaign_family + " | " + data.source_name
                             + " | " + data.country_code + " | " + data.ad_set_name)
    data.loc[data.ad_set_id.eq(0), "ad_set_filter"] = "Not Applicable"
    data["month_start"] = pd.to_datetime(dict(year=data.year, month=data.month, day=1))
    data["quarter"] = ((data.month - 1) // 3 + 1).astype("int64")
    require(len(data) == len(monthly), "Dimension join changed grain")
    require(not data.duplicated(["year", "month", "execution_id"]).any(), "Duplicate monthly execution")
    return data.sort_values(["year", "month", "execution_id"]).reset_index(drop=True)


def validate_actuals(operational, folder, years):
    """Reconcile all original additive measures against the verified summaries."""
    rolled = rollup(operational, ["year", "month", "channel"])
    for year, file in zip(years, ["historical_summary", "executed_summary"]):
        expected = pd.read_parquet(folder / f"{file}_{year}.parquet")
        actual = rolled.loc[rolled.year.eq(year)].rename(columns={"source_rows": "rows"})
        cols = ["month", "channel", "actual_spend_cents", *METRICS, "rows"]
        pd.testing.assert_frame_equal(
            actual[cols].sort_values(["month", "channel"]).reset_index(drop=True),
            expected[cols].sort_values(["month", "channel"]).reset_index(drop=True),
            check_dtype=False)
    require(operational.loc[operational.media_type.eq("Organic"), "actual_spend_cents"].eq(0).all(),
            "Organic spend is not zero")
    require(operational.loc[operational.subchannel.eq("Organic Search"),"interactions"].isna().all(),
            "SEO interactions should be unavailable")
    return rolled


def read_objectives(root):
    objectives = pd.read_csv(Path(root) / "config" / "channel_objectives_2024.csv")
    require(objectives.channel.is_unique and set(objectives.channel) == set(CHANNELS), "Invalid channel objectives")
    for col in ["primary_kpi", "secondary_kpi"]:
        require(objectives[col].isin(PLAN_METRICS).all(), f"Unsupported {col}")
    for col in ["primary_direction", "secondary_direction"]:
        require(objectives[col].isin(["MAX", "MIN"]).all(), f"Invalid {col}")
    return objectives.set_index("channel")


def plan_value(row, name):
    num, den, scale = PLAN_METRICS[name]
    numerator = row[num if num == "planned_budget_cents" else f"target_{num}"]
    if den is None:
        return float(numerator) if not pd.isna(numerator) else np.nan
    return safe_divide(numerator, row[f"target_{den}"], scale)


def score_status(score, settings):
    if pd.isna(score):
        return "Not Available"
    if score >= settings["success_threshold"] - 1e-12:
        return "On Target"
    return "At Risk" if score >= settings["warning_threshold"] - 1e-12 else "Below Target"


def plan_cents(frame):
    return frame.assign(planned_budget_cents=frame.planned_budget.map(lambda n: int(n * 100)).astype("int64"))


def build_strategy(rolled, channel_plan, config, objectives):
    """Materialize each of the 78 contiguous full-month 2024 intervals.

    Scores are recalculated from aggregate numerators and denominators per
    interval, never averaged across months. Use full-plan channel scope only.
    """
    strategy = config["strategy"]
    year = strategy["simulation"]["planning_year"]
    settings = strategy["performance_evaluation"]
    weights = strategy["strategic_weights"]
    plans = plan_cents(channel_plan)
    plan_columns = ["planned_budget_cents", *[f"target_{m}" for m in PLAN_COUNTS]]
    actual = rolled.loc[rolled.year.eq(year)]
    channel_rows, global_rows = [], []
    for first in range(1, 13):
        for last in range(first, 13):
            period = {"year": year, "start_month": first, "end_month": last,
                      "period_id": f"{year}-{first:02d}..{last:02d}",
                      "period_start": pd.Timestamp(year, first, 1),
                      "period_end": pd.Timestamp(year, last, 1) + pd.offsets.MonthEnd(0)}
            rows = []
            for channel in CHANNELS:
                p = sum_rows(plans.loc[plans.channel.eq(channel) & plans.month.between(first, last)], plan_columns)
                a = sum_rows(actual.loc[actual.channel.eq(channel) & actual.month.between(first, last)], ADDITIVE)
                objective = objectives.loc[channel]
                primary, secondary = objective.primary_kpi, objective.secondary_kpi
                p1, p2 = plan_value(p, primary), plan_value(p, secondary)
                a1, a2 = kpi(a, primary), kpi(a, secondary)
                s1 = achievement(a1, p1, objective.primary_direction, settings["achievement_cap"])
                s2 = achievement(a2, p2, objective.secondary_direction, settings["achievement_cap"])
                score = (s1 * settings["primary_kpi_weight"] + s2 * settings["secondary_kpi_weight"]
                         if not (pd.isna(s1) or pd.isna(s2)) else np.nan)
                row = {**period, "channel": channel, "strategic_weight": weights[channel],
                       "primary_kpi": primary, "primary_direction": objective.primary_direction,
                       "primary_target": p1, "primary_actual": a1, "primary_score": s1,
                       "secondary_kpi": secondary, "secondary_direction": objective.secondary_direction,
                       "secondary_target": p2, "secondary_actual": a2, "secondary_score": s2,
                       "channel_score": score, "channel_status": score_status(score, settings),
                       "planned_budget_cents": int(p.planned_budget_cents),
                       "actual_spend_cents": int(a.actual_spend_cents),
                       "budget_variance_cents": int(a.actual_spend_cents - p.planned_budget_cents),
                       "budget_utilization": safe_divide(a.actual_spend_cents, p.planned_budget_cents)}
                for col in PLAN_COUNTS:
                    row[f"target_{col}"] = p[f"target_{col}"]
                    row[col] = a[col]
                rows.append(row)
            channel_rows.extend(rows)
            scored = [r for r in rows if not pd.isna(r["channel_score"])]
            coverage = sum(r["strategic_weight"] for r in scored)
            mpi = sum(r["strategic_weight"] * r["channel_score"] for r in scored) if len(scored) == len(CHANNELS) else np.nan
            budget, spend = (sum(r[key] for r in rows) for key in ["planned_budget_cents", "actual_spend_cents"])
            critical = [r["channel"] for r in rows if r["channel_status"] == "Below Target"]
            totals = pd.DataFrame(rows)[[c for m in PLAN_COUNTS for c in (m, f"target_{m}")]].sum(min_count=1).to_dict()
            global_rows.append({**period, **totals, "marketing_performance_index": mpi,
                                "marketing_status": score_status(mpi, settings),
                                "weight_coverage": coverage,
                                "critical_channel_count": len(critical),
                                "critical_channels": ", ".join(critical),
                                "lowest_scoring_channel": min(scored, key=lambda r: r["channel_score"])["channel"] if scored else "",
                                "planned_budget_cents": budget, "actual_spend_cents": spend,
                                "budget_variance_cents": spend - budget,
                                "budget_utilization": safe_divide(spend, budget)})
    channels, marketing = pd.DataFrame(channel_rows), pd.DataFrame(global_rows)
    # Nullable count columns should never become floating-point storage.
    for col in PLAN_COUNTS:
        channels[col] = channels[col].astype("Int64")
        channels[f"target_{col}"] = channels[f"target_{col}"].astype("Int64")
        marketing[col] = marketing[col].astype("Int64")
        marketing[f"target_{col}"] = marketing[f"target_{col}"].astype("Int64")
    require(len(channels) == 312 and len(marketing) == 78, "Wrong strategic period grain")
    require(not channels.duplicated(["period_id", "channel"]).any() and marketing.period_id.is_unique,
            "Duplicate strategy period")
    require(channels.channel_score.dropna().between(0, 1 + 1e-12).all(), "Invalid channel score")
    require(marketing.marketing_performance_index.dropna().between(0, 1 + 1e-12).all(), "Invalid MPI")
    annual = marketing.loc[marketing.start_month.eq(1) & marketing.end_month.eq(12)].iloc[0]
    require(annual.planned_budget_cents == int(strategy["budget"]["planned_budget"] * 100),
            "Annual strategy budget mismatch")
    return channels, marketing


def executive_snapshot(operational, start_month=1, end_month=12, dimension=None):
    """Review the same month range in each year, respecting year-neutral labels."""
    require(1 <= start_month <= end_month <= 12, "Invalid month interval")
    filtered = operational.loc[operational.month.between(start_month, end_month)]
    groups = filtered.groupby(["year", *([dimension] if dimension else [])], observed=True)[ADDITIVE].sum(min_count=1)
    prior, current = groups.xs(2023, level="year") if dimension else groups.loc[2023], groups.xs(2024,level="year") if dimension else groups.loc[2024]
    if not dimension:
        rows = []
        for name in ["Spend", "CPM", "CTR", "CPC", "Video Views", "Impressions", "Conversions", "CVR"]:
            a, b = kpi(current,name), kpi(prior,name)
            delta, relative = yoy(a,b)
            rows.append({"kpi": name, "actual_2024": a, "actual_2023": b,
                         "absolute_change": delta, "relative_change": relative})
        return pd.DataFrame(rows)
    rows = []
    for key in current.index.union(prior.index):
        a, b = current.loc[key] if key in current.index else None, prior.loc[key] if key in prior.index else None
        row = {dimension:key}
        for name, col in [("Impressions","impressions"),("CTR","ctr")]:
            v = kpi(a,name) if a is not None else np.nan
            p = kpi(b,name) if b is not None else np.nan
            _, pct = yoy(v,p)
            row.update({f"{col}_2024":v,f"{col}_2023":p,f"{col}_yoy":pct})
        rows.append(row)
    return pd.DataFrame(rows).sort_values("impressions_2024",ascending=False).reset_index(drop=True)


def export_table(frame, folder, name):
    """Parquet for typed reuse and CSV for Tableau Public text-file import."""
    path = folder / f"{name}.parquet"
    temporary = path.with_suffix(".tmp")
    frame.to_parquet(temporary,index=False,compression="zstd")
    pd.testing.assert_frame_equal(frame,pd.read_parquet(temporary),check_dtype=False)
    temporary.replace(path)
    csv = folder / f"{name}.csv"
    tmp_csv = csv.with_suffix(".tmp")
    frame.to_csv(tmp_csv,index=False,date_format="%Y-%m-%d",na_rep="")
    # Check CSV schema and rows; CSV is a transport representation, not the source of truth.
    integer_cols = [c for c in frame.columns if pd.api.types.is_integer_dtype(frame[c])]
    check = pd.read_csv(tmp_csv,usecols=list(dict.fromkeys([frame.columns[0],*integer_cols])),
                        dtype={c:"Int64" for c in integer_cols})
    require(len(check)==len(frame),f"CSV row count mismatch: {name}")
    for col in integer_cols:
        pd.testing.assert_series_equal(check[col],frame[col].astype("Int64").reset_index(drop=True),check_names=False)
    tmp_csv.replace(csv)
    print(f"{name}: {len(frame):,} rows (Parquet + CSV)")


def run(root=ROOT):
    root = Path(root)
    config,dims,execution,_ = load_inputs(root)
    strategy = config["strategy"]["simulation"]
    years = [strategy["historical_year"], strategy["planning_year"]]
    facts = root/"data"/"facts"
    output = root/"data"/"tableau"
    output.mkdir(parents=True,exist_ok=True)
    monthly = pd.concat([aggregate_facts(facts/f"fact_marketing_executed_{year}.parquet",year,execution,dims)
                         for year in years],ignore_index=True)
    operational = enrich(monthly,execution,dims)
    rolled = validate_actuals(operational,facts,years)
    year = years[-1]
    plans = {level:pd.read_parquet(facts/f"business_plan_{level}_{year}.parquet")
             for level in ("corporate","channel","campaign")}
    validate_business_plans(plans,config)
    objectives = read_objectives(root)
    channels, marketing = build_strategy(rolled,plans["channel"],config,objectives)
    campaign = pd.read_parquet(facts/f"campaign_performance_{year}.parquet")
    require(len(campaign)==18 and campaign.campaign_id.is_unique,"Invalid campaign diagnostic grain")
    require(campaign.campaign_status.eq("Below Target").any(),"Missing below-target campaign")
    # Verify the original full-campaign spend and objective values from the mart.
    actual_campaigns = rollup(operational.loc[operational.year.eq(year)],["campaign_id"]).set_index("campaign_id")
    for row in campaign.itertuples():
        require(int(row.actual_spend*100)==actual_campaigns.loc[row.campaign_id,"actual_spend_cents"],
                "Campaign spend mismatch")
        planned = plans["campaign"].set_index("campaign_id").loc[row.campaign_id]
        a = actual_campaigns.loc[row.campaign_id]
        for name, stored in ((row.primary_kpi,row.primary_actual),(row.secondary_kpi,row.secondary_actual)):
            computed = kpi(a,"Social Engagement Rate" if name=="Engagement Rate" else name)
            require(np.isclose(computed,stored,rtol=1e-12,equal_nan=True),"Campaign KPI mismatch")
        require(row.planned_budget==planned.planned_budget and row.primary_target==planned.primary_target
                and row.secondary_target==planned.secondary_target,"Campaign target mismatch")
    tables = {"marketing_actual_monthly":operational,
              "strategy_channel_period":channels,"strategy_marketing_period":marketing,
              "campaign_diagnostics_2024":campaign}
    for name,frame in tables.items():
        export_table(frame,output,name)
    annual = channels.loc[channels.start_month.eq(1)&channels.end_month.eq(12)]
    print(annual[["channel","primary_kpi","secondary_kpi","channel_score","channel_status"]].to_string(index=False))
    print(marketing.loc[marketing.start_month.eq(1)&marketing.end_month.eq(12),
                        ["marketing_performance_index","marketing_status","critical_channels"]].to_string(index=False))
    return tables


if __name__ == "__main__":
    run()
