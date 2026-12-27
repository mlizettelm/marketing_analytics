"""Business and referential integrity checks for the master-data release."""
from decimal import Decimal
import numpy as np
import pandas as pd

from .dimensions import CHANNELS, KEYS


def require(condition, message):
    if not condition:
        raise ValueError(message)


def budget_preview(config):
    """Exact monthly channel envelopes in USD; no performance facts yet."""
    strategy = config["strategy"]
    factor = Decimal("1") + Decimal(str(strategy["budget"]["annual_growth"]))
    rows = []
    for row in config["budget"].to_dict("records"):
        for channel in CHANNELS:
            prior = Decimal(str(row[channel]))
            planned = (prior * factor).quantize(Decimal("0.01"))
            rows.append({"month": row["month"], "channel": channel,
                         "historical_spend": prior, "planned_budget": planned})
    return pd.DataFrame(rows)


def validate_config(config):
    s, c, b = config["strategy"], config["campaigns"], config["budget"]
    budget = s["budget"]
    for weights in (s["regional_allocation"], s["strategic_weights"]):
        require(all(0 <= w <= 1 for w in weights.values()) and np.isclose(sum(weights.values()), 1),
                "Invalid region or strategy weights")
    require(set(s["strategic_weights"]) == set(CHANNELS), "Invalid channel weights")
    ev = s["performance_evaluation"]
    require(np.isclose(ev["primary_kpi_weight"] + ev["secondary_kpi_weight"], 1), "Invalid KPI weights")
    require(0 <= ev["warning_threshold"] < ev["success_threshold"] <= ev["achievement_cap"],
            "Invalid score thresholds")
    require(len(b) == 12 and set(b.month) == set(range(1, 13)), "Invalid monthly reference")
    require((b[CHANNELS] >= 0).all().all() and b["Organic"].eq(0).all(), "Invalid spend reference")
    preview = budget_preview(config)
    require(sum(preview.historical_spend) == Decimal(str(budget["historical_spend"])), "Historical total mismatch")
    require(sum(preview.planned_budget) == Decimal(str(budget["planned_budget"])), "Planned total mismatch")
    require(len(c) == s["simulation"]["campaigns_per_year"] and c.family_id.is_unique,
            "Invalid campaign count or duplicate family")
    require(set(c.campaign_type) == {"Evergreen", "Seasonal"}, "Invalid campaign type")
    require(c.campaign_type.value_counts().to_dict() == {"Seasonal": 12, "Evergreen": 6}, "Invalid campaign types")
    require(c[CHANNELS].isin([0, 1]).all().all() and c[CHANNELS].sum(axis=1).gt(0).all(), "Invalid channel matrix")
    require(c.start_month.between(1, 12).all() and c.end_month.between(1, 12).all()
            and (c.start_month <= c.end_month).all(), "Invalid campaign calendar")
    require(set(c.product_category) == set(s["product_categories"]), "Invalid product categories")
    require(c.budget_weight.ge(0).all() and np.isclose(c.budget_weight.sum(), 1), "Invalid campaign weights")
    paid = c[CHANNELS[:3]].sum(axis=1).gt(0)
    require(c.loc[~paid, "budget_weight"].eq(0).all() and c.loc[paid, "budget_weight"].gt(0).all(),
            "Invalid paid/organic campaign weights")
    for kind in ("Evergreen", "Seasonal"):
        require(np.isclose(c.loc[c.campaign_type == kind, "budget_weight"].sum(), budget[f"{kind.lower()}_allocation"]),
                f"Invalid {kind} allocation")
    # The proposed 35/65 split can be applied inside each paid month/channel
    # without forcing unavailable campaign types into the calendar.
    for row in preview.itertuples(index=False):
        if row.planned_budget == 0:
            continue
        active = c.loc[(c.start_month <= row.month) & (c.end_month >= row.month) &
                       (c[row.channel] == 1)]
        require(set(active.campaign_type) == {"Evergreen", "Seasonal"},
                f"No active campaigns for both allocation types: {row.month}, {row.channel}")
    profiles = config["profiles"]
    require(profiles.subchannel.is_unique, "Duplicate performance profile")
    require(profiles.ctr_min.gt(0).all() and (profiles.ctr_max >= profiles.ctr_min).all()
            and profiles.ctr_max.le(1).all(), "Invalid CTR profile")
    require(profiles.cvr_min.gt(0).all() and (profiles.cvr_max >= profiles.cvr_min).all()
            and profiles.cvr_max.le(1).all(), "Invalid CVR profile")
    paid_profiles = ~profiles.subchannel.str.startswith("Organic")
    require(profiles.loc[paid_profiles, "cpm_min"].gt(0).all() and
            (profiles.loc[paid_profiles, "cpm_max"] >= profiles.loc[paid_profiles, "cpm_min"]).all()
            and profiles.loc[~paid_profiles, ["cpm_min", "cpm_max"]].isna().all().all(), "Invalid CPM profile")
    require(set(config["channel_targets"].channel) == set(CHANNELS), "Invalid channel growth targets")
    return preview


