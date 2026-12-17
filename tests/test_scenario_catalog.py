from pathlib import Path

from utils.scenario_catalog import ScenarioCatalog


SCENARIO_DIRECTORY = Path(__file__).resolve().parents[1] / "test_data" / "scenarios"


def test_all_feature_scenario_catalogs_are_valid():
    catalog_paths = sorted(SCENARIO_DIRECTORY.glob("*.json"))
    assert catalog_paths, f"No feature scenario catalogs found in {SCENARIO_DIRECTORY}"

    for catalog_path in catalog_paths:
        catalog = ScenarioCatalog.load(catalog_path)
        assert catalog.scenarios
        assert catalog.case_keys
        assert set(catalog.dependencies) == catalog.case_keys
