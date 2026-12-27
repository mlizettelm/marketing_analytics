# Master data and strategy specification

## Scope and grain

The constellation contains daily Executed facts (2023–2024) and three
business-grain planning tables for 2024: annual corporate, monthly channel,
and campaign lifetime. Each executed row represents a day and valid execution
slice (channel/subchannel, source, campaign, ad set, market, format and device).
The execution catalog fixes seven dimension keys and an active date interval;
(date_id, execution_id) is unique. A separate daily technical allocation is
retained for simulation only. Aggregate actuals to the business plan grain
before comparison; never repeat a monthly or campaign target on daily rows.
See [business planning](business_planning.md).

| Dimension | Grain | Primary key |
|---|---|---|
| dim_date | Calendar day (731 days) | date_id |
| dim_channel | Subchannel (6, grouped into 4 channels) | channel_id |
| dim_data_source | Reporting source (12) | source_id |
| dim_region | Country / market (12, grouped into 4 regions) | region_id |
| dim_ad_format | Creative format (10) | format_id |
| dim_device | Device type (5) | device_id |
| dim_objective | Campaign objective type (7) | objective_id |
| dim_campaign | Commercial campaign per year (36) | campaign_id |
| dim_ad_set | Campaign/source/market-specific targeting group | ad_set_id |

Campaigns use stable family_id values across years for YoY comparisons.
Ad set 0 is the not-applicable member for organic traffic. Other ad sets
are scoped by campaign, source, market and audience; no creative-level
measurement is implied. The source catalog does not force a one-to-one channel
mapping: the execution rules define eligible source/subchannel combinations.
Google Analytics sessions are complementary attributed measures within the
future execution fact, not an additional source of duplicated impressions.

## Approved targets and assumptions

- 18 campaigns per year: six evergreen, twelve seasonal.
- Paid advertising budget: 35% evergreen / 65% seasonal as annual allocation
  targets. Organic advertising spend is zero (operating cost excluded).
- Region mix: North America 40%, Latin America 10%, EMEA 30%, APAC 20%.
- Strategic weights: Programmatic 25%, Paid Search 35%, Paid Social 25%,
  Organic 15%; independent of paid budget.
- Global growth targets: impressions 10%, clicks 12%, conversions 15%, video
  views 12%, video completions 18%, social interactions 15%.
- Channel growth percentages and CPM/CTR/CVR ranges are proposed simulation
  inputs, not real industry benchmarks. Reconcile channel targets against
  historical metric volumes before freezing the global plan.
- Campaign budget weights are initial relative priorities, not independent
  hard annual constraints. Monthly channel envelopes have precedence.

## Budget reconciliation

| Channel | Estimated 2023 spend | 2024 planned |
|---|---:|---:|
| Programmatic | 85,300,000 | 89,565,000 |
| Paid Search | 57,300,000 | 60,165,000 |
| Paid Social | 33,550,000 | 35,227,500 |
| Organic | 0 | 0 |
| Total | 176,150,000 | 184,957,500 |

Each monthly/channel reference cell is multiplied by 1.05 using decimal
arithmetic. The reference shares sum to 100% and split 35/65. Validation
checks that each paid month/channel has at least one active campaign of each
type. A feasible allocation approach is to split each monthly/channel envelope
by campaign type and region, then distribute within each group among eligible
campaigns proportional to their relative weights, among eligible markets,
and among valid execution slices using allocation_weight. All campaigns
cover all four regions. Use largest-remainder cent allocation in the planning
release so rounding preserves every envelope. The first release checks
feasibility and the reference totals, not the final distributed plan.

## Execution rule decisions

Evergreen campaigns operate in all twelve markets; seasonal campaigns use six
markets across all four regions. Market selections rotate by campaign family
and are held constant across years for comparability; regional season dates
are shared initially. LinkedIn is limited to three relevant campaigns. Sources
represent mutually exclusive simulated delivery partitions: Meta placements
and ad-server/DSP reporting never double count the same activity. Search Ads
360 and Amazon Ad Server names are retained from the assessment reference.

The original channel matrix is preserved (12 Programmatic, 12 Paid Search,
15 Paid Social, 14 Organic campaign families). The business objective lives in
dim_campaign; the execution catalog carries applicable KPI names and directions.
A Programmatic execution of a social engagement campaign uses awareness
(Impressions/CPM) because it cannot measure social likes/comments/shares.
Organic cost-based secondary KPIs are replaced by CTR or CVR. Video engagement
uses video only. Connected TV is limited to eligible video objectives without
a direct click path; future click-dependent results on CTV must be zero or
not applicable, as defined in the fact-generation rules.

allocation_weight sums to one within (campaign_id, channel, region_id);
it is a relative device-weighted allocation across compatible placements,
formats and targeting groups, not the regional or strategic allocation.
No actual budgets or performance metrics are stored in the execution catalog.

## Evaluation (future facts)

Use sums of applicable numerator and denominator measures, not arithmetic
means of row-level ratios. For paid cost ratios, exclude organic activity
from the denominator; explicitly label cross-channel paid cost KPIs.
CTR and CVR may cover all comparable channels. Use absolute YoY differences
for KPI cards, percentage-point differences for rate cards, relative YoY
changes for comparison tables. Compare recurring campaigns by family; document
the leap-day policy when implementing date comparisons.

Primary and secondary KPI achievement weights are 70/30. For MAX metrics
score actual/target; for MIN metrics score target/actual; cap scores at 1
before aggregation. Missing/nonapplicable targets are not zero scores.
A channel score now uses the approved channel-level objective pair and
monthly business-plan totals rather than fabricated campaign/segment targets.
The global index uses the approved channel weights and reports coverage if
any channel score is unavailable. See [analytical layer](analytical_layer.md). Green >= 100%,
amber >= 90% and below 100%, red below 90%. Budget utilization is a separate
measure, not a generic higher-is-better metric. A critical channel alert
should remain visible even if the weighted global score is healthy.

## Future metrics

Executed base metrics: actual_spend, impressions, clicks, conversions,
video_views, video_completions, likes, comments, shares, measurable_impressions,
viewable_impressions, attributed_sessions, engaged_sessions.
Planned: planned_budget, target_impressions, target_clicks, target_conversions,
target_video_views, target_video_completions, target_interactions.
Derived rates and costs are calculated after aggregation (with zero/null
handling). No user-level deduplication, keyword or URL data, or transaction
facts are included in this scope. Conversion counts assume a common
deduplicated click-attributed definition. NULL denotes unavailable/not
applicable, distinct from a measured zero.

## Scale

The execution catalog is intentionally independent of daily facts. For later
releases, use vectorized generation/chunks and Parquet; prepare reduced
Tableau views or extracts instead of loading every possible row into a single
workbook without testing its performance.
