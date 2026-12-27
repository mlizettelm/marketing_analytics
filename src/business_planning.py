"""Business-grain planning and objective-aware campaign evaluation.

Daily simulation allocation is a technical input, not a business fact.
The three planning outputs are independent rollups, never additive to each other.
"""
from decimal import Decimal
from pathlib import Path
import argparse

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .dimensions import ROOT, CHANNELS
from .historical import load_inputs
from .planning import BASE, resolve_simulation_plan
from .validation import require, budget_preview

MEASURES = ["spend", *BASE]
GROUP_KEYS = ["month", "channel_id", "campaign_id"]
PRIMARY_METRICS = {
    "Impressions":"impressions","Clicks":"clicks","Conversions":"conversions",
    "Video Views":"video_views","Interactions":"interactions",
}


def aggregate_input(path, planned, year, dims):
    """Batched additive rollup; retain applicability and paid-only denominators."""
    measure_cols = (["planned_budget",*[f"target_{x}" for x in BASE]] if planned else
                    ["actual_spend","impressions","clicks","conversions","video_views","video_completions",
                     "likes","comments","shares"])
    batches = []
    for batch in pq.ParquetFile(path).iter_batches(columns=["date_id","channel_id","campaign_id",*measure_cols]):
        frame = batch.to_pandas()
        require(frame.date_id.floordiv(10000).eq(year).all(),"Unexpected input year")
        frame["month"] = frame.date_id.floordiv(100).mod(100)
        if planned:
            frame = frame.rename(columns={"planned_budget":"spend",**{f"target_{x}":x for x in BASE}})
        else:
            frame["interactions"] = frame[["likes","comments","shares"]].sum(axis=1,min_count=1)
            frame = frame.rename(columns={"actual_spend":"spend"})
        for col in BASE:
            frame[col] = frame[col].astype("Int64")
        batches.append(frame.groupby(GROUP_KEYS)[MEASURES].sum(min_count=1))
    totals = pd.concat(batches).groupby(level=[0,1,2])[MEASURES].sum(min_count=1).reset_index()
    totals = totals.merge(dims["dim_channel"][["channel_id","channel","subchannel","media_type"]],
                          on="channel_id",validate="many_to_one")
    require(set(totals.month)==set(range(1,13)),"Missing months")
    require(totals.campaign_id.isin(dims["dim_campaign"].loc[dims["dim_campaign"].year==year,"campaign_id"]).all(),
            "Unexpected campaign")
    for metric in ("impressions","clicks","conversions"):
        totals[f"paid_{metric}"] = totals[metric].where(totals.media_type.eq("Paid"),0)
    totals["social_impressions"] = totals.impressions.where(totals.subchannel.isin(["Paid Social","Organic Social"]),0)
    return totals


def _rollup(frame, keys):
    cols = [*MEASURES,"paid_impressions","paid_clicks","paid_conversions","social_impressions"]
    return frame.groupby(keys,dropna=False)[cols].sum(min_count=1).reset_index()


def safe_ratio(num,den,scale=1):
    if pd.isna(num) or pd.isna(den) or den<=0:
        return np.nan
    return float(num)/float(den)*scale


def metric_value(row,kpi):
    if kpi in PRIMARY_METRICS:
        value=row[PRIMARY_METRICS[kpi]]
        return float(value) if not pd.isna(value) else np.nan
    ratios = {
        "CPM":("spend","paid_impressions",1000),"CPC":("spend","paid_clicks",1),
        "CPA":("spend","paid_conversions",1),"CTR":("clicks","impressions",1),
        "CVR":("conversions","clicks",1),"Video Completion Rate":("video_completions","video_views",1),
        "Engagement Rate":("interactions","social_impressions",1)
    }
    num,den,scale=ratios[kpi]
    return safe_ratio(row[num],row[den],scale)


def achievement(actual,target,direction,cap=1.0):
    if pd.isna(actual) or pd.isna(target) or target<=0 or actual<0:
        return np.nan
    if direction=="MIN":
        return cap if actual==0 else min(target/actual,cap)
    return min(actual/target,cap)


def campaign_goals(frame,dims):
    """Formal campaign objectives are evaluated over their full active windows."""
    campaigns=dims["dim_campaign"][["campaign_id","campaign_name","campaign_family","campaign_type","start_date","end_date","objective_id"]]
    objectives=dims["dim_objective"][["objective_id","objective_name","primary_kpi","secondary_kpi",
                                     "primary_direction","secondary_direction"]]
    result=_rollup(frame,["campaign_id"]).merge(campaigns,on="campaign_id",validate="one_to_one").merge(
        objectives,on="objective_id",validate="many_to_one")
    # Organic-only goals do not have a paid media denominator.
    for i,row in result.iterrows():
        if row.paid_impressions==0 and row.secondary_kpi in ("CPM","CPC","CPA"):
            result.at[i,"secondary_kpi"]="CVR" if row.primary_kpi=="Conversions" else "CTR"
            result.at[i,"secondary_direction"]="MAX"
    return result


