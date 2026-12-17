from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill


class ExcelExecutionReport:
    """Collect per-scenario execution outcomes and write them to an Excel workbook."""

    HEADERS = ("Test Case ID", "Test Scenario", "Actual", "Expected", "Status")

    def __init__(self, output_path: Path):
        self.output_path = output_path
        self._rows: dict[tuple[str, str], tuple[str, str, str, str, str]] = {}
        self._load_existing_rows()

    def _load_existing_rows(self) -> None:
        if not self.output_path.exists():
            return

        try:
            workbook = load_workbook(
                self.output_path, read_only=True, data_only=True
            )
        except PermissionError as error:
            raise RuntimeError(
                f"Close the execution workbook before rerunning tests: {self.output_path}"
            ) from error

        try:
            if "Execution Results" not in workbook.sheetnames:
                return
            sheet = workbook["Execution Results"]
            rows = sheet.iter_rows(values_only=True)
            headers = next(rows, None)
            if tuple(headers or ()) != self.HEADERS:
                raise RuntimeError(
                    f"Execution workbook has unexpected columns: {headers}"
                )
            for row in rows:
                if not row or not row[0] or not row[1]:
                    continue
                normalized = tuple(str(value or "") for value in row[:5])
                self._rows[(normalized[0], normalized[1])] = normalized
        finally:
            workbook.close()

    def select_case_keys(
        self,
        all_case_keys: set[tuple[str, str]],
        dependencies: dict[tuple[str, str], set[tuple[str, str]]],
        rerun_failed: bool,
        only_case_ids: set[str] | None = None,
    ) -> set[tuple[str, str]]:
        """Select all, requested IDs, or prior failures plus prerequisites."""
        only_case_ids = {case_id.upper() for case_id in (only_case_ids or set())}
        if rerun_failed and only_case_ids:
            raise ValueError("Use either rerun_failed or only_case_ids, not both")

        if only_case_ids:
            known_ids = {case_id for case_id, _ in all_case_keys}
            unknown_ids = only_case_ids - known_ids
            if unknown_ids:
                raise ValueError(
                    f"Unregistered case IDs in this feature: {', '.join(sorted(unknown_ids))}"
                )
            selected = {
                key for key in all_case_keys if key[0].upper() in only_case_ids
            }
        elif not rerun_failed:
            return set(all_case_keys)
        else:
            if not self.output_path.exists():
                raise FileNotFoundError(
                    "Cannot rerun failures: no prior execution workbook exists at "
                    f"{self.output_path}"
                )
            selected = {
                key
                for key, row in self._rows.items()
                if row[4].strip().upper() == "FAIL" and key in all_case_keys
            }

        pending = list(selected)
        while pending:
            case_key = pending.pop()
            for dependency in dependencies.get(case_key, set()):
                if dependency not in all_case_keys:
                    raise ValueError(
                        f"Dependency {dependency!r} for {case_key!r} is not registered"
                    )
                if dependency not in selected:
                    selected.add(dependency)
                    pending.append(dependency)
        return selected

    def add_result(
        self,
        test_case_id: str,
        test_scenario: str,
        actual: str,
        expected: str,
        status: str,
    ) -> None:
        normalized_status = status.strip().upper()
        if normalized_status not in {"PASS", "FAIL", "SKIP", "BLOCKED"}:
            raise ValueError(f"Unsupported execution status: {status}")

        row = (
            str(test_case_id),
            str(test_scenario),
            str(actual),
            str(expected),
            normalized_status,
        )
        self._rows[(row[0], row[1])] = row

    def retain_registered_scenarios(
        self, registered_case_keys: set[tuple[str, str]]
    ) -> None:
        """Remove obsolete scenario titles for IDs owned by the active catalog.

        Results for other case IDs are preserved so feature-specific catalogs can
        share one execution workbook without deleting unrelated feature results.
        """
        registered_ids = {case_id for case_id, _ in registered_case_keys}
        stale_keys = {
            key
            for key in self._rows
            if key[0] in registered_ids and key not in registered_case_keys
        }
        for key in stale_keys:
            del self._rows[key]

    def write(self) -> Path:
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Execution Results"
        sheet.append(self.HEADERS)

        header_fill = PatternFill(fill_type="solid", fgColor="1F4E78")
        for cell in sheet[1]:
            cell.font = Font(color="FFFFFF", bold=True)
            cell.fill = header_fill
            cell.alignment = Alignment(vertical="top", wrap_text=True)

        for row in self._rows.values():
            sheet.append(row)

        widths = {"A": 18, "B": 48, "C": 72, "D": 60, "E": 14}
        for column, width in widths.items():
            sheet.column_dimensions[column].width = width

        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)

        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        workbook.save(self.output_path)
        return self.output_path
