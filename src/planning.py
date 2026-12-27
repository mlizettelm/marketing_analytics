"""Generate an exact, reconciled 2024 daily plan from the historical baseline."""
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .allocation import allocate_integer, allocate_paid, daily_slices
from .dimensions import ROOT, CHANNELS
from .historical import FACT_KEYS, load_inputs
from .validation import budget_preview, require

BASE = ["impressions", "clicks", "conversions", "video_views", "video_completions", "interactions"]
TARGETS = [f"target_{name}" for name in BASE]
HIST_COLS = ["date_id", "execution_id", "impressions", "clicks", "conversions",
             "video_views", "video_completions", "likes", "comments", "shares"]


def allocate_capped(total, weights, capacities):
    """Weighted integer allocation bounded by available parent-event counts."""
    w = np.asarray(weights, dtype=float).copy()
    cap = np.asarray(capacities, dtype=np.int64)
    total = int(total)
    require(w.shape == cap.shape and w.ndim == 1 and total >= 0 and
            np.isfinite(w).all() and (w >= 0).all() and (cap >= 0).all(),
            "Invalid bounded allocation inputs")
    require(total <= cap.sum(), "Target exceeds eligible parent-event capacity")
    if total == 0:
        return np.zeros(len(cap), dtype=np.int64)
    w[cap == 0] = 0
    if w.sum() == 0:
        w = (cap > 0).astype(float)
    # Water-fill weighted quotas. Saturated rows cannot receive further events.
    allocation = np.zeros(len(cap), dtype=np.int64)
    remaining = total
    while remaining:
        available = cap - allocation
        eligible = available > 0
        ww = np.where(eligible, w, 0)
        if ww.sum() == 0:
            ww = eligible.astype(float)
        proposed = allocate_integer(remaining, ww)
        take = np.minimum(proposed, available)
        allocation += take
        remaining -= int(take.sum())
        require(take.sum() > 0, "Bounded allocation stalled")
    return allocation


def read_historical(root, config, execution):
    """Read monthly execution sums in batches; never materialize the full fact."""
    year = config["strategy"]["simulation"]["historical_year"]
    path = Path(root) / "data" / "facts" / f"fact_marketing_executed_{year}.parquet"
    if not path.exists():
        raise FileNotFoundError("Run notebook 02 before constructing the plan.")
    hist_indexes = set(execution.loc[execution.execution_start_date.dt.year == year, "execution_id"])
    batches = []
    for batch in pq.ParquetFile(path).iter_batches(columns=HIST_COLS):
        frame = batch.to_pandas()
        require(frame.date_id.floordiv(10000).eq(year).all() and
                frame.execution_id.isin(hist_indexes).all(), "Unexpected historical keys")
        frame["month"] = frame.date_id.floordiv(100).mod(100)
        frame["interactions"] = frame[["likes", "comments", "shares"]].sum(axis=1, min_count=1)
        batches.append(frame.groupby(["month", "execution_id"])[BASE].sum(min_count=1))
    historical = pd.concat(batches).groupby(level=[0,1])[BASE].sum(min_count=1).reset_index()
    historical = historical.merge(execution[["execution_id", "channel"]], on="execution_id", validate="many_to_one")
    require(set(historical.month) == set(range(1,13)), "Incomplete history")
    return historical


def map_historical_executions(historical, execution, dims, config):
    """Match repeated campaign families and segment attributes, not annual IDs."""
    fields = ["channel_id","source_id","family_id","ad_set_name","region_id","format_id","device_id"]
    lookup = execution[["execution_id","channel_id","source_id","campaign_id","ad_set_id",
                        "region_id","format_id","device_id"]].merge(
        dims["dim_campaign"][["campaign_id","family_id","year"]], on="campaign_id", validate="many_to_one"
    ).merge(dims["dim_ad_set"][["ad_set_id","ad_set_name"]], on="ad_set_id", validate="many_to_one")
    old = lookup.loc[lookup.year == config["strategy"]["simulation"]["historical_year"]]
    new = lookup.loc[lookup.year == config["strategy"]["simulation"]["planning_year"]]
    require(not old.duplicated(fields).any() and not new.duplicated(fields).any(), "Ambiguous recurring segment")
    mapping = old[["execution_id", *fields]].merge(new[["execution_id", *fields]], on=fields,
                                                 suffixes=("_old","_new"), validate="one_to_one")
    require(len(mapping) == len(old) == len(new), "Unmatched recurring execution")
    mapped = historical.merge(mapping[["execution_id_old","execution_id_new"]],
                              left_on="execution_id", right_on="execution_id_old", validate="many_to_one")
    require(len(mapped) == len(historical), "Unmapped historical observations")
    return mapped.drop(columns=["execution_id","execution_id_old"]).rename(columns={"execution_id_new":"execution_id"})


