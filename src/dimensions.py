"""Build deterministic master data and compatible execution configurations."""
from __future__ import annotations

import calendar
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
KEYS = ["channel_id", "source_id", "campaign_id", "ad_set_id", "region_id",
        "format_id", "device_id"]
CHANNELS = ["Programmatic", "Paid Search", "Paid Social", "Organic"]


def load_config(root: Path = ROOT) -> dict:
    """Read the business specification, without modifying input files."""
    config = root / "config"
    return {
        "strategy": json.loads((config / "strategy.json").read_text()),
        "rules": json.loads((config / "execution_rules.json").read_text()),
        "budget": pd.read_csv(config / "budget_reference_2023.csv"),
        "campaigns": pd.read_csv(config / "campaign_config.csv", keep_default_na=False),
        "profiles": pd.read_csv(config / "performance_profiles.csv"),
        "channel_targets": pd.read_csv(config / "channel_growth_targets.csv"),
    }


def build_dimensions(config: dict) -> dict[str, pd.DataFrame]:
    """Create nine dimensions. IDs are stable for the approved configuration."""
    strategy = config["strategy"]
    first = strategy["simulation"]["historical_year"]
    last = strategy["simulation"]["planning_year"]
    dates = pd.Series(pd.date_range(f"{first}-01-01", f"{last}-12-31"), name="full_date")
    iso = dates.dt.isocalendar()
    date = pd.DataFrame({
        "date_id": dates.dt.strftime("%Y%m%d").astype(int), "full_date": dates,
        "year": dates.dt.year, "quarter": dates.dt.quarter, "month": dates.dt.month,
        "month_name": dates.dt.month_name(), "week_of_year": iso.week.astype(int),
        "iso_year": iso.year.astype(int), "day_of_month": dates.dt.day,
        "day_of_week": dates.dt.dayofweek + 1, "day_name": dates.dt.day_name(),
        "is_weekend": dates.dt.dayofweek >= 5,
    })
    channel = pd.DataFrame([
        (1, "Paid", "Programmatic", "Programmatic Display", "Automated display inventory"),
        (2, "Paid", "Programmatic", "Programmatic Video", "Automated video inventory"),
        (3, "Paid", "Paid Search", "Paid Search", "Sponsored search results"),
        (4, "Paid", "Paid Social", "Paid Social", "Sponsored social content"),
        (5, "Organic", "Organic", "Organic Search", "Unpaid search visibility"),
        (6, "Organic", "Organic", "Organic Social", "Unpaid social and video content"),
    ], columns=["channel_id", "media_type", "channel", "subchannel", "description"])
    source_rows = [
        ("Amazon Ad Server", "Amazon", "Ad Server"),
        ("StackAdapt", "StackAdapt", "DSP"),
        ("Google Display & Video 360", "Google", "DSP"),
        ("Microsoft Advertising", "Microsoft", "Search Ads"),
        ("Google Search Ads 360", "Google", "Search Management"),
        ("Facebook Ads", "Meta", "Social Ads"),
        ("LinkedIn Ads", "LinkedIn", "Social Ads"),
        ("Instagram Ads", "Meta", "Social Ads"),
        ("Google Search Console", "Google", "Search Analytics"),
        ("Facebook Insights", "Meta", "Social Analytics"),
        ("Instagram Insights", "Meta", "Social Analytics"),
        ("YouTube Analytics", "Google", "Video Analytics"),
    ]
    source = pd.DataFrame(source_rows, columns=["source_name", "provider", "source_type"])
    source.insert(0, "source_id", range(1, len(source) + 1))
    region = pd.DataFrame([
        ("North America", "United States", "US"), ("North America", "Canada", "CA"),
        ("Latin America", "Mexico", "MX"), ("Latin America", "Brazil", "BR"),
        ("Latin America", "Colombia", "CO"), ("EMEA", "United Kingdom", "GB"),
        ("EMEA", "Germany", "DE"), ("EMEA", "France", "FR"), ("EMEA", "Spain", "ES"),
        ("APAC", "Japan", "JP"), ("APAC", "Australia", "AU"), ("APAC", "South Korea", "KR"),
    ], columns=["region_name", "country_name", "country_code"])
    region.insert(0, "region_id", range(1, len(region) + 1))
    region["market_name"] = region["country_name"]
    formats = ["Text", "Image", "Video", "Carousel", "Display Banner", "Native",
               "Shopping Ad", "Organic Search Result", "Organic Post", "Not Applicable"]
    ad_format = pd.DataFrame({"format_id": range(1, len(formats) + 1), "format_name": formats})
    ad_format["is_video"] = ad_format["format_name"].eq("Video")
    devices = ["Desktop", "Mobile", "Tablet", "Connected TV", "Unknown / Not Applicable"]
    device = pd.DataFrame({"device_id": range(1, len(devices) + 1), "device_type": devices})
    objective = pd.DataFrame([
        ("Brand Awareness", "Impressions", "CPM", "MAX", "MIN"),
        ("Traffic Acquisition", "Clicks", "CPC", "MAX", "MIN"),
        ("Sales Conversion", "Conversions", "CPA", "MAX", "MIN"),
        ("Customer Retention", "Conversions", "CPA", "MAX", "MIN"),
        ("Video Engagement", "Video Views", "Video Completion Rate", "MAX", "MAX"),
        ("Social Engagement", "Interactions", "Engagement Rate", "MAX", "MAX"),
        ("Organic Visibility", "Impressions", "CTR", "MAX", "MAX"),
    ], columns=["objective_name", "primary_kpi", "secondary_kpi", "primary_direction", "secondary_direction"])
    objective.insert(0, "objective_id", range(1, len(objective) + 1))
    evaluation = strategy["performance_evaluation"]
    for k in ("primary_kpi_weight", "secondary_kpi_weight", "warning_threshold", "success_threshold"):
        objective[k.replace("_kpi_", "_")] = evaluation[k]
    objective_ids = objective.set_index("objective_name")["objective_id"].to_dict()
    campaign_rows = []
    for year in range(first, last + 1):
        for row in config["campaigns"].to_dict("records"):
            campaign_rows.append({
                "campaign_id": year * 100 + row["family_id"],
                "family_id": row["family_id"],
                "campaign_name": f'{row["campaign_family"]} {year}',
                "campaign_family": row["campaign_family"],
                "objective_id": objective_ids[row["objective"]],
                "start_date": pd.Timestamp(year, row["start_month"], 1),
                "end_date": pd.Timestamp(year, row["end_month"], calendar.monthrange(year, row["end_month"])[1]),
                "product_category": row["product_category"],
                "campaign_type": row["campaign_type"],
                "year": year,
            })
    return {"dim_date": date, "dim_channel": channel, "dim_data_source": source,
            "dim_region": region, "dim_ad_format": ad_format, "dim_device": device,
            "dim_objective": objective, "dim_campaign": pd.DataFrame(campaign_rows)}


