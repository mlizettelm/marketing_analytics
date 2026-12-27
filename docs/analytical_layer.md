# Analytical data layer and Tableau contract

## Design decisions

The ten agreed views share one reusable operational mart and small strategic
datasets. Executive Summary retains the eight reference KPIs, monthly trend,
and **three simultaneous breakdown tables** (Channel, Data Source, Campaign).
The dashboard will have its own VERTEX Sports visual identity. No workbook
or finished dashboard is included in this release.

Operational facts remain daily in data/facts. The Tableau mart is monthly
execution-grain to reduce the import from 4,221,780 daily rows to 138,684
monthly rows while retaining all seven execution dimension keys. It supports
full calendar-month ranges, not arbitrary partial days. The original facts
can support a future daily extension if needed. No objectives are inferred
at source, country, device, format or ad-set level.

## Data sources

Each table is written in both Zstandard Parquet (typed canonical output)
and CSV (Tableau text-file import) under data/tableau. Use the CSV exports
to build separate Tableau data sources; never join a period or campaign
plan onto the lower-grain operational mart.

| Table | Grain / unique key | Rows | Use |
| --- | --- | ---: | --- |
| marketing_actual_monthly | year, month, execution_id | 138,684 | All operational views and historical comparisons |
| strategy_channel_period | period_id, channel | 312 | Channel Performance and Insights |
| strategy_marketing_period | period_id | 78 | Marketing Insights |
| campaign_diagnostics_2024 | campaign_id (full campaign period) | 18 | Optional full-campaign diagnostic |

The two period tables represent every contiguous interval of full calendar
months in 2024 (12 single months, 11 two-month periods, etc., 78 total).
Rows across intervals overlap; **select exactly one period** before reading
any strategic measures, including budget. A 2024-01..12 selection represents
the entire year. A period's budget is the sum of its approved monthly-channel
envelopes. The annual global targets reconcile to the corporate plan;
shorter periods are channel-plan rollups, not independently approved
corporate targets. Never sum periods, average scores, or sum overlapping
campaign/channel/corporate plan levels.

All count measures are nullable integers; blank CSV cells mean unavailable,
not zero. Money in the operational and period marts is integer USD cents
(use SUM(actual_spend_cents)/100 or SUM(planned_budget_cents)/100 for display).
Campaign diagnostics preserve the original USD decimals. Rates and scores
are fractions (format as percentages). Daily source row counts reconcile
to both existing executed partitions. All original additive totals are
reconciled to the verified monthly/channel summaries and stored exports
re-read. Generated outputs are ignored by Git.

## Operational dimensions and date controls

Use year-neutral filters for comparable periods: channel, subchannel,
source_name, campaign_family, region_name, country_name, device_type,
format_name, campaign_type, product_category, and ad_set_filter.
The latter is scoped by campaign family, source, country and group name
and does not change between years. Organic has the Not Applicable member.
The year-specific IDs and names are retained for auditing, not as default
YoY filters. For campaigns, display campaign_family and label the numeric
columns by year (2024/2023). Filtering a year-specific campaign_id or
ad_set_id would exclude its historical counterpart.

Set integer parameters Start Month and End Month (1..12, start <= end).
Use a Boolean month-range filter on operational sheets:
`[month] >= [Start Month] AND [month] <= [End Month]`.
Do not filter the operational data source to 2024 on YoY sheets: both years
must remain in scope. Select 2024 through conditional measures and keep 2023
as the comparison. Month is an integer month of year; month_start is a
true date field. Use month for aligned YoY trends, month_start for chronological
two-year series. February includes Feb 29 in 2024; compare complete calendar
months without normalizing by day count, and disclose the leap day.
This release intentionally uses monthly period selection instead of
arbitrary exact-date filters.

On strategy sheets use the same parameters with
`[start_month] = [Start Month] AND [end_month] = [End Month]`.
Do not apply operational dimension filters to fixed-grain plan comparisons.
Only channel is a valid additional filter for the channel period table;
the global MPI always covers all four channels. Global and channel sheets
remain separate sources. On campaign diagnostics, display the full active
window explicitly and only use when the selected range covers that whole
window (or in a dedicated lifetime diagnostic); do not compare a filtered
partial campaign against the lifetime target.

