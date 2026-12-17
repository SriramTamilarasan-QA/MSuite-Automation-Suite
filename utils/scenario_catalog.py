import json
from pathlib import Path
from typing import Any

from utils.case_inventory import CaseInventory

REQUIRED_SCENARIO_FIELDS = {
    "key",
    "test_id",
    "scenario",
    "expected",
    "action",
    "params",
    "depends_on",
}


class ScenarioCatalog:
    """Validated, feature-scoped collection of runnable scenario definitions."""

    def __init__(self, path: Path, scenarios: list[dict[str, Any]], inventory: CaseInventory):
        self.path = path
        self.inventory = inventory
        self.scenarios = scenarios
        self.by_key = {scenario["key"]: scenario for scenario in scenarios}
        self.case_keys = {
            (scenario["test_id"], scenario["scenario"])
            for scenario in scenarios
        }
        self.dependencies = {
            (scenario["test_id"], scenario["scenario"]): {
                (
                    self.by_key[dependency]["test_id"],
                    self.by_key[dependency]["scenario"],
                )
                for dependency in scenario["depends_on"]
            }
            for scenario in scenarios
        }

    @classmethod
    def load(cls, path: Path) -> "ScenarioCatalog":
        if not path.is_file():
            raise FileNotFoundError(f"Scenario catalog not found: {path}")

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid JSON in scenario catalog {path}: {error}") from error

        if not isinstance(data, dict) or not isinstance(data.get("scenarios"), list):
            raise ValueError(f"{path} must contain a top-level 'scenarios' list")

        scenarios = data["scenarios"]
        if not scenarios:
            raise ValueError(f"{path} contains no scenarios")

        seen_keys: set[str] = set()
        seen_case_keys: set[tuple[str, str]] = set()
        for index, scenario in enumerate(scenarios):
            location = f"{path}: scenarios[{index}]"
            if not isinstance(scenario, dict):
                raise ValueError(f"{location} must be an object")

            missing_fields = REQUIRED_SCENARIO_FIELDS - scenario.keys()
            if missing_fields:
                raise ValueError(
                    f"{location} is missing fields: {', '.join(sorted(missing_fields))}"
                )

            for field in ("key", "test_id", "scenario", "expected", "action"):
                if not isinstance(scenario[field], str) or not scenario[field].strip():
                    raise ValueError(f"{location}.{field} must be a non-empty string")

            if scenario["key"] in seen_keys:
                raise ValueError(f"Duplicate scenario key {scenario['key']!r} in {path}")
            seen_keys.add(scenario["key"])

            case_key = (scenario["test_id"], scenario["scenario"])
            if case_key in seen_case_keys:
                raise ValueError(f"Duplicate test ID/scenario pair {case_key!r} in {path}")
            seen_case_keys.add(case_key)

            if not isinstance(scenario["params"], dict):
                raise ValueError(f"{location}.params must be an object")
            if not isinstance(scenario["depends_on"], list) or not all(
                isinstance(dependency, str) and dependency for dependency in scenario["depends_on"]
            ):
                raise ValueError(f"{location}.depends_on must be a list of scenario keys")

        known_keys = {scenario["key"] for scenario in scenarios}
        for scenario in scenarios:
            unknown = set(scenario["depends_on"]) - known_keys
            if unknown:
                raise ValueError(
                    f"Scenario {scenario['key']!r} references unknown dependencies: "
                    f"{', '.join(sorted(unknown))}"
                )
            if scenario["key"] in scenario["depends_on"]:
                raise ValueError(f"Scenario {scenario['key']!r} depends on itself")

        cls._validate_acyclic_dependencies(scenarios)
        inventory_name = data.get("inventory")
        if not isinstance(inventory_name, str) or not inventory_name.strip():
            raise ValueError(f"{path}: 'inventory' must name a relative Excel workbook")
        if Path(inventory_name).is_absolute():
            raise ValueError(f"{path}: 'inventory' must be relative to the catalog")
        inventory = CaseInventory.load(path.parent / inventory_name)
        unknown_ids = {scenario["test_id"] for scenario in scenarios} - inventory.by_id.keys()
        if unknown_ids:
            raise ValueError(f"{path}: scenario IDs missing from inventory: {sorted(unknown_ids)}")
        return cls(path, scenarios, inventory)

    @staticmethod
    def _validate_acyclic_dependencies(scenarios: list[dict[str, Any]]) -> None:
        dependencies = {
            scenario["key"]: set(scenario["depends_on"])
            for scenario in scenarios
        }
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(key: str) -> None:
            if key in visiting:
                raise ValueError(f"Scenario dependency cycle detected at {key!r}")
            if key in visited:
                return
            visiting.add(key)
            for dependency in dependencies[key]:
                visit(dependency)
            visiting.remove(key)
            visited.add(key)

        for key in dependencies:
            visit(key)
