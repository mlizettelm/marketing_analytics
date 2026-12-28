# VERTEX Sports — Assessment handoff

**[Published interactive dashboard](https://public.tableau.com/views/VERTEX_Sports_Marketing_Analytics_dark/MarketingInsights?:embed=y&:showVizHome=n)**

The final dark workbook was published on 28 December 2026. The direct
visualization link was verified in a signed-out browser; the standard
Tableau Public profile view may be too narrow for some numeric cells.
Use the direct link in a wide desktop browser window.

## Business objective

Help a marketing leadership team compare campaign and channel delivery,
efficiency and strategic target attainment for 2024, using 2023 as the
historical reference. VERTEX Sports is fictional and all performance
records are synthetic. The annual approved budget is USD 184,957,500
(+5% versus the estimated 2023 reference). There are 18 campaigns
(6 evergreen, 12 seasonal) across four regions and five product families.

## Approach

- Nine conformed dimensions and a valid execution catalog establish
  consistent channel, source, campaign, region and creative combinations.
- Executed activity is simulated at daily execution grain and stored in
  Parquet. The official plan is defined separately at corporate-year,
  channel-month and campaign-lifetime grain; its allocations are not
  additive across planning levels.
- The monthly Tableau mart supports comparable-period year-over-year
  analysis. Ratios are calculated from summed numerators and denominators,
  not averaged row-level percentages.
- Strategic attainment uses the approved 70/30 primary/secondary KPI
  mix and channel weights of 25% Programmatic, 35% Paid Search, 25% Paid
  Social and 15% Organic. These weights express strategic importance,
  not media spending shares. Organic has no paid media budget.
- Strategic period tables use complete selected months; operational
  filters do not silently change strategic targets.

## Illustrative findings

For the deterministic reference run, with the rounded strategic indicators
confirmed in the published Marketing Insights view:

- Full-year marketing performance index: 96.0% as displayed (At Risk).
- Spend: USD 187.41M versus USD 184.96M planned, approximately 1.33% over.
- Programmatic attainment: 84.2% (Below Target). Delivery was approximately
  85% of the impressions target, while CPM was USD 7.44 against a USD 6.12
  target; spend was approximately 3.3% over the channel budget.
- Paid Search, Paid Social and Organic attained their weighted objectives.
  This does not mean every campaign or every secondary metric performed well.
- Performance Footwear Launch was a weak campaign in the reference run
  (81.73% campaign attainment), illustrating why campaign-level targets
  and delivery diagnostics matter.

Recommended investigation: review Programmatic placements, formats, regions
and campaigns for inefficient delivery before testing a reallocation.
Compare marginal acquisition performance in Paid Search and Paid Social.
These are hypotheses supported by simulated data, not causal findings.

## Scope and limitations

Ten views: Marketing Insights, Executive Summary, Channel Performance,
Channel Segments & Trends, Paid Ads x Google Analytics, Paid Search,
Paid Social, Search Engine Optimization, Organic Social and Programmatic.
The Executive Summary includes separate channel, source and campaign tables.
Traffic-light assessment appears only on the two strategic views.
GA and SEO are simplified analyses from synthetic metrics rather than live
connectors. No eCommerce or customer-level attribution is included.
Historical estimates were approximated from the supplied visual reference;
therefore comparisons illustrate the methodology, not real business results.

## Release acceptance

- [x] Run the automated data and workbook tests.
- [x] Open the full native workbook in Tableau Public without errors
      (confirmed by the project owner).
- [ ] Compare full-year spend, CTR, conversions and attainment values to
      the validation report and strategic CSVs.
- [x] Review filters, navigation, tooltips and ten dashboard views in the
      native application (confirmed by the project owner).
- [x] Review strategic color/status mapping and the full-year strategic
      KPIs in the published direct view; verify navigation to Executive Summary.
- [ ] Independently verify the campaign diagnostic worksheet and all filter
      combinations in the published browser view if required.
- [x] Save and publish; verify the final direct link without login.
- [ ] Grant Improvado reviewers access to the private repository if sharing
      it; alternatively supply a permitted source-code archive.
- [ ] Send the dashboard link and a concise explanation of the approach,
      scope and limitations.

Reproduction instructions: [README](../README.md).
