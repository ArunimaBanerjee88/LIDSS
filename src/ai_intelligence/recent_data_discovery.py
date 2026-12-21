"""Manual Agent 1 discovery for current and next reporting periods only."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Iterable

import yaml

from src.ai_intelligence.port_year_discovery import discover_port_years
from src.ai_intelligence.recovery_agent import extraction_recovery_agent
from src.extraction.parameter_registry import global_parameter_registry
from src.models import MetricMetadata


CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "recent_data_sources.yaml"
PORT_TRAFFIC_PATTERN = re.compile(r"^LOG-CMP-001-[12]$")


def reporting_years(today: date | None = None) -> tuple[int, int]:
    """The only allowed targets: present year Y and immediate next year Y+1."""
    year = (today or date.today()).year
    return year, year + 1


def period_label(year: int) -> str:
    return f"{year - 1}-{str(year)[-2:]} / {year}"


def _rules() -> list[dict]:
    if not CONFIG_PATH.exists():
        return []
    payload = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}
    return list(payload.get("rules") or [])


def _rule_for(code: str) -> dict | None:
    for rule in _rules():
        if any(re.search(pattern, code) for pattern in rule.get("metric_code_patterns") or []):
            return rule
    return None


def _explicit_year(metric: MetricMetadata) -> bool:
    if getattr(metric, "data_year", None) not in (None, ""):
        return True
    text = " ".join((metric.metric_name, metric.expected_document, metric.source_name))
    return bool(re.search(r"\b20\d{2}(?:\s*[-–/]\s*\d{2,4})?\b|\bFY\s*\(?\d{2,4}\)?", text, re.I))


def _family_key(metric: MetricMetadata) -> tuple[str, ...]:
    name = re.sub(r"\bFY\s*\(?\d{2,4}\)?|\b20\d{2}\s*[-–/]\s*\d{2,4}|\b20\d{2}\b", "", metric.metric_name, flags=re.I)
    name = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
    return (metric.category_code, metric.parameter_group, metric.sub_parameter, name, metric.unit)


def _configured_year(metric: MetricMetadata) -> int:
    text = str(getattr(metric, "data_year", "") or "")
    fiscal = re.search(r"(20\d{2})\s*[-–/]\s*(\d{2,4})", text)
    if fiscal:
        return int(fiscal.group(2)) if len(fiscal.group(2)) == 4 else 2000 + int(fiscal.group(2))
    years = re.findall(r"20\d{2}", text + " " + metric.metric_name)
    return max((int(value) for value in years), default=0)


def _selected_metrics(nic_code: str, metric_codes: Iterable[str]) -> list[MetricMetadata]:
    requested = {str(code).strip() for code in metric_codes if str(code).strip()}
    metrics = global_parameter_registry.discover_parameters_for_nic(nic_code)
    candidates = [
        metric for metric in metrics
        if not any(re.search(r"\.xls[xm]?(?:[?#]|$)", str(getattr(metric, field, "") or ""), re.I)
                   for field in ("source_url", "canonical_source_url"))
        and str(metric.extraction_method or "").lower() != "excel_table_extractor"
        and metric.metric_code in requested
        and str(metric.scoring_type).upper() != "NA"
        and (_explicit_year(metric) or _rule_for(metric.metric_code))
    ]
    # Search one latest registry row per semantic family.  For example FY24 and
    # FY25 port rows are one family, not two independent searches.
    latest: dict[tuple[str, ...], MetricMetadata] = {}
    for metric in candidates:
        key = _family_key(metric)
        if key not in latest or _configured_year(metric) > _configured_year(latest[key]):
            latest[key] = metric
    return list(latest.values())


def _recent_metric(base: MetricMetadata, year: int, rule: dict | None) -> MetricMetadata:
    label = period_label(year)
    portals = list((rule or {}).get("portals") or [])
    source_url = portals[0] if portals else base.source_url
    canonical_url = portals[1] if len(portals) > 1 else (base.canonical_source_url or source_url)
    clean_name = re.sub(
        r"\s*(?:in\s+)?FY\s*\(?\d{2,4}\)?|\s*[—-]?\s*20\d{2}\s*[-–/]\s*\d{2,4}",
        "", base.metric_name, flags=re.I,
    ).strip(" -—")
    return base.model_copy(update={
        "metric_code": f"{base.metric_code}-RECENT-{year}",
        "metric_name": f"{clean_name} — reporting period {label}",
        "definition": (
            f"{base.definition} Search only reporting period {label}; "
            "accept a value only when the official source explicitly identifies the period and geography."
        ).strip(),
        "extraction_guideline": (
            f"{base.extraction_guideline} Extract only {label}; no estimates, carry-forwards, or inferred values."
        ).strip(),
        "data_year": year,
        "source_url": source_url,
        "canonical_source_url": canonical_url,
        "source_priority": "Official only",
        "expected_document": f"Official publication for reporting period {label}",
    })


def discover_recent_data(
    location: str,
    nic_code: str,
    project_id: str,
    metric_codes: Iterable[str],
) -> dict:
    """Run only after an explicit UI request; never called by normal extraction."""
    selected = _selected_metrics(nic_code, metric_codes)
    records = []
    searches = []

    if any(PORT_TRAFFIC_PATTERN.match(metric.metric_code) for metric in selected):
        port_result = discover_port_years(location, nic_code, project_id)
        records.extend(port_result["records"])
        searches.append({
            "family": "port_container_traffic",
            "metric_code": "LOG-CMP-001",
            "message": port_result["message"],
        })

    for base in selected:
        if PORT_TRAFFIC_PATTERN.match(base.metric_code):
            continue
        rule = _rule_for(base.metric_code)
        for year in reporting_years():
            metric = _recent_metric(base, year, rule)
            candidate, diagnostic = extraction_recovery_agent.recover_detailed(
                location_name=location,
                metric=metric,
                nic_code=nic_code,
                project_id=project_id,
            )
            if candidate is not None:
                candidate.project_id = project_id
                candidate.recovery_agent = "Agent 1 — Recent Official Data"
                records.append(candidate)
            searches.append({
                "family": (rule or {}).get("id", "configured_official_source"),
                "metric_code": metric.metric_code,
                "period": period_label(year),
                "found": candidate is not None,
                "message": diagnostic,
            })

    return {
        "location": location,
        "target_years": list(reporting_years()),
        "records": records,
        "searches": searches,
        "message": f"Verified {len(records)} recent value(s)." if records else "No recent values passed official-source verification.",
    }