## KPI contract

Compute ratios from summed components, never average precomputed row rates.
Use `IF SUM([denominator]) > 0 THEN ... END` for Tableau calculated fields.
For numeric measures use SUM; for rate display format the result as %. The
following definitions match src/analytical_layer.py.

| KPI | Formula on aggregated columns | Scope / unit |
| --- | --- | --- |
| Spend | SUM(actual_spend_cents)/100 | USD, paid only (zero organic ad spend) |
| Impressions | SUM(impressions) | Count |
| Clicks | SUM(clicks) | Count (CTV has measured synthetic zero click-path events) |
| Conversions | SUM(conversions) | Simplified click-attributed actions |
| CTR | SUM(clicks)/SUM(impressions) | Fraction; all applicable delivery including CTV zero clicks |
| CPM | 10*SUM(actual_spend_cents)/SUM(paid_impressions) | USD per 1,000 paid impressions |
| CPC | SUM(actual_spend_cents)/100/SUM(paid_clicks) | USD per paid click |
| CPA | SUM(actual_spend_cents)/100/SUM(paid_conversions) | USD per paid conversion |
| CVR | SUM(conversions)/SUM(clicks) | Fraction |
| Video Views | SUM(video_views) | Video only |
| Video Completion Rate | SUM(video_completions)/SUM(video_views) | Video fraction |
| Interactions | SUM(interactions) | Likes + comments + shares; social only |
| Social Engagement Rate | SUM(interactions)/SUM(social_impressions) | Social fraction |
| CPE | SUM(paid_social_spend_cents)/100/SUM(paid_social_interactions) | USD per paid social interaction |
| Viewability Rate | SUM(viewable_impressions)/SUM(measurable_impressions) | Programmatic fraction |
| Attributed Sessions | SUM(attributed_sessions) | Simulated paid eligible web sessions |
| Engaged Sessions | SUM(engaged_sessions) | Simulated paid engaged sessions |
| Session Engagement Rate | SUM(engaged_sessions)/SUM(attributed_sessions) | Fraction |
| Cost per Session | SUM(session_eligible_spend_cents)/100/SUM(attributed_sessions) | USD; excludes organic and CTV |
| Click to Session Rate | SUM(attributed_sessions)/SUM(session_eligible_clicks) | Fraction; same eligibility |
| Likes, Comments, Shares | SUM(respective metric) | Social counts |

Do not use ROAS, revenue, profit, unique reach, SEO position or keyword-level
metrics: the dataset has no such measured inputs. Paid Ads x Google Analytics
is a simplified simulation of attributed sessions, not an independent live
Google Analytics connector. It has no event-level deduplication, GA users,
revenue, attribution windows or bounce rate. SEO is limited to organic search
impressions, clicks and CTR; do not imply traffic acquisition from GA for it.

### Example Tableau calculations (Executive Summary)

```
Impressions 2024 = SUM(IF [year] = 2024 THEN [impressions] END)
Impressions 2023 = SUM(IF [year] = 2023 THEN [impressions] END)
Impressions YoY % =
IF [Impressions 2023] > 0 THEN
    [Impressions 2024] / [Impressions 2023] - 1
END

CTR 2024 =
IF [Impressions 2024] > 0 THEN
    SUM(IF [year] = 2024 THEN [clicks] END) / [Impressions 2024]
END
CTR 2023 =
IF [Impressions 2023] > 0 THEN
    SUM(IF [year] = 2023 THEN [clicks] END) / [Impressions 2023]
END
CTR YoY % = IF [CTR 2023] > 0 THEN [CTR 2024]/[CTR 2023]-1 END
CTR Change (pp) = 100 * ([CTR 2024]-[CTR 2023])

Spend 2024 = SUM(IF [year] = 2024 THEN [actual_spend_cents] END) / 100
CPM 2024 =
IF SUM(IF [year] = 2024 THEN [paid_impressions] END)>0 THEN
    1000*[Spend 2024]/SUM(IF [year] = 2024 THEN [paid_impressions] END)
END
```

