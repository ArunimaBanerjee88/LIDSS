import json
from unittest.mock import patch

import pandas as pd

from src.ai_intelligence.port_year_discovery import (
    _extract_from_page, _port_aliases, discover_port_years, metric_code,
)


def test_qwen_port_year_requires_verbatim_official_row():
    page = {
        "url": "https://shipmin.gov.in/sites/default/files/bps-2025-26.pdf",
        "content": "Basic Port Statistics 2025-26 Table 9 Container traffic handled (million TEUs) Mumbai Port 5.25",
    }
    answer = {
        "found": True, "year": 2026, "port": "Mumbai Port", "value": 5.25,
        "source_unit": "million TEUs", "row_quote": "Mumbai Port 5.25",
    }
    with patch("src.ai_intelligence.port_year_discovery.ask_local_llm", side_effect=lambda *args, **kwargs: json.dumps(answer)):
        assert _extract_from_page(page, "Mumbai Port", 2026)["value"] == 5.25
        assert _extract_from_page(page, "Mumbai Port", 2027) is None
        assert _extract_from_page(page, "Chennai Port", 2026) is None
        answer["row_quote"] = "Mumbai Port 9.99"
        assert _extract_from_page(page, "Mumbai Port", 2026) is None
    assert metric_code(2027) == "LOG-CMP-001-FY2027"
    assert "Kandla" in _port_aliases("Deendayal Port (Kandla)")


def test_state_uses_displayed_port_without_district_resolution():
    class EmptySearch:
        def __init__(self, **kwargs):
            pass

        def _search_bing(self, query):
            return []

        def _search_duckduckgo(self, query):
            return []

        def _fetch_pages(self, results):
            return []

    with patch("src.ai_intelligence.port_year_discovery.ExtractionRecoveryAgent", EmptySearch), \
         patch("src.ai_intelligence.port_year_discovery.ExtractionAgent._lookup_location_record", return_value={
             "state": "Gujarat", "level": "State", "nearest_port_name": "Deendayal Port (Kandla)"
         }), \
         patch("src.ai_intelligence.port_year_discovery.global_parameter_registry.get_metric", return_value=object()), \
         patch("src.ai_intelligence.port_year_discovery.get_extracted_values", return_value=pd.DataFrame()), \
         patch("src.ai_intelligence.port_year_discovery.start_audit", return_value="attempt"), \
         patch("src.ai_intelligence.port_year_discovery.finish_audit"), \
         patch("src.ai_intelligence.port_year_discovery.GISExtractor.resolve_nearest_major_port") as resolver:
        result = discover_port_years("Gujarat", "C", "project", through_year=2026)
    assert result["port"] == "Deendayal Port (Kandla)"
    resolver.assert_not_called()
