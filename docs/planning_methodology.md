# Marketing Planning 2024

This release creates the technical simulation allocation using the validated 2023
Executed fact, approved strategy and master data. It never uses simulated
2024 actual results to set targets.

## Budget

Each month/channel budget is the historical spend envelope times 1.05.
The annual result is USD 184,957,500. Exact integer-cent allocation splits
each paid envelope 35/65 by campaign type, then 40/10/30/20 across regions,
then distributes according to eligible campaign, market, execution and daily
weights. As in the previous release, individual campaign weights are
relative priorities rather than independently binding annual shares. Organic
advertising budget is zero. The daily allocation is reproducible; it is an
analytical distribution of the monthly plan, not an observed budget process.

## Global target reconciliation

For each additive base measure, calculate its historical total and multiply
it by the approved global growth factor, rounding half up to an integer.
The global targets are +10% impressions, +12% clicks, +15% conversions,
+12% video views, +18% video completions, and +15% social interactions.

Channel growth rates in channel_growth_targets.csv are relative preferences,
not independent promises. A channel's initial allocation weight is its
historical volume multiplied by one plus its preferred growth. Normalize
these weights to the exact global target using largest remainder; then
distribute each channel target across months according to its historical
seasonality. As a result, achieved planning growth rates can differ from the
provisional channel percentages. Targets for inapplicable channel metrics
remain null. This avoids conflicting global and channel totals.

Map 2023 and 2024 execution slices using campaign family, subchannel, source,
market, Ad Set name, format and device. Stable annual IDs are not assumed.
Within each month/channel allocate targets by comparable historical
execution volumes and 2024 daily pacing weights. All eligible days are
included, including February 29. Apply a bounded integer allocation for
child events, preserving totals while ensuring clicks <= impressions,
conversions <= clicks, video views <= video impressions, completions <=
views and interactions <= eligible impressions. CTV has no direct clicks
or click-attributed conversions. Non-video and non-social targets remain
null when inapplicable. This is a synthetic planning model, not a forecast.

## Outputs

Run notebooks 01 and 02 first, then notebook 03 or python -m src.planning.
Files generated under data/facts (not tracked by Git):

- simulation_plan_2024.parquet: daily technical allocation, date_id + execution_id
  unique, all seven dimension keys, exact decimal budget and six additive
  target counts.
- planned_summary_2024.parquet: monthly/channel aggregate for inspection.
- target_reconciliation_2024.parquet: historical and planned counts for
  comparison before any 2024 actuals exist.

The writer processes one month at a time using Zstandard compression. It
validates every month and re-reads the completed temporary Parquet file to
reconcile stored budget and all six targets before replacing the output.

Derive CTR, CVR, CPM, CPC, CPA and video completion or engagement rates
from summed numerators and denominators. Cost metrics use paid activity
only and are not applicable for Organic. Execution uses this frozen allocation. Official business targets are rolled up
without referencing actuals; see [business planning](business_planning.md).
The legacy filename fact_marketing_planned_2024.parquet is supported for
existing local installations.
