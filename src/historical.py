"""Generate the 2023 historical Executed partition as compressed Parquet."""
from decimal import Decimal
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .dimensions import ROOT, KEYS, CHANNELS, load_config
from .validation import validate_config, validate_master_data, require
from .allocation import daily_slices, allocate_paid, allocate_integer
from .simulation import simulate_metrics

FACT_KEYS = ["date_id", "execution_id", *KEYS]
METRICS = ["impressions", "clicks", "conversions", "video_views", "video_completions",
           "likes", "comments", "shares", "measurable_impressions", "viewable_impressions",
           "attributed_sessions", "engaged_sessions"]


def load_inputs(root=ROOT):
    root = Path(root)
    config = load_config(root)
    validate_config(config)
    folder = root / "data" / "dimensions"
    names = ["date", "channel", "data_source", "region", "ad_format",
             "device", "objective", "campaign", "ad_set"]
    try:
        dims = {f"dim_{name}": pd.read_parquet(folder / f"dim_{name}.parquet") for name in names}
        execution = pd.read_parquet(folder / "campaign_execution_config.parquet")
    except FileNotFoundError as exc:
        raise FileNotFoundError("Run notebook 01 or python -m src.master_data first.") from exc
    validate_master_data(config, dims, execution)
    assumptions = json.loads((root / "config" / "historical_simulation.json").read_text())
    return config, dims, execution, assumptions


def simulate_month(month, config, dims, execution, assumptions):
    year = config["strategy"]["simulation"]["historical_year"]
    # Independent stream per month: rerunning one month does not change others.
    rng = np.random.default_rng(np.random.SeedSequence([config["strategy"]["simulation"]["random_seed"], year, month]))
    dates = dims["dim_date"].loc[(dims["dim_date"].year == year) & (dims["dim_date"].month == month)]
    daily = daily_slices(execution, dates, dims, config, assumptions, rng)
    envelope = config["budget"].set_index("month").loc[month]
    cents = allocate_paid(daily, envelope, config["strategy"])
    metrics = simulate_metrics(daily, cents, month, config, assumptions, rng)
    fact = pd.concat([daily[FACT_KEYS], metrics], axis=1)
    validate_month(fact, daily, envelope, config)
    return fact, daily


def validate_month(fact, daily, envelope, config):
    require(len(fact) == len(daily) and not fact.duplicated(["date_id","execution_id"]).any(),
            "Duplicate or missing daily grain")
    require(fact[FACT_KEYS].equals(daily[FACT_KEYS]), "Unexpected execution keys")
    require(fact[FACT_KEYS].notna().all().all(), "Missing dimension keys")
    require(fact[["actual_spend_cents","impressions","clicks","conversions"]].notna().all().all(),
            "Missing core metric")
    require(fact[["actual_spend_cents", *METRICS]].ge(0).fillna(True).all().all(), "Negative metric")
    require((fact.clicks <= fact.impressions).all() and (fact.conversions <= fact.clicks).all(),
            "Invalid click conversion funnel")
    require(fact.loc[daily.device_type.eq("Connected TV"), ["clicks","conversions"]].eq(0).all().all(),
            "CTV has click-based conversions")
    for child, parent in [("video_views","impressions"), ("video_completions","video_views"),
                          ("measurable_impressions","impressions"), ("viewable_impressions","measurable_impressions"),
                          ("attributed_sessions","clicks"), ("engaged_sessions","attributed_sessions")]:
        require((fact[child] <= fact[parent]).fillna(True).all(), f"Invalid {child}")
    require((fact[["likes","comments","shares"]].sum(axis=1) <= fact.impressions).all(), "Invalid social events")
    for cols, mask in [
        (["video_views","video_completions"], daily.is_video),
        (["likes","comments","shares"], daily.subchannel.isin(["Paid Social","Organic Social"])),
        (["measurable_impressions","viewable_impressions"], daily.channel.eq("Programmatic")),
        (["attributed_sessions","engaged_sessions"], daily.channel.ne("Organic") & daily.device_type.ne("Connected TV"))]:
        require(fact.loc[mask, cols].notna().all().all() and fact.loc[~mask, cols].isna().all().all(),
                f"Invalid applicability: {cols}")
    require((fact.loc[fact.attributed_sessions.notna(), "conversions"] <=
             fact.loc[fact.attributed_sessions.notna(), "attributed_sessions"]).all(), "Invalid attributed conversions")
    totals = fact.actual_spend_cents.groupby(daily.channel).sum()
    require(all(int(totals.get(ch, 0)) == int(envelope[ch])*100 for ch in CHANNELS),
            "Monthly channel spend mismatch")
    for ch in CHANNELS[:3]:
        rows = daily.channel.eq(ch)
        types = config["strategy"]["budget"]
        type_amounts = allocate_integer(int(envelope[ch])*100, [types["evergreen_allocation"],types["seasonal_allocation"]])
        for kind, amount in zip(["Evergreen","Seasonal"], type_amounts):
            mask = rows & daily.campaign_type.eq(kind)
            require(fact.loc[mask,"actual_spend_cents"].sum() == amount, "Campaign type allocation mismatch")
            weights = config["strategy"]["regional_allocation"]
            for region, expected in zip(weights, allocate_integer(int(amount),list(weights.values()))):
                require(fact.loc[mask & daily.region_name.eq(region),"actual_spend_cents"].sum() == expected,
                        "Regional allocation mismatch")


