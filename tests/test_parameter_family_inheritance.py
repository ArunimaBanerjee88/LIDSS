from pathlib import Path

import yaml

from src.ai_intelligence.recent_data_discovery import (
    _recent_metric,
    _rule_for,
    _selected_metrics,
)
from src.extraction.parameter_registry import ParameterRegistry
from src.ingestion.nic_parser import NICParser


REGISTRY_PATH = Path(__file__).resolve().parents[1] / "config" / "parameter_registry.yaml"


def _reset_registry_cache():
    ParameterRegistry._yaml_families = None


def test_manufacturing_is_the_unchanged_shared_parameter_parent():
    payload = yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8"))
    families = payload["parameter_families"]
    manufacturing = families["manufacturing"]

    assert "inherits" not in manufacturing
    assert len(manufacturing["categories"]) == 6
    assert sum(len(category["parameters"]) for category in manufacturing["categories"]) == 79
    assert all(
        family.get("inherits") == "manufacturing"
        for name, family in families.items()
        if name != "manufacturing"
    )
    assert payload["metadata"]["total_parameters"] == sum(
        len(category.get("parameters", []))
        for family in families.values()
        for category in family.get("categories", [])
    )


def test_non_manufacturing_family_resolves_shared_and_unique_metrics():
    _reset_registry_cache()
    education = ParameterRegistry.discover_parameters_for_nic("85")
    codes = {metric.metric_code for metric in education}

    assert "LOG-CMP-001" in codes
    assert "LOG-AIR-001-1" in codes
    assert "UTL-ELE-001-1" in codes
    assert "MAN-SUP-005" in codes
    assert "EDU-UNI-001" in codes
    assert "EDU-NAAC-001" in codes
    assert "EDU-AIR-001" not in codes
    assert len(codes) == len(education)


def test_verified_duplicate_sector_leaves_are_removed_in_favour_of_shared_metrics():
    _reset_registry_cache()
    energy_codes = {
        metric.metric_code
        for metric in ParameterRegistry.discover_parameters_for_nic("35")
    }
    assert {"UTL-ELE-001-1", "UTL-ELE-001-9", "UTL-ELE-001-13"} <= energy_codes
    assert not {"ENG-CAP-001", "ENG-ATC-001", "ENG-REN-001"} & energy_codes
    assert {"ENG-GRD-001", "ENG-GAS-001", "ENG-PLF-001"} <= energy_codes


def test_all_numeric_nic_families_are_routed_to_their_registry_family():
    expected = {
        "46": "trade", "55": "hospitality", "59": "media",
        "65": "finance", "68": "realestate", "71": "professional",
        "78": "admin", "84": "government", "91": "arts",
        "95": "services", "97": "households", "99": "extraterritorial",
    }
    assert {
        code: NICParser.detect_sector_family(code)
        for code in expected
    } == expected


def test_agent1_manual_discovery_can_select_inherited_source_backed_metrics():
    _reset_registry_cache()
    selected = _selected_metrics("85", ["LOG-CMP-001-1", "MAN-SUP-005"])
    by_code = {metric.metric_code: metric for metric in selected}

    assert set(by_code) == {"LOG-CMP-001-1"}  # Excel metrics bypass AI discovery
    assert all(metric.source_configured for metric in selected)

    assert "MAN-SUP-005" not in by_code
