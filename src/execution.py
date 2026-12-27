"""Simulate actual 2024 delivery against the immutable daily plan."""
from decimal import Decimal
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .dimensions import ROOT, CHANNELS
from .historical import FACT_KEYS, METRICS, load_inputs, monthly_summary, kpi_summary, to_arrow
from .planning import TARGETS, BASE, resolve_simulation_plan
from .simulation import _nullable
from .validation import budget_preview, require

FACTOR_NAMES = ["spend","cpm","ctr","cvr","video_view_rate","video_completion_rate",
                "interaction_rate","organic_volume"]


def load_scenarios(root=ROOT):
    scenarios = json.loads((Path(root)/"config"/"execution_scenarios_2024.json").read_text())
    require(set(scenarios["channel_factors"]) == set(CHANNELS), "Missing channel scenario")
    for channel, factors in scenarios["channel_factors"].items():
        require(set(factors) == set(FACTOR_NAMES), f"Incomplete scenario: {channel}")
        for name,value in factors.items():
            require(np.isfinite(value) and (value > 0 or (channel=="Organic" and name=="spend" and value==0)),
                    f"Invalid channel factor: {channel}/{name}")
    for factors in [*scenarios["region_factors"].values(), *scenarios["campaign_factors"].values(),
                    *(v for months in scenarios["monthly_factors"].values() for v in months.values())]:
        require(set(factors) <= set(FACTOR_NAMES) and all(np.isfinite(v) and v>0 for v in factors.values()),
                "Invalid scenario override")
    require(all(0 <= scenarios[k] <= .5 for k in ("persistent_noise","daily_noise")), "Invalid noise scale")
    return scenarios


def month_file(path,year,month):
    """Use the date_id filter so Parquet can prune monthly row groups."""
    lo = year*10000+month*100+1
    hi = year*10000+month*100+31
    return pd.read_parquet(path,filters=[("date_id",">=",lo),("date_id","<=",hi)])


def prepare_plan(plan, month, config, dims, execution):
    year = config["strategy"]["simulation"]["planning_year"]
    require(set([*FACT_KEYS,"planned_budget",*TARGETS]) <= set(plan.columns), "Invalid plan schema")
    require(not plan.empty and not plan.duplicated(["date_id","execution_id"]).any(), "Invalid plan grain")
    require(plan[FACT_KEYS].notna().all().all(), "Missing plan key")
    require(plan.date_id.floordiv(100).eq(year*100+month).all(), "Wrong plan month")
    daily = plan.sort_values(["date_id","execution_id"]).reset_index(drop=True)
    info = execution[["execution_id",*FACT_KEYS[2:],"channel","subchannel","execution_start_date","execution_end_date"]]
    daily = daily.merge(info,on=["execution_id",*FACT_KEYS[2:]],validate="many_to_one")
    require(len(daily)==len(plan), "Plan contains invalid execution keys")
    valid_dates = dims["dim_date"].loc[(dims["dim_date"].year==year)&(dims["dim_date"].month==month),"full_date"]
    day = pd.to_datetime(daily.date_id.astype(str),format="%Y%m%d")
    require(day.between(daily.execution_start_date,daily.execution_end_date).all() and day.isin(valid_dates).all(),
            "Plan execution outside active calendar")
    active = info.loc[(info.execution_start_date <= valid_dates.max()) &
                      (info.execution_end_date >= valid_dates.min())]
    expected = ((active.execution_end_date.clip(upper=valid_dates.max())-
                 active.execution_start_date.clip(lower=valid_dates.min())).dt.days+1).sum()
    require(len(daily)==expected, "Missing planned daily execution")
    daily = daily.merge(dims["dim_region"][["region_id","region_name"]],on="region_id",validate="many_to_one")
    daily = daily.merge(dims["dim_campaign"][["campaign_id","campaign_family"]],on="campaign_id",validate="many_to_one")
    daily = daily.merge(dims["dim_ad_format"][["format_id","is_video"]],on="format_id",validate="many_to_one")
    daily = daily.merge(dims["dim_device"][["device_id","device_type"]],on="device_id",validate="many_to_one")
    daily = daily.merge(config["profiles"],on="subchannel",validate="many_to_one")
    require(daily.planned_budget.notna().all() and daily.planned_budget.ge(0).all(), "Invalid planned budget")
    daily["planned_budget_cents"] = np.array([int(v*100) for v in daily.planned_budget],dtype=np.int64)
    expected_budget = budget_preview(config).set_index(["month","channel"]).planned_budget
    for ch in CHANNELS:
        require(daily.loc[daily.channel.eq(ch),"planned_budget_cents"].sum()==int(expected_budget.loc[(month,ch)]*100),
                "Plan no longer matches approved budget")
    require(daily[TARGETS].ge(0).fillna(True).all().all() and
            daily[["target_impressions","target_clicks","target_conversions"]].notna().all().all(), "Invalid planned counts")
    return daily


