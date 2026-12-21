import json
from datetime import date
from unittest.mock import patch

from src.ai_intelligence.capacity_expansion import _extract, discover_capacity


def test_capacity_requires_cited_facility_value_unit_and_future_year():
    year = date.today().year + 4
    quote = f"Chennai Port planned capacity expansion 30% by {year}"
    page = {"url": "https://shipmin.gov.in/report", "content": f"Official plan. {quote}."}
    answer = {"found": True, "facility": "Chennai Port", "target_year": year,
              "unit": "%", "stated_expansion": 30, "current_capacity": None,
              "future_capacity": None, "evidence_quote": quote}
    with patch("src.ai_intelligence.capacity_expansion.ask_local_llm", side_effect=lambda *a, **k: json.dumps(answer)):
        assert _extract(page, "Chennai Port", "port")["value"] == 30
        answer["evidence_quote"] = quote.replace("30%", "40%")
        assert _extract(page, "Chennai Port", "port") is None
        answer["evidence_quote"] = quote.replace("Chennai Port", "Mumbai Port")
        assert _extract(page, "Chennai Port", "port") is None


def test_capacity_percent_is_calculated_from_cited_current_and_future_values():
    year = date.today().year + 4
    quote = f"Kempegowda International Airport capacity from 30 million passengers per annum to 50 million passengers per annum by {year}"
    page = {"url": "https://aai.aero/report", "content": quote}
    answer = {"found": True, "facility": "Kempegowda International Airport", "target_year": year,
              "unit": "million passengers/year", "stated_expansion": None,
              "current_capacity": 30, "future_capacity": 50, "evidence_quote": quote}
    with patch("src.ai_intelligence.capacity_expansion.ask_local_llm", return_value=json.dumps(answer)):
        found = _extract(page, "Kempegowda Intl (BLR)", "airport")
    assert found["unit"] == "%"
    assert round(found["value"], 2) == 66.67


def test_conflicting_official_values_are_not_accepted():
    year = date.today().year + 4
    pages = [{"url": f"https://shipmin.gov.in/report-{i}", "title": f"Report {i}", "content": "evidence"}
             for i in (1, 2)]

    class PagesAgent:
        def __init__(self, **kwargs):
            pass

        def _fetch_pages(self, found):
            return pages

    facts = [
        {"value": 30, "unit": "%", "year": year, "quote": "Chennai Port expansion 30%", "math": "stated"},
        {"value": 40, "unit": "%", "year": year, "quote": "Chennai Port expansion 40%", "math": "stated"},
    ]
    with patch("src.ai_intelligence.capacity_expansion._facility", return_value="Chennai Port"), \
         patch("src.ai_intelligence.capacity_expansion.start_audit", return_value="attempt"), \
         patch("src.ai_intelligence.capacity_expansion.finish_audit") as audit, \
         patch("src.ai_intelligence.capacity_expansion.ExtractionRecoveryAgent", PagesAgent), \
         patch("src.ai_intelligence.capacity_expansion.search_official", return_value=pages), \
         patch("src.ai_intelligence.capacity_expansion._extract", side_effect=facts):
        result = discover_capacity("Chennai", "project", "C", "port")
    assert result["record"] is None
    assert "Conflicting" in result["message"]
    assert audit.call_args.args[1] is None
