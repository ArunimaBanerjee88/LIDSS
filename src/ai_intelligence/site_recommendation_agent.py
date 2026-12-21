"""Agent 2: verified possible industrial-location listings for the ranked winner.

This agent does not claim that land is empty, available, approved, or allotted.
It shows only possible industrial/manufacturing locations explicitly listed in
official sources, with links and verbatim evidence for the user to verify.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime, timezone
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse

from src.ai_intelligence.ollama_service import ask_local_llm
from src.ai_intelligence.recovery_agent import ExtractionRecoveryAgent
from src.database import create_agent2_search, update_agent2_search


ProgressCallback = Optional[Callable[[str, Dict[str, Any]], None]]
OFFICIAL_HOST_SUFFIXES = ("gov.in", "nic.in", "gov", "investindia.gov.in")
SECTOR_STOPWORDS = {
    "industry", "industries", "manufacturing", "sector", "products", "product",
    "and", "the", "for", "division", "class", "other", "activities", "of",
}


def _compact(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _normalize(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _compact(value).lower()).strip()


def _aliases(value: str) -> set[str]:
    names = {_compact(value)}
    lowered = value.lower()
    if "bengaluru" in lowered:
        names.add(re.sub("bengaluru", "bangalore", value, flags=re.IGNORECASE))
    if "bangalore" in lowered:
        names.add(re.sub("bangalore", "bengaluru", value, flags=re.IGNORECASE))
    return {name for name in names if name}


def _official_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").rstrip(".").lower()
        return parsed.scheme == "https" and any(
            host == suffix or host.endswith("." + suffix)
            for suffix in OFFICIAL_HOST_SUFFIXES
        )
    except ValueError:
        return False


def _quote_in_source(quote: str, source_text: str) -> bool:
    quote = _compact(quote)
    return bool(quote) and quote in _compact(source_text)


def _number_in_quote(value: Any, quote: str) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return False
    number = str(int(value)) if float(value).is_integer() else str(value)
    return bool(re.search(rf"(?<!\d){re.escape(number)}(?!\d)", quote.replace(",", "")))


def _year_from_text(value: str) -> Optional[int]:
    match = re.search(r"\b(20\d{2})\b", value or "")
    return int(match.group(1)) if match else None


def _focus_source(text: str, geography: str, sector_name: str) -> str:
    """Keep page headings and evidence windows near geography/industrial terms."""
    compact = _compact(text)
    if len(compact) <= 30000:
        return compact
    terms = list(_aliases(geography))
    sector_tokens = [
        token for token in _normalize(sector_name).split()
        if len(token) >= 4 and token not in SECTOR_STOPWORDS
    ][:6]
    terms.extend(sector_tokens)
    terms.extend(["industrial park", "industrial area", "land bank", "available land"])
    windows: List[str] = [compact[:2500]]
    seen = set()
    for term in terms:
        for match in list(re.finditer(re.escape(term), compact, re.IGNORECASE))[:12]:
            start, end = max(0, match.start() - 900), min(len(compact), match.end() + 1500)
            key = start // 400
            if key not in seen:
                seen.add(key)
                windows.append(compact[start:end])
    return "\n---\n".join(windows)[:32000]


def _candidate_schema() -> Dict[str, Any]:
    item = {
        "type": "object",
        "properties": {
            "site_name": {"type": "string"},
            "project_name": {"type": "string"},
            "site_type": {"type": "string"},
            "state": {"type": "string"},
            "district": {"type": "string"},
            "naming_authority": {"type": "string"},
            "listing_quote": {"type": "string"},
            "sector_suitability_quote": {"type": "string"},
        },
        "required": [
            "site_name", "project_name", "site_type", "state", "district",
            "naming_authority", "listing_quote", "sector_suitability_quote",
        ],
    }
    return {
        "type": "object",
        "properties": {"candidates": {"type": "array", "items": item}},
        "required": ["candidates"],
    }


def _extract_page_candidates(
    page: Dict[str, str], geography: str, geography_level: str,
    state_name: str, district_name: str, sector_name: str, nic_code: str,
) -> List[Dict[str, Any]]:
    source_text = page.get("content", "")
    focused = _focus_source(source_text, geography, sector_name)
    if not any(alias.lower() in focused.lower() for alias in _aliases(geography)):
        return []
    prompt = f"""
You are Agent 2, an evidence-only official-listing extractor.
The ranking engine selected {geography} at {geography_level} level.
The proposed industry is {sector_name}; NIC code: {nic_code or 'not supplied'}.

Extract only possible industrial areas, estates, parks, allotment/land-bank listings,
or manufacturing locations explicitly located inside the selected geography.
Each returned listing must have a contiguous, verbatim listing_quote from this source.
Do not infer that land is empty, vacant, available, approved, allotted, or suitable.
Do not extract area, square kilometres, plot dimensions, or an exact proposed site.
sector_suitability_quote is optional: use it only when the source explicitly mentions
the proposed industry or a relevant manufacturing use; otherwise return an empty string.
Do not return projects outside {geography}. Do not invent names, authorities, dates,
availability, approvals, reasons, or locations. Return an empty candidates array when
the source does not explicitly list a possible location in the selected geography.

