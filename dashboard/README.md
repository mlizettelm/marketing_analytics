# VERTEX Sports Tableau workbook draft

## Native Tableau Public compatibility gate

The reference workbook saved by Tableau Public 2026.3.3 uses internal
document version 18.1 and feature flags, including SheetIdentifierTracking
and WindowsPersistSimpleIdentifiers. Its data source was a published data
source rather than a local CSV. The previous version-26.3 generated draft
did not open in the installed application despite its XSD validation.

Before regenerating the full draft, run this separate, non-destructive probe:

    python -m src.tableau_compatibility

Open dashboard/VERTEX_Compatibility_01.twbx in Tableau Public. It contains
the original monthly actual CSV and a single worksheet with SUM(Impressions)
by Channel across both years (2023 and 2024). Check the four totals against
the terminal output; report any opening, connection or rendering error.
No reference workbook fingerprints, personal data or remote connections
are copied. The full draft and existing data remain unchanged. Native
rendering and publication of this probe must be confirmed before the
next compatibility stage.

## Stage 2 — native Hyper extract dashboard probe

Tableau Public refused the live-CSV stage 1 workbook (error 3C242D89).
A native VERTEX_Test_Extract.twbx saved from Tableau Public 2026.3.3 with
the monthly CSV contains an enabled Hyper extract and its full 60-field
metadata. Use the native reference saved locally (not a .twb file):

    python -m src.tableau_extract_probe dashboard/VERTEX_Test_Extract.twbx

The reference can be at another path; pass that path instead. Open
dashboard/VERTEX_Compatibility_02_Extract.twbx in Tableau Public. It contains
two programmatically generated worksheets and a single dashboard with
desktop and phone layouts. The native data source metadata and Hyper
database are preserved (the Hyper bytes are identical); the CSV is bundled
for relative-path refresh. The workbook author/machine identity and
repository coordinates are not copied. Inspect impressions and clicks by
channel against the expected Parquet totals printed by the script.
Native opening, metric rendering and actual Hyper contents are not yet
verified by Python. The full ten-dashboard draft remains unchanged.

Do not commit native reference or generated .twbx files. This stage uses
the reference's extract; automatic creation of all four extracts is a
separate next step after a successful native test.

## Stage 3 — Executive Summary

After successful native opening of stage 2, reuse the same verified native
reference extract for the Executive Summary:

    python -m src.tableau_executive_probe dashboard/VERTEX_Test_Extract.twbx

Open dashboard/VERTEX_Compatibility_03_Executive.twbx in Tableau Public.
This compatibility version includes eight KPI cards, a monthly channel
trend, the three separate performance tables, and period/channel/source/
campaign/region/ad set controls. The default period is January–December.
Expected values for 2024: spend $187,414,116.26, CPM $10.53, CTR 1.2405%,
CPC $1.05, video views 2,399,457,813, impressions 20,647,393,236,
conversions 11,420,334, CVR 4.4587%. Compare against the terminal report;
test parameter controls and the 2023 comparisons before adding more views.
The template's Hyper data is copied without changes; the Python checks
do not validate native calculation execution or formatting. Navigation and
phone-specific presentation are deferred until the complete workbook.
Only the Executive Summary is generated in this stage; the earlier
ten-view draft is not overwritten.

Readability revision: large values are shown in millions (M = 1,000,000) or
billions (B = 1,000,000,000), Spend in USD millions, and the four corresponding KPI comparisons in YoY
percentages. CPM/CPC retain dollar differences; CTR/CVR retain percentage
point differences. CTR and CVR use two decimal places. Trend metrics and
impression-table columns are scaled for display, not changed in the
underlying data. Eight cards now span the full canvas width in two rows;
the three tables receive 58% of the lower canvas, with shorter column
captions and fixed-size tiled layout constraints. Review the native
layout again after generation. Compare local terminal exact KPI totals
with the unrounded worksheet values because the native Hyper reference
may have been created from a different local data generation run.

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

Use Tableau Desktop 2026.3 or newer (format 26.3). The target installation is
Tableau Desktop 2026.3.3 for macOS on Apple Silicon.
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

The generator targets Tableau 2026.3 using the official workbook XSD and
the version-based document manifest. It generates required worksheet/dashboard
identifiers, the current manual-sort syntax, and a named Desktop device layout
with the same size and zones as the default canvas. Earlier workbook versions
used a different grammar; they should not be mixed with version 26.3.

To rebuild from an updated checkout, run from the repository root with the
existing Python environment activated:

    git pull origin main
    python -m src.tableau_workbook

Alternatively, restart the notebook 07 kernel and run all cells. Notebooks
01–06 need not be rerun if their generated data remains present.
The report field reported_desktop_schema_checks must read "passed".
This covers targeted regression checks. During development, the generated
packaged TWB was also validated against the official 2026.3.0 XSD, using
local namespace definitions for the two imports without schema locations.
The XSD checks structure rather than native rendering or semantic behavior.

Optional reproducible XSD validation (download the official XSD linked below
to a local path; install lxml only if it is not already installed):

    python -m pip install lxml
    python -m src.validate_tableau_xsd dashboard/VERTEX_Sports_Marketing_Analytics.twbx /path/to/twb_2026.3.0.xsd

Official schema and versioning documentation:
https://github.com/tableau/tableau-document-schemas
https://github.com/tableau/tableau-document-schemas/blob/main/schemas/2026_3/twb_2026.3.0.xsd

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

## Release 08 — Tableau Public

