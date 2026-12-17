import json
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from utils.case_inventory import CASE_HEADERS, CaseInventory
from utils.coverage_report import load_coverage, write_coverage_report
from utils.scenario_catalog import ScenarioCatalog


def make_inventory(tmp_path, category="Example", case_id="EX_001"):
    path = tmp_path / f"{category}_Test_Cases.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Test Cases"
    sheet.append(CASE_HEADERS)
    row = {field: None for field in CASE_HEADERS}
    row.update(
        Test_ID=case_id, Feature="Filter", Suite="Regression", Title="Filter documents",
        Steps="Select filter", Expected_Result="Matching documents", Priority="High",
        Category=category, Automation_Status="Not Assessed",
    )
    sheet.append([row[field] for field in CASE_HEADERS])
    workbook.save(path)
    workbook.close()
    return path


def change_cell(path, field, value):
    workbook = load_workbook(path)
    workbook["Test Cases"].cell(2, CASE_HEADERS.index(field) + 1, value)
    workbook.save(path)
    workbook.close()


def make_catalog(tmp_path, inventory, case_id="EX_001"):
    directory = tmp_path / "scenarios"
    directory.mkdir(exist_ok=True)
    path = directory / "example.json"
    path.write_text(json.dumps({
        "inventory": f"../{inventory.name}",
        "scenarios": [{
            "key": "filter", "test_id": case_id, "scenario": "Select filter",
            "expected": "Matching documents", "action": "single_filter",
            "params": {"filter": "DE"}, "depends_on": [],
        }],
    }), encoding="utf-8")
    return path


def test_real_inventories_and_catalogs_have_traceability():
    test_data = Path(__file__).resolve().parents[1] / "test_data"
    inventories, catalogs = load_coverage(test_data)
    assert {inventory.category for inventory in inventories} >= {
        "Downstream Use Indicators", "Missing Document Warnings",
    }
    assert all(inventory.by_id for inventory in inventories)
    assert catalogs


@pytest.mark.parametrize("field,value", [
    ("Steps", ""), ("Priority", "Urgent"), ("Automation_Status", "Done"),
    ("Automation_Status", "Automated"),
])
def test_inventory_rejects_invalid_values(tmp_path, field, value):
    path = make_inventory(tmp_path)
    change_cell(path, field, value)
    with pytest.raises(ValueError):
        CaseInventory.load(path)


def test_inventory_rejects_duplicate_ids(tmp_path):
    path = make_inventory(tmp_path)
    workbook = load_workbook(path)
    sheet = workbook["Test Cases"]
    sheet.append([cell.value for cell in sheet[2]])
    workbook.save(path)
    workbook.close()
    with pytest.raises(ValueError, match="duplicate"):
        CaseInventory.load(path)


def test_inventory_rejects_wrong_header_order(tmp_path):
    path = make_inventory(tmp_path)
    workbook = load_workbook(path)
    workbook["Test Cases"]["A1"] = "Case ID"
    workbook.save(path)
    workbook.close()
    with pytest.raises(ValueError, match="columns"):
        CaseInventory.load(path)


def test_catalog_rejects_id_missing_from_inventory(tmp_path):
    inventory = make_inventory(tmp_path)
    catalog = make_catalog(tmp_path, inventory, "EX_999")
    with pytest.raises(ValueError, match="missing from inventory"):
        ScenarioCatalog.load(catalog)


def test_catalog_requires_inventory_link(tmp_path):
    inventory = make_inventory(tmp_path)
    catalog = make_catalog(tmp_path, inventory)
    data = json.loads(catalog.read_text(encoding="utf-8"))
    del data["inventory"]
    catalog.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="inventory"):
        ScenarioCatalog.load(catalog)


def test_report_includes_unimplemented_feature_without_changing_inventories(tmp_path):
    registered = make_inventory(tmp_path)
    unimplemented = make_inventory(tmp_path, "New Feature", "NEW_001")
    make_catalog(tmp_path, registered)
    before = {path: path.read_bytes() for path in (registered, unimplemented)}
    report = write_coverage_report(tmp_path, tmp_path / "reports/coverage.xlsx")
    workbook = load_workbook(report, read_only=True, data_only=True)
    rows = list(workbook["Summary"].iter_rows(min_row=2, values_only=True))
    assert ("Example", 1, 1, 0, 1) in rows
    assert ("New Feature", 1, 0, 1, 0) in rows
    details = list(workbook["Case Coverage"].iter_rows(min_row=2, values_only=True))
    assert {row[6] for row in details} == {"Registered - Review Required", "Not Registered"}
    assert {row[5] for row in details} == {"Not Assessed"}
    workbook.close()
    assert all(path.read_bytes() == contents for path, contents in before.items())


def test_shared_id_requires_explicit_relationship(tmp_path):
    make_inventory(tmp_path)
    make_inventory(tmp_path, "Other")
    with pytest.raises(ValueError, match="duplicated ID"):
        load_coverage(tmp_path)


def test_shared_case_definition_must_match(tmp_path):
    first = make_inventory(tmp_path)
    second = make_inventory(tmp_path, "Other")
    for path, related in ((first, "Other"), (second, "Example")):
        change_cell(path, "Related_Features", related)
        change_cell(path, "Dependency_Notes", "Both feature flows apply")
    change_cell(second, "Expected_Result", "Different outcome")
    with pytest.raises(ValueError, match="definitions differ"):
        load_coverage(tmp_path)


def test_related_feature_does_not_require_a_duplicate_case(tmp_path):
    first = make_inventory(tmp_path)
    change_cell(first, "Related_Features", "Other")
    make_inventory(tmp_path, "Other", "OTHER_001")
    inventories, _ = load_coverage(tmp_path)
    assert len(inventories) == 2


def test_shared_case_requires_dependency_notes(tmp_path):
    first = make_inventory(tmp_path)
    second = make_inventory(tmp_path, "Other")
    for path, related in ((first, "Other"), (second, "Example")):
        change_cell(path, "Related_Features", related)
    with pytest.raises(ValueError, match="requires Dependency_Notes"):
        load_coverage(tmp_path)