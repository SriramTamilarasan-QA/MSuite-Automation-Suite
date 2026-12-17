"""Read and validate the shared Excel test-case inventory contract."""

from pathlib import Path
from typing import Any

from openpyxl import load_workbook


CASE_HEADERS = (
    "Test_ID", "Feature", "Suite", "Title", "Preconditions", "Steps",
    "Test_Data", "Expected_Result", "Priority", "Category", "Related_Features",
    "Dependency_Notes", "Automation_Status", "Automation_Reference",
    "Defect_ID", "Comments",
)
REQUIRED_VALUES = {
    "Test_ID", "Feature", "Suite", "Title", "Steps", "Expected_Result",
    "Priority", "Category", "Automation_Status",
}
AUTOMATION_STATUSES = {
    "Not Assessed", "Planned", "In Progress", "Automated", "Blocked", "Manual",
}
class CaseInventory:
    def __init__(self, path: Path, cases: list[dict[str, Any]]):
        self.path = path
        self.cases = cases
        self.by_id = {case["Test_ID"]: case for case in cases}
        self.category = cases[0]["Category"]

    @classmethod
    def load(cls, path: Path) -> "CaseInventory":
        path = Path(path).resolve()
        workbook = load_workbook(path, read_only=True, data_only=False)
        try:
            if "Test Cases" not in workbook.sheetnames:
                raise ValueError(f"{path}: missing 'Test Cases' worksheet")
            rows = workbook["Test Cases"].iter_rows(values_only=True)
            if tuple(next(rows, ())) != CASE_HEADERS:
                raise ValueError(f"{path}: expected columns in order: {CASE_HEADERS}")
            cases = []
            seen = set()
            for row_number, values in enumerate(rows, start=2):
                if all(value is None for value in values):
                    continue
                case = dict(zip(CASE_HEADERS, values))
                location = f"{path}: row {row_number}"
                for field in REQUIRED_VALUES:
                    value = case[field]
                    if not isinstance(value, str) or not value.strip():
                        raise ValueError(f"{location}: {field} must be a non-empty string")
                case_id = case["Test_ID"]
                if case_id != case_id.strip() or case_id in seen:
                    raise ValueError(f"{location}: duplicate or padded Test_ID {case_id!r}")
                seen.add(case_id)
                for field, allowed in (
                    ("Priority", {"High", "Medium", "Low"}),
                    ("Automation_Status", AUTOMATION_STATUSES),
                ):
                    if case[field] not in allowed:
                        raise ValueError(f"{location}: invalid {field}: {case[field]!r}")
                if case["Automation_Status"] == "Automated" and not str(
                    case["Automation_Reference"] or ""
                ).strip():
                    raise ValueError(f"{location}: Automated requires Automation_Reference")
                cases.append(case)
            if not cases:
                raise ValueError(f"{path}: no test cases")
            if len({case["Category"] for case in cases}) != 1:
                raise ValueError(f"{path}: one Category is required per workbook")
            return cls(path, cases)
        finally:
            workbook.close()