Source URL: {page.get('url', '')}
Source title: {page.get('title', '')}
Source evidence:
{focused}
""".strip()
    try:
        payload = json.loads(ask_local_llm(
            prompt, response_schema=_candidate_schema(), caller="Agent 2",
        ))
    except Exception:
        return []
    accepted: List[Dict[str, Any]] = []
    for raw in payload.get("candidates", [])[:8]:
        candidate = _validate_candidate(
            raw, source_text, page, geography, geography_level,
            state_name, district_name, sector_name,
        )
        if candidate:
            accepted.append(candidate)
    return accepted


def _validate_candidate(
    raw: Dict[str, Any], source_text: str, page: Dict[str, str],
    geography: str, geography_level: str, state_name: str,
    district_name: str, sector_name: str,
) -> Optional[Dict[str, Any]]:
    """Independently validate Qwen's candidate against exact source text."""
    site_name = _compact(raw.get("site_name"))
    project_name = _compact(raw.get("project_name"))
    listing_quote = _compact(raw.get("listing_quote"))
    if not site_name or not project_name:
        return None
    if not _quote_in_source(listing_quote, source_text):
        return None
    if _normalize(site_name) not in _normalize(listing_quote):
        return None
    if _normalize(project_name) not in _normalize(listing_quote):
        return None
    geo_aliases = {_normalize(alias) for alias in _aliases(geography)}
    all_quotes = " ".join(_compact(raw.get(key)) for key in (
        "listing_quote", "sector_suitability_quote",
    ))
    if not any(alias in _normalize(all_quotes) for alias in geo_aliases):
        return None
    if geography_level.lower() == "district" and district_name:
        district_aliases = {_normalize(alias) for alias in _aliases(district_name)}
        if not any(alias in _normalize(all_quotes) for alias in district_aliases):
            return None
    elif state_name and _normalize(state_name) not in _normalize(all_quotes):
        return None

    naming_authority = _compact(raw.get("naming_authority"))
    authority_verified = bool(
        naming_authority and _normalize(naming_authority) in _normalize(listing_quote)
    )
    suitability_quote = _compact(raw.get("sector_suitability_quote"))
    sector_tokens = [
        token for token in _normalize(sector_name).split()
        if len(token) >= 4 and token not in SECTOR_STOPWORDS
    ]
    sector_verified = bool(
        suitability_quote and _quote_in_source(suitability_quote, source_text)
        and _normalize(site_name) in _normalize(suitability_quote)
        and sector_tokens
        and any(token in _normalize(suitability_quote) for token in sector_tokens)
    )

    return {
        "site_name": site_name,
        "project_name": project_name,
        "site_type": _compact(raw.get("site_type")),
        "state": _compact(raw.get("state")) or state_name,
        "district": _compact(raw.get("district")) or district_name,
        "naming_authority": naming_authority,
        "authority_verified": authority_verified,
        "sector_suitability_verified": sector_verified,
        "listing_verified": True,
        "source": {
            "url": page.get("url", ""),
            "title": page.get("title", "") or page.get("url", ""),
            "document_type": page.get("document_type", "Official publication"),
        },
        "evidence": {
            "listing": listing_quote,
            "sector_suitability": suitability_quote if sector_verified else "",
        },
    }


