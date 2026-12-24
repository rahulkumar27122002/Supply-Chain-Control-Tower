# Repository structure and change review

The repository contains a reproducible analytical snapshot. The [setup guide](STEP_BY_STEP_GUIDE.md) separates viewing that snapshot from generating a replacement.

## Where changes belong

| Concern | Source of truth | Review alongside it |
|---|---|---|
| Order generation | [Generator](../src/etl/generate_dataset.py) | Raw schema, seed, date limits and cancellation rules |
| Transformations | [ETL](../src/etl/build_powerbi_tables.py) | Fact and dimension exports, SQL projection and M schema checks |
| Predictions and segmentation | [Model scripts](../src/models/) | All related scores, profiles, metrics and backtests in [data/powerbi](../data/powerbi/) |
| Database | [SQL scripts and loaders](../sql/) | Schema, foreign keys, staging instructions and pinned snapshot checksums |
| Power BI | [PBIP entry point](../powerbi/ControlTower.pbip), [report](../powerbi/ControlTower.Report/) and [semantic model](../powerbi/ControlTower.SemanticModel/) | Keep relative folder names intact. Check the M, DAX and theme references when Desktop saves model changes |
| Streamlit | [Application](../streamlit_app/app.py) | Input schemas, filters, error states and [requirements](../requirements.txt) |

## What to keep local

- Keep credentials, local environments, backups and editor caches out of the repository. The [ignore rules](../.gitignore) cover these common cases. The [secrets example](../.streamlit/secrets.toml.example) is a placeholder.
- Power BI creates local caches and settings under `.pbi`. Exclude `cache.abf`, `localSettings.json` and `unappliedChanges.json`. Preserve project metadata such as `.platform` and `editorSettings.json`.
- Saving a configured `DataFolder` can put an absolute path back into [expressions.tmdl](../powerbi/ControlTower.SemanticModel/definition/expressions.tmdl). Follow the [portability checklist](../powerbi/POWER_QUERY_M_IMPLEMENTATION.md) before sharing.
- Keep the project folders together. A report definition by itself cannot resolve the local semantic model.

## Review a change

1. Inspect tracked and untracked files with `git status --short --untracked-files=all`. Review `git diff` and any new files separately. Confirm the intended remote with `git remote -v` before publication.
2. For data changes, check unique keys, cancellation treatment, calendar coverage and feature cutoffs. Reconcile the [reference results](BUSINESS_INSIGHTS.md) before updating any documented values or checksums.
3. For report changes, refresh from the exported snapshot, inspect slicer behavior and verify the final-test filters. For application changes, check unfiltered totals, an empty selection and a category with a different forecast model.
4. State which checks were run. Separate source changes from regenerated data in the review so differences are easy to explain.
