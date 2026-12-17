# Test Commands (PowerShell)

Run these commands from the workspace root. Ensure the project virtual environment is active and `.env` contains the required UAT and test-loan settings. The live UAT tests require completing Microsoft MFA.

## Run all currently implemented tests

```powershell
pytest --environment uat --headed -v -s
```

This runs the implemented suite, including offline checks, smoke navigation, Downstream Use Indicators, and a separate locator-discovery test. Those live tests use separate browser sessions; this does not implement every inventory case.

## Run all Downstream Use Indicators scenarios

```powershell
pytest tests/test_downstream_use_indicators.py --environment uat --headed -vv -s
```

Add `--discover-hil-locators` to capture a HIL snapshot before these scenarios in the same authenticated session.

## Rerun failed scenarios and their prerequisites

```powershell
pytest tests/test_downstream_use_indicators.py --environment uat --headed -v -s --rerun-failed
```

This reads `artifacts/reports/downstream_use_indicators_execution_results.xlsx`, selects its failed scenarios plus their declared prerequisites, reruns those scenarios, and updates their rows while preserving other results. Close the workbook before running. If there are no failed scenarios, the downstream test is skipped.

## Run selected Downstream Use Indicators case IDs

Use one or more comma-separated IDs. Declared prerequisites are automatically included.

```powershell
pytest tests/test_downstream_use_indicators.py --environment uat --headed -v -s --only-cases DUI-030
```

```powershell
pytest tests/test_downstream_use_indicators.py --environment uat --headed -v -s --only-cases DUI-031,DUI-032
```

Selecting an ID runs all registered scenarios mapped to that ID; a registered scenario does not necessarily cover every step of its source case. Scenario titles and expectations explicitly identify partial checks. Do not combine `--only-cases` with `--rerun-failed`.

The runner records unavailable prerequisites as `BLOCKED` in Excel but does not fail pytest for blocked scenarios. A green pytest result therefore does not imply all selected scenarios passed.

Currently registered IDs: `DUI-001`, `DUI-004`, `DUI-005`, `DUI-009`, `DUI-010`, `DUI-016`, `DUI-024`, `DUI-025`, `DUI-027`, `DUI-029`–`DUI-033`, `DUI-035`, `DUI-037`, and `DUI-039`. See the coverage report for all unregistered cases.

The partial `DUI-037` scenario moves a page on the configured loan and is blocked by default. Use `--allow-page-moves` only for an explicitly authorized test loan; it is placed last in the scenario catalog. The runner does not submit the loan. The `--discover-hil-interactions` option inspects the New Document picker and page thumbnails without creating a document.

## Run the smoke-marked test(s)

```powershell
pytest -m smoke --environment uat --headed -v -s
```

## Run offline/unit checks only

```powershell
pytest tests/test_case_inventory.py tests/test_scenario_catalog.py tests/test_execution_report.py tests/test_classification_hil_badge_logic.py tests/test_hil_setup.py tests/test_drawer_reload_persistence.py tests/test_locator_probe_unit.py tests/test_downstream_catalog_actions.py -q
```

## List tests without executing them

```powershell
pytest tests/test_downstream_use_indicators.py --collect-only --override-ini="addopts="
```

`--collect-only` does not exercise the UI and is not an execution result. The default headed run closes Chromium after the test so pytest can finish writing its reports. Use `--keep-browser-open` only for debugging; the run and reports will wait until the browser closes.

## Output files

- HTML report: `artifacts/reports/report.html`
- Downstream Excel results: `artifacts/reports/downstream_use_indicators_execution_results.xlsx`

## Maintaining downstream scenarios

Scenario catalogs are feature-scoped JSON files under the scenarios directory; see [the Downstream Use Indicators catalog](test_data/scenarios/downstream_use_indicators.json). Each catalog must link a workbook using a relative top-level `inventory` property. The shared loader validates required fields, unique keys, acyclic dependencies, workbook structure, and that every scenario case ID exists in that inventory. Add a record to the matching feature catalog when a scenario fits an existing action (`single_filter`, `toggle_filter`, `combine_or`, `replace_filter`, `reset_all`, or `search_with_filter`). Add a Python action handler only when a new kind of UI behavior is needed. Use a unique `key` and list prerequisite scenario keys in `depends_on`.

## Validate inventories and generate coverage offline

Run the inventory, catalog, and reporting tests without signing into UAT:

```powershell
pytest tests/test_case_inventory.py tests/test_scenario_catalog.py tests/test_execution_report.py -q
```

Generate the reusable coverage report without a browser:

```powershell
python -m utils.coverage_report
```

The report is also generated before live feature execution. It discovers all category workbooks named with the `_Test_Cases.xlsx` suffix directly under the test-data directory. It lists each case as `Registered - Review Required` or `Not Registered`, along with the inventory's reviewer-maintained automation status. A registered scenario does not prove complete coverage, and report generation is not functional testing. Inventories are never updated by execution/report generation. Automated outcomes remain in per-feature execution reports. With pytest-xdist, workers use suffixed report filenames; use consistent worker settings when rerunning failures.

See the [workbook contract and feature-onboarding guide](PYTHON_FILE_GUIDE.md#test-case-workbook-structure) for required columns and adding future features.

See [the locator reference](docs/MSUITE_LOCATOR_REFERENCE.md) for live-observed controls, limited scenario results, and remaining locator/test-data blockers.