def build_business_plans(plan_groups,config,dims):
    """Derive business-level plans solely from frozen simulation inputs."""
    year=config["strategy"]["simulation"]["planning_year"]
    corporate=plan_groups.assign(year=year)
    corporate=_rollup(corporate,["year"])
    channel=_rollup(plan_groups,["month","channel"])
    channel.insert(0,"year",year)
    campaign=campaign_goals(plan_groups,dims)
    campaign.insert(0,"year",year)
    campaign["primary_target"]=[metric_value(row,row.primary_kpi) for _,row in campaign.iterrows()]
    campaign["secondary_target"]=[metric_value(row,row.secondary_kpi) for _,row in campaign.iterrows()]
    require(campaign[["primary_target","secondary_target"]].notna().all().all(),"Missing formal target")
    rename={"spend":"planned_budget",**{x:f"target_{x}" for x in BASE},
            **{x:f"target_{x}" for x in ("paid_impressions","paid_clicks","paid_conversions","social_impressions")}}
    outputs={"corporate":corporate.rename(columns=rename),
             "channel":channel.rename(columns=rename),
             "campaign":campaign.rename(columns=rename)}
    validate_business_plans(outputs,config)
    return outputs


def validate_business_plans(plans,config):
    annual=plans["corporate"]
    require(len(annual)==1 and len(plans["channel"])==48 and len(plans["campaign"])==18,"Wrong business plan grain")
    require(not plans["channel"].duplicated(["year","month","channel"]).any(),"Duplicate channel plan")
    require(plans["campaign"].campaign_id.is_unique,"Duplicate campaign plan")
    channel=plans["channel"].set_index(["month","channel"]).planned_budget.sort_index()
    expected=budget_preview(config).set_index(["month","channel"]).planned_budget.sort_index()
    require(channel.index.equals(expected.index),"Invalid monthly channel keys")
    require(channel.eq(expected).all(),"Monthly channel budget mismatch")
    require(annual.planned_budget.iloc[0]==Decimal(str(config["strategy"]["budget"]["planned_budget"])),
            "Corporate budget mismatch")
    for key in ("channel","campaign"):
        for measure in ("planned_budget",*[f"target_{m}" for m in BASE],
                        "target_paid_impressions","target_paid_clicks","target_paid_conversions","target_social_impressions"):
            require(plans[key][measure].sum(min_count=1)==annual[measure].iloc[0],
                    f"{key} does not reconcile: {measure}")


def evaluate_campaigns(campaign_plan,actual_groups,config,dims):
    """Calculate scores from the formally recorded campaign targets, never rewrite them."""
    actual=campaign_goals(actual_groups,dims).set_index("campaign_id")
    settings=config["strategy"]["performance_evaluation"]
    output=[]
    for _,p in campaign_plan.iterrows():
        a=actual.loc[p.campaign_id]
        primary=metric_value(a,p.primary_kpi)
        secondary=metric_value(a,p.secondary_kpi)
        first=achievement(primary,p.primary_target,p.primary_direction,settings["achievement_cap"])
        second=achievement(secondary,p.secondary_target,p.secondary_direction,settings["achievement_cap"])
        score=(settings["primary_kpi_weight"]*first+settings["secondary_kpi_weight"]*second
               if not(pd.isna(first) or pd.isna(second)) else np.nan)
        status=("Not Available" if pd.isna(score) else
                "On Target" if score>=settings["success_threshold"] else
                "At Risk" if score>=settings["warning_threshold"] else "Below Target")
        output.append({
            "year":p.year,"campaign_id":p.campaign_id,"campaign_name":p.campaign_name,
            "campaign_family":p.campaign_family,"objective_name":p.objective_name,
            "start_date":p.start_date,"end_date":p.end_date,
            "planned_budget":p.planned_budget,"actual_spend":a.spend,
            "primary_kpi":p.primary_kpi,"primary_direction":p.primary_direction,
            "primary_target":p.primary_target,"primary_actual":primary,"primary_score":first,
            "secondary_kpi":p.secondary_kpi,"secondary_direction":p.secondary_direction,
            "secondary_target":p.secondary_target,"secondary_actual":secondary,"secondary_score":second,
            "campaign_score":score,"campaign_status":status,
        })
    return pd.DataFrame(output)


def write_business_plans(root=ROOT):
    config,dims,_,_=load_inputs(root)
    year=config["strategy"]["simulation"]["planning_year"]
    folder=Path(root)/"data"/"facts"
    path=resolve_simulation_plan(root,year)
    groups=aggregate_input(path,True,year,dims)
    plans=build_business_plans(groups,config,dims)
    for name,frame in plans.items():
        output=folder/f"business_plan_{name}_{year}.parquet"
        frame.to_parquet(output,index=False,compression="zstd")
        pd.testing.assert_frame_equal(pd.read_parquet(output),frame,check_dtype=False)
        print(f"{output.name}: {len(frame)} rows")
    return plans


def run(root=ROOT,plan_only=False):
    plans=write_business_plans(root)
    if plan_only:
        return plans,None
    config,dims,_,_=load_inputs(root)
    year=config["strategy"]["simulation"]["planning_year"]
    folder=Path(root)/"data"/"facts"
    actual=aggregate_input(folder/f"fact_marketing_executed_{year}.parquet",False,year,dims)
    comparison=evaluate_campaigns(plans["campaign"],actual,config,dims)
    require(len(comparison)==18 and comparison.campaign_id.is_unique,"Wrong campaign comparison grain")
    require(comparison.campaign_status.eq("Below Target").any(),"Scenario has no below-target campaign")
    path=folder/f"campaign_performance_{year}.parquet"
    comparison.to_parquet(path,index=False,compression="zstd")
    pd.testing.assert_frame_equal(pd.read_parquet(path),comparison,check_dtype=False)
    print(comparison[["campaign_name","primary_kpi","primary_target","primary_actual","campaign_score","campaign_status"]].to_string(index=False))
    return plans,comparison


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--plan-only",action="store_true",help="Do not read actual results")
    run(plan_only=parser.parse_args().plan_only)