def scenario_factors(daily, month, scenarios, rng, seed):
    """Persistent execution differences plus independent monthly/daily noise."""
    ids = daily.execution_id.to_numpy()
    unique, inverse = np.unique(ids,return_inverse=True)
    # Deterministic per-execution draws, identical across months.
    persistent = np.random.default_rng(np.random.SeedSequence([seed,2024,909]))
    by_id = persistent.lognormal(0,scenarios["persistent_noise"],size=(int(ids.max())+1,len(FACTOR_NAMES)))
    output = {}
    for j,key in enumerate(FACTOR_NAMES):
        base = daily.channel.map({ch:f[key] for ch,f in scenarios["channel_factors"].items()}).to_numpy()
        region = daily.region_name.map({r:f.get(key,1.) for r,f in scenarios["region_factors"].items()}).fillna(1).to_numpy()
        campaign = daily.campaign_family.map({c:f.get(key,1.) for c,f in scenarios["campaign_factors"].items()}).fillna(1).to_numpy()
        seasonal = daily.channel.map({ch:months.get(str(month),{}).get(key,1.)
                                      for ch,months in scenarios["monthly_factors"].items()}).fillna(1).to_numpy()
        daily_noise = rng.lognormal(0,scenarios["daily_noise"],len(daily))
        output[key] = base*region*campaign*seasonal*by_id[unique,j][inverse]*daily_noise
    return output


def anchored_rate(daily,num,den,fallback):
    """Use monthly execution totals to avoid unstable tiny daily denominators."""
    numerator = daily.groupby("execution_id")[num].transform("sum").to_numpy(dtype=float,na_value=0)
    denominator = daily.groupby("execution_id")[den].transform("sum").to_numpy(dtype=float,na_value=0)
    return np.divide(numerator,denominator,out=np.broadcast_to(np.asarray(fallback,dtype=float),len(daily)).copy(),
                     where=denominator>0)


