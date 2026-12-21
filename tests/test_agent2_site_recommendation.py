import json
from datetime import date
from unittest.mock import patch

from src.ai_intelligence.site_recommendation_agent import (
    _extract_page_candidates,
    _official_url,
)


def _source_and_payload():
    current_year = date.today().year
    listing = (
        "Government Industrial Authority lists Alpha Chemical Park Project at "
        "Alpha Chemical Park in Winner District, Test State."
    )
    area = "Alpha Chemical Park has 100 hectares of available land in Winner District."
    approval = (
        "Approval Order A-1 approved Alpha Chemical Park by "
        "Test State Environment Authority."
    )
    availability = (
        f"As of {current_year}, Alpha Chemical Park has 100 hectares of available land."
    )
    suitability = (
        "Alpha Chemical Park permits Chemicals manufacturing units in Winner District."
    )
    page = {
        "url": "https://industry.test.gov.in/land-bank",
        "title": "Official industrial land bank",
        "document_type": "HTML webpage",
        "content": " ".join((listing, area, approval, availability, suitability)),
    }
    payload = {
        "candidates": [{
            "site_name": "Alpha Chemical Park",
            "project_name": "Alpha Chemical Park Project",
            "site_type": "Industrial park",
            "state": "Test State",
            "district": "Winner District",
            "area_value": 100,
            "area_unit": "hectare",
            "area_basis": "available_land",
            "naming_authority": "Government Industrial Authority",
            "approval_authority": "Test State Environment Authority",
            "approval_reference": "Approval Order A-1",
            "availability_status": "officially_available",
            "availability_as_of": str(current_year),
            "listing_quote": listing,
            "area_quote": area,
            "approval_quote": approval,
            "availability_quote": availability,
            "sector_suitability_quote": suitability,
            "why_suitable": "Model-generated wording must not be trusted.",
        }]
    }
    return page, payload


def test_agent2_accepts_a_cited_possible_official_listing_without_recommending_land():
    page, payload = _source_and_payload()
    with patch(
        "src.ai_intelligence.site_recommendation_agent.ask_local_llm",
        return_value=json.dumps(payload),
    ):
        candidates = _extract_page_candidates(
            page, "Winner District", "District", "Test State",
            "Winner District", "Chemicals manufacturing", "20",
        )
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate["listing_verified"] is True
    assert candidate["sector_suitability_verified"] is True
    assert candidate["source"]["url"] == page["url"]


def test_agent2_does_not_require_area_or_current_availability_for_a_possible_listing():
    page, payload = _source_and_payload()
    payload["candidates"][0]["area_value"] = None
    payload["candidates"][0]["availability_status"] = "not_verified"
    with patch(
        "src.ai_intelligence.site_recommendation_agent.ask_local_llm",
        return_value=json.dumps(payload),
    ):
        candidates = _extract_page_candidates(
            page, "Winner District", "District", "Test State",
            "Winner District", "Chemicals manufacturing", "20",
        )
    assert len(candidates) == 1
    assert candidates[0]["listing_verified"] is True


def test_agent2_rejects_nonofficial_or_insecure_sources():
    assert _official_url("https://industry.example.gov.in/project") is True
    assert _official_url("http://industry.example.gov.in/project") is False
    assert _official_url("https://commercial-example.com/project") is False
