import json
from pathlib import Path
from typing import Any

from openpyxl import load_workbook


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_json(relative_path: str) -> Any:
    path = PROJECT_ROOT / "test_data" / relative_path
    if not path.exists():
        raise FileNotFoundError(f"Test data file not found: {path}")
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def load_excel_rows(relative_path: str, sheet_name: str) -> list[dict[str, Any]]:
    path = PROJECT_ROOT / "test_data" / relative_path
    if not path.exists():
        raise FileNotFoundError(f"Test data file not found: {path}")

    workbook = load_workbook(path, data_only=True, read_only=True)
    try:
        if sheet_name not in workbook.sheetnames:
            raise RuntimeError(f"Worksheet '{sheet_name}' not found in {path}")
        sheet = workbook[sheet_name]
        rows = sheet.iter_rows(values_only=True)
        headers = next(rows)
        return [dict(zip(headers, row)) for row in rows]
    finally:
        workbook.close()
