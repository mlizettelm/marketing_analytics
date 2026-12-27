# Business planning grain and campaign evaluation

## Business plan versus technical simulation

The original 2024 daily allocation was more granular than a typical
business plan. Its historical and strategy-based numbers are preserved as
technical inputs for actual generation. The official business plan now has
three separate, reconciled levels:

| File (under data/facts) | Business grain / key | Rows |
| --- | --- | ---: |
| business_plan_corporate_2024.parquet | year | 1 |
| business_plan_channel_2024.parquet | year, month, channel (four groups) | 48 |
| business_plan_campaign_2024.parquet | year, campaign_id (full active interval) | 18 |
| campaign_performance_2024.parquet | year, campaign_id | 18 |

Each of the first three tables contains exact USD budget and additive target
counts, along with applicable denominators for paid-only and social-only
ratios. Together they describe the same annual $184,957,500 plan; they are
alternate views, never additive to one another. Targets are reconciled from
the previously frozen plan, not independently negotiated new objectives,
and no actuals are used to set them. Campaign target measures describe the
complete active period, not daily, source, market or ad-set commitments.

Actuals remain at daily execution grain for operational analysis. Compare
actuals by aggregation to the relevant plan grain (year, month/channel, or
campaign). Don't join a higher-grain plan directly to daily rows and sum
repeated budgets. Filters below the planning grain should not imply a
corresponding target exists. Campaign-period goals are not monthly targets.

## Campaign comparison

Campaign objectives are defined in dim_campaign and dim_objective. Primary
and secondary targets are calculated from aggregate counts and applicable
denominators. Paid ratios exclude organic counts; engagement uses social
impressions. For wholly organic campaigns with cost-based secondary
objectives, the applicable CTR or CVR is used instead. Rates are fractions,
and CPM/CPC/CPA are USD. They are not averages of daily ratios.

For maximize KPIs, achievement = actual / target; for minimize KPIs,
achievement = target / actual. Each achievement is capped at 100% before
applying the approved 70/30 weights. Unavailable ratios yield unavailable
scores, not zeros. A valid actual cost of zero against a positive target
receives full achievement. The final score is green (On Target) at 100%,
amber (At Risk) from 90% to below 100%, and red (Below Target) below 90%.

The existing deterministic execution scenario already contains underperforming
campaigns. Neither the actuals nor the original plan need to be manipulated
after observing results. Campaign evaluation is a diagnostic dataset; the
agreed dashboard traffic lights remain scoped to Channel Performance and
Marketing Insights. Their index is not implemented here.

## Reproducibility

For existing installations, notebook 05 or python -m src.business_planning
uses the preserved fact_marketing_planned_2024.parquet if the newly named
simulation_plan_2024.parquet does not exist. For new installations, notebook
03 creates the technical allocation and the three plan tables; notebook 04
uses the allocation and notebook 05 evaluates actuals. The --plan-only
option can be run before actuals exist. Generated files stay ignored by Git.
