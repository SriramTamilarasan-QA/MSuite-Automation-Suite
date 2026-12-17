# Python File Guide

This guide covers project files, not installed packages in the virtual environment. For run commands, see [TEST_COMMANDS.md](TEST_COMMANDS.md).

## Tests and fixtures

| File | Purpose | Live UAT? |
| --- | --- | --- |
| [tests/conftest.py](tests/conftest.py) | Shared pytest options and fixtures: browser, login, HIL setup, screenshots, traces, inventory coverage, and the per-feature execution-report factory. Not a standalone test. | Used by live tests |
| [tests/test_downstream_use_indicators.py](tests/test_downstream_use_indicators.py) | Runs registered downstream-filter scenarios, checks results, and records each scenario in Excel. | Yes; manual MFA |
| [tests/test_smoke.py](tests/test_smoke.py) | Checks settings and both category workbooks; its smoke test also signs in and opens the configured loan. | Only the navigation test |
| [tests/test_locator_discovery.py](tests/test_locator_discovery.py) | Captures visible control details and API shape/path information for locator investigation; may select LOS then All and expand then collapse one document type. It is not a full functional test. | Yes; manual MFA |
| [tests/test_hil_setup.py](tests/test_hil_setup.py) | Checks the HIL setup fixture using mocks; does not open the application. | No |
| [tests/test_classification_hil_badge_logic.py](tests/test_classification_hil_badge_logic.py) | Checks how expected filtered document names are derived from sample usage badges. | No |
| [tests/test_execution_report.py](tests/test_execution_report.py) | Checks Excel result writing, case selection, prerequisites, and removal of outdated scenario rows using temporary files. | No |
| [tests/test_scenario_catalog.py](tests/test_scenario_catalog.py) | Checks that feature scenario catalogs have valid structure and dependencies; does not execute scenarios. | No |
| [tests/test_case_inventory.py](tests/test_case_inventory.py) | Checks Excel schemas, catalog-to-inventory IDs, shared-case consistency, and coverage reports without opening UAT. | No |
| [tests/test_drawer_reload_persistence.py](tests/test_drawer_reload_persistence.py) | Checks drawer reload and long-name scenario logic and cleanup with mocks. | No |
| [tests/test_downstream_catalog_actions.py](tests/test_downstream_catalog_actions.py) | Checks DUI filter setup, missing-data handling, and response interception with mocks. | No |
| [tests/test_locator_probe_unit.py](tests/test_locator_probe_unit.py) | Checks that the optional locator probe isolates each filter. | No |

The downstream runner executes multiple catalog scenarios inside one pytest test; a case ID may have several scenario rows. Passing a scenario does **not** necessarily mean every step in the corresponding source workbook case has been covered. Missing Document Warnings is not implemented.

Locator-discovery artifacts can include application text and attributes despite URL sanitization; review them for sensitive information before sharing. A full pytest run also collects the live locator-discovery test.

## Configuration and page objects

| File | Purpose |
| --- | --- |
| [config/settings.py](config/settings.py) | Reads environment configuration, including UAT URL, login settings, customer, and loan. |
| [pages/base_page.py](pages/base_page.py) | Common Playwright page actions and waiting helpers. |
| [pages/login_page.py](pages/login_page.py) | Microsoft sign-in flow and waiting for manual MFA. |
| [pages/classification_page.py](pages/classification_page.py) | Opens Classification, checks the customer, searches and opens the configured loan. |
| [pages/classification_hil_page.py](pages/classification_hil_page.py) | Locators and actions for usage pills, document badges, search, summary and Clear; Missing Document Warnings is a placeholder. |

## Utilities

| File | Purpose |
| --- | --- |
| [utils/scenario_catalog.py](utils/scenario_catalog.py) | Loads and validates scenario definitions and their dependencies. |
| [utils/case_inventory.py](utils/case_inventory.py) | Validates the common Excel inventory schema and case metadata without modifying the workbook. |
| [utils/coverage_report.py](utils/coverage_report.py) | Discovers feature workbooks/catalogs, validates shared cases, and generates a separate traceability/coverage workbook. Also supports offline use as a Python module. |
| [utils/execution_report.py](utils/execution_report.py) | Maintains Excel scenario results and selects failed or requested cases with prerequisites. |
| [utils/test_data_loader.py](utils/test_data_loader.py) | Loads JSON and Excel test data. |
| [utils/logger.py](utils/logger.py) | Provides a console and file logger. |

[config/__init__.py](config/__init__.py), [pages/__init__.py](pages/__init__.py), [tests/__init__.py](tests/__init__.py), and [utils/__init__.py](utils/__init__.py) are package initializer files, not tests.

## Related files