def reconcile_targets(historical, config):
    """Prioritize exact global growth; channel rates are relative preferences."""
    index = pd.MultiIndex.from_product([range(1,13), CHANNELS], names=["month","channel"])
    baseline = historical.groupby(["month","channel"])[BASE].sum(min_count=1).reindex(index)
    preference = config["channel_targets"].set_index("channel")
    global_growth = config["strategy"]["growth_targets"]
    result = baseline.copy()
    for metric in BASE:
        values = baseline[metric].fillna(0).astype("int64")
        total = int((Decimal(int(values.sum()))*(1+Decimal(str(global_growth[metric])))).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP))
        channel_prior = values.groupby("channel").sum().reindex(CHANNELS)
        multipliers = (1+preference[metric].reindex(CHANNELS)).fillna(1)
        # Channel allocation respects applicability; monthly allocation respects historical seasonality.
        channel_weights = channel_prior.to_numpy() * multipliers.to_numpy()
        channel_totals = allocate_integer(total, channel_weights)
        allocated = pd.Series(pd.NA, index=index, dtype="Int64")
        for ch, target in zip(CHANNELS, channel_totals):
            mask = index.get_level_values("channel") == ch
            applicable = baseline.loc[mask, metric].notna()
            if not applicable.any():
                require(target == 0, f"Inapplicable target: {ch}, {metric}")
                continue
            weights = values.loc[mask].to_numpy()
            allocation = allocate_integer(int(target), weights) if target else np.zeros(12, dtype=np.int64)
            allocated.loc[mask] = pd.array(allocation, dtype="Int64")
            allocated.loc[mask & baseline[metric].isna().to_numpy()] = pd.NA
        result[metric] = allocated
        require(int(result[metric].sum()) == total, f"Global target mismatch: {metric}")
    return baseline, result


def planned_month(month, config, dims, execution, assumptions, mapped, target_table):
    year = config["strategy"]["simulation"]["planning_year"]
    rng = np.random.default_rng(np.random.SeedSequence([config["strategy"]["simulation"]["random_seed"], year, month, 101]))
    dates = dims["dim_date"].loc[(dims["dim_date"].year == year) & (dims["dim_date"].month == month)]
    daily = daily_slices(execution, dates, dims, config, assumptions, rng)
    budget = budget_preview(config)
    envelope = budget.loc[budget.month == month].set_index("channel").planned_budget
    require(all(v == int(v) for v in envelope), "Cent-level envelope support required")
    cents = allocate_paid(daily, envelope, config["strategy"])
    prior = mapped.loc[mapped.month == month, ["execution_id", *BASE]].rename(
        columns={m:f"historical_{m}" for m in BASE})
    daily = daily.merge(prior, on="execution_id", how="left", validate="many_to_one")
    require(daily.historical_impressions.notna().all(), "Missing analogous monthly execution")
    fact = daily[FACT_KEYS].copy()
    fact["planned_budget_cents"] = cents
    day_fraction = daily.weight.to_numpy() / daily.base_weight.to_numpy()
    channel_masks = {ch: daily.channel.eq(ch).to_numpy() for ch in CHANNELS}
    ctv = daily.device_type.eq("Connected TV").to_numpy()
    video = daily.is_video.to_numpy()
    social = daily.subchannel.isin(["Paid Social","Organic Social"]).to_numpy()
    for metric in BASE:
        eligible = {"clicks":~ctv,"conversions":~ctv,"video_views":video,
                    "video_completions":video,"interactions":social}.get(metric,np.ones(len(daily),bool))
        weights = daily[f"historical_{metric}"].fillna(0).to_numpy(dtype=float) * day_fraction
        result = np.zeros(len(daily), dtype=np.int64)
        parent = {"clicks":"impressions","conversions":"clicks","video_views":"impressions",
                  "video_completions":"video_views","interactions":"impressions"}.get(metric)
        for ch, mask in channel_masks.items():
            value = target_table.loc[(month,ch), metric]
            if pd.isna(value):
                require(not (mask & eligible).any(), "Missing applicable target")
                continue
            ix = np.flatnonzero(mask & eligible)
            require(len(ix) > 0 or value == 0, "No eligible execution for target")
            if not len(ix):
                continue
            w = weights[ix]
            if w.sum() == 0:
                w = daily.weight.to_numpy()[ix]
            if parent:
                capacity = fact[f"target_{parent}"].fillna(0).to_numpy(dtype=np.int64)[ix]
                result[ix] = allocate_capped(int(value), w, capacity)
            else:
                result[ix] = allocate_integer(int(value), w)
        # CTV click/conversion zero; non-video and non-social metrics are null.
        nullable = metric in ("video_views","video_completions","interactions")
        fact[f"target_{metric}"] = pd.Series(result, dtype="Int64").mask(~eligible) if nullable else result
    validate_plan_month(fact, daily, envelope, target_table, month, config)
    return fact, daily