def simulate_actual_month(plan,month,config,dims,execution,assumptions,scenarios):
    daily = prepare_plan(plan,month,config,dims,execution)
    year = config["strategy"]["simulation"]["planning_year"]
    seed = config["strategy"]["simulation"]["random_seed"]
    rng = np.random.default_rng(np.random.SeedSequence([seed,year,month,202]))
    factors = scenario_factors(daily,month,scenarios,rng,seed)
    paid = daily.channel.ne("Organic").to_numpy()
    video = daily.is_video.to_numpy()
    social = daily.subchannel.isin(["Paid Social","Organic Social"]).to_numpy()
    programmatic = daily.channel.eq("Programmatic").to_numpy()
    ctv = daily.device_type.eq("Connected TV").to_numpy()
    cents = np.rint(daily.planned_budget_cents.to_numpy()*factors["spend"]).astype(np.int64)
    cents[~paid]=0
    # Cost efficiency is based on planned CPM, not directly on a target-count multiplier.
    planned_cpm = 10*anchored_rate(daily,"planned_budget_cents","target_impressions",
                                  (daily.cpm_min.fillna(0)+daily.cpm_max.fillna(0)).to_numpy()/20)
    actual_cpm = np.maximum(planned_cpm*factors["cpm"],.05)
    impressions = np.zeros(len(daily),dtype=np.int64)
    impressions[paid] = np.rint(cents[paid]*10/actual_cpm[paid]).astype(np.int64)
    impressions[~paid] = np.rint(daily.target_impressions.to_numpy()[~paid]*
                                factors["organic_volume"][~paid]).astype(np.int64)
    ctr = anchored_rate(daily,"target_clicks","target_impressions",
                        (daily.ctr_min+daily.ctr_max).to_numpy()/2)
    cvr = anchored_rate(daily,"target_conversions","target_clicks",
                        (daily.cvr_min+daily.cvr_max).to_numpy()/2)
    def draw(parent,rate):
        return rng.binomial(parent,np.clip(rate,0,1))
    clicks = draw(impressions,np.where(ctv,0,ctr*factors["ctr"]))
    conversions = draw(clicks,cvr*factors["cvr"])
    views = draw(impressions,anchored_rate(daily,"target_video_views","target_impressions",.4)*factors["video_view_rate"])
    completions = draw(views,anchored_rate(daily,"target_video_completions","target_video_views",.45)*factors["video_completion_rate"])
    interactions = draw(impressions,anchored_rate(daily,"target_interactions","target_impressions",.02)*factors["interaction_rate"])
    like_share,comment_share,_ = assumptions["interaction_mix"]
    likes = draw(interactions,like_share)
    comments = draw(interactions-likes,comment_share/(1-like_share))
    shares = interactions-likes-comments
    def extra(parent,name):
        return draw(parent,rng.uniform(*assumptions[name],len(daily)))
    measurable = extra(impressions,"measurable_impression_rate")
    viewable = extra(measurable,"viewability_rate")
    sessions = conversions+extra(clicks-conversions,"click_to_session_rate")
    engaged = conversions+extra(sessions-conversions,"session_engagement_rate")
    web = paid & ~ctv
    fact = daily[FACT_KEYS].copy()
    fact["actual_spend_cents"]=cents
    for name,values in [("impressions",impressions),("clicks",clicks),("conversions",conversions)]:
        fact[name]=values
    for name,values,mask in [
        ("video_views",views,video),("video_completions",completions,video),
        ("likes",likes,social),("comments",comments,social),("shares",shares,social),
        ("measurable_impressions",measurable,programmatic),("viewable_impressions",viewable,programmatic),
        ("attributed_sessions",sessions,web),("engaged_sessions",engaged,web)]:
        fact[name]=_nullable(values,mask)
    validate_actual(fact,daily)
    return fact,daily


def validate_actual(fact,daily):
    require(fact[FACT_KEYS].equals(daily[FACT_KEYS]) and not fact.duplicated(["date_id","execution_id"]).any(),
            "Actual/plan grain mismatch")
    require(fact[["actual_spend_cents","impressions","clicks","conversions"]].notna().all().all(),
            "Missing core actual metric")
    require(fact[["actual_spend_cents",*METRICS]].ge(0).fillna(True).all().all(),"Negative actual metric")
    require(fact.loc[daily.channel.eq("Organic"),"actual_spend_cents"].eq(0).all(),"Organic spend")
    require(fact.loc[daily.device_type.eq("Connected TV"),["clicks","conversions"]].eq(0).all().all(),"CTV click path")
    for child,parent in [("clicks","impressions"),("conversions","clicks"),("video_views","impressions"),
                         ("video_completions","video_views"),("measurable_impressions","impressions"),
                         ("viewable_impressions","measurable_impressions"),("attributed_sessions","clicks"),
                         ("engaged_sessions","attributed_sessions")]:
        require((fact[child]<=fact[parent]).fillna(True).all(),f"Invalid actual funnel: {child}")
    require((fact[["likes","comments","shares"]].sum(axis=1)<=fact.impressions).all(),"Invalid social events")
    for cols,mask in [(["video_views","video_completions"],daily.is_video),
                      (["likes","comments","shares"],daily.subchannel.isin(["Paid Social","Organic Social"])),
                      (["measurable_impressions","viewable_impressions"],daily.channel.eq("Programmatic")),
                      (["attributed_sessions","engaged_sessions"],daily.channel.ne("Organic")&daily.device_type.ne("Connected TV"))]:
        require(fact.loc[mask,cols].notna().all().all() and fact.loc[~mask,cols].isna().all().all(),
                f"Actual applicability mismatch: {cols}")
    web=fact.attributed_sessions.notna()
    require((fact.loc[web,"conversions"]<=fact.loc[web,"attributed_sessions"]).all(),"Invalid attributed conversions")