def _markets(region: pd.DataFrame, family: int, evergreen: bool) -> list[int]:
    if evergreen:
        return region["region_id"].tolist()
    result = []
    for name, group in region.groupby("region_name", sort=False):
        ids = group["region_id"].tolist()
        count = 2 if name in ("North America", "EMEA") else 1
        result.extend(ids[(family + i) % len(ids)] for i in range(count))
    return result


def build_executions(config: dict, dims: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Populate dim_ad_set and return valid execution slices (without dates)."""
    rules = config["rules"]
    definitions = config["campaigns"].set_index("family_id")
    ch = dims["dim_channel"].set_index("subchannel").to_dict("index")
    ids = lambda table, name, key: dims[table].set_index(name)[key].to_dict()
    sources = ids("dim_data_source", "source_name", "source_id")
    formats = ids("dim_ad_format", "format_name", "format_id")
    devices = ids("dim_device", "device_type", "device_id")
    objectives = dims["dim_objective"].set_index("objective_id").to_dict("index")
    adsets = [{"ad_set_id": 0, "platform_ad_set_id": "N/A", "ad_set_name": "Not Applicable",
               "audience_segment": "N/A", "targeting_type": "N/A", "age_group": "N/A",
               "campaign_id": None, "source_id": None, "region_id": None}]
    adset_ids = {}
    records = []
    for campaign in dims["dim_campaign"].to_dict("records"):
        family = campaign["family_id"]
        cfg = definitions.loc[family]
        goal = objectives[campaign["objective_id"]]
        markets = _markets(dims["dim_region"], family, cfg["campaign_type"] == "Evergreen")
        for placement in rules["placements"]:
            sub = placement["subchannel"]
            channel = ch[sub]["channel"]
            if not cfg[channel] or family not in placement.get("family_ids", [family]):
                continue
            if sub == "Organic Search" and cfg["organic_scope"] not in ("Search", "Both"):
                continue
            if sub == "Organic Social" and cfg["organic_scope"] not in ("Social", "Both"):
                continue
            # A video objective requires video inventory; non-social inventory cannot
            # be scored against social interactions. Preserve the business objective
            # in dim_campaign and record the applicable execution KPI here.
            primary, secondary = goal["primary_kpi"], goal["secondary_kpi"]
            direction = goal["secondary_direction"]
            if primary == "Interactions" and sub not in ("Paid Social", "Organic Social"):
                primary, secondary, direction = "Impressions", "CPM", "MIN"
            if channel == "Organic" and secondary in ("CPM", "CPC", "CPA"):
                secondary, direction = ("CVR", "MAX") if primary == "Conversions" else ("CTR", "MAX")
            source_id = sources[placement["source"]]
            if channel == "Organic":
                audiences = ["Not Applicable"]
            elif goal["objective_name"] == "Customer Retention":
                audiences = ["Previous Customers"]
            else:
                audiences = rules["audience_segments"][channel]
            for market in markets:
                for audience in audiences:
                    aid = 0
                    if channel != "Organic":
                        k = (campaign["campaign_id"], source_id, market, audience)
                        if k not in adset_ids:
                            aid = len(adsets)
                            adset_ids[k] = aid
                            targeting = ("Retargeting" if audience in ("Previous Customers", "Website Visitors")
                                         else "Keyword Based" if "Keywords" in audience
                                         else "Lookalike" if audience == "Lookalike"
                                         else "Broad Targeting" if audience == "Broad Audience"
                                         else "Interest Based")
                            adsets.append({"ad_set_id": aid, "platform_ad_set_id": f"SIM-{aid:06d}",
                                           "ad_set_name": audience, "audience_segment": audience,
                                           "targeting_type": targeting, "age_group": "18+",
                                           "campaign_id": k[0], "source_id": k[1], "region_id": k[2]})
                        aid = adset_ids[k]
                    for fmt in placement["formats"]:
                        if primary == "Video Views" and fmt != "Video":
                            continue
                        for dev in placement["devices"]:
                            if dev == "Connected TV" and (fmt != "Video" or primary not in ("Impressions", "Video Views")):
                                continue
                            # CTV inventory has no direct click path in this simulation.
                            if dev == "Connected TV" and secondary == "CTR":
                                continue
                            records.append({
                                "channel_id": ch[sub]["channel_id"], "source_id": source_id,
                                "campaign_id": campaign["campaign_id"], "ad_set_id": aid,
                                "region_id": market, "format_id": formats[fmt], "device_id": devices[dev],
                                "execution_start_date": campaign["start_date"],
                                "execution_end_date": campaign["end_date"],
                                "channel": channel, "subchannel": sub,
                                "primary_kpi": primary, "secondary_kpi": secondary,
                                "primary_direction": "MAX", "secondary_direction": direction,
                                "raw_allocation_weight": rules["device_weights"][dev],
                            })
    execution = pd.DataFrame(records).sort_values(KEYS).reset_index(drop=True)
    execution.insert(0, "execution_id", range(1, len(execution) + 1))
    group = ["campaign_id", "channel", "region_id"]
    execution["allocation_weight"] = (
        execution["raw_allocation_weight"] /
        execution.groupby(group)["raw_allocation_weight"].transform("sum")
    )
    dims["dim_ad_set"] = pd.DataFrame(adsets)
    for col in ("campaign_id", "source_id", "region_id"):
        dims["dim_ad_set"][col] = dims["dim_ad_set"][col].astype("Int64")
    # Remove unused ad sets if an objective excluded every placement.
    dims["dim_ad_set"] = dims["dim_ad_set"].loc[
        dims["dim_ad_set"]["ad_set_id"].isin(set(execution["ad_set_id"]) | {0})
    ].reset_index(drop=True)
    return execution


def export_master_data(dims: dict, execution: pd.DataFrame, root: Path = ROOT) -> None:
    """Export CSV and Parquet to the existing ignored generated-data directory."""
    output = root / "data" / "dimensions"
    output.mkdir(parents=True, exist_ok=True)
    for name, frame in {**dims, "campaign_execution_config": execution}.items():
        frame.to_csv(output / f"{name}.csv", index=False)
        frame.to_parquet(output / f"{name}.parquet", index=False)