def validate_plan_month(fact, daily, envelope, targets, month, config):
    require(len(fact) == len(daily) and not fact.duplicated(["date_id","execution_id"]).any(),
            "Invalid plan grain")
    require(fact[FACT_KEYS].equals(daily[FACT_KEYS]), "Invalid planned dimension keys")
    require(fact[["planned_budget_cents", *TARGETS]].ge(0).fillna(True).all().all(), "Negative plan metric")
    for child,parent in [("clicks","impressions"),("conversions","clicks"),("video_views","impressions"),
                         ("video_completions","video_views"),("interactions","impressions")]:
        require((fact[f"target_{child}"] <= fact[f"target_{parent}"]).fillna(True).all(), "Target funnel violation")
    for cols, mask in [(["target_video_views","target_video_completions"],daily.is_video),
                       (["target_interactions"],daily.subchannel.isin(["Paid Social","Organic Social"]))]:
        require(fact.loc[mask,cols].notna().all().all() and fact.loc[~mask,cols].isna().all().all(),
                "Invalid target applicability")
    require(fact.loc[daily.device_type.eq("Connected TV"),["target_clicks","target_conversions"]].eq(0).all().all(),
            "CTV planned click targets")
    for ch in CHANNELS:
        mask = daily.channel.eq(ch)
        require(int(fact.loc[mask,"planned_budget_cents"].sum()) == int(envelope[ch]*100), "Plan budget mismatch")
        for metric in BASE:
            actual = fact.loc[mask,f"target_{metric}"].sum(min_count=1)
            expected = targets.loc[(month,ch),metric]
            require((pd.isna(actual) and pd.isna(expected)) or
                    (not pd.isna(actual) and not pd.isna(expected) and actual == expected), "Monthly target mismatch")
    budget = config["strategy"]["budget"]
    regional = config["strategy"]["regional_allocation"]
    for ch in CHANNELS[:3]:
        amount = int(envelope[ch]*100)
        type_amounts = allocate_integer(amount,[budget["evergreen_allocation"],budget["seasonal_allocation"]])
        for kind, type_total in zip(["Evergreen","Seasonal"],type_amounts):
            mask = daily.channel.eq(ch) & daily.campaign_type.eq(kind)
            require(fact.loc[mask,"planned_budget_cents"].sum() == type_total, "Plan campaign type mismatch")
            for region, expected in zip(regional, allocate_integer(int(type_total),list(regional.values()))):
                require(fact.loc[mask & daily.region_name.eq(region),"planned_budget_cents"].sum() == expected,
                        "Plan regional budget mismatch")
    require(fact.date_id.floordiv(100).mod(100).eq(month).all(), "Wrong plan month")


