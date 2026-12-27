# Marketing Execution 2024

This release simulates daily actual delivery using the frozen technical simulation allocation,
without altering its budget or targets. Its output has exactly the same
grain and metric schema as the historical Executed 2023 partition.

## Scenario assumptions

Factors are synthetic business hypotheses, not observed platform statistics.
They are declared in config/execution_scenarios_2024.json before generating
any results. Programmatic is deliberately exposed to higher costs and lower
efficiency; Paid Search has improved acquisition efficiency; Paid Social
has higher engagement but weaker conversion rates; Organic has better
volume and engagement without direct advertising cost. Regional, campaign
and month-specific factors create variation (e.g., seasonal conversions and
launch costs). The random seed adds stable execution-level heterogeneity
and independent daily fluctuations.

Actual spend is a rounded integer-cent variation of daily planned spend.
Unlike the historical baseline or plan, actual spend is deliberately not
forced to reconcile to budget. The plan's monthly execution-level implied
CPM anchors paid delivery; actual spend and simulated CPM determine
impressions. Organic delivery is independent of spend, anchored to planned
organic impressions and a separate volume multiplier. Clicks, conversions,
video, interactions, viewability and web sessions are drawn conditionally
from valid parent counts. The implied plan rates are calculated from summed
monthly execution targets to avoid unstable denominators on tiny daily
rows. Probabilities are bounded between zero and one. These are simulation
inputs, not a prediction of real ads performance.

All conversion counts remain simplified, deduplicated click-attributed
actions; CTV has zero click-path conversions. Organic cost KPIs are not
applicable, and inapplicable measures remain null. Web sessions model
complementary paid attribution rather than a separate duplicated source.

## Validation and outputs

After notebook 03, run notebook 04 or python -m src.execution. The generator
checks that the plan has exactly the expected active-date grain, valid
dimensions and approved monthly channel envelopes. It validates the actual
funnel, applicability, nonnegative counts and exact row alignment with the
plan, then re-reads the output month by month to check exact money and all
metric aggregates against the in-memory comparison. It checks schema
compatibility with the historical fact before replacing the file.

Generated files under data/facts (ignored by Git):

- fact_marketing_executed_2024.parquet — Zstandard-compressed, exact decimal
  actual_spend and the same nullable metric schema as Executed 2023.
- executed_summary_2024.parquet — derived monthly/channel comparison of
  Planned vs Executed, including integer-cent budget/spend and additive
  base measures. It is not a separate fact process.

The historical fact and technical allocation remain separate and unchanged.
Campaign objective scores are derived in [business planning](business_planning.md).
The strategic channel index and final Tableau model remain downstream work. These are calculated downstream from filtered comparable
aggregates, not randomly generated outcomes. In particular conversion
achievement is not a channel score when campaign objectives differ.
