"""Exact integer allocation and daily execution expansion."""
import numpy as np
import pandas as pd


def allocate_integer(total: int, weights) -> np.ndarray:
    """Largest remainder allocation; stable ties; preserves the integer total."""
    w = np.asarray(weights, dtype=np.float64)
    if total < 0 or w.ndim != 1 or not len(w) or not np.isfinite(w).all() or (w < 0).any() or w.sum() <= 0:
        raise ValueError("Invalid allocation total or weights")
    exact = total * (w / w.sum())
    result = np.floor(exact).astype(np.int64)
    remaining = int(total - result.sum())
    if not 0 <= remaining <= len(w):
        raise ValueError("Allocation rounding error")
    if remaining:
        result[np.argsort(-(exact - result), kind="stable")[:remaining]] += 1
    if result.sum() != total:
        raise ValueError("Allocation did not reconcile")
    return result


def daily_slices(execution, month_dates, dims, config, assumptions, rng):
    """Expand only active executions; attach allocation weights, not facts."""
    start, end = month_dates.full_date.min(), month_dates.full_date.max()
    active = execution.loc[(execution.execution_start_date <= end) &
                           (execution.execution_end_date >= start)].copy()
    active = active.merge(dims["dim_campaign"][["campaign_id", "family_id", "campaign_type"]],
                          on="campaign_id", validate="many_to_one")
    active = active.merge(dims["dim_region"][["region_id", "region_name"]],
                          on="region_id", validate="many_to_one")
    active = active.merge(dims["dim_ad_set"][["ad_set_id", "targeting_type"]],
                          on="ad_set_id", validate="many_to_one")
    active = active.merge(dims["dim_ad_format"][["format_id", "is_video"]],
                          on="format_id", validate="many_to_one")
    active = active.merge(dims["dim_device"][["device_id", "device_type"]],
                          on="device_id", validate="many_to_one")
    active = active.merge(config["profiles"], on="subchannel", validate="many_to_one")
    active = active.merge(config["campaigns"][["family_id", "budget_weight"]],
                          on="family_id", validate="many_to_one")
    groups = ["campaign_id", "channel", "region_name"]
    market_counts = active.groupby(groups).region_id.transform("nunique")
    # Sum to the campaign weight independent of the number of countries or placements.
    active["base_weight"] = active.allocation_weight / market_counts
    active["base_weight"] *= np.where(active.channel.eq("Organic"),
                                      np.where(active.budget_weight > 0, active.budget_weight, 0.10),
                                      active.budget_weight)
    daily = active.merge(month_dates[["date_id","full_date","is_weekend"]], how="cross")
    daily = daily.loc[daily.full_date.between(daily.execution_start_date, daily.execution_end_date)].copy()
    daily = daily.sort_values(["date_id", "execution_id"]).reset_index(drop=True)
    # Distribute each execution's monthly weight across its active dates.
    daily["weight"] = np.where(daily.is_weekend,
                               daily.channel.map(assumptions["weekend_spend_factor"]), 1.)
    daily["weight"] *= rng.lognormal(0, assumptions["daily_allocation_noise"], len(daily))
    daily["weight"] = daily.base_weight * daily.weight / daily.groupby("execution_id").weight.transform("sum")
    return daily


def allocate_paid(daily, envelope, strategy):
    """Split envelopes by type and region, then relative campaign/execution weights."""
    cents = np.zeros(len(daily), dtype=np.int64)
    regions = strategy["regional_allocation"]
    types = {"Evergreen": strategy["budget"]["evergreen_allocation"],
             "Seasonal": strategy["budget"]["seasonal_allocation"]}
    for channel in ("Programmatic", "Paid Search", "Paid Social"):
        type_totals = allocate_integer(int(envelope[channel]) * 100, list(types.values()))
        for kind, type_total in zip(types, type_totals):
            region_totals = allocate_integer(int(type_total), list(regions.values()))
            for region, total in zip(regions, region_totals):
                mask = daily.channel.eq(channel) & daily.campaign_type.eq(kind) & daily.region_name.eq(region)
                index = np.flatnonzero(mask.to_numpy())
                cents[index] = allocate_integer(int(total), daily.weight.iloc[index])
    return cents
