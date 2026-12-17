"""Inventory/catalog traceability report, usable offline and by feature runners."""

import argparse
from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from utils.case_inventory import CASE_HEADERS, CaseInventory
from utils.scenario_catalog import ScenarioCatalog


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_coverage(test_data: Path) -> tuple[list[CaseInventory], list[ScenarioCatalog]]:
    inventories = [
        CaseInventory.load(path) for path in sorted(test_data.glob("*_Test_Cases.xlsx"))
        if not path.name.startswith("~$")
    ]
    if not inventories:
        raise ValueError(f"No feature inventories found in {test_data}")
    by_path = {inventory.path: inventory for inventory in inventories}
    by_category = {inventory.category: inventory for inventory in inventories}
    if len(by_category) != len(inventories):
        raise ValueError("Each category must have exactly one inventory workbook")
    catalogs = [
        ScenarioCatalog.load(path) for path in sorted((test_data / "scenarios").glob("*.json"))
    ]
    for catalog in catalogs:
        if catalog.inventory.path not in by_path:
            raise ValueError(f"{catalog.path}: inventory is outside the discovered feature workbooks")
    # Related_Features can name a product feature without a corresponding
    # inventory. Only repeated IDs claim to be shared inventory cases.
    occurrences = defaultdict(list)
    for inventory in inventories:
        for case in inventory.cases:
            occurrences[case["Test_ID"]].append((inventory.category, case))
    for case_id, copies in occurrences.items():
        for category, case in copies:
            related = {value.strip() for value in (case["Related_Features"] or "").split(";")}
            if any(other != category and other not in related for other, _ in copies):
                raise ValueError(f"{case_id}: duplicated ID without a Related_Features link")
            if len(copies) > 1:
                if not str(case["Dependency_Notes"] or "").strip():
                    raise ValueError(f"{case_id}: shared case requires Dependency_Notes")
                if any(
                    case[field] != copies[0][1][field] for field in CASE_HEADERS[:9]
                ):
                    raise ValueError(f"{case_id}: shared case definitions differ")
    return inventories, catalogs


def write_coverage_report(test_data: Path, output: Path) -> Path:
    """Report scenario registration, not inferred full automation or execution."""
    inventories, catalogs = load_coverage(test_data)
    registered = defaultdict(list)
    for catalog in catalogs:
        for scenario in catalog.scenarios:
            registered[(catalog.inventory.path, scenario["test_id"])].append(
                f"{catalog.path.stem}:{scenario['key']}"
            )
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    summary.append(["Category", "Inventory Cases", "Cases With Scenarios", "Cases Without Scenarios", "Registered Scenarios"])
    detail = workbook.create_sheet("Case Coverage")
    detail.append([
        "Category", "Test_ID", "Feature", "Title", "Priority", "Inventory Automation Status",
        "Registration", "Scenario Count", "Scenario References", "Automation Reference",
    ])
    for inventory in inventories:
        counts = [len(registered[(inventory.path, case["Test_ID"])]) for case in inventory.cases]
        covered = sum(count > 0 for count in counts)
        summary.append([inventory.category, len(counts), covered, len(counts) - covered, sum(counts)])
        for case in inventory.cases:
            refs = registered[(inventory.path, case["Test_ID"])]
            detail.append([
                inventory.category, case["Test_ID"], case["Feature"], case["Title"], case["Priority"],
                case["Automation_Status"], "Registered - Review Required" if refs else "Not Registered",
                len(refs), "; ".join(refs), case["Automation_Reference"],
            ])
    notes = workbook.create_sheet("Read Me")
    notes.append(["Coverage report meaning"])
    notes.append(["Registration links scenario code to an inventory ID; it does not prove complete case coverage or a passing test."])
    notes.append(["Inventory automation status is a reviewer-maintained declaration. This report never changes the inventory."])
    notes.append(["Unregistered cases may be manual, blocked, or not implemented; inspect Inventory Automation Status and prerequisites."])
    notes.append(["Execution outcomes remain in separate per-feature execution workbooks, not this report."])
    for sheet in workbook:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="17365D")
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = 38
            for cell in column:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
    notes.column_dimensions["A"].width = 115
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        workbook.save(output)
    finally:
        workbook.close()
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-data", type=Path, default=PROJECT_ROOT / "test_data")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "artifacts/reports/test_case_coverage.xlsx")
    args = parser.parse_args()
    print(f"Coverage report: {write_coverage_report(args.test_data, args.output)}")


if __name__ == "__main__":
    main()