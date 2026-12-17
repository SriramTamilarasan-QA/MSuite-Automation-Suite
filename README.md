# Msuite HIL Regression Automation Suite

Reusable Python, Playwright, and Pytest framework for the Msuite UAT application.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
```

Copy `.env.example` to `.env` and configure environment values.

## Run Tests

```powershell
pytest tests/test_downstream_use_indicators.py --environment uat --headed -vv -s
pytest -m smoke --environment uat --headed
```

The Microsoft login flow pauses for manual MFA. Complete MFA within the configured timeout.
Add `--discover-hil-locators` to capture a locator snapshot before the downstream
scenarios using the same authenticated session.
The downstream runner records individual scenario outcomes in Excel; a pytest pass can include
BLOCKED scenarios. Check the execution report rather than treating a green pytest result as full coverage.
Headed runs close Chromium after the test so pytest can finish and write the HTML report.
Add `--keep-browser-open` only when debugging; pytest will wait for you to close the browser,
and the report will not be finalized until then.
Add `--rerun-failed` to select failed downstream scenarios from the previous Excel execution
report plus their declared prerequisites. Close the Excel workbook before rerunning so pytest
can update it.
Use `--only-cases DUI-030,DUI-031` to run selected registered case IDs plus their prerequisites.
See [TEST_COMMANDS.md](TEST_COMMANDS.md) for copy-paste commands and the currently supported case IDs.
See [PYTHON_FILE_GUIDE.md](PYTHON_FILE_GUIDE.md) for a brief explanation of the tests and other Python files.

## Artifacts

- HTML report: `artifacts/reports/report.html`
- Downstream Use Indicators execution results: `artifacts/reports/downstream_use_indicators_execution_results.xlsx` (latest known outcome per scenario; selected runs preserve unrelated rows)
- Inventory/catalog coverage: `artifacts/reports/test_case_coverage.xlsx` (registration is not proof of full automation or execution)
- Screenshots: `artifacts/screenshots/`
- Playwright traces: `artifacts/traces/`
- Logs: `artifacts/test_run_*.log`
- Sanitized live locator snapshot: `artifacts/locator_discovery/classification_hil_controls.json`

## Status

The [Downstream Use Indicators inventory](test_data/Downstream_Use_Indicators_Test_Cases.xlsx) has 51 DUI cases; 17 currently have registered scenarios, some explicitly partial. The [Missing Document Warnings inventory](test_data/Missing_Document_Warnings_Test_Cases.xlsx) has 69 cases and no registered scenarios. Registration is not proof of complete coverage.

The 2026-12-17 live runs recorded 14 passing, six blocked, and one failing scenario. The DUI-025 partial narrow-drawer check observed a tag beside rather than below its name at 260 px. Rules-tagged and multi-version data were unavailable. The partial DUI-037 drag moved a page on the authorized loan; no submit was performed. Page moves require explicit `--allow-page-moves` opt-in. See the [locator reference](docs/MSUITE_LOCATOR_REFERENCE.md) and execution workbook for limits and details.

## Azure pipeline scope

The checked-in pipeline runs offline inventory, catalog, report, and unit checks, and publishes JUnit and coverage artifacts. It does **not** run live UAT tests. The current Microsoft sign-in requires human MFA, so unattended live testing needs an approved noninteractive authentication approach, test-data provisioning, and a pipeline security review before it can be enabled. Do not treat the offline pipeline as evidence of UAT execution.

## Scalable feature workflow

Excel inventories define cases for review; feature-scoped JSON catalogs define executable parameters/actions; Python/Playwright implements assertions and reusable page actions. Each catalog links its inventory, and IDs are validated before execution. New inventory workbooks are discovered by the coverage report even before a runner is implemented. No natural-language Excel steps are interpreted as code. Outputs are separate from inventories. See the [schema and feature-onboarding guide](PYTHON_FILE_GUIDE.md#test-case-workbook-structure) and [offline coverage workflow](TEST_COMMANDS.md#validate-inventories-and-generate-coverage-offline).