def validate_master_data(config, dims, execution):
    pk = {"dim_date":"date_id", "dim_channel":"channel_id", "dim_data_source":"source_id",
          "dim_region":"region_id", "dim_ad_format":"format_id", "dim_device":"device_id",
          "dim_objective":"objective_id", "dim_campaign":"campaign_id", "dim_ad_set":"ad_set_id"}
    require(set(dims) == set(pk), "Expected nine dimensions")
    for name, key in pk.items():
        require(dims[name][key].notna().all() and dims[name][key].is_unique, f"Invalid PK: {name}")
    require(len(dims["dim_date"]) == 731 and dims["dim_date"].year.value_counts().to_dict() == {2024:366, 2023:365},
            "Calendar mismatch")
    for name, count in {"dim_channel":6, "dim_data_source":12, "dim_region":12,
                        "dim_ad_format":10, "dim_device":5, "dim_objective":7, "dim_campaign":36}.items():
        require(len(dims[name]) == count, f"Unexpected count: {name}")
    require(dims["dim_campaign"].objective_id.isin(dims["dim_objective"].objective_id).all(), "Unknown objective")
    require(set(config["profiles"].subchannel) == set(dims["dim_channel"].subchannel), "Missing profile")
    require(execution.execution_id.is_unique and not execution.duplicated(KEYS).any(), "Duplicate execution")
    for name, key in pk.items():
        if key in KEYS:
            require(execution[key].notna().all() and execution[key].isin(dims[name][key]).all(), f"Invalid FK {key}")
    c = dims["dim_campaign"]
    check = execution.merge(c[["campaign_id", "family_id", "year", "start_date", "end_date", "campaign_type"]],
                            on="campaign_id", validate="many_to_one")
    require(check.execution_start_date.ge(check.start_date).all() and check.execution_end_date.le(check.end_date).all()
            and check.execution_start_date.le(check.execution_end_date).all(), "Invalid execution dates")
    allowed = config["campaigns"].melt(id_vars="family_id", value_vars=CHANNELS,
                                       var_name="channel", value_name="allowed")
    expected = set(map(tuple, allowed.loc[allowed.allowed == 1, ["family_id", "channel"]].to_numpy()))
    for year, group in check.groupby("year"):
        require(set(map(tuple, group[["family_id", "channel"]].drop_duplicates().to_numpy())) == expected,
                f"Execution channel matrix mismatch in {year}")
    require(execution.loc[execution.channel == "Organic", "ad_set_id"].eq(0).all() and
            execution.loc[execution.channel != "Organic", "ad_set_id"].gt(0).all(), "Invalid ad sets")
    paid = execution.loc[execution.ad_set_id != 0]
    require(len(paid.merge(dims["dim_ad_set"], on=["ad_set_id", "campaign_id", "source_id", "region_id"],
                           validate="many_to_one")) == len(paid), "Ad set scope mismatch")
    named = execution.merge(dims["dim_channel"][["channel_id", "subchannel", "channel"]],
                            on=["channel_id", "subchannel", "channel"], validate="many_to_one")
    require(len(named) == len(execution), "Inconsistent channel labels")
    for table, key, name in [("dim_data_source","source_id","source_name"),
                             ("dim_ad_format","format_id","format_name"), ("dim_device","device_id","device_type"),
                             ("dim_region","region_id","region_name")]:
        named = named.merge(dims[table][[key,name]], on=key, validate="many_to_one")
    valid = {(p["subchannel"], p["source"], f, d) for p in config["rules"]["placements"]
             for f in p["formats"] for d in p["devices"]}
    require(set(map(tuple, named[["subchannel","source_name","format_name","device_type"]].drop_duplicates().to_numpy()))
            <= valid, "Incompatible source, format or device")
    require(named.loc[named.primary_kpi == "Video Views", "format_name"].eq("Video").all(), "Non-video execution")
    require(named.loc[named.primary_kpi == "Interactions", "subchannel"].isin(["Paid Social","Organic Social"]).all(),
            "Inapplicable interaction target")
    require(named.loc[named.channel == "Organic", "secondary_kpi"].isin(["CTR","CVR","Engagement Rate","Video Completion Rate"]).all(),
            "Organic cost KPI")
    require(named.loc[named.device_type == "Connected TV", "format_name"].eq("Video").all(), "Invalid CTV format")
    require((named.groupby(["campaign_id","channel"]).region_name.nunique() == 4).all(), "Missing regional coverage")
    require(np.allclose(execution.groupby(["campaign_id","channel","region_id"]).allocation_weight.sum(), 1),
            "Execution allocation weights do not reconcile")
    require(execution.allocation_weight.gt(0).all(), "Nonpositive execution weight")
    return {"dimensions": len(dims), "execution_rows": len(execution),
            "campaign_channel_counts": config["campaigns"][CHANNELS].sum().to_dict(),
            "estimated_daily_rows": int(((execution.execution_end_date-execution.execution_start_date).dt.days+1).sum())}
