"""Discover newly published major-port container traffic using local Qwen and cited official reports."""
from __future__ import annotations

import json
import re
from datetime import date

from src.ai_intelligence.ollama_service import ask_local_llm
from src.ai_intelligence.agent1_discovery import finish_audit, official_url, search_official, start_audit
from src.ai_intelligence.recovery_agent import ExtractionRecoveryAgent
from src.database import get_extracted_values
from src.extraction.extraction_agent import ExtractionAgent
from src.extraction.gis.gis_extractor_fixed_latest import GISExtractor
from src.extraction.parameter_registry import global_parameter_registry
from src.models import ExtractedMetricValue

OFFICIAL_HOSTS = ("shipmin.gov.in", "ipa.nic.in", "ports.gov.in")


def metric_code(year: int) -> str:
    return f"LOG-CMP-001-FY{year}"


def _official(url: str) -> bool:
    return official_url(url, OFFICIAL_HOSTS)


def _port_aliases(port: str) -> set[str]:
    names = {port.strip()}
    names.update(match.strip() for match in re.findall(r"\(([^)]+)\)", port))
    names.add(re.sub(r"\([^)]*\)", "", port).strip())
    names.update(re.sub(r"\bPort\b", "", name, flags=re.I).strip() for name in list(names))
    return {name for name in names if len(name) >= 5}


def _evidence_window(text: str, port: str, year: int) -> str:
    """Keep report headings and the port's nearby table rows within Qwen's context."""
    compact = re.sub(r"\s+", " ", text)
    heading = compact[:1800]
    terms = {name.lower() for name in _port_aliases(port)}
    windows = []
    for term in terms:
        for match in list(re.finditer(re.escape(term), compact, re.I))[:24]:
            start, end = max(0, match.start() - 1100), min(len(compact), match.end() + 1100)
            windows.append(compact[start:end])
    return f"Report beginning: {heading}\nRelevant excerpts:\n" + "\n---\n".join(windows[:18])[:30000]


def _extract_from_page(page: dict, port: str, year: int) -> dict | None:
    text = page.get("content", "")
    if not re.search(
        rf"\b{year - 1}\s*[-–/]\s*{str(year)[-2:]}\b|\bFY\s*{year}\b|\b{year}\b",
        text, re.I,
    ):
        return None
    excerpt = _evidence_window(text, port, year)
    aliases = _port_aliases(port)
    if not any(alias.lower() in excerpt.lower() for alias in aliases):
        return None
    schema = {
        "type": "object", "properties": {
            "found": {"type": "boolean"},
            "year": {"type": "integer"},
            "port": {"type": "string"},
            "value": {"type": "number"},
            "source_unit": {"type": "string", "enum": ["million TEUs", "thousand TEUs", "TEUs", "unknown"]},
            "row_quote": {"type": "string"},
        }, "required": ["found", "year", "port", "value", "source_unit", "row_quote"],
    }
    prompt = (
        f"Extract container traffic HANDLED in FY ending {year} for major port {port}. "
        "Use only the source excerpt below. Return found=false unless the report explicitly "
        "gives this port's container traffic for this fiscal year and its unit. "
        "Do not use capacity, cargo tonnage, growth rate, another port, or another year. "
        "row_quote must copy a contiguous text span containing the port and numeric value. "
        f"Source URL: {page['url']}\n{excerpt}"
    )
    try:
        answer = json.loads(ask_local_llm(prompt, response_schema=schema))
    except Exception:
        return None
    if not answer.get("found") or answer.get("year") != year:
        return None
    if re.sub(r"\W", "", str(answer.get("port", "")).lower()) not in {
        re.sub(r"\W", "", alias.lower()) for alias in aliases
    }:
        return None
    quote = re.sub(r"\s+", " ", str(answer.get("row_quote", ""))).strip()
    flat = re.sub(r"\s+", " ", text)
    value = answer.get("value")
    if not quote or quote not in flat or not any(alias.lower() in quote.lower() for alias in aliases):
        return None
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
        return None
    numeric_text = quote.replace(",", "")
    value_text = str(int(value)) if float(value).is_integer() else str(value)
    if not re.search(rf"(?<!\d){re.escape(value_text)}(?!\d)", numeric_text):
        return None
    unit = answer.get("source_unit")
    if unit == "unknown" or unit not in {"million TEUs", "thousand TEUs", "TEUs"}:
        return None
    if unit == "million TEUs" and not re.search(r"million\s+teus?|mn\s+teus?", excerpt, re.I):
        return None
    if unit == "thousand TEUs" and not re.search(r"thousand\s+teus?|000\s*teus?", excerpt, re.I):
        return None
    if not re.search(r"\bteus?\b", excerpt, re.I):
        return None
    divisor = {"million TEUs": 1, "thousand TEUs": 1000, "TEUs": 1_000_000}[unit]
    return {"value": value / divisor, "quote": quote[:600], "source_unit": unit}


