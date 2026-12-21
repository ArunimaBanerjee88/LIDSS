"""Agent 1 research for cited, future port and airport capacity expansion facts."""
from __future__ import annotations

import json
import re
from datetime import date

from src.ai_intelligence.agent1_discovery import finish_audit, official_url, search_official, start_audit
from src.ai_intelligence.ollama_service import ask_local_llm
from src.ai_intelligence.port_year_discovery import _port_aliases
from src.ai_intelligence.recovery_agent import ExtractionRecoveryAgent
from src.database import get_extracted_values
from src.extraction.extraction_agent import ExtractionAgent
from src.extraction.gis.gis_extractor_fixed_latest import GISExtractor
from src.extraction.parameter_registry import global_parameter_registry
from src.models import ExtractedMetricValue

CAPACITY_METRICS = {
    "port": ("LOG-CMP-001", "LOG-CMP-001-EXP", "Planned Capacity Expansion — Port"),
    "airport": ("LOG-AIR-001", "LOG-AIR-001-10", "Planned Capacity Expansion"),
}
SOURCE_HOSTS = {
    "port": ("shipmin.gov.in", "ipa.nic.in", "pib.gov.in", "gov.in", "nic.in"),
    "airport": ("aai.aero", "civilaviation.gov.in", "pib.gov.in", "gov.in", "nic.in"),
}
UNIT_PATTERNS = {
    "%": r"%|\bpercent\b|\bper\s+cent\b",
    "million tonnes/year": r"\b(?:mm?tpa|million\s+(?:metric\s+)?tonnes?\s+(?:per\s+annum|per\s+year|/\s*year))\b",
    "million TEUs/year": r"\b(?:million\s+teus?|mteus?)\b",
    "million passengers/year": r"\b(?:mppa|million\s+passengers?\s+(?:per\s+annum|per\s+year|/\s*year))\b",
}


def _aliases(name: str, kind: str) -> set[str]:
    if kind == "port":
        return _port_aliases(name)
    names = {name, re.sub(r"\([^)]*\)", "", name).strip()}
    names.update(re.findall(r"\(([^)]+)\)", name))
    names.update(re.sub(r"\bIntl\b", "International", item, flags=re.I) for item in list(names))
    names.update(item + " Airport" for item in list(names) if "International" in item and "Airport" not in item)
    return {item.strip() for item in names if len(item.strip()) >= 4}


def _number_in(text: str, value: float | int | None) -> bool:
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    val = str(int(value)) if float(value).is_integer() else str(value)
    return bool(re.search(rf"(?<!\d){re.escape(val)}(?!\d)", text.replace(",", "")))


def _extract(page: dict, facility: str, kind: str) -> dict | None:
    text = re.sub(r"\s+", " ", page.get("content", ""))
    aliases = _aliases(facility, kind)
    matches = []
    for alias in aliases:
        for hit in list(re.finditer(re.escape(alias), text, re.I))[:20]:
            matches.append(text[max(0, hit.start() - 700):min(len(text), hit.end() + 1100)])
    if not matches:
        return None
    excerpt = "\n---\n".join(matches[:18])[:28000]
    schema = {
        "type": "object", "properties": {
            "found": {"type": "boolean"}, "facility": {"type": "string"},
            "target_year": {"type": "integer"},
            "unit": {"type": "string", "enum": list(UNIT_PATTERNS)},
            "stated_expansion": {"type": ["number", "null"]},
            "current_capacity": {"type": ["number", "null"]},
            "future_capacity": {"type": ["number", "null"]},
            "evidence_quote": {"type": "string"},
        }, "required": ["found", "facility", "target_year", "unit", "stated_expansion", "current_capacity", "future_capacity", "evidence_quote"],
    }
    prompt = (
        f"Agent 1: Find the officially PLANNED capacity EXPANSION for {kind} {facility}. "
        "Return found=false unless the source explicitly names this facility, a future target year, "
        "and either a stated expansion amount/percentage or both current and future capacity in the same unit. "
        "Do not treat current capacity, actual traffic, project budget or a different facility as expansion. "
        "Copy one contiguous evidence_quote containing facility, numbers, unit and target year. "
        "Use null for missing numbers. Do not guess. "
        f"Source: {page['url']}\nEvidence:\n{excerpt}"
    )
    try:
        result = json.loads(ask_local_llm(prompt, response_schema=schema))
    except Exception:
        return None
    if not result.get("found"):
        return None
    quote = re.sub(r"\s+", " ", str(result.get("evidence_quote", ""))).strip()
    named_facility = re.sub(r"\W", "", str(result.get("facility", "")).lower())
    if named_facility not in {re.sub(r"\W", "", alias.lower()) for alias in aliases}:
        return None
    year = result.get("target_year")
    unit = result.get("unit")
    if not isinstance(year, int) or isinstance(year, bool) or year < date.today().year or year > date.today().year + 30:
        return None
    if not quote or len(quote) > 900 or quote not in text or not re.search(rf"(?<!\d){year}(?!\d)", quote):
        return None
    if not any(alias.lower() in quote.lower() for alias in aliases):
        return None
    if unit not in UNIT_PATTERNS or not re.search(UNIT_PATTERNS[unit], quote, re.I):
        return None
    stated, current, future = (result.get(key) for key in ("stated_expansion", "current_capacity", "future_capacity"))
    capacity_unit = unit
    if (_number_in(quote, current) and _number_in(quote, future) and current > 0
          and future >= current and unit != "%" and re.search(r"\bfrom\b.*\bto\b", quote, re.I)):
        increase = future - current
        value = 100.0 * increase / current
        evidence_math = f"Current capacity: {current}; planned capacity: {future}; increase: {increase} {capacity_unit}; increase percentage: {value:.2f}%"
        unit = "%"
    elif (_number_in(quote, stated) and stated >= 0
            and re.search(r"\b(?:expansion|additional|increment|increase\s+by|augment)\b", quote, re.I)):
        value = float(stated)
        evidence_math = "Explicit expansion stated in source"
        if unit != "%":
            evidence_math += f": {value} {unit}; percentage unavailable because no verified baseline was found"
        else:
            evidence_math += f": {value}%; absolute capacity increase unavailable without a verified baseline"
    else:
        return None
    return {"value": value, "unit": unit, "year": year, "quote": quote[:900], "math": evidence_math}