class SiteRecommendationAgent:
    """Research officially listed industrial land inside the verified winner."""

    def __init__(self, search_agent: Optional[ExtractionRecoveryAgent] = None):
        self.search_agent = search_agent or ExtractionRecoveryAgent(max_results=30, max_pages=12)

    @staticmethod
    def build_queries(
        winner_location: str, geography_level: str, state_name: str,
        sector_name: str, nic_code: str,
    ) -> List[str]:
        geography = f'"{winner_location}"'
        sector = f'"{sector_name}"' if sector_name else "industrial"
        state = f'"{state_name}"' if state_name and state_name != winner_location else ""
        queries = [
            f"{geography} {state} industrial area estate park manufacturing site:gov.in",
            f"{geography} {state} industrial allotment land bank site:gov.in",
            f"{geography} {state} industrial estate allotment site:nic.in",
            f"{geography} {state} {sector} manufacturing industrial area site:gov.in",
            f"{geography} {state} {sector} manufacturing site:investindia.gov.in",
            f"{geography} {state} industrial location site:indiaindustriallandbank.gov.in",
        ]
        if nic_code:
            queries.append(f'{geography} {state} "NIC {nic_code}" industrial land site:gov.in')
        return [re.sub(r"\s+", " ", query).strip() for query in queries]

    def _search_official(self, queries: List[str], progress: ProgressCallback) -> List[Dict[str, str]]:
        found: Dict[str, Dict[str, str]] = {}
        for index, query in enumerate(queries, 1):
            if progress:
                progress("search_query", {"query": query, "index": index, "total": len(queries)})
            results = self.search_agent._search_bing(query) + self.search_agent._search_duckduckgo(query)
            for item in results:
                url = str(item.get("url") or "").strip()
                if _official_url(url):
                    found.setdefault(url.split("#", 1)[0], {**item, "url": url.split("#", 1)[0]})
        return list(found.values())[:30]

    def research(
        self, *, project_id: str, winner_location: str, geography_level: str,
        state_name: str, district_name: str, sector_name: str, nic_code: str,
        progress: ProgressCallback = None,
    ) -> Dict[str, Any]:
        attempt_id = str(uuid.uuid4())
        started_at = datetime.now(timezone.utc).isoformat()
        queries = self.build_queries(
            winner_location, geography_level, state_name, sector_name, nic_code,
        )
        create_agent2_search({
            "attempt_id": attempt_id, "project_id": project_id,
            "winner_location": winner_location, "geography_level": geography_level,
            "sector_name": sector_name, "nic_code": nic_code,
            "status": "SEARCHING", "search_queries": queries,
            "started_at": started_at,
        })
        sources: List[Dict[str, str]] = []
        try:
            if progress:
                progress("discovery_start", {"attempt_id": attempt_id, "queries": queries})
            sources = self._search_official(queries, progress)
            if progress:
                progress("sources_found", {
                    "count": len(sources),
                    "sources": [{"title": item.get("title", ""), "url": item["url"]} for item in sources],
                })
            pages = self.search_agent._fetch_pages(sources)
            if progress:
                progress("documents_fetched", {"count": len(pages)})
            candidates: List[Dict[str, Any]] = []
            for index, page in enumerate(pages, 1):
                if not _official_url(page.get("url", "")):
                    continue
                if progress:
                    progress("qwen_extracting", {
                        "index": index, "total": len(pages),
                        "title": page.get("title", ""), "url": page.get("url", ""),
                    })
                candidates.extend(_extract_page_candidates(
                    page, winner_location, geography_level, state_name,
                    district_name, sector_name, nic_code,
                ))
            deduplicated: Dict[str, Dict[str, Any]] = {}
            for candidate in candidates:
                key = _normalize(candidate["site_name"] + " " + candidate["project_name"])
                current = deduplicated.get(key)
                if current is None or (
                    candidate["sector_suitability_verified"] and not current["sector_suitability_verified"]
                ):
                    deduplicated[key] = candidate
            candidates = sorted(
                deduplicated.values(),
                key=lambda item: (
                    not item["sector_suitability_verified"],
                    not item["authority_verified"], item["site_name"].lower(),
                ),
            )
            result = {
                "attempt_id": attempt_id,
                "winner_location": winner_location,
                "geography_level": geography_level,
                "sector_name": sector_name,
                "nic_code": nic_code,
                # Agent 2 lists possible official locations; it does not choose
                # a plot, assert availability, or make an exact-site recommendation.
                "recommended_site": None,
                "candidates": candidates,
                "verified_sources": [
                    {"title": item.get("title", "") or item["url"], "url": item["url"]}
                    for item in sources
                ],
                "source_count": len(sources),
                "document_count": len(pages),
                "decision": "possible_locations_listed" if candidates else "official_sources_listed_no_location_extract",
                "decision_reason": (
                    "These are possible industrial/manufacturing locations explicitly listed in official sources. "
                    "They are not plot recommendations, availability claims, or allotment confirmations."
                    if candidates else
                    "No possible location could be extracted with a verifiable quotation. The official sources searched are listed below."
                ),
                "completed_at": datetime.now(timezone.utc).isoformat(),
            }
            status = "COMPLETED" if candidates else "NO_VERIFIED_LOCATIONS"
            update_agent2_search(attempt_id, {
                "status": status, "result": result, "search_queries": queries,
                "discovered_sources": [
                    {"title": item.get("title", ""), "url": item["url"]} for item in sources
                ],
                "diagnostic": result["decision_reason"],
                "completed_at": result["completed_at"],
            })
            if progress:
                progress("complete", {"result": result})
            return result
        except Exception as exc:
            completed_at = datetime.now(timezone.utc).isoformat()
            diagnostic = f"Agent 2 failed: {type(exc).__name__}: {str(exc)[:240]}"
            update_agent2_search(attempt_id, {
                "status": "FAILED", "result": {}, "search_queries": queries,
                "discovered_sources": [
                    {"title": item.get("title", ""), "url": item["url"]} for item in sources
                ],
                "diagnostic": diagnostic, "completed_at": completed_at,
            })
            if progress:
                progress("failed", {"message": diagnostic})
            raise


site_recommendation_agent = SiteRecommendationAgent()