def discover_port_years(location: str, nic_code: str, project_id: str, through_year: int | None = None) -> dict:
    """Search each eligible FY for the selected location's closest major port."""
    loc = ExtractionAgent._lookup_location_record(location) or {}
    parent = global_parameter_registry.get_metric("LOG-CMP-001", nic_code)
    if parent is None:
        return {"location": location, "port": None, "records": [], "message": "Port metric is unavailable for this sector."}
    # The parent identification row is the port already displayed to the user.
    existing = get_extracted_values([location], project_id=project_id)
    identified = existing[existing["metric_code"] == "LOG-CMP-001"] if not existing.empty else existing
    displayed_port = str(identified.iloc[0]["raw_value"]).strip() if not identified.empty else ""
    if displayed_port.lower() in {"none", "nan", "missing"}:
        displayed_port = ""
    nearest = None
    if not displayed_port and loc.get("level") == "State":
        displayed_port = str(loc.get("nearest_port_name") or "").strip()
    if not displayed_port:
        nearest = GISExtractor.resolve_nearest_major_port(
            location_name=location, state=loc.get("state", ""),
            district=loc.get("district", "") or location, metric=parent, nic_code=nic_code,
        )
    if not displayed_port and not nearest:
        return {"location": location, "port": None, "records": [], "message": "Closest major port could not be resolved."}
    port = displayed_port or nearest["name"]
    agent = ExtractionRecoveryAgent(max_results=12, max_pages=5)
    current_year = date.today().year
    latest = min(through_year or current_year + 1, current_year + 1)
    target_years = [year for year in (current_year, current_year + 1) if year <= latest]
    records = []
    for year in target_years:
        fiscal_label = f"{year - 1}-{str(year)[-2:]}"
        queries = [
            f'site:shipmin.gov.in "Basic Port Statistics" "{fiscal_label}" "container"',
            f'site:shipmin.gov.in "Basic Port Statistics" "{year}" "container"',
            f'site:ipa.nic.in "{port}" "container traffic" "{fiscal_label}"',
            f'site:ipa.nic.in "{port}" "container traffic" "{year}"',
        ]
        code = metric_code(year)
        name = f"Container traffic handled by the port — {fiscal_label} / {year}"
        attempt_id = start_audit(project_id, location, code, name, "Million TEUs", queries)
        try:
            found = search_official(agent, queries, OFFICIAL_HOSTS)
            pages = agent._fetch_pages(found)
        except Exception as exc:
            finish_audit(attempt_id, diagnostic=f"Official source search failed: {type(exc).__name__}")
            continue
        accepted = None
        for page in pages:
            if not _official(page.get("url", "")):
                continue
            extracted = _extract_from_page(page, port, year)
            if not extracted:
                continue
            record = ExtractedMetricValue(
                location_name=location, metric_code=code,
                metric_name=name,
                raw_value=extracted["value"], unit="Million TEUs", year=year,
                source_agency="Ministry of Ports, Shipping and Waterways",
                source_type=page.get("document_type", "Official report"),
                source_document=page.get("title", "Basic Port Statistics"),
                source_url=page["url"], source_page_or_chunk=extracted["quote"],
                confidence_score=0.85, extraction_status="extracted",
                explanation=f"Reporting period {fiscal_label} or calendar {year} container traffic for {port}; original unit: {extracted['source_unit']}.",
                provenance=f"Agent 1 | Closest Major Port: {port} | Qwen extraction from official source",
                nic_code=nic_code, project_id=project_id, recovered_by_agent=True,
                recovery_agent="Agent 1 — Port Year Discovery",
            )
            records.append(record)
            accepted = record
            break
        finish_audit(
            attempt_id, accepted,
            f"Verified {fiscal_label}/{year} container traffic for {port}." if accepted else f"No official {fiscal_label}/{year} port-specific container traffic value verified for {port}.",
            [{"url": item["url"], "title": item.get("title", "")} for item in found],
        )
    return {
        "location": location, "port": port,
        "records": records,
        "message": f"Found {len(records)} newly published fiscal year(s) for {port}." if records else f"No verified newer container traffic report found for {port}.",
    }
