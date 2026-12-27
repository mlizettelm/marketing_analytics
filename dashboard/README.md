# VERTEX Sports Tableau workbook draft

## Generate locally

After notebook 06 has generated the four CSV/Parquet pairs in data/tableau,
run notebook 07 or execute this command from the repository root:

    python -m src.tableau_workbook

The generator writes:

- VERTEX_Sports_Marketing_Analytics.twbx — packaged editable Tableau workbook
  draft with all four CSV sources embedded. Open this file first.
- VERTEX_Sports_Marketing_Analytics.twb — unpackaged XML using the repository's
  relative data/tableau paths, useful for diagnosis or editing.
- workbook_validation.json — structural validation report.

The generated files are intentionally ignored by Git. Re-running the generator
replaces them; save any manually edited Tableau workbook with a different name.

## Open and validate on macOS

Use a recent installation of Tableau Desktop Public Edition or Tableau Desktop.
Open the generated .twbx locally. Do not publish the assessment to Tableau
Public before choosing to share it: published workbooks/data are public.

This workbook is authored programmatically in native Tableau XML, not saved
by a running Tableau Desktop application. The package, calculation references,
worksheet bindings, dashboard coordinates, and navigation target IDs are
validated by Python. The installed Tableau application must still validate
the native XML, calculations, display formatting, and actual UI behavior.
The report therefore sets native_render_verified to false. If Tableau raises
an import or calculation error, retain the exact message/screenshot so the
generator can be corrected; the original datasets are unchanged.

### Regenerate after Desktop error D2E8DA72

The generator fixes the reported XML errors: required source-build metadata,
unsupported Attr derivation, unsupported worksheet/dashboard simple-id elements,
and dashboard child ordering (including device layouts). Navigation window
identifiers are retained. To rebuild from an updated checkout, run from the
repository root with the existing Python environment activated:

    git pull origin main
    python -m src.tableau_workbook

Alternatively, restart the notebook 07 kernel and run all cells. Notebooks
01–06 need not be rerun if their generated data remains present.
The new report field reported_desktop_schema_checks must read "passed".
This covers the reported parser errors only; it is not a full Tableau schema
or native rendering validation.

## Review sequence

1. Open Marketing Insights; set Start Month = 1, End Month = 12. Expected
   Marketing Performance Index = 96.05%, At Risk; Programmatic = 84.19%,
   Below Target; annual actual spend = USD 187,414,116.26 and approved
   budget = USD 184,957,500.00.
2. Navigate to Executive Summary. Confirm eight KPI cards and all three
   independent breakdown tables. Confirm 2024 impressions = 20.647B
   (approximately), CTR = 1.24%, and conversions = 11.42M. Prior values
   must correspond to the equivalent 2023 months.
3. Change the range to months 1–3 and check the strategic score against
   strategy_marketing_period.csv for period 2024-01..03. The period selection
   is shared across views. If Start Month > End Month the filter returns no
   records (choose a valid interval; no partial-day targets).
4. In Executive Summary select Paid Search, then reset Channel to All.
   Try a source, campaign family, region and scoped ad set. These parameters
   are single-selection controls with All as default. Their choices affect
   operational sheets only; strategic plan comparisons stay at full-channel
   scope. Fixed channel detail views ignore the cross-channel Channel parameter.
5. Open each of the other nine dashboard tabs or use sidebar navigation.
   Verify table scroll/fit, record counts, axis labels, tooltips and that
   text/marks are readable at your display size. Rates are fractions formatted
   as percentages; score values should not be summed over periods.
6. Check Paid Ads x Google Analytics uses only eligible synthetic paid web
   sessions (no live GA connection). SEO uses Organic Search only; eCommerce
   remains excluded. The diagnostic worksheet compares complete campaign
   windows; it is not an additional dashboard.
7. Save a separate local edited copy from Tableau once the native checks pass.

The dashboard uses a fixed desktop canvas (1600 x 1050), original VERTEX
styling (deep navy/teal and muted channel colors). The four channel colors
are consistent on cross-channel charts. Strategic status colors are used
only on Marketing Insights and Channel Performance. The Executive Summary
retains the functional arrangement of eight KPIs, an adjustable monthly
trend and separate Channel, Data Source and Campaign Performance tables.

Tableau packaging reference:
https://help.tableau.com/current/pro/desktop/en-us/save_savework_packagedworkbooks.htm

Tableau Public local-workbook and publishing visibility reference:
https://help.tableau.com/current/pro/desktop/en-us/publish_workbooks_tableaupublic.htm
