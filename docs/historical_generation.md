# Historical Performance 2023

This release generates a synthetic historical Executed partition. The
historical spend envelopes are estimates from the assessment screenshot;
no original ad delivery data is available. All other metrics are simulated.

## Allocation

For each month and paid channel, split the approved historical spend envelope
35/65 between evergreen and seasonal campaigns, then 40/10/30/20 across
North America, Latin America, EMEA and APAC. Using these 2024-approved shares
for the 2023 baseline is an explicit simplifying assumption, not a historical
observation. Within each group, use campaign weights as relative priorities,
equal shares across eligible countries within a region, the normalized
execution weights, and day-of-week and lognormal daily pacing variation.
Integer largest-remainder allocation preserves cents at every budget split.
Campaign annual weights are not independently enforced as hard constraints.

## Synthetic delivery model

The source/subchannel profiles define CPM, CTR and CVR ranges. Geographic
cost rank, source rank, campaign objective, retargeting and bounded random
daily variation produce distinct simulated rates. Paid impressions derive
from spend and CPM, clicks are binomial draws conditional on impressions,
and conversions are binomial draws conditional on clicks. Connected TV has
zero direct clicks and conversions. All conversions are assumed to be
deduplicated click-attributed actions under a shared synthetic definition.

Organic advertising spend is zero. Its monthly impressions are generated
independently of spend using a volume scenario of 10% to 14% of paid
impressions from January to December, then distributed among eligible
regions, campaigns and dates. This is a synthetic baseline, not an estimate
of organic performance in the provided screenshot. The organic conversion
funnel uses organic channel profiles.

Video views are conditional on video impressions; completions are conditional
on views. Social interactions are conditional on eligible impressions and
partitioned into likes, comments and shares. Programmatic viewable impressions
are a subset of measurable impressions. Paid web sessions are a simplified
click-attributed subset of clicks, and engaged sessions are a subset of
sessions. This is not a real Google Analytics integration. Metrics that
do not apply are null, not zero.

## Storage and reproducibility

Run notebook 01 first. Notebook 02 (or `python -m src.historical`) reads
validated Parquet master catalogs and generates months independently using
NumPy SeedSequence with the approved seed, year and month. Determinism is
expected using the same dependency versions and configuration. Output is
`data/facts/fact_marketing_executed_2023.parquet` with Zstandard compression,
monthly writes, and exact DECIMAL(18,2) actual_spend. The additional
`historical_summary_2023.parquet` is a derived monthly/channel aggregate,
not a new fact process. Its monetary field is integer cents. Temporary
output is validated, including a re-read and exact spend reconciliation,
before replacement. All generated data stays local and ignored by Git.

The daily grain is date_id + execution_id; the seven foreign keys retain
direct compatibility with the conformed dimensions. No independent rate
fields are persisted. Aggregate KPIs from sums; use paid-only denominators
for paid cost KPIs and N/A for organic cost metrics.

## Next release

The 2023 baseline supplies additive comparable historical measures. The
2024 planning process must reconcile channel-specific growth preferences
against approved global targets before allocating daily targets. It does
not yet exist in this release; no executed 2024 rows are generated here.
