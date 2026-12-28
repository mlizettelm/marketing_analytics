# VERTEX Sports — Marketing Analytics

Synthetic cross-channel marketing analytics for a fictional sporting-goods company.
The project is a technical assessment prototype; none of the generated records
represent Nike, Improvado customers, or actual advertising performance.

## Final delivery — published interactive dashboard

**[Open the VERTEX Sports Marketing Analytics dashboard](https://public.tableau.com/views/VERTEX_Sports_Marketing_Analytics_dark/MarketingInsights?:embed=y&:showVizHome=n)**

Published on Tableau Public on 28 December 2026. The direct visualization
link opens without a Tableau account and uses the available browser width.
Use a desktop/laptop window; the standard Tableau Public profile page can
constrain the embedded view and display truncated labels or `#####` values.
The final dark workbook includes ten navigable dashboards and four native
Hyper extracts, with 2024 actuals, matching 2023 periods and official
strategic objectives.

The simulated full-year result is a 96.0% Marketing Performance Index
(At Risk), USD 187.41M spend against USD 184.96M planned, and Programmatic
as the only below-target channel (84.2% attainment). Paid Search, Paid
Social and Organic meet their weighted strategic objectives.

See the [assessment handoff](docs/assessment_handoff.md) for the business
interpretation, methodology, limitations and verification status, and the
[dashboard instructions](dashboard/README.md) for reproduction. Releases
01–09 below document the implementation history; the published deliverable
is the final dark variant (09.3).

## Release 01 — Master Data & Strategy Configuration

The approved strategy covers 2023 historical estimates and 2024 planning and
execution. The 2024 advertising budget is USD 184,957,500 (+5% versus the
estimated 2023 spend of USD 176,150,000). The historical monthly figures were
visually estimated from the assessment reference; the first-quarter estimates
do not exactly match its KPI card. They are not extracted transaction data.

The intended deliverables are ten distinct dashboard views: Marketing Insights,
Executive Summary, Channel Performance, Channel Segments & Trends, Paid Ads x
Google Analytics (simplified), Paid Search, Paid Social, Search Engine
Optimization (simplified), Organic Social, and Programmatic. eCommerce is
outside the current scope. Dashboard development remains a subsequent release.

### Quick start (macOS / Python 3.12)

From the repository root:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m src.master_data
```

Alternatively open `notebooks/01_master_data.ipynb` in VS Code, select the
project's virtual environment as its kernel, and run all cells. The notebook
calls the same functions as the CLI, so either entry point is sufficient.

Both produce nine dimensions and a valid execution catalog in
`data/dimensions/` as CSV and Parquet. Generated outputs are intentionally
ignored by Git, as are virtual environments. No credentials are needed.

### Repository structure

- `config/`: approved strategy, 2023 reference budget, campaign matrix,
  provisional performance and growth profiles, execution compatibility rules.
- `src/`: master data generation and validation.
- `notebooks/`: reproducible guided analysis.
- `tests/`: positive and negative checks.
- `docs/`: data model, budget and evaluation decisions.
- `data/dimensions/`: reproducible generated catalogs (not committed).
- `data/facts/`, `data/tableau/`, `dashboard/`: later releases.

See [the model and methodology](docs/master_data.md) for the grain, business
rules, known limitations and reconciliation strategy.

## Release 02 — Historical Performance 2023

After generating the master catalogs, open
`notebooks/02_historical_performance.ipynb` and run the cells sequentially,
or execute:

```bash
python -m src.historical
python -m unittest discover -s tests -v
```

The program writes the 2023 Executed partition and a monthly/channel summary
to `data/facts/` as compressed Parquet. See
[historical generation methodology](docs/historical_generation.md) for
allocation, metric applicability, synthetic assumptions and storage details.
Planning and execution for 2024 remain subsequent releases.

## Release 03 — Marketing Planning 2024

After generating the 2023 historical facts, run
`notebooks/03_marketing_planning.ipynb` or `python -m src.planning`.
The program reconciles six global growth targets and exact monthly budgets,
then generates the daily technical simulation allocation, monthly summary, and historical/target
reconciliation Parquet files in `data/facts/`. See
[planning methodology](docs/planning_methodology.md) for the rules and
assumptions. The 2024 execution simulation is a subsequent release.

## Release 04 — Marketing Execution 2024

After generating the frozen 2024 simulation allocation, run
`notebooks/04_marketing_execution.ipynb` or `python -m src.execution`.
The generator uses predefined scenario factors and the frozen plan to create
the 2024 Executed partition and monthly comparison summary under
`data/facts/`. The historical fact and the frozen allocation remain unchanged.
See [execution methodology](docs/execution_methodology.md) for assumptions
and validation. Strategic measures and Tableau datasets are subsequent work.

## Release 05 — Business Planning Grain & Campaign Evaluation

The official plan is now represented by three separate, reconciled Parquet
tables: annual corporate targets (1 row), monthly channel targets (48 rows),
and campaign-lifetime targets (18 rows). The daily allocation is retained
only as a technical input for reproducible simulation, not as a business fact.

If releases 01–04 have already been generated, simply run:

```bash
python -m src.business_planning
python -m unittest discover -s tests -v
```

Or run `notebooks/05_business_planning.ipynb`. The legacy daily allocation
filename is automatically supported; no regeneration is needed.
For planning before actuals exist, use `python -m src.business_planning --plan-only`.
The three plan tables are alternate aggregation levels, not additive to one
another. The campaign comparison is calculated from the frozen targets and
unchanged actuals. See [business planning methodology](docs/business_planning.md).

## Release 06 — Analytical Data Layer

After notebooks 01–05, run `notebooks/06_analytical_layer.ipynb` or:

```bash
python -m src.analytical_layer
python -m unittest discover -s tests -v
```

The release builds one reusable monthly execution mart, two strategic
period tables and a campaign-lifetime diagnostic under `data/tableau/`,
each in compressed Parquet and CSV for Tableau consumption. Read the
[analytical layer and Tableau contract](docs/analytical_layer.md) for KPI
definitions, full-month YoY filters, target grain, score calculations and
the ten agreed views. The Executive Summary keeps all three breakdowns.
No dashboard workbook has been built yet. Previous daily facts and official
plans are unchanged.

## Release 07 — Tableau Dashboard Draft

After notebook 06, execute notebook 07 or run:

```bash
python -m src.tableau_workbook
```

Open `dashboard/VERTEX_Sports_Marketing_Analytics.twbx` locally in Tableau.
The package contains ten dashboards and the four embedded CSV data sources.
It is generated from native workbook XML and structurally verified in Python;
native rendering must be checked in Tableau Desktop/Public Edition. The
[specific review and acceptance steps](dashboard/README.md) document expected
values and filter behavior. Generated workbook files remain ignored by Git;
save a separate copy before making manual Tableau edits.

## Release 08 — Tableau Public workbook

This release established the native extraction workflow; the final published
deliverable is the dark variant in release 09.3.
It generates ten dashboards with native Hyper extracts, compact KPI units,
shared navigation and automatic sizing. The existing data and business plan
remain unchanged. The four extracts must be created and saved once in Tableau
Public from the CSV marts generated by notebook 06.

Follow [the native workbook instructions](dashboard/README.md#release-08--tableau-public)
and execute `notebooks/08_tableau_public.ipynb` or the CLI:

```bash
python -m src.tableau_public_workbook dashboard/VERTEX_All_Extracts.twbx
python -m unittest discover -s tests -v
```

The package includes all four native extracts. Structural validation does
not replace opening, checking and publishing it in Tableau Public. The
[assessment handoff](docs/assessment_handoff.md) describes scope, methodology,
illustrative findings and final acceptance checks.

## Release 09 — Dark Tableau Public variant

Use `notebooks/09_tableau_dark.ipynb` to generate a separate dark workbook
with left-side navigation, native legends, compact units, and wider tables.
It reuses the existing four extracts; no upstream data regeneration is
required. See [dashboard instructions](dashboard/README.md#release-09--dark-theme-independent-variant).
