"""Shared official-source discovery and durable audit for proactive Agent 1 research."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

from src.database import create_agent1_attempt, update_agent1_attempt


def official_url(url: str, hosts: tuple[str, ...]) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and any(host == item or host.endswith("." + item) for item in hosts)


def search_official(agent, queries: list[str], hosts: tuple[str, ...], limit: int = 12) -> list[dict]:
    found = {}
    for query in queries:
        for item in agent._search_bing(query) + agent._search_duckduckgo(query):
            url = item.get("url", "")
            if official_url(url, hosts):
                found[url] = item
    return list(found.values())[:limit]


def start_audit(project_id: str, location: str, metric_code: str, metric_name: str, unit: str, queries: list[str]) -> str:
    attempt_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    create_agent1_attempt({
        "attempt_id": attempt_id, "project_id": project_id, "location_name": location,
        "metric_code": metric_code, "metric_name": metric_name, "unit": unit,
        "status": "RECOVERING", "started_at": now, "search_queries": queries,
    })
    return attempt_id


def finish_audit(attempt_id: str, record=None, diagnostic: str = "", sources: list[dict] | None = None) -> None:
    update_agent1_attempt(attempt_id, {
        "status": "RECOVERED" if record else "MISSING",
        "recovered_value": record.raw_value if record else None,
        "unit": record.unit if record else "",
        "year": record.year if record else None,
        "confidence_score": record.confidence_score if record else None,
        "source_url": record.source_url if record else "",
        "source_title": record.source_document if record else "",
        "source_type": record.source_type if record else "",
        "evidence_quote": record.source_page_or_chunk if record else "",
        "discovered_sources": sources or [],
        "diagnostic": diagnostic,
        "completed_at": datetime.now(timezone.utc).isoformat(),
    })