- [test_data/scenarios/downstream_use_indicators.json](test_data/scenarios/downstream_use_indicators.json): scenario IDs, expected results, actions and dependencies used by the downstream runner.
- [test_data/Downstream_Use_Indicators_Test_Cases.xlsx](test_data/Downstream_Use_Indicators_Test_Cases.xlsx): categorized Downstream Use Indicators cases.
- [test_data/Missing_Document_Warnings_Test_Cases.xlsx](test_data/Missing_Document_Warnings_Test_Cases.xlsx): categorized Missing Document Warnings cases.
- [docs/MSUITE_LOCATOR_REFERENCE.md](docs/MSUITE_LOCATOR_REFERENCE.md): observed locators, limited live results, and current blockers.

## Test-case workbook structure

The two category workbooks use the same 16-column schema. Keep the headers and order unchanged when adding cases or creating another feature workbook. `Test_ID`, `Feature`, `Suite`, `Title`, `Steps`, `Expected_Result`, `Priority`, and `Category` are required for every case; `Preconditions` and `Test_Data` may be blank when they do not apply. The remaining fields keep cross-feature dependencies and automation tracking consistent. Execution outcomes are stored separately in the execution report.

| Column | Required? | Use |
| --- | --- | --- |
| `Test_ID` | Yes | Unique, stable case ID from the source; do not reuse it. |
| `Feature` | Yes | Specific area within the category, such as Usage Tags or Expected Documents. |
| `Suite` | Yes | Execution grouping; current source values are `Smoke`, `Regression`, and `Performance`. Reuse these where possible and document any new value. |
| `Title` | Yes | Short, outcome-focused test objective. |
| `Preconditions` | No | Required setup, state, access, or environment. |
| `Steps` | Yes | Ordered, reproducible actions. |
| `Test_Data` | No | Loan, project, document, or other data needed to run the case. Never put credentials here. |
| `Expected_Result` | Yes | Observable pass criteria. |
| `Priority` | Yes | `High`, `Medium`, or `Low`. |
| `Category` | Yes | The category represented by the workbook. |
| `Related_Features` | No | Related product features or categories, separated by semicolons. A reference does not by itself imply a duplicate case in another workbook. |
| `Dependency_Notes` | No | Why the case spans categories or depends on another feature. |
| `Automation_Status` | Yes | Defaults to `Not Assessed`; allowed values are `Not Assessed`, `Planned`, `In Progress`, `Automated`, `Blocked`, and `Manual`. Mark `Automated` only after reviewing full-case coverage and provide `Automation_Reference`. |
| `Automation_Reference` | No | Pytest test, scenario key, or other implementation reference. |
| `Defect_ID` | No | Optional issue or defect reference; automated runs do not populate it. |
| `Comments` | No | Additional review or maintenance notes. |

If the same `Test_ID` is intentionally repeated across category workbooks, keep the first nine definition fields identical, provide `Dependency_Notes`, and list the other category in each copy's `Related_Features`. A product-feature reference on an otherwise unique ID does not require a second workbook or dependency notes. A cross-feature coverage link is not an execution-order dependency.

## Adding a feature without changing the framework

1. Add one feature/category workbook directly under the test-data directory, named with the `_Test_Cases.xlsx` suffix, using the exact 16 headers and a `Test Cases` sheet. The coverage report discovers it even if no automation exists yet. Do not copy stale execution outcomes into a new inventory.
2. When implementing automation, add a feature-scoped JSON catalog beside the [current catalog](test_data/scenarios/downstream_use_indicators.json). Its top-level `inventory` property is the workbook path relative to the catalog (for example `../Downstream_Use_Indicators_Test_Cases.xlsx`), with a `scenarios` list. Every `test_id` must exist in that inventory; typos fail before browser setup.
3. Keep executable parameters, action names, scenario keys, and prerequisite keys in JSON. Do not copy full case steps into JSON or interpret Excel prose as code. The existing scenario-level `scenario` and `expected` text describe narrower assertions, not a second full-case specification.
4. Implement feature-specific Python assertions/actions and reuse page objects and fixtures. Follow [the downstream runner](tests/test_downstream_use_indicators.py): obtain a report using `feature_execution_report(CATALOG)` and retain/select registered scenarios. Dependencies stay within the catalog; provision shared data with fixtures rather than depending on another feature's tests. The current runner still executes its scenarios inside one pytest test; it is not one collected test per Excel row.
5. Run the offline inventory tests and coverage command documented in [TEST_COMMANDS.md](TEST_COMMANDS.md). Review `Registered - Review Required` against the entire case before marking the inventory `Automated`. `Not Registered` is not a failure; it means no catalog scenario maps to that case in that workbook. Manual/blocked/planned declarations remain reviewer-maintained metadata.

The framework writes coverage and per-feature execution workbooks under the reports directory and never writes automated results into inventory files. Coverage lists all cases, registration counts/references, and the declared automation status. Execution reports retain latest known per-scenario outcomes (including outcomes preserved from earlier selected runs); they are not timestamped run history. The runner writes coverage before requesting a live browser. With pytest-xdist, report filenames include a worker suffix to prevent concurrent writes; rerun failed scenarios with the same worker mode as the original run.