Use analogous year-conditional sums for every KPI. On cards show absolute
YoY difference in USD/counts and percentage-point difference for rates;
tables show relative YoY changes for impressions and CTR. Prior zero or
unavailable -> relative change unavailable, not 0%. Do not label increased
spend automatically good/bad. Direction of YoY is descriptive, not an
objective status. On channel tables use MIN or ATTR for precomputed score
after selecting one period and grouping by channel (never sum scores).

## Strategic evaluation

The channel-specific objective pairs are configured in
config/channel_objectives_2024.csv, reflecting the approved analytical
proposal rather than inventing new budget or volume targets. Derive CPM,
CPA, CVR and social engagement targets from the existing official monthly
plan's summed measures and applicable denominators.

| Channel | Primary (70%, MAX) | Secondary (30%) | Strategic weight |
| --- | --- | --- | ---: |
| Programmatic | Impressions | CPM (MIN) | 25% |
| Paid Search | Conversions | CPA (MIN) | 35% |
| Paid Social | Interactions | Social Engagement Rate (MAX) | 25% |
| Organic | Clicks | CVR (MAX) | 15% |

For each KPI use actual/target (MAX) or target/actual (MIN), capped at 1
before weighting 70/30. Valid zero actual cost against a positive target
scores 1; zero/undefined denominators are unavailable. The score must have
both KPI values. MPI is the sum of channel scores times fixed strategic
weights, unavailable if any channel cannot be scored. Report weight coverage
and critical channels. Green at 100%, amber 90% to <100%, red below 90%.
The channel status and MPI are not equivalent to budget performance.
Budget variance is actual minus plan; utilization actual/plan; Organic
utilization is unavailable. Show a critical-channel alert even if global
MPI is amber or green. Do not use traffic-light colors on other views.

## View-by-view consumption contract

| View | Data source and recommended visuals |
| --- | --- |
| Marketing Insights | strategy_marketing_period (MPI, utilization, critical alert), strategy_channel_period (four channel bars), campaign diagnostics only for full lifetimes |
| Executive Summary | marketing_actual_monthly; 8 KPI cards (Spend, CPM, CTR, CPC, Video Views, Impressions, Conversions, CVR); monthly channel lines with selectable KPI; three simultaneous tables with Impressions, Impressions YoY %, CTR, CTR YoY % by channel, source_name, campaign_family |
| Channel Performance | strategy_channel_period; four channels with primary and secondary actual/target, score/status, budget variance/utilization |
| Channel Segments & Trends | marketing_actual_monthly; monthly/quarterly trends, region/device/format and campaign type with metric and dimension selectors |
| Paid Ads x Google Analytics | marketing_actual_monthly; media_type Paid, sessions eligible; attributed & engaged sessions, eligible clicks, engagement, cost/session; clicks-to-sessions-to-conversions progression is simulated, not independent attribution |
| Paid Search | marketing_actual_monthly; channel Paid Search; spend, impressions, clicks, CTR, CPC, conversions, CVR, CPA; source and campaign drilldown |
| Paid Social | marketing_actual_monthly; channel Paid Social; spend, interactions, engagement, completion rate, CPE, CPA; source/campaign/format |
| Search Engine Optimization | marketing_actual_monthly; subchannel Organic Search; impressions, clicks, CTR, YoY, source/region |
| Organic Social | marketing_actual_monthly; subchannel Organic Social; impressions, likes, comments, shares, engagement, video views; source/campaign |
| Programmatic | marketing_actual_monthly; channel Programmatic; spend, impressions, CPM, viewability and video completion; source/format/device |

Use a consistent four-channel palette, not objective-status colors on charts.
Spend and reach are not interchangeable when comparing organic and paid.
Executive Summary retains all three breakdowns instead of a toggle.