def _facility(location: str, project_id: str, nic_code: str, kind: str) -> str:
    parent_code = CAPACITY_METRICS[kind][0]
    existing = get_extracted_values([location], project_id=project_id)
    identified = existing[existing["metric_code"] == parent_code] if not existing.empty else existing
    if not identified.empty:
        value = str(identified.iloc[0]["raw_value"] or "").strip()
        if value.lower() not in {"none", "nan", "missing"}:
            return value
    loc = ExtractionAgent._lookup_location_record(location) or {}
    if kind == "port" and loc.get("level") == "State":
        return str(loc.get("nearest_port_name") or "").strip()
    parent = global_parameter_registry.get_metric(parent_code, nic_code)
    if parent is None:
        return ""
    resolver = GISExtractor.resolve_nearest_major_port if kind == "port" else GISExtractor.resolve_nearest_airport
    found = resolver(location_name=location, state=loc.get("state", ""),
                     district=loc.get("district", "") or location, metric=parent, nic_code=nic_code)
    return str((found or {}).get("name") or "").strip()


def discover_capacity(location: str, project_id: str, nic_code: str, kind: str) -> dict:
    """One facility, one result; missing evidence stays missing and is audited."""
    if kind not in CAPACITY_METRICS:
        raise ValueError(f"Unknown facility type: {kind}")
    _, code, name = CAPACITY_METRICS[kind]
    facility = _facility(location, project_id, nic_code, kind)
    if not facility:
        return {"location": location, "kind": kind, "facility": None, "record": None,
                "message": "Selected facility could not be identified."}
    queries = [
        f'"{facility}" planned capacity expansion target year site:gov.in',
        f'"{facility}" expansion current future capacity official {kind}',
        f'"{facility}" capacity master plan {kind} site:{"shipmin.gov.in" if kind == "port" else "aai.aero"}',
    ]
    attempt_id = start_audit(project_id, location, code, name, "Capacity expansion", queries)
    agent = ExtractionRecoveryAgent(max_results=12, max_pages=6)
    try:
        found = search_official(agent, queries, SOURCE_HOSTS[kind])
        pages = agent._fetch_pages(found)
    except Exception as exc:
        finish_audit(attempt_id, diagnostic=f"Official source search failed: {type(exc).__name__}")
        return {"location": location, "kind": kind, "facility": facility, "record": None,
                "message": "Official source search failed."}
    candidates = []
    for page in pages:
        if not official_url(page.get("url", ""), SOURCE_HOSTS[kind]):
            continue
        fact = _extract(page, facility, kind)
        if fact:
            candidates.append((fact, page))
    # A single existing metric row represents the earliest future milestone.
    # Conflicting values or dimensions for that year are not silently resolved.
    record = None
    diagnostic = f"No cited planned expansion with facility, target year and capacity number verified for {facility}."
    if candidates:
        target_year = min(fact["year"] for fact, _ in candidates)
        same_year = [(fact, page) for fact, page in candidates if fact["year"] == target_year]
        distinct = {(fact["unit"], round(fact["value"], 6)) for fact, _ in same_year}
        if len(distinct) == 1:
            fact, page = same_year[0]
            diagnostic = f"Verified earliest future expansion milestone for {facility}, target {target_year}."
        else:
            fact, page = None, None
            diagnostic = f"Conflicting official expansion values or units for {facility}, target {target_year}; no value accepted."
    else:
        fact, page = None, None
    if fact is not None:
        record = ExtractedMetricValue(
            location_name=location, metric_code=code, metric_name=name,
            raw_value=fact["value"], unit=fact["unit"], year=fact["year"],
            source_agency="Official facility / government publication",
            source_type=page.get("document_type", "Official publication"),
            source_document=page.get("title") or page["url"], source_url=page["url"],
            source_page_or_chunk=fact["quote"], confidence_score=0.85,
            extraction_status="extracted",
            explanation=f"{facility}; earliest verified future target year {fact['year']}; {fact['math']}.",
            provenance=f"Agent 1 | Planned capacity expansion | {kind}: {facility}",
            nic_code=nic_code, project_id=project_id, recovered_by_agent=True,
            recovery_agent="Agent 1 — Capacity Discovery",
        )
    finish_audit(
        attempt_id, record, diagnostic,
        [{"url": item["url"], "title": item.get("title", "")} for item in found],
    )
    return {"location": location, "kind": kind, "facility": facility, "record": record,
            "message": diagnostic}