def to_arrow_plan(fact):
    spend = pa.array([Decimal(int(c)).scaleb(-2) for c in fact.planned_budget_cents],
                     type=pa.decimal128(18,2))
    table = pa.Table.from_pandas(fact.drop(columns="planned_budget_cents"), preserve_index=False)
    return table.add_column(len(FACT_KEYS),"planned_budget",spend)


def verify_plan_file(path, config, execution, target_table, expected_rows):
    channel_map = execution.set_index("execution_id").channel
    sums = []
    total = 0
    for batch in pq.ParquetFile(path).iter_batches(columns=["date_id","execution_id","planned_budget",*TARGETS]):
        data = batch.to_pandas()
        total += len(data)
        require(data.date_id.floordiv(10000).eq(config["strategy"]["simulation"]["planning_year"]).all(),
                "Wrong stored planning year")
        data["month"] = data.date_id.floordiv(100).mod(100)
        data["channel"] = data.execution_id.map(channel_map)
        require(data.channel.notna().all(), "Unknown stored execution")
        sums.append(data.groupby(["month","channel"])[["planned_budget", *TARGETS]].sum(min_count=1))
    summary = pd.concat(sums).groupby(level=[0,1])[["planned_budget",*TARGETS]].sum(min_count=1)
    require(total == expected_rows, "Stored plan row mismatch")
    reference = budget_preview(config).set_index(["month","channel"]).planned_budget
    for key,value in reference.items():
        require(summary.loc[key,"planned_budget"] == value, "Stored planned budget mismatch")
        for metric in BASE:
            expected = target_table.loc[key,metric]
            actual = summary.loc[key,f"target_{metric}"]
            require((pd.isna(actual) and pd.isna(expected)) or
                    (not pd.isna(actual) and not pd.isna(expected) and actual == expected), "Stored target mismatch")
    return summary


def resolve_simulation_plan(root=ROOT, year=2024):
    """Prefer the canonical technical allocation; accept the legacy file."""
    folder = Path(root)/"data"/"facts"
    canonical = folder/f"simulation_plan_{year}.parquet"
    legacy = folder/f"fact_marketing_planned_{year}.parquet"
    if canonical.exists():
        return canonical
    if legacy.exists():
        return legacy
    raise FileNotFoundError("Run notebook 03 before using simulation parameters.")


def run(root=ROOT):
    config,dims,execution,assumptions = load_inputs(root)
    year = config["strategy"]["simulation"]["planning_year"]
    historical = read_historical(root, config, execution)
    baseline, targets = reconcile_targets(historical, config)
    mapped = map_historical_executions(historical, execution, dims, config)
    folder = Path(root)/"data"/"facts"
    path = folder/f"simulation_plan_{year}.parquet"
    temp = path.with_suffix(".tmp")
    writer = None
    rows = 0
    try:
        for month in range(1,13):
            fact,daily = planned_month(month,config,dims,execution,assumptions,mapped,targets)
            table = to_arrow_plan(fact)
            if writer is None:
                writer = pq.ParquetWriter(temp,table.schema,compression="zstd")
            writer.write_table(table)
            rows += len(fact)
            print(f"{year}-{month:02d}: {len(fact):,} rows; planned USD {fact.planned_budget_cents.sum()/100:,.2f}")
        writer.close()
        writer = None
        summary = verify_plan_file(temp,config,execution,targets,rows)
        temp.replace(path)
    finally:
        if writer is not None:
            writer.close()
        temp.unlink(missing_ok=True)
    summary.reset_index().to_parquet(folder/f"planned_summary_{year}.parquet",index=False)
    baseline.add_prefix("historical_").join(targets.add_prefix("target_")).reset_index().to_parquet(
        folder/f"target_reconciliation_{year}.parquet",index=False)
    print(f"Verified {rows:,} plan rows; {path.stat().st_size/1024**2:.2f} MiB")
    return path,baseline,targets,summary


if __name__ == "__main__":
    _,baseline,targets,summary = run()
    print(summary.groupby("channel").sum(min_count=1))
    print(pd.DataFrame({"historical":baseline.sum(),"target":targets.sum()}))