def to_arrow(fact):
    """Store money as exact DECIMAL(18,2), counts as nullable integers."""
    cents = fact.actual_spend_cents.to_numpy()
    spend = pa.array([Decimal(int(c)).scaleb(-2) for c in cents], type=pa.decimal128(18,2))
    table = pa.Table.from_pandas(fact.drop(columns="actual_spend_cents"), preserve_index=False)
    return table.add_column(len(FACT_KEYS), "actual_spend", spend)


def monthly_summary(fact, daily, month):
    totals = fact.groupby(daily.channel)[["actual_spend_cents", *METRICS]].sum(min_count=1)
    totals = totals.reset_index().rename(columns={"index":"channel"})
    totals.insert(0,"month",month)
    totals["rows"] = daily.groupby("channel").size().reindex(totals.channel).to_numpy()
    return totals


def kpi_summary(summary):
    """Calculate weighted ratios; zero denominators and organic costs are NA."""
    sums = summary.groupby("channel")[["actual_spend_cents", *METRICS, "rows"]].sum(min_count=1)
    sums["Spend"] = sums.actual_spend_cents / 100
    def ratio(num, den, multiplier=1):
        return num.div(den.where(den > 0)) * multiplier
    sums["CPM"] = ratio(sums.Spend, sums.impressions, 1000)
    sums["CTR"] = ratio(sums.clicks, sums.impressions, 100)
    sums["CPC"] = ratio(sums.Spend, sums.clicks)
    sums["CVR"] = ratio(sums.conversions, sums.clicks, 100)
    sums["CPA"] = ratio(sums.Spend, sums.conversions)
    sums.loc["Organic", ["CPM","CPC","CPA"]] = pd.NA
    return sums


def verify_file(path, config, expected_rows):
    """Re-read stored Parquet and reconcile all monthly/channel spend totals."""
    year = config["strategy"]["simulation"]["historical_year"]
    channel_map = {1:"Programmatic",2:"Programmatic",3:"Paid Search",4:"Paid Social",5:"Organic",6:"Organic"}
    totals = {}
    rows = 0
    for batch in pq.ParquetFile(path).iter_batches(columns=["date_id","channel_id","actual_spend"]):
        data = batch.to_pandas()
        rows += len(data)
        require(data.date_id.floordiv(10000).eq(year).all(), "Invalid stored year")
        month = data.date_id.floordiv(100).mod(100)
        channel = data.channel_id.map(channel_map)
        for key, value in data.actual_spend.groupby([month,channel]).sum().items():
            totals[key] = totals.get(key, Decimal("0.00")) + value
    require(rows == expected_rows, "Stored row count mismatch")
    for record in config["budget"].to_dict("records"):
        for ch in CHANNELS:
            require(totals.get((record["month"],ch),0) == Decimal(str(record[ch])), "Stored spend mismatch")
    return rows


def run(root=ROOT):
    config, dims, execution, assumptions = load_inputs(root)
    year = config["strategy"]["simulation"]["historical_year"]
    output = Path(root) / "data" / "facts"
    output.mkdir(parents=True, exist_ok=True)
    path = output / f"fact_marketing_executed_{year}.parquet"
    temp = path.with_suffix(".tmp")
    writer = None
    summaries = []
    rows = 0
    try:
        for month in range(1,13):
            fact, daily = simulate_month(month, config, dims, execution, assumptions)
            table = to_arrow(fact)
            if writer is None:
                writer = pq.ParquetWriter(temp, table.schema, compression="zstd")
            writer.write_table(table)
            summaries.append(monthly_summary(fact, daily, month))
            rows += len(fact)
            print(f"{year}-{month:02d}: {len(fact):,} rows, spend USD {fact.actual_spend_cents.sum()/100:,.2f}")
        writer.close()
        writer = None
        verify_file(temp, config, rows)
        temp.replace(path)
    finally:
        if writer is not None:
            writer.close()
        temp.unlink(missing_ok=True)
    summary = pd.concat(summaries, ignore_index=True)
    summary.to_parquet(output / f"historical_summary_{year}.parquet", index=False)
    print(f"Verified {rows:,} rows in {path.name} ({path.stat().st_size / 1024**2:.2f} MiB)")
    return path, summary


if __name__ == "__main__":
    _, summary = run()
    print(kpi_summary(summary)[["Spend","impressions","clicks","conversions","CPM","CTR","CPC","CVR","CPA"]])
