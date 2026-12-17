from pathlib import Path
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook

import tests.conftest as framework
from utils.execution_report import ExcelExecutionReport


def test_execution_report_writes_requested_columns_and_results(tmp_path):
    report_path = tmp_path / "execution_results.xlsx"
    report = ExcelExecutionReport(report_path)
    report.add_result(
        "DWUI_051",
        "Deselecting DE restores all document types",
        "Only URLA remained visible",
        "All baseline document types are restored",
        "FAIL",
    )

    report.write()

    workbook = load_workbook(report_path, read_only=True, data_only=True)
    worksheet = workbook["Execution Results"]
    rows = list(worksheet.iter_rows(values_only=True))

    assert rows[0] == (
        "Test Case ID",
        "Test Scenario",
        "Actual",
        "Expected",
        "Status",
    )
    assert rows[1] == (
        "DWUI_051",
        "Deselecting DE restores all document types",
        "Only URLA remained visible",
        "All baseline document types are restored",
        "FAIL",
    )
    workbook.close()


def test_failed_only_selection_includes_dependencies_and_preserves_other_rows(tmp_path):
    report_path = tmp_path / "execution_results.xlsx"
    prerequisite = ("DWUI_045", "Capture the All baseline")
    failed_case = ("DWUI_051", "Deselect DE")
    unrelated_case = ("DWUI_046", "Check Used downstream")

    prior = ExcelExecutionReport(report_path)
    prior.add_result(*prerequisite, "baseline captured", "baseline visible", "PASS")
    prior.add_result(*failed_case, "only one row remained", "restore baseline", "FAIL")
    prior.add_result(*unrelated_case, "3 types", "3 types", "PASS")
    prior.write()

    rerun = ExcelExecutionReport(report_path)
    selected = rerun.select_case_keys(
        {prerequisite, failed_case, unrelated_case},
        {failed_case: {prerequisite}},
        rerun_failed=True,
    )
    assert selected == {prerequisite, failed_case}

    rerun.add_result(*failed_case, "baseline restored", "restore baseline", "PASS")
    rerun.write()

    workbook = load_workbook(report_path, read_only=True, data_only=True)
    rows = list(workbook["Execution Results"].iter_rows(values_only=True))
    workbook.close()
    assert len(rows) == 4
    assert next(row for row in rows[1:] if row[0] == "DWUI_051")[4] == "PASS"
    assert next(row for row in rows[1:] if row[0] == "DWUI_046")[4] == "PASS"


def test_selective_case_id_includes_transitive_prerequisites(tmp_path):
    report = ExcelExecutionReport(tmp_path / "execution_results.xlsx")
    baseline = ("DWUI_045", "Capture the All baseline")
    de_case = ("DWUI_047", "Capture DE-only types")
    failed_case = ("DWUI_051", "Deselect DE")
    dependencies = {
        de_case: {baseline},
        failed_case: {de_case},
    }

    selected = report.select_case_keys(
        {baseline, de_case, failed_case},
        dependencies,
        rerun_failed=False,
        only_case_ids={"dWui_051"},
    )

    assert selected == {baseline, de_case, failed_case}


def test_catalog_pruning_removes_stale_titles_and_preserves_other_cases(tmp_path):
    report_path = tmp_path / "execution_results.xlsx"
    report = ExcelExecutionReport(report_path)
    report.add_result("DWUI_051", "Old deselection expectation", "old", "old", "FAIL")
    report.add_result("DWUI_051", "Current deselection expectation", "new", "new", "PASS")
    report.add_result("DWUI_118", "Other feature case", "unrelated", "unrelated", "PASS")

    report.retain_registered_scenarios(
        {("DWUI_051", "Current deselection expectation")}
    )
    report.write()

    workbook = load_workbook(report_path, read_only=True, data_only=True)
    rows = list(workbook["Execution Results"].iter_rows(values_only=True))
    workbook.close()
    scenarios = {(row[0], row[1]) for row in rows[1:]}

    assert scenarios == {
        ("DWUI_051", "Current deselection expectation"),
        ("DWUI_118", "Other feature case"),
    }


@pytest.mark.parametrize("worker", ["", "gw0"])
def test_report_factory_is_feature_scoped_and_preserves_selection_options(tmp_path, monkeypatch, worker):
    coverage_paths = []
    monkeypatch.setattr(
        framework, "write_coverage_report", lambda data, output: coverage_paths.append(output)
    )
    monkeypatch.setattr(
        framework, "ExcelExecutionReport", lambda path: ExcelExecutionReport(tmp_path / path.name)
    )
    options = {"--rerun-failed": False, "--only-cases": "ex_001, EX_002"}
    request = SimpleNamespace(config=SimpleNamespace(
        getoption=options.__getitem__, workerinput={"workerid": worker},
    ))
    lifecycle = framework.feature_execution_report.__wrapped__(request)
    factory = next(lifecycle)
    first_catalog = SimpleNamespace(path=Path("first_feature.json"))
    first = factory(first_catalog)
    second = factory(SimpleNamespace(path=Path("second_feature.json")))
    assert factory(first_catalog) is first
    assert first.only_case_ids == {"EX_001", "EX_002"}
    assert first.rerun_failed is False
    assert first.output_path != second.output_path
    first.add_result("EX_001", "First", "ok", "ok", "PASS")
    second.add_result("EX_002", "Second", "ok", "ok", "PASS")
    with pytest.raises(StopIteration):
        next(lifecycle)
    suffix = f"_{worker}" if worker else ""
    assert coverage_paths[0].name == f"test_case_coverage{suffix}.xlsx"
    assert first.output_path.name == f"first_feature_execution_results{suffix}.xlsx"
    assert first.output_path.is_file() and second.output_path.is_file()