def compare_month(fact,daily,month):
    actual=monthly_summary(fact,daily,month).set_index(["month","channel"])
    actual["interactions"]=fact[["likes","comments","shares"]].sum(axis=1,min_count=1).groupby(daily.channel).sum(min_count=1).reindex(actual.index.get_level_values("channel")).to_numpy()
    planned=daily.groupby("channel")[["planned_budget_cents",*TARGETS]].sum(min_count=1)
    planned["month"]=month
    return actual.join(planned.reset_index().set_index(["month","channel"]),validate="one_to_one").reset_index()


def verify_file(path,plan_path,year,expected,dims):
    """Read saved months back; check keys against plan and exact aggregate measures."""
    channel_map=dims["dim_channel"].set_index("channel_id").channel
    summaries=[]
    rows=0
    for month in range(1,13):
        fact=month_file(path,year,month)
        plan=month_file(plan_path,year,month)
        require(fact[FACT_KEYS].equals(plan[FACT_KEYS]),"Stored actual keys differ from frozen plan")
        fact["actual_spend_cents"]=np.array([int(v*100) for v in fact.actual_spend],dtype=np.int64)
        fact["channel"]=fact.channel_id.map(channel_map)
        s=monthly_summary(fact,fact,month)
        summaries.append(s)
        rows+=len(fact)
    persisted=pd.concat(summaries,ignore_index=True)
    expected_cols=["month","channel","actual_spend_cents",*METRICS,"rows"]
    pd.testing.assert_frame_equal(persisted[expected_cols],expected[expected_cols],check_dtype=False)
    return rows


def run(root=ROOT):
    config,dims,execution,assumptions=load_inputs(root)
    scenarios=load_scenarios(root)
    year=config["strategy"]["simulation"]["planning_year"]
    folder=Path(root)/"data"/"facts"
    plan_path=resolve_simulation_plan(root,year)
    if not plan_path.exists():
        raise FileNotFoundError("Run notebook 03 before simulating actuals.")
    path=folder/f"fact_marketing_executed_{year}.parquet"
    temp=path.with_suffix(".tmp")
    writer=None
    summaries=[]
    try:
        for month in range(1,13):
            plan=month_file(plan_path,year,month)
            fact,daily=simulate_actual_month(plan,month,config,dims,execution,assumptions,scenarios)
            table=to_arrow(fact)
            if writer is None:
                writer=pq.ParquetWriter(temp,table.schema,compression="zstd")
            writer.write_table(table)
            summaries.append(compare_month(fact,daily,month))
            print(f"{year}-{month:02d}: {len(fact):,} rows; actual USD {fact.actual_spend_cents.sum()/100:,.2f}")
        writer.close()
        writer=None
        summary=pd.concat(summaries,ignore_index=True)
        rows=verify_file(temp,plan_path,year,summary,dims)
        history=folder/f"fact_marketing_executed_{config['strategy']['simulation']['historical_year']}.parquet"
        require(pq.ParquetFile(temp).schema_arrow.equals(pq.ParquetFile(history).schema_arrow,check_metadata=False),
                "Actual schema differs from historical schema")
        temp.replace(path)
    finally:
        if writer is not None:
            writer.close()
        temp.unlink(missing_ok=True)
    summary.to_parquet(folder/f"executed_summary_{year}.parquet",index=False)
    print(f"Verified {rows:,} rows; {path.stat().st_size/1024**2:.2f} MiB")
    return path,summary


if __name__=="__main__":
    _,summary=run()
    annual=summary.groupby("channel").sum(numeric_only=True,min_count=1)
    print(annual[["planned_budget_cents","actual_spend_cents","target_impressions","impressions",
                  "target_conversions","conversions"]].to_string())