This is the preferred submission workflow. It supersedes the fixed-size
CSV draft and the three compatibility probes. Tableau Public 2026.3.3 on
Apple Silicon saves native reference workbooks with document version 18.1
and requires an extract for every connected source.

### Prepare native sources (one time)

Use the already successfully opened native extract test workbook
(`VERTEX_Test_Extract.twbx`) in Tableau Public. Add the three remaining
text-file data sources using the CSVs in `data/tableau/`. Create a worksheet
with a field from each source and ensure each uses an Extract rather than Live.
Keep the original monthly marketing extract. Save a **new** packaged workbook
as `dashboard/VERTEX_All_Extracts.twbx`. It must contain all four distinct sources:

- `marketing_actual_monthly.csv`
- `strategy_channel_period.csv`
- `strategy_marketing_period.csv`
- `campaign_diagnostics_2024.csv`

Alternatively supply several native TWBX references, each containing a
different subset of sources. The schema must match the CSV/Parquet marts
from the same run of notebook 06. Do not regenerate those marts between
creating the extracts and building the dashboard.

### Generate and review the submission workbook

Run this after notebook 06 (no need to run the older notebook 07):

```bash
python -m src.tableau_public_workbook dashboard/VERTEX_All_Extracts.twbx
```

Or run notebook 08. Multiple inputs can be specified on the command line.
The generator preserves native extract bytes and metadata, checks source
schemas, adds calculations and builds the ten automatic-sized dashboards.
Open `dashboard/VERTEX_Sports_Marketing_Analytics.twbx` in Tableau Public.
The JSON validation report includes expected full-year KPIs, source row
counts and extract hashes. The fields `hyper_rows_verified` and
`native_render_verified` remain false until independently checked;
Python's structural validation cannot certify Tableau rendering or extract
freshness.

The dashboard is designed for laptop/desktop viewing. Check each view,
navigation button, filter, strategic score, and compact-unit label.
Do not publish the compatibility test workbook or the initial CSV draft.
Save the final workbook in Tableau before publishing. Use a private
browser window to check the shared Tableau Public link without logging in.
Only publish if the assessment instructions permit public disclosure.
The project uses synthetic data rather than real customer records.

### Sparse numeric fields inferred as text

Tableau Public may infer sparse social metrics (likes, comments, shares,
interactions, paid social interactions, and paid social spend cents) as text
when it imports CSV. The native workbook generator preserves the physical
text fields as nominal dimensions, creates numeric FLOAT conversions, and
routes the KPI formulas through those measures. Null values are preserved.
This avoids treating text fields as quantitative measures without altering
the original extracts. Rebuild the workbook with the same reference package
after updating the code; no data regeneration is needed.

## Release 09 — Dark theme (independent variant)

Run notebook 09 or use the same native reference package:

```bash
python -m src.tableau_public_workbook dashboard/VERTEX_All_Extracts.twbx --theme dark
```

Output: `dashboard/VERTEX_Sports_Marketing_Analytics_dark.twbx`.
The light workbook and its validation report are not overwritten. The dark
variant has its own validation report, `workbook_validation_dark.json`.

The desktop layout uses a navy sidebar at 18% of the normalized canvas
(180 logical pixels; intended for desktop widths of at least 900 pixels).
The full view names remain in workbook tabs. Dark navy panels, light text,
compact table headers, wider breakdown tables and impressions in billions
improve legibility. Strategic status colors use explicit green, amber,
red and gray mappings; cross-channel charts use a separate categorical
palette. Legends are native Tableau color legends bound to the actual
encoded field, not manually painted swatches. Native color rendering,
responsive layout, and control contrast still require an in-app review.
All four native extracts, KPI definitions and business rules are retained.

### Release 09.1 — Dark theme refinement

The dark theme reserves explicit pixel heights for KPI cards, filter rows
and short tables to avoid clipped labels in automatic desktop layouts.
Operational detail views position short breakdown tables above the monthly
trend and alongside the campaign chart. The traffic-light mapping is green
for On Target, yellow for At Risk, red for Below Target and gray for Not
Available. It is explicitly set at both datasource and worksheet level;
categorical channel colors remain separate from strategic status colors.
Filter and legend panels use the same dark surface as worksheet cards.
Review the native dropdown interiors and actual rendered mark colors in
Tableau Public, since the desktop client may override control styling.

### Release 09.2 — Tableau 2026.3 compatibility correction

Removed the unsupported `font-color` format attribute (retaining the
accepted `color` attribute), and moved native datasource column-instance
definitions ahead of extract and layout elements as required by Tableau's
workbook schema. Regression checks cover both reported load errors.

### Release 09.3 — Final visual review candidate

The strategic charts have flexible vertical space, with a reserved detail
table at the bottom. The Executive Summary allocates extra height to the
four-channel table. Strategic measure captions use aggregate display
calculations (the same MIN aggregation as before), and dropdown value text
is darkened for contrast against the native gray control. These are display
changes only; the Hyper extracts and official objectives are unchanged.

Before publication:

1. Open the dark workbook in Tableau Public and review the ten views.
2. Navigate using the sidebar, and verify month, region, campaign, source and
   Ad Set selection on applicable dashboards. Reset all selections afterward.
3. Compare the full-year and January–March strategic figures against
   `data/tableau/strategy_marketing_period.parquet` and
   `data/tableau/strategy_channel_period.parquet`.
4. Confirm red/yellow/green status semantics, readable filters and no clipped
   KPI values. Save the validated workbook in Tableau.
5. Publish synthetic data only if the assessment allows public sharing.
   Check the public link in a signed-out browser and reset default parameters.
