"""
LIDSS Agent 1 — Evidence-backed extraction recovery.

The deterministic extractor remains the primary path. This agent is invoked only
for failed/low-confidence records and follows a strict pipeline:
discovery -> document retrieval -> Qwen candidate extraction -> independent
geography/evidence/unit/year validation -> accepted candidate or explicit failure.

No value, year, source URL, confidence, or geography is silently defaulted.
"""
from __future__ import annotations

import io
import ipaddress
import json
import logging
import os
import re
import socket
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed, wait, FIRST_COMPLETED, TimeoutError as FuturesTimeoutError
import zipfile
from collections import deque
from functools import lru_cache
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urljoin, urlparse, parse_qs

import pandas as pd
import requests
import urllib3
from lxml import html as lxml_html
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from src.ai_intelligence.ollama_service import ask_local_llm
from src.ai_intelligence.infrastructure_catalog import (
    nearest_catalog_facility, nearest_road_from_geojson,
)
from src.extraction.validation import ExtractionValidator
from src.models import ExtractedMetricValue, MetricMetadata

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT = float(os.getenv("LIDSS_RECOVERY_CONNECT_TIMEOUT", "8"))
READ_TIMEOUT = float(os.getenv("LIDSS_RECOVERY_READ_TIMEOUT", "30"))
MAX_DOWNLOAD_BYTES = int(os.getenv("LIDSS_RECOVERY_MAX_DOWNLOAD_BYTES", str(35 * 1024 * 1024)))
MAX_SEARCH_RESULTS = int(os.getenv("LIDSS_RECOVERY_MAX_SEARCH_RESULTS", "40"))
MAX_PAGES_TO_FETCH = int(os.getenv("LIDSS_RECOVERY_MAX_PAGES", "14"))
MAX_PAGE_CHARS = int(os.getenv("LIDSS_RECOVERY_MAX_PAGE_CHARS", "50000"))
MAX_DOCUMENT_CHARS = int(os.getenv("LIDSS_RECOVERY_MAX_DOCUMENT_CHARS", str(1_500_000)))
MAX_PROMPT_DOCS = int(os.getenv("LIDSS_RECOVERY_PROMPT_DOCS", "10"))
MAX_PROMPT_DOC_CHARS = int(os.getenv("LIDSS_RECOVERY_PROMPT_DOC_CHARS", "8000"))
MAX_PDF_PAGES = int(os.getenv("LIDSS_RECOVERY_MAX_PDF_PAGES", "200"))
MAX_WORKBOOK_ROWS = int(os.getenv("LIDSS_RECOVERY_MAX_WORKBOOK_ROWS", "10000"))
MAX_WORKBOOK_SHEETS = int(os.getenv("LIDSS_RECOVERY_MAX_WORKBOOK_SHEETS", "50"))
MAX_CRAWL_PAGES = int(os.getenv("LIDSS_RECOVERY_MAX_CRAWL_PAGES", "24"))
MIN_ACCEPT_CONFIDENCE = float(os.getenv("LIDSS_RECOVERY_MIN_CONFIDENCE", "0.70"))
RECOVERY_DEADLINE_SECONDS = float(os.getenv("LIDSS_RECOVERY_DEADLINE_SECONDS", "240"))
LLM_TIMEOUT_SECONDS = float(os.getenv("LIDSS_OLLAMA_TIMEOUT_SECONDS", "42"))
MAX_PARALLEL_SEARCH_QUERIES = int(os.getenv("LIDSS_RECOVERY_PARALLEL_QUERIES", "5"))
REQUEST_TIMEOUT = (CONNECT_TIMEOUT, READ_TIMEOUT)

OFFICIAL_SUFFIXES = (
    ".gov.in", ".nic.in", ".gov", ".org.in", ".edu.in", ".ac.in",
    "mospi.gov.in", "data.gov.in", "morth.nic.in", "cgwb.gov.in",
    "cea.nic.in", "cwc.gov.in", "niti.gov.in", "jalshakti.gov.in",
)

DOCUMENT_EXTENSIONS = {
    ".pdf", ".csv", ".tsv", ".xls", ".xlsx", ".xlsm", ".ods",
    ".docx", ".json", ".zip", ".txt", ".xml",
}

LOCATION_ALIASES: Dict[str, set[str]] = {
    # Keep district aliases district-specific. "Bengaluru"/"Bangalore" alone
    # can refer to the city and are not sufficient to prove Bengaluru Urban.
    "bengaluru urban": {"bengaluru urban", "bangalore urban"},
    "bangalore urban": {"bengaluru urban", "bangalore urban"},
    "kolkata": {"kolkata", "calcutta"},
    "chennai": {"chennai", "madras"},
    "mumbai": {"mumbai", "bombay"},
    "mumbai suburban": {"mumbai suburban", "bombay suburban"},
    "delhi": {"delhi", "new delhi"},
    "gurugram": {"gurugram", "gurgaon"},
    "prayagraj": {"prayagraj", "allahabad"},
    "mysuru": {"mysuru", "mysore"},
    "kochi": {"kochi", "cochin"},
    "visakhapatnam": {"visakhapatnam", "vizag"},
}

class RecoveryPayload(BaseModel):
    """Strict Qwen response contract. Missing fields remain missing."""
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    metric_code: str
    metric_name: str
    location: str
    state: Optional[str] = None
    district: Optional[str] = None
    geography_level: str
    extracted_value: Any
    unit: str
    year: Optional[int] = None
    source_url: str
    source_title: str
    evidence_quote: str
    confidence_score: float = Field(ge=0.0, le=1.0)
    extraction_status: str
    explanation: str = ""

    @field_validator("extraction_status", mode="before")
    @classmethod
    def normalize_status(cls, value: Any) -> str:
        status = str(value or "").strip().lower()
        if status in {"extracted", "verified", "success"}:
            return "extracted"
        if status in {"missing", "not_found", "none"}:
            return "missing"
        if status in {"ambiguous", "conflict"}:
            return "ambiguous"
        return "needs_review"


def _normalize(value: Any) -> str:
    text = str(value or "").casefold().replace("&", " and ")
    text = re.sub(r"[\u2010-\u2015]", "-", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _compact(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _normalize_quote(value: str) -> str:
    return _normalize(value)


def _requested_reporting_year(metric: MetricMetadata) -> Optional[int]:
    """Return the configured reporting-period end year, when one is explicit."""
    raw = str(getattr(metric, "data_year", "") or "").strip()
    if re.fullmatch(r"20\d{2}", raw):
        return int(raw)
    fiscal = re.search(r"(20\d{2})\s*[-–/]\s*(\d{2,4})", raw)
    if fiscal:
        end = fiscal.group(2)
        return int(end) if len(end) == 4 else 2000 + int(end)
    return None


@lru_cache(maxsize=512)
def _public_host(host: str, port: int) -> bool:
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".internal")):
        return False
    try:
        addresses = socket.getaddrinfo(host, port)
        return bool(addresses) and all(ipaddress.ip_address(item[4][0]).is_global for item in addresses)
    except (socket.gaierror, ValueError, OSError):
        return False


def _public_url(url: str) -> bool:
    """Reject non-http, local/private hosts and unsafe redirect targets."""
    try:
        parsed = urlparse(str(url).strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return False
        return _public_host(
            parsed.hostname.rstrip(".").lower(),
            parsed.port or (443 if parsed.scheme == "https" else 80),
        )
    except (ValueError, OSError):
        return False


def _unwrap_search_url(url: str) -> str:
    parsed = urlparse(url)
    if "bing.com" in (parsed.hostname or ""):
        query = parse_qs(parsed.query)
        target = (query.get("u") or [""])[0]
        if target.startswith("a1"):
            import base64
            try:
                decoded = base64.urlsafe_b64decode(target[2:] + "=" * (-len(target[2:]) % 4)).decode()
                if decoded.startswith(("http://", "https://")):
                    return decoded
            except Exception:
                pass
    return url


def _unwrap_duckduckgo_url(href: str) -> str:
    parsed = urlparse(href if not href.startswith("//") else "https:" + href)
    query = parse_qs(parsed.query)
    target = (query.get("uddg") or [""])[0]
    return target or (parsed.geturl() if parsed.scheme else href)


def _is_document_url(url: str) -> bool:
    return Path(urlparse(url).path.lower()).suffix in DOCUMENT_EXTENSIONS


class ExtractionRecoveryAgent:
    """Bounded, multi-provider, evidence-verifying recovery agent."""

    def __init__(
        self,
        session: Optional[requests.Session] = None,
        llm_callable=ask_local_llm,
        confidence_threshold: float = MIN_ACCEPT_CONFIDENCE,
        max_results: int = MAX_SEARCH_RESULTS,
        max_pages: int = MAX_PAGES_TO_FETCH,
    ):
        self.session = session or requests.Session()
        self.session.verify = True
        self.llm_callable = llm_callable
        self.confidence_threshold = max(0.0, min(float(confidence_threshold), 1.0))
        self.max_results = max(8, min(int(max_results), 80))
        self.max_pages = max(4, min(int(max_pages), 30))
        self._geocode_cache: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
        self._nearby_cache: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
        self.session.headers.update({
            "User-Agent": "LIDSS-Research-Agent/2.0 (+https://lidss.local; evidence retrieval)",
            "Accept-Language": "en-IN,en;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/pdf,text/csv,application/json,*/*;q=0.8",
        })

    @staticmethod
    def should_recover(result: Optional[ExtractedMetricValue]) -> bool:
        if result is None:
            return True
        status = str(result.extraction_status or "").strip().lower()
        try:
            confidence = float(result.confidence_score or 0.0)
        except (TypeError, ValueError):
            confidence = 0.0
        return (
            result.raw_value is None
            or status in {
                "missing", "ambiguous", "needs_review", "unverified",
                "source_not_configured", "gis_source_missing",
            }
            or confidence < MIN_ACCEPT_CONFIDENCE
        )

    def _aliases(self, location_name: str) -> List[str]:
        norm = _normalize(location_name)
        aliases = {location_name.strip(), norm}
        for key, values in LOCATION_ALIASES.items():
            if norm == key or norm in values:
                aliases.update(values)
        return sorted((a for a in aliases if a), key=len, reverse=True)

    def _location_context(self, location_name: str) -> Dict[str, str]:
        """Resolve target location level and parent state from the canonical location master."""
        try:
            from src.database import get_all_locations
            frame = get_all_locations()
            if frame is not None and not frame.empty:
                target = _normalize(location_name)
                rows = frame[frame["location_name"].map(_normalize) == target]
                if rows.empty:
                    aliases = {_normalize(x) for x in self._aliases(location_name)}
                    rows = frame[frame["location_name"].map(_normalize).isin(aliases)]
                if not rows.empty:
                    row = rows.iloc[0].to_dict()
                    level = str(row.get("level") or "").strip().title()
                    state = str(row.get("state") or "").strip()
                    district = str(row.get("district") or "").strip()
                    if level not in {"State", "District"}:
                        level = "District" if district else "State"
                    return {
                        "level": level,
                        "state": state if level == "District" else "",
                        "district": district or (location_name if level == "District" else ""),
                    }
        except Exception as exc:
            logger.warning("Could not resolve location master context for %s: %s", location_name, exc)
        # Do not guess state/district. A canonical location master match is required.
        return {"level": "", "state": "", "district": ""}

    def _search_google_cse(self, query: str) -> List[Dict[str, str]]:
        key, cx = os.getenv("GOOGLE_CSE_API_KEY"), os.getenv("GOOGLE_CSE_CX")
        if not key or not cx:
            return []
        try:
            response = self.session.get(
                "https://www.googleapis.com/customsearch/v1",
                params={"key": key, "cx": cx, "q": query, "num": 10},
                timeout=REQUEST_TIMEOUT,
            )
            response.raise_for_status()
            items = response.json().get("items", [])
            return [{
                "title": item.get("title", ""),
                "url": item.get("link", ""),
                "snippet": item.get("snippet", ""),
                "provider": "Google Programmable Search",
            } for item in items if _public_url(item.get("link", ""))]
        except Exception as exc:
            logger.warning("Google CSE search failed: %s", exc)
            return []

    def _search_bing(self, query: str) -> List[Dict[str, str]]:
        results: List[Dict[str, str]] = []
        try:
            response = self.session.get(
                "https://www.bing.com/search",
                params={"q": query, "mkt": "en-IN"},
                timeout=REQUEST_TIMEOUT,
            )
            response.raise_for_status()
            tree = lxml_html.fromstring(response.content)
            for node in tree.xpath('//li[contains(@class,"b_algo")]'):
                links = node.xpath('.//h2//a[@href]')
                if not links:
                    continue
                url = _unwrap_search_url(links[0].get("href", ""))
                if not _public_url(url):
                    continue
                snippet = " ".join(node.xpath('.//p//text()')).strip()
                results.append({
                    "title": _compact(" ".join(links[0].itertext())),
                    "url": url,
                    "snippet": snippet,
                    "provider": "Bing",
                })
        except Exception as exc:
            logger.warning("Bing search failed for %r: %s", query, exc)
        return results

    def _search_duckduckgo(self, query: str) -> List[Dict[str, str]]:
        results: List[Dict[str, str]] = []
        try:
            response = self.session.get(
                "https://html.duckduckgo.com/html/",
                params={"q": query},
                timeout=REQUEST_TIMEOUT,
            )
            response.raise_for_status()
            tree = lxml_html.fromstring(response.content)
            for node in tree.xpath('//a[contains(@class,"result__a")][@href]'):
                url = _unwrap_duckduckgo_url(node.get("href", ""))
                if not _public_url(url):
                    continue
                parent = node.getparent()
                snippet = " ".join(parent.xpath('.//*[contains(@class,"result__snippet")]//text()')) if parent is not None else ""
                results.append({
                    "title": _compact(" ".join(node.itertext())),
                    "url": url,
                    "snippet": _compact(snippet),
                    "provider": "DuckDuckGo",
                })
        except Exception as exc:
            logger.warning("DuckDuckGo search failed for %r: %s", query, exc)
        return results

    def _search_openalex(self, query: str) -> List[Dict[str, str]]:
        try:
            response = self.session.get(
                "https://api.openalex.org/works",
                params={"search": query, "per_page": 8},
                timeout=REQUEST_TIMEOUT,
            )
            response.raise_for_status()
            output = []
            for item in response.json().get("results", []):
                loc = item.get("primary_location") or {}
                url = loc.get("landing_page_url") or item.get("doi") or ""
                if _public_url(url):
                    output.append({
                        "title": item.get("display_name") or "",
                        "url": url,
                        "snippet": f"OpenAlex publication year {item.get('publication_year')}: {item.get('display_name', '')}",
                        "provider": "OpenAlex",
                    })
            return output
        except Exception as exc:
            logger.info("OpenAlex search unavailable: %s", exc)
            return []

    def _load_configured_local_documents(self, metric: MetricMetadata) -> List[Dict[str, str]]:
        """Read explicitly configured local registry files (e.g. uploaded XLSX datasets)."""
        candidates: List[Tuple[Path, str]] = []
        project_root = Path(__file__).resolve().parents[2]
        for attribute in ("proximity_matrix_source", "canonical_source_url", "source_url"):
            configured = str(getattr(metric, attribute, "") or "").strip()
            if not configured or configured.startswith(("http://", "https://")):
                continue
            normalized = configured.replace("\\", "/")
            if normalized.startswith("file://"):
                normalized = normalized[7:]
            raw_path = Path(normalized).expanduser()
            if raw_path.is_absolute():
                candidates.append((raw_path, configured))
            else:
                candidates.extend([
                    (Path.cwd() / raw_path, configured),
                    (project_root / raw_path, configured),
                    (project_root.parent / raw_path, configured),
                ])
                # Registries may store a project-folder prefix even when the
                # current working directory is already inside that folder.
                prefix = f"{project_root.name}/"
                if normalized.startswith(prefix):
                    candidates.append((project_root / normalized[len(prefix):], configured))

        seen = set()
        for path, source_ref in candidates:
            try:
                resolved = path.resolve()
                if resolved in seen or not resolved.is_file():
                    continue
                seen.add(resolved)
                if resolved.stat().st_size > MAX_DOWNLOAD_BYTES:
                    logger.warning("Configured local recovery source exceeds size limit: %s", resolved)
                    continue
                raw = resolved.read_bytes()
                content, document_type = self._parse_document_bytes(raw, resolved.name)
                if not content.strip():
                    continue
                return [{
                    "title": resolved.name,
                    "url": source_ref or str(resolved),
                    "search_snippet": "Configured local LIDSS source file",
                    "provider": "Configured local dataset",
                    "document_type": document_type,
                    "content": content[:MAX_DOCUMENT_CHARS],
                }]
            except Exception as exc:
                logger.warning("Could not read configured local source %s: %s", path, exc)
        return []

    def _search_official_portals(self, metric: MetricMetadata, location_name: str) -> List[Dict[str, str]]:
        """Bounded same-domain crawl from configured portal URLs; discover nested files and pages."""
        seeds = []
        for attr in ("canonical_source_url", "source_url"):
            value = str(getattr(metric, attr, "") or "").strip()
            if value.startswith(("http://", "https://")) and _public_url(value):
                seeds.append(value)
        if not seeds:
            return []

        aliases = {_normalize(x) for x in self._aliases(location_name)}
        keywords = {
            _normalize(metric.metric_name),
            _normalize(metric.metric_code),
            _normalize(getattr(metric, "source_name", "")),
            _normalize(getattr(metric, "expected_document", "")),
            " ".join(_normalize(metric.metric_name).split()[:3]),
        }
        keywords = {k for k in keywords if len(k) >= 4}
        found: Dict[str, Dict[str, str]] = {}
        queue = deque((url, 0) for url in dict.fromkeys(seeds))
        visited = set()

        while queue and len(visited) < MAX_CRAWL_PAGES:
            url, depth = queue.popleft()
            parsed = urlparse(url)
            origin = f"{parsed.scheme}://{parsed.netloc}".lower()
            key = url.split("#", 1)[0]
            if key in visited or not _public_url(key):
                continue
            visited.add(key)
            if _is_document_url(key):
                found[key] = {
                    "title": Path(parsed.path).name or key,
                    "url": key,
                    "snippet": "Configured official source document",
                    "provider": "Configured official portal",
                }
                continue
            if depth > 2:
                continue
            try:
                response = self.session.get(key, timeout=REQUEST_TIMEOUT, allow_redirects=True, stream=True)
                response.raise_for_status()
                if not _public_url(response.url):
                    response.close()
                    continue
                content_type = (response.headers.get("Content-Type") or "").lower()
                if "html" not in content_type and not content_type.startswith("text/"):
                    response.close()
                    continue
                raw = response.raw.read(min(MAX_DOWNLOAD_BYTES, 4 * 1024 * 1024), decode_content=True)
                response.close()
                tree = lxml_html.fromstring(raw, base_url=response.url)
                title = _compact(" ".join(tree.xpath("//title//text()"))) or response.url
                text = _normalize(" ".join(tree.xpath("//body//text()")))
                for anchor in tree.xpath("//a[@href]"):
                    href = urljoin(response.url, anchor.get("href", "").strip())
                    if not _public_url(href):
                        continue
                    hparsed = urlparse(href)
                    if f"{hparsed.scheme}://{hparsed.netloc}".lower() != origin:
                        continue
                    label = _compact(" ".join(anchor.itertext()))
                    candidate_text = _normalize(label + " " + href)
                    is_doc = _is_document_url(href)
                    relevant = (
                        is_doc and (
                            any(alias and alias in candidate_text for alias in aliases)
                            or any(word in candidate_text for word in keywords)
                            or any(term in candidate_text for term in ("report", "statistic", "dataset", "publication", "ground water", "groundwater", "district"))
                        )
                    )
                    if relevant:
                        found[href] = {
                            "title": label or Path(hparsed.path).name or title,
                            "url": href,
                            "snippet": f"Discovered on configured official portal: {title}",
                            "provider": "Configured official portal",
                        }
                    elif depth < 2 and not is_doc:
                        # Crawl internal pages likely to lead to reports/datasets.
                        if len(queue) < 120 and any(term in candidate_text for term in ("report", "publication", "data", "statistic", "ground", "download", "district", "resource")):
                            queue.append((href, depth + 1))
                # Keep page itself as evidence candidate where relevant.
                if any(alias in text for alias in aliases) and any(word in text for word in keywords):
                    found[response.url] = {
                        "title": title, "url": response.url,
                        "snippet": "Configured official portal page",
                        "provider": "Configured official portal",
                    }
            except Exception as exc:
                logger.debug("Portal crawl failed for %s: %s", key, exc)

        return list(found.values())

    def build_search_queries(
        self, metric: MetricMetadata, location_name: str, location_context: Dict[str, str]
    ) -> List[str]:
        aliases = self._aliases(location_name)
        state = location_context.get("state", "")
        district = location_context.get("district", "") or location_name
        geo = location_context.get("level", "") or getattr(metric, "geography_level", "")
        metric_terms = " ".join(filter(None, [
            metric.metric_name, metric.metric_code,
            getattr(metric, "definition", ""),
            getattr(metric, "extraction_guideline", ""),
            getattr(metric, "source_name", ""),
        ]))
        requested_year = _requested_reporting_year(metric)
        reporting_terms = ""
        if requested_year:
            reporting_terms = f' "{requested_year - 1}-{str(requested_year)[-2:]}" OR "{requested_year}"'
        base = [
            f'"{district}" "{metric.metric_name}" {state} India{reporting_terms}',
            f'"{district}" "{metric.metric_code}" {state} India{reporting_terms}',
            f'{metric.metric_name} district-wise {district} {state} government data{reporting_terms}',
            f'{metric.metric_name} {district} {state} PDF XLS XLSX CSV{reporting_terms}',
            f'{metric.metric_name} {district} {state} official report{reporting_terms}',
        ]
        if state:
            base.extend([
                f'"{district}" "{state}" {metric.metric_name} table',
                f'{metric.metric_name} {state} district statistical handbook {district}',
            ])
        for alias in aliases[:3]:
            if _normalize(alias) != _normalize(location_name):
                base.append(f'"{alias}" {metric.metric_name} {state} India')
        source_name = getattr(metric, "source_name", "")
        if source_name:
            base.append(f'"{source_name}" {district} {state} {metric.metric_name}')
        if getattr(metric, "source_agency", ""):
            base.append(f'{metric_terms} {district} {state} site:gov.in')
        # Preserve order and remove duplicate queries.
        return list(dict.fromkeys(q.strip() for q in base if q.strip()))

    def multi_provider_search(
        self, metric: MetricMetadata, location_name: str, nic_code: Optional[str] = None,
        location_context: Optional[Dict[str, str]] = None,
    ) -> Tuple[List[Dict[str, str]], List[str]]:
        """Discover sources concurrently; one slow provider cannot block the others."""
        context = location_context or self._location_context(location_name)
        queries = self.build_search_queries(metric, location_name, context)
        jobs = []
        # Configured official portal discovery is independent of public search.
        jobs.append(("configured_portals", lambda: self._search_official_portals(metric, location_name)))
        for query in queries[:MAX_PARALLEL_SEARCH_QUERIES]:
            jobs.extend([
                (f"bing:{query}", lambda q=query: self._search_bing(q)),
                (f"duckduckgo:{query}", lambda q=query: self._search_duckduckgo(q)),
                (f"google_cse:{query}", lambda q=query: self._search_google_cse(q)),
            ])
        jobs.append(("openalex", lambda: self._search_openalex(f'"{metric.metric_name}" "{location_name}" India')))

        found: Dict[str, Dict[str, str]] = {}
        workers = min(16, max(4, len(jobs)))
        executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="agent1-search")
        futures = {executor.submit(fn): label for label, fn in jobs}
        try:
            for future in as_completed(futures, timeout=max(5.0, READ_TIMEOUT + CONNECT_TIMEOUT + 3.0)):
                try:
                    items = future.result() or []
                except Exception as exc:
                    logger.debug("Search provider %s failed: %s", futures[future], exc)
                    continue
                for item in items:
                    url = str(item.get("url") or "").strip()
                    if not url or not _public_url(url):
                        continue
                    normalized = url.split("#", 1)[0]
                    found.setdefault(normalized, {**item, "url": normalized})
        except FuturesTimeoutError:
            logger.info("Some Agent 1 search providers exceeded their discovery window")
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

        def rank(item: Dict[str, str]) -> Tuple[int, int, int]:
            host = (urlparse(item["url"]).hostname or "").lower()
            official = int(any(host == suffix.lstrip(".") or host.endswith(suffix) for suffix in OFFICIAL_SUFFIXES))
            exact_location = int(_normalize(location_name) in _normalize(item.get("title", "") + " " + item.get("snippet", "") + " " + item["url"]))
            document = int(_is_document_url(item["url"]))
            return (official, exact_location, document)

        candidates = sorted(found.values(), key=rank, reverse=True)
        return candidates[:self.max_results], queries

    def _parse_pdf(self, raw: bytes) -> str:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw))
        chunks = []
        for index, page in enumerate(reader.pages[:MAX_PDF_PAGES]):
            text = page.extract_text() or ""
            if text.strip():
                chunks.append(f"[PDF page {index + 1}]\n{text}")
        combined = "\n\n".join(chunks)
        if len(combined.strip()) < 80:
            # OCR is optional and used only for scanned/image PDFs.
            try:
                from pdf2image import convert_from_bytes
                import pytesseract
                images = convert_from_bytes(raw, first_page=1, last_page=30, dpi=180)
                ocr = [f"[PDF OCR page {i + 1}]\n{pytesseract.image_to_string(img)}" for i, img in enumerate(images)]
                combined = "\n\n".join(ocr)
            except Exception as exc:
                logger.debug("Optional PDF OCR unavailable: %s", exc)
        return combined

    def _parse_workbook(self, raw: bytes) -> str:
        frames = pd.read_excel(io.BytesIO(raw), sheet_name=None, nrows=MAX_WORKBOOK_ROWS)
        parts = []
        for sheet_name, frame in list(frames.items())[:MAX_WORKBOOK_SHEETS]:
            frame = frame.dropna(how="all").dropna(axis=1, how="all").fillna("")
            parts.append(f"[Workbook sheet: {sheet_name}]\n{frame.to_csv(index=False)}")
        return "\n\n".join(parts)

    def _parse_document_bytes(self, raw: bytes, filename: str, content_type: str = "") -> Tuple[str, str]:
        suffix = Path(urlparse(filename).path).suffix.lower()
        ctype = (content_type or "").lower()
        if raw.startswith(b"%PDF") or suffix == ".pdf" or "pdf" in ctype:
            return self._parse_pdf(raw), "PDF"
        if suffix in {".xlsx", ".xls", ".xlsm", ".ods"} or "spreadsheet" in ctype or "excel" in ctype:
            return self._parse_workbook(raw), "Spreadsheet workbook"
        if suffix in {".csv", ".tsv"} or "csv" in ctype or "tab-separated" in ctype:
            try:
                decoded = raw.decode("utf-8-sig", errors="replace")
                if suffix == ".tsv" or "tab-separated" in ctype:
                    frame = pd.read_csv(io.StringIO(decoded), sep="\t")
                    return frame.to_csv(index=False), "TSV dataset"
                return decoded, "CSV"
            except Exception:
                return raw.decode("latin-1", errors="replace"), "Delimited text dataset"
        if suffix == ".docx" or "wordprocessingml" in ctype:
            from docx import Document
            doc = Document(io.BytesIO(raw))
            chunks = [p.text for p in doc.paragraphs if p.text.strip()]
            for table_idx, table in enumerate(doc.tables):
                chunks.append(f"[DOCX table {table_idx + 1}]")
                for row in table.rows:
                    chunks.append(" | ".join(cell.text.strip() for cell in row.cells))
            return "\n".join(chunks), "Word document"
        if suffix == ".json" or "json" in ctype:
            return json.dumps(json.loads(raw.decode("utf-8-sig")), ensure_ascii=False, indent=2), "JSON dataset"
        if suffix == ".zip" or "zip" in ctype:
            parts = []
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                for info in archive.infolist()[:40]:
                    if info.is_dir() or info.file_size > MAX_DOWNLOAD_BYTES:
                        continue
                    ext = Path(info.filename).suffix.lower()
                    if ext not in DOCUMENT_EXTENSIONS - {".zip"}:
                        continue
                    nested = archive.read(info)
                    try:
                        text, kind = self._parse_document_bytes(nested, info.filename)
                        if text.strip():
                            parts.append(f"[Archive file: {info.filename} | {kind}]\n{text}")
                    except Exception as exc:
                        logger.debug("Archive member parse failed %s: %s", info.filename, exc)
            return "\n\n".join(parts), "ZIP archive"
        if suffix == ".xml" or "xml" in ctype:
            tree = lxml_html.fromstring(raw)
            return _compact(" ".join(tree.itertext())), "XML document"
        if "html" in ctype or suffix in {".html", ".htm"} or raw.lstrip().startswith((b"<!DOCTYPE html", b"<html")):
            tree = lxml_html.fromstring(raw)
            tables = []
            for idx, table in enumerate(tree.xpath("//table")[:40]):
                rows = []
                for tr in table.xpath(".//tr"):
                    cells = [_compact(" ".join(cell.itertext())) for cell in tr.xpath("./th | ./td")]
                    if any(cells):
                        rows.append(" | ".join(cells))
                if rows:
                    tables.append(f"[HTML table {idx + 1}]\n" + "\n".join(rows))
            for node in tree.xpath("//script | //style | //noscript | //svg"):
                node.drop_tree()
            body = _compact(" ".join(tree.xpath("//body//text()")))
            return "\n\n".join(tables + [body]), "HTML webpage"
        # Plain text fallback for public text endpoints.
        return raw.decode("utf-8-sig", errors="replace"), "Text document"

    def _fetch_pages(self, results: List[Dict[str, str]]) -> List[Dict[str, str]]:
        """Fetch and parse candidate sources concurrently, preserving provider order."""
        def fetch_one(item: Dict[str, str]) -> Optional[Dict[str, str]]:
            url = item["url"]
            try:
                if not _public_url(url):
                    return None
                response = self.session.get(url, timeout=(min(CONNECT_TIMEOUT, 5), min(READ_TIMEOUT, 12)), allow_redirects=True, stream=True)
                response.raise_for_status()
                if not _public_url(response.url):
                    response.close()
                    return None
                content_length = response.headers.get("Content-Length")
                if content_length and int(content_length) > MAX_DOWNLOAD_BYTES:
                    response.close()
                    return None
                raw = response.raw.read(MAX_DOWNLOAD_BYTES + 1, decode_content=True)
                content_type = response.headers.get("Content-Type", "")
                final_url = response.url
                response.close()
                if len(raw) > MAX_DOWNLOAD_BYTES:
                    return None
                content, document_type = self._parse_document_bytes(raw, final_url, content_type)
                content = content[:MAX_DOCUMENT_CHARS]
                if len(content.strip()) < 30:
                    content = self._render_js_page(final_url)[:MAX_PAGE_CHARS]
                    if content.strip():
                        document_type = "Rendered HTML webpage"
                if len(content.strip()) < 30:
                    return None
                return {
                    "title": item.get("title") or final_url, "url": final_url,
                    "search_snippet": item.get("snippet", ""),
                    "provider": item.get("provider", "Web"),
                    "document_type": document_type, "content": content,
                }
            except Exception as exc:
                logger.info("Recovery document fetch/parse failed for %s: %s", url, exc)
                return None

        selected = results[:self.max_pages]
        if not selected:
            return []
        pages: List[Dict[str, str]] = []
        executor = ThreadPoolExecutor(max_workers=min(8, len(selected)), thread_name_prefix="agent1-fetch")
        futures = {executor.submit(fetch_one, item): index for index, item in enumerate(selected)}
        try:
            completed = as_completed(futures, timeout=min(35.0, READ_TIMEOUT + 8.0))
            ordered: Dict[int, Dict[str, str]] = {}
            for future in completed:
                try:
                    page = future.result()
                    if page:
                        ordered[futures[future]] = page
                except Exception:
                    continue
            pages = [ordered[i] for i in sorted(ordered)]
        except FuturesTimeoutError:
            logger.info("Some Agent 1 source downloads exceeded the fetch window")
            for future in futures:
                if future.done() and not future.cancelled():
                    try:
                        page = future.result()
                        if page:
                            pages.append(page)
                    except Exception:
                        pass
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
        return pages

    @staticmethod
    def _render_js_page(url: str) -> str:
        """Use Playwright when installed; otherwise return empty without failing recovery."""
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=20000)
                page.wait_for_timeout(1200)
                html = page.content()
                browser.close()
            tree = lxml_html.fromstring(html)
            for node in tree.xpath("//script | //style | //noscript"):
                node.drop_tree()
            text = _compact(" ".join(tree.xpath("//body//text()")))
            tables = []
            for table in tree.xpath("//table")[:30]:
                for row in table.xpath(".//tr"):
                    cells = [_compact(" ".join(c.itertext())) for c in row.xpath("./th | ./td")]
                    if any(cells):
                        tables.append(" | ".join(cells))
            return "\n".join(tables + [text])
        except Exception:
            return ""

    def _focus_document_content(
        self, content: str, metric: MetricMetadata, location_name: str,
        context: Dict[str, str],
    ) -> str:
        """Select location/metric evidence windows while retaining table headers."""
        lines = content.splitlines()
        if len(lines) <= 80:
            return content[:MAX_PROMPT_DOC_CHARS]
        aliases = [_normalize(alias) for alias in self._aliases(location_name)]
        state = _normalize(context.get("state", ""))
        metric_terms = {
            token for token in _normalize(
                f"{metric.metric_name} {metric.metric_code} {getattr(metric, 'definition', '')} "
                f"{getattr(metric, 'extraction_guideline', '')}"
            ).split() if len(token) >= 4
        }
        scored: List[Tuple[int, int]] = []
        for index, line in enumerate(lines):
            normalized = _normalize(line)
            if not normalized:
                continue
            has_location = any(alias and alias in normalized for alias in aliases)
            overlap = len(metric_terms.intersection(normalized.split()))
            score = (12 if has_location else 0) + min(overlap, 5) + (2 if state and state in normalized else 0)
            if has_location or score >= 5:
                scored.append((score, index))
        scored.sort(reverse=True)
        selected = set(range(min(18, len(lines))))  # document title, reporting year and table headers
        for _, index in scored[:100]:
            selected.update(range(max(0, index - 5), min(len(lines), index + 6)))
        ordered = sorted(selected)
        chunks = []
        previous = -2
        for index in ordered:
            if index > previous + 1:
                chunks.append("...[omitted unrelated document lines]...")
            chunks.append(lines[index])
            previous = index
        focused = "\n".join(chunks)
        return focused[:MAX_PROMPT_DOC_CHARS]

    def _prompt(
        self, location_name: str, metric: MetricMetadata, context: Dict[str, str],
        pages: List[Dict[str, str]], aliases: List[str],
        related_entity: Optional[str] = None,
    ) -> str:
        target_level = context["level"]
        expected_geo = str(getattr(metric, "geography_level", "") or getattr(metric, "level", "")).strip()
        doc_payload = [{
            "title": p["title"], "url": p["url"], "document_type": p["document_type"],
            "provider": p["provider"],
            "content": self._focus_document_content(p["content"], metric, location_name, context),
        } for p in pages[:MAX_PROMPT_DOCS]]
        return f"""
You are Agent 1, a precision statistical data recovery extractor for LIDSS.
Use ONLY the document contents supplied below. Never use prior knowledge or infer a missing value.

REQUEST
- Metric code: {metric.metric_code}
- Metric name: {metric.metric_name}
- Definition: {getattr(metric, 'definition', '')}
- Extraction guidance: {getattr(metric, 'extraction_guideline', '')}
- Expected unit: {metric.expected_unit or metric.unit}
- Requested location: {location_name}
- Requested geography level (resolved from LIDSS location master): {target_level}
- Parent state (must match when district-level): {context.get('state') or 'not applicable'}
- District (must match when district-level): {context.get('district') or 'not applicable'}
- Parameter registry geography applicability: {expected_geo}
- Recognized location aliases: {", ".join(aliases)}
- Related infrastructure entity, if applicable: {related_entity or 'none'}
- Requested NIC: {getattr(metric, 'metric_code', '')}
- Required reporting-period end/calendar year: {_requested_reporting_year(metric) or 'not constrained'}

NON-NEGOTIABLE RULES
1. Extract only an explicitly published value for the requested subject.
2. If a related infrastructure entity is supplied, extract the metric for that exact airport/port entity. The entity may be outside the selected district/state; do NOT require the source table to contain the district name.
3. If no related infrastructure entity is supplied, use the exact requested location and geography. A state total, state average, regional total, neighboring district, or similarly named city is NOT a substitute.
4. Keep the selected district/state as the assessment location in the response fields; the related entity is the subject of the source row.
4. Do not calculate, estimate, interpolate, carry forward, or invent values.
5. The evidence_quote must be copied verbatim from one supplied document. For tabular evidence include the row and relevant header labels in the quote.
6. source_url must exactly equal one supplied document URL. Do not invent or normalize a URL.
7. year must be explicitly evidenced in the supplied document. Never use the current year or registry year as a substitute.
7a. When a required reporting year is supplied, return only that year. A fiscal period such as 2025-26 has reporting year 2026.
8. unit must be the unit explicitly associated with the value. Do not assume the expected unit if the source uses another unit.
9. If the value is not directly evidenced for the target location, return missing with extracted_value=null.
10. If multiple conflicting values apply to the same location/year/metric, return ambiguous and extracted_value=null.
11. Confidence is your assessment of this specific evidence, not a default. If uncertain, return below 0.70.
12. Do not treat search snippets as source evidence; use fetched document content only.

Return exactly one JSON object with these required keys:
{{
 "metric_code": "{metric.metric_code}",
 "metric_name": "{metric.metric_name}",
 "location": "{location_name}",
 "state": "{context.get('state', '')}",
 "district": "{context.get('district', '')}",
 "geography_level": "{target_level}",
 "extracted_value": null,
 "unit": "",
 "year": null,
 "source_url": "",
 "source_title": "",
 "evidence_quote": "",
 "confidence_score": 0.0,
 "extraction_status": "missing",
 "explanation": ""
}}

DOCUMENTS:
{json.dumps(doc_payload, ensure_ascii=False)}
"""

    @staticmethod
    def _value_in_quote(value: Any, quote: str) -> bool:
        if value is None:
            return False
        raw = str(value).strip()
        if not raw:
            return False
        candidates = {raw, raw.replace(",", "")}
        try:
            numeric = float(raw.replace(",", ""))
            candidates.update({str(numeric), f"{numeric:g}"})
        except (TypeError, ValueError):
            pass
        # Remove thousands separators before comparison (e.g. 12,500 in source
        # versus 12500.0 in the structured model response).
        q = _normalize(re.sub(r"(?<=\d),(?=\d)", "", quote))
        return any(_normalize(c) and _normalize(c) in q for c in candidates)

    def _verify_geography(
        self, payload: RecoveryPayload, location_name: str, metric: MetricMetadata,
        context: Dict[str, str], selected_page: Dict[str, str],
        related_entity: Optional[str] = None,
    ) -> Tuple[bool, str]:
        target_level = context.get("level", "")
        if not target_level:
            return False, "Target location could not be resolved against the LIDSS location master; geography cannot be verified."

        actual_level = str(payload.geography_level or "").strip().title()
        if actual_level != target_level:
            return False, f"Geography mismatch: requested {target_level}, Qwen identified {actual_level or 'unspecified'}."

        metric_geo = str(getattr(metric, "geography_level", "") or getattr(metric, "level", "")).strip().lower()
        if metric_geo not in {"", "both", "state", "district"}:
            return False, f"Unsupported registry geography level: {metric_geo}."
        if not related_entity and metric_geo in {"state", "district"} and metric_geo.title() != target_level:
            return False, f"Metric is configured for {metric_geo.title()} geography, but requested location is {target_level}."

        expected_aliases = {_normalize(x) for x in self._aliases(location_name)}
        quote_norm = _normalize(payload.evidence_quote)
        if related_entity:
            entity_norm = _normalize(related_entity)
            if not entity_norm or entity_norm not in quote_norm:
                return False, f"The source evidence does not identify the required related infrastructure entity: {related_entity}."
            payload_location = _normalize(payload.location)
            if not any(alias and alias in payload_location for alias in expected_aliases):
                return False, "Qwen changed the assessment location while extracting a related infrastructure metric."
            if target_level == "District":
                payload_district = _normalize(payload.district or "")
                if not any(alias and alias in payload_district for alias in expected_aliases):
                    return False, "Qwen's assessment district does not match the requested district."
            return True, f"Assessment geography verified; source row identifies the related infrastructure entity {related_entity}."
        if not any(alias and re.search(rf"\\b{re.escape(alias)}\\b", quote_norm) for alias in expected_aliases):
            return False, "The verbatim evidence quotation does not identify the requested location."

        if target_level == "District":
            expected_state = _normalize(context.get("state", ""))
            if not expected_state:
                return False, "Parent state is missing from the LIDSS location master."
            page_norm = _normalize(selected_page.get("content", ""))
            quote_position = page_norm.find(quote_norm)
            nearby_context = (
                page_norm[max(0, quote_position - 350): quote_position + len(quote_norm) + 350]
                if quote_position >= 0 else ""
            )
            title_norm = _normalize(selected_page.get("title", ""))
            if expected_state not in nearby_context and expected_state not in title_norm:
                return False, f"Source evidence does not associate the district row with parent state {context.get('state')}."
            payload_state = _normalize(payload.state or "")
            if payload_state and expected_state not in payload_state:
                return False, f"Parent-state mismatch: expected {context.get('state')}, received {payload.state}."
            payload_district = _normalize(payload.district or payload.location)
            if not any(alias in payload_district for alias in expected_aliases):
                return False, "Qwen's district field does not match the requested district."
        else:
            target_state = _normalize(location_name)
            if not any(alias in _normalize(payload.location) for alias in expected_aliases):
                return False, "Qwen's state location field does not match the requested state."

        return True, "Geography verified against the LIDSS location master and source evidence."

    @staticmethod
    def _source_authority_score(page: Dict[str, str]) -> float:
        provider = str(page.get("provider") or "").lower()
        if provider == "configured local dataset":
            return 0.98
        host = (urlparse(page.get("url", "")).hostname or "").lower()
        if any(host == suffix.lstrip(".") or host.endswith(suffix) for suffix in OFFICIAL_SUFFIXES):
            return 0.95
        if host.endswith((".edu", ".edu.in", ".ac.in", ".org.in")):
            return 0.85
        return 0.75

    def _verify_candidate(
        self, payload: RecoveryPayload, location_name: str, metric: MetricMetadata,
        context: Dict[str, str], pages: List[Dict[str, str]],
        nic_code: Optional[str],
        related_entity: Optional[str] = None,
    ) -> Tuple[Optional[ExtractedMetricValue], str]:
        if payload.extraction_status != "extracted" or payload.extracted_value is None:
            return None, payload.explanation or "No explicitly published value was found for the requested location."

        if payload.metric_code.strip() != metric.metric_code.strip():
            return None, "Qwen returned a different metric code."
        if _normalize(payload.metric_name) != _normalize(metric.metric_name):
            return None, "Qwen returned a different metric name."
        if not payload.location.strip() or not payload.geography_level.strip():
            return None, "Qwen omitted the location or geography level."

        source_url = payload.source_url.strip()
        selected_page = next((p for p in pages if p["url"].rstrip("/") == source_url.rstrip("/")), None)
        if selected_page is None:
            return None, "Qwen source_url did not exactly match any fetched document. No first-page fallback is permitted."

        if "official only" in str(getattr(metric, "source_priority", "") or "").lower():
            selected_host = (urlparse(source_url).hostname or "").lower()
            configured_hosts = {
                (urlparse(str(getattr(metric, attr, "") or "")).hostname or "").lower()
                for attr in ("source_url", "canonical_source_url")
            }
            configured_hosts.discard("")
            official_host = any(
                selected_host == suffix.lstrip(".") or selected_host.endswith(suffix)
                for suffix in OFFICIAL_SUFFIXES
            ) or any(
                selected_host == host or selected_host.endswith("." + host)
                for host in configured_hosts
            )
            if not official_host:
                return None, "Recent-data search accepts only configured or Indian government/official portal sources."

        source_confidence = self._source_authority_score(selected_page)
        verified_confidence = min(float(payload.confidence_score), source_confidence)
        if verified_confidence < self.confidence_threshold:
            return None, (
                f"Evidence confidence {payload.confidence_score:.2f}, capped by source authority "
                f"({source_confidence:.2f}), is below the acceptance threshold {self.confidence_threshold:.2f}."
            )

        quote = _compact(payload.evidence_quote)
        if len(quote) < 20:
            return None, "Evidence quotation is missing or too short to verify."
        source_norm = _normalize_quote(selected_page["content"])
        quote_norm = _normalize_quote(quote)
        if not quote_norm or quote_norm not in source_norm:
            return None, "The model's evidence quotation could not be matched verbatim to the fetched document."
        if not self._value_in_quote(payload.extracted_value, quote):
            return None, "The extracted value does not appear in the quoted evidence."

        geo_ok, geo_reason = self._verify_geography(
            payload, location_name, metric, context, selected_page, related_entity=related_entity
        )
        if not geo_ok:
            return None, geo_reason

        # Year is mandatory and must be evidenced by the selected document.
        if payload.year is None:
            return None, "Qwen did not identify a reporting year."
        requested_year = _requested_reporting_year(metric)
        if requested_year is not None and payload.year != requested_year:
            return None, f"Source reports {payload.year}, but this search is limited to reporting year {requested_year}."
        year_text = str(payload.year)
        quote_position = source_norm.find(quote_norm)
        nearby_evidence = source_norm[max(0, quote_position - 500): quote_position + len(quote_norm) + 500]
        year_evidence = (
            nearby_evidence + " "
            + source_norm[:5000] + " "
            + _normalize(selected_page.get("title", ""))
        )
        year_pattern = rf"(?<!\d){re.escape(year_text)}(?!\d)"
        fiscal_pattern = rf"\b{re.escape(str(payload.year - 1))}\s*[-–/]\s*{re.escape(str(payload.year)[-2:])}\b"
        if not re.search(year_pattern, year_evidence) and not re.search(fiscal_pattern, year_evidence):
            return None, f"Reporting year {payload.year} is not evidenced near the extracted row or in the document title."

        expected_unit = metric.expected_unit or metric.unit
        if not payload.unit.strip():
            return None, "Qwen did not identify a source unit."
        compatible, unit_reason = ExtractionValidator.are_units_compatible(expected_unit, payload.unit)
        if not compatible:
            return None, f"Unit validation failed: {unit_reason}"

        is_text_metric = (
            str(getattr(metric, "data_type", "") or "").strip().lower() == "string"
            or str(getattr(metric, "scoring_type", "") or "").strip().upper() == "NA"
            or str(metric.unit or "").strip().lower() in {"name", "status"}
        )
        if is_text_metric:
            final_value: Any = str(payload.extracted_value).strip()
            if not final_value:
                return None, "Recovered text value is empty."
        else:
            try:
                raw = str(payload.extracted_value).replace(",", "").replace("%", "").strip()
                final_value = float(raw)
                if not pd.notna(final_value):
                    raise ValueError("non-finite value")
            except (TypeError, ValueError):
                return None, f"Recovered value {payload.extracted_value!r} is not a valid numeric measurement."

        candidate = ExtractedMetricValue(
            location_name=location_name,
            metric_code=metric.metric_code,
            metric_name=metric.metric_name,
            raw_value=final_value,
            unit=payload.unit,
            year=payload.year,
            source_agency=metric.source_agency or metric.source_name or "",
            source_type=selected_page["document_type"],
            source_document=selected_page["title"],
            source_url=selected_page["url"],
            source_page_or_chunk=selected_page["document_type"],
            confidence_score=verified_confidence,
            extraction_status="extracted",
            explanation=(
                f"Agent 1 recovered from fetched evidence. {geo_reason} "
                f"Unit: {unit_reason}. {payload.explanation}"
            ).strip(),
            nic_code=nic_code or "",
            provenance=f"Agent 1 | {selected_page['title']} | Evidence: {quote}",
            geography_level=context["level"],
            recovered_by_agent=True,
            recovery_agent="Agent 1 — Ollama Qwen",
        )

        # Existing validator remains a second gate, after Agent 1's independent checks.
        validated = ExtractionValidator.validate_extracted_value(
            candidate, metric, geography_context=context["level"]
        )
        if validated.raw_value is None or str(validated.extraction_status).lower() != "extracted":
            return None, f"Existing extraction validator rejected the recovered candidate: {validated.explanation}"
        return validated, "Recovered value passed evidence, geography, unit, year and existing extraction validation."


    @staticmethod
    def _is_proximity_metric(metric: MetricMetadata) -> bool:
        """Identify metrics whose meaning is nearest infrastructure, not an exact district statistic."""
        code = str(getattr(metric, "metric_code", "") or "").upper()
        name = _normalize(getattr(metric, "metric_name", ""))
        definition = _normalize(getattr(metric, "definition", ""))
        terms = f"{name} {definition}"
        known_codes = {
            "LOG-AIR-001", "LOG-AIR-001-1", "LOG-CMP-001",
        }
        proximity_terms = (
            "nearest airport", "name of airport", "closest airport",
            "closest major port", "nearest major port", "nearest port",
            "nearest national highway", "closest national highway",
            "nearest highway", "nearest road", "closest road",
        )
        return code in known_codes or any(term in terms for term in proximity_terms)

    @staticmethod
    def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        from math import radians, sin, cos, asin, sqrt
        radius = 6371.0088
        dlat = radians(lat2 - lat1)
        dlon = radians(lon2 - lon1)
        a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
        return 2 * radius * asin(sqrt(min(1.0, max(0.0, a))))

    @staticmethod
    def _distance_to_geometry_km(
        origin_lat: float, origin_lon: float, geometry: List[Dict[str, Any]]
    ) -> Tuple[float, Tuple[float, float]]:
        """Approximate shortest geodesic distance to an OSM road polyline."""
        if not geometry:
            return float("inf"), (origin_lat, origin_lon)
        from math import cos, radians, sqrt
        scale_x = 111.32 * cos(radians(origin_lat))
        scale_y = 111.32
        points = [
            ((float(p["lon"]) - origin_lon) * scale_x, (float(p["lat"]) - origin_lat) * scale_y,
             float(p["lat"]), float(p["lon"]))
            for p in geometry if "lat" in p and "lon" in p
        ]
        if len(points) == 1:
            return ExtractionRecoveryAgent._haversine_km(origin_lat, origin_lon, points[0][2], points[0][3]), (points[0][2], points[0][3])
        best = (float("inf"), (origin_lat, origin_lon))
        for first, second in zip(points, points[1:]):
            x1, y1 = first[0], first[1]
            x2, y2 = second[0], second[1]
            dx, dy = x2 - x1, y2 - y1
            denom = dx * dx + dy * dy
            t = 0.0 if denom == 0 else max(0.0, min(1.0, -(x1 * dx + y1 * dy) / denom))
            px, py = x1 + t * dx, y1 + t * dy
            distance = sqrt(px * px + py * py)
            point = (origin_lat + py / scale_y, origin_lon + px / scale_x)
            if distance < best[0]:
                best = (distance, point)
        return best

    @staticmethod
    def _major_port_name(name: str) -> bool:
        normalized = _normalize(name)
        major_ports = (
            ("deendayal", "kandla"),
            ("mumbai",),
            ("jawaharlal nehru", "jnpa", "nhava sheva"),
            ("mormugao", "marmagao"),
            ("new mangalore", "mangaluru"),
            ("cochin", "kochi"),
            ("v o chidambaranar", "voc", "tuticorin", "thoothukudi"),
            ("chennai",),
            ("kamarajar", "ennore"),
            ("visakhapatnam", "vizag"),
            ("paradip", "paradeep"),
            ("syama prasad", "kolkata", "haldia"),
        )
        return any(any(alias in normalized for alias in group) for group in major_ports)

    def _geocode_target(self, location_name: str, context: Dict[str, str]) -> Dict[str, Any]:
        """Resolve a district/state using resilient geocoder fallback.

        Nominatim is optional: public instances can return 403/429 when a client
        is not identified or access is restricted. Photon is attempted first;
        Nominatim is attempted only when an operator supplies a real contact
        identifier in LIDSS_GEO_USER_AGENT.
        """
        state = context.get("state") or location_name
        level = str(context.get("level", "District"))
        cache_key = (_normalize(location_name), _normalize(state), level)
        if cache_key in self._geocode_cache:
            return dict(self._geocode_cache[cache_key])

        query = (
            f"{location_name}, {state}, India"
            if level == "District" else f"{location_name}, India"
        )
        expected_location = _normalize(location_name)
        expected_state = _normalize(state)
        failures: List[str] = []

        # Photon is an independent geocoding service, so a Nominatim 403 does
        # not terminate recovery. Keep the query country-bounded to India.
        photon_url = os.getenv("LIDSS_PHOTON_URL", "https://photon.komoot.io/api/")
        try:
            response = self.session.get(
                photon_url,
                params={"q": query, "limit": 10, "lang": "en"},
                headers={"User-Agent": os.getenv("LIDSS_GEO_USER_AGENT", "LIDSS-Location-Intelligence/1.0")},
                timeout=(5, 14),
            )
            response.raise_for_status()
            features = (response.json() or {}).get("features", [])
            ranked = []
            for feature in features if isinstance(features, list) else []:
                props = feature.get("properties") or {}
                coords = (feature.get("geometry") or {}).get("coordinates") or []
                if len(coords) < 2:
                    continue
                name_values = {
                    _normalize(props.get(k, ""))
                    for k in ("name", "district", "county", "city", "locality")
                    if props.get(k)
                }
                state_value = _normalize(props.get("state", ""))
                country_value = _normalize(props.get("country", ""))
                location_match = (
                    expected_location in name_values
                    or any(expected_location == value for value in name_values)
                )
                state_match = level != "District" or not state_value or state_value == expected_state
                country_match = not country_value or country_value in {"india", "republic of india"}
                if not (location_match and state_match and country_match):
                    continue
                score = 2 if state_value == expected_state else 0
                score += 1 if str(props.get("osm_value", "")).lower() in {"administrative", "county", "state"} else 0
                ranked.append((score, feature, props, coords))
            if ranked:
                ranked.sort(key=lambda item: item[0], reverse=True)
                _, feature, props, coords = ranked[0]
                resolved = {
                    "lat": float(coords[1]),
                    "lon": float(coords[0]),
                    "display_name": ", ".join(str(props.get(k)) for k in ("name", "state", "country") if props.get(k)),
                    "osm_type": str(props.get("osm_type", "")),
                    "osm_id": str(props.get("osm_id", "")),
                    "address": props,
                    "geocoder": "Photon",
                }
                self._geocode_cache[cache_key] = dict(resolved)
                return resolved
            failures.append("Photon: no exact administrative-area match")
        except Exception as exc:
            failures.append(f"Photon: {type(exc).__name__}: {exc}")

        # Use Nominatim only with an operator-configured, identifiable UA.
        # Never send the placeholder admin@example.com identity.
        configured_ua = os.getenv("LIDSS_GEO_USER_AGENT", "").strip()
        if configured_ua and "example.com" not in configured_ua.lower():
            endpoint = os.getenv("LIDSS_NOMINATIM_URL", "https://nominatim.openstreetmap.org/search")
            try:
                response = self.session.get(
                    endpoint,
                    params={"q": query, "format": "jsonv2", "addressdetails": 1, "limit": 10},
                    headers={"User-Agent": configured_ua},
                    timeout=(4, 12),
                )
                response.raise_for_status()
                results = response.json()
                ranked = []
                for item in results if isinstance(results, list) else []:
                    address = item.get("address") or {}
                    address_values = {_normalize(v) for v in address.values() if v}
                    display = _normalize(item.get("display_name", ""))
                    location_match = (
                        expected_location in address_values
                        or expected_location in display
                        or _normalize(item.get("name", "")) == expected_location
                    )
                    state_match = level != "District" or expected_state in address_values or expected_state in display
                    if location_match and state_match:
                        category = str(item.get("category") or item.get("class") or "").lower()
                        typ = str(item.get("type") or "").lower()
                        administrative = int(category == "boundary" or typ in {"administrative", "state", "county"})
                        ranked.append((administrative, item))
                if ranked:
                    ranked.sort(key=lambda pair: pair[0], reverse=True)
                    selected = ranked[0][1]
                    resolved = {
                        "lat": float(selected["lat"]),
                        "lon": float(selected["lon"]),
                        "display_name": selected.get("display_name", query),
                        "osm_type": selected.get("osm_type", ""),
                        "osm_id": selected.get("osm_id", ""),
                        "address": selected.get("address") or {},
                        "geocoder": "Nominatim",
                    }
                    self._geocode_cache[cache_key] = dict(resolved)
                    return resolved
                failures.append("Nominatim: no exact administrative-area match")
            except Exception as exc:
                failures.append(f"Nominatim: {type(exc).__name__}: {exc}")
        else:
            failures.append("Nominatim skipped: set LIDSS_GEO_USER_AGENT to a real app identity and contact")

        raise RuntimeError(
            f"All configured geocoders failed for {query}. " + " | ".join(failures)
        )

    @staticmethod
    def _overpass_element_point(element: Dict[str, Any]) -> Optional[Tuple[float, float]]:
        if "lat" in element and "lon" in element:
            return float(element["lat"]), float(element["lon"])
        center = element.get("center") or {}
        if "lat" in center and "lon" in center:
            return float(center["lat"]), float(center["lon"])
        geometry = element.get("geometry") or []
        if geometry:
            return (
                sum(float(p["lat"]) for p in geometry) / len(geometry),
                sum(float(p["lon"]) for p in geometry) / len(geometry),
            )
        return None

    def _overpass_query(self, query: str, timeout: int = 22) -> List[Dict[str, Any]]:
        """Query independent Overpass mirrors concurrently; return first valid result.

        A single slow community instance must not block the recovery attempt. Each
        request has a bounded timeout, and failures are collected for the audit.
        """
        configured = os.getenv("LIDSS_OVERPASS_URL", "https://overpass-api.de/api/interpreter").strip()
        endpoints = list(dict.fromkeys([
            configured,
            "https://overpass.kumi.systems/api/interpreter",
            "https://overpass.private.coffee/api/interpreter",
            "https://overpass.nchc.org.tw/api/interpreter",
        ]))
        headers = {
            "User-Agent": os.getenv(
                "LIDSS_GEO_USER_AGENT",
                "LIDSS-Location-Intelligence/1.0 (contact: configure-contact-in-env)",
            ),
            "Accept": "application/json",
        }
        errors: List[str] = []

        def fetch(endpoint: str) -> Tuple[str, List[Dict[str, Any]]]:
            response = requests.post(
                endpoint,
                data={"data": query},
                headers=headers,
                timeout=(4, max(8, min(int(timeout), 16))),
            )
            response.raise_for_status()
            payload = response.json()
            elements = payload.get("elements") if isinstance(payload, dict) else None
            if not isinstance(elements, list):
                raise ValueError("Overpass response has no elements array")
            return endpoint, elements

        # Run mirrors concurrently so one slow endpoint does not consume the
        # entire four-minute per-parameter budget before another is attempted.
        pool = ThreadPoolExecutor(max_workers=min(4, len(endpoints)))
        futures = {pool.submit(fetch, endpoint): endpoint for endpoint in endpoints}
        pending = set(futures)
        deadline = time.monotonic() + max(10, min(int(timeout) + 3, 20))
        try:
            while pending and time.monotonic() < deadline:
                done, pending = wait(
                    pending,
                    timeout=max(0.1, deadline - time.monotonic()),
                    return_when=FIRST_COMPLETED,
                )
                for future in done:
                    endpoint = futures[future]
                    try:
                        source, elements = future.result()
                        if elements:
                            for other in pending:
                                other.cancel()
                            pool.shutdown(wait=False, cancel_futures=True)
                            return elements
                        errors.append(f"{source}: valid response contained no matching elements")
                    except Exception as exc:
                        errors.append(f"{endpoint}: {type(exc).__name__}: {str(exc)[:120]}")
        finally:
            for future in pending:
                future.cancel()
            pool.shutdown(wait=False, cancel_futures=True)
        raise RuntimeError("All concurrent Overpass mirrors failed or returned no features. " + " | ".join(errors[:4]))


    def _read_nearest_from_local_matrix(
        self, metric: MetricMetadata, location_name: str, context: Dict[str, str],
        is_port: bool,
    ) -> Optional[Dict[str, Any]]:
        """Read a configured district/state-to-facility distance matrix when present."""
        configured_paths = []
        project_root = Path(__file__).resolve().parents[2]
        for attribute in ("proximity_matrix_source", "canonical_source_url", "source_url"):
            configured = str(getattr(metric, attribute, "") or "").strip()
            if not configured or configured.startswith(("http://", "https://")):
                continue
            normalized = configured.replace("\\", "/")
            raw_path = Path(normalized).expanduser()
            if raw_path.is_absolute():
                configured_paths.append(raw_path)
            else:
                configured_paths.extend([
                    Path.cwd() / raw_path,
                    project_root / raw_path,
                    project_root.parent / raw_path,
                ])
                prefix = f"{project_root.name}/"
                if normalized.startswith(prefix):
                    configured_paths.append(project_root / normalized[len(prefix):])
        aliases = {_normalize(x) for x in self._aliases(location_name)}
        facility_headers = (
            ("deendayal", "kandla", "mumbai", "jawaharlal nehru", "jnpa",
             "mormugao", "new mangalore", "cochin", "kochi", "chidambaranar",
             "tuticorin", "chennai", "kamarajar", "ennore", "visakhapatnam",
             "paradip", "paradeep", "syama prasad", "kolkata", "haldia")
            if is_port else
            ("airport", "bengaluru", "bangalore", "chennai", "mumbai", "hyderabad",
             "mangalore", "mangaluru", "hubli", "belgaum", "kochi", "cochin",
             "tirupati", "pune", "goa", "mysore", "shivamogga", "kalaburagi")
        )
        for path in dict.fromkeys(configured_paths):
            try:
                resolved = path.resolve()
                if not resolved.is_file() or resolved.suffix.lower() not in {".xlsx", ".xls", ".xlsm"}:
                    continue
                sheets = pd.read_excel(resolved, sheet_name=None, header=None)
                for sheet_name, frame in sheets.items():
                    if frame.empty:
                        continue
                    values = frame.fillna("").astype(str)
                    target_rows = []
                    for row_index in range(len(values)):
                        row_values = [_normalize(v) for v in values.iloc[row_index].tolist()]
                        if any(v in aliases for v in row_values if v):
                            target_rows.append(row_index)
                    for row_index in target_rows:
                        row = frame.iloc[row_index]
                        options = []
                        for col_index, cell in enumerate(row.tolist()):
                            try:
                                distance = float(str(cell).replace(",", "").strip())
                            except (TypeError, ValueError):
                                continue
                            if not pd.notna(distance) or distance < 0 or distance > 3000:
                                continue
                            header_parts = []
                            for header_row in range(0, row_index):
                                header_cell = str(frame.iat[header_row, col_index] if col_index < frame.shape[1] else "").strip()
                                if header_cell and header_cell.lower() != "nan":
                                    header_parts.append(header_cell)
                            header = " ".join(header_parts).strip()
                            header_norm = _normalize(header)
                            if not header or not any(token in header_norm for token in facility_headers):
                                continue
                            if is_port and not self._major_port_name(header):
                                continue
                            options.append((distance, header, col_index))
                        if not options:
                            continue
                        distance, facility_name, col_index = min(options, key=lambda item: item[0])
                        row_evidence = " | ".join(
                            str(value).strip() for value in frame.iloc[row_index].tolist()
                            if str(value).strip() and str(value).lower() != "nan"
                        )
                        return {
                            "name": facility_name,
                            "distance_km": distance,
                            "source_url": str(resolved),
                            "source_title": resolved.name,
                            "source_type": "Configured local proximity matrix",
                            "evidence": (
                                f"Workbook: {resolved.name}; sheet: {sheet_name}; "
                                f"location row: {row_evidence}; selected nearest facility column: "
                                f"{facility_name}; distance: {distance:g} km."
                            ),
                        }
            except Exception as exc:
                logger.warning("Could not read proximity matrix %s: %s", path, exc)
        return None

    def _find_nearby_infrastructure(
        self, metric: MetricMetadata, location_name: str, context: Dict[str, str]
    ) -> Tuple[Optional[ExtractedMetricValue], str, Dict[str, Any]]:
        """
        Geospatial recovery path for nearest airport/port/highway/road metrics.
        It deliberately permits the selected infrastructure to lie outside the
        selected district/state boundary. Distance is measured from the
        geocoder's representative administrative-area point.
        """
        code = str(metric.metric_code).upper()
        terms = _normalize(f"{metric.metric_name} {metric.definition} {metric.extraction_guideline}")
        is_airport = "airport" in terms or code.startswith("LOG-AIR")
        is_port = bool(re.search(r"\bport\b", terms)) or code.startswith("LOG-CMP")
        is_national_highway = "national highway" in terms or bool(re.search(r"\bnh\b", terms))
        is_highway = is_national_highway or "highway" in terms
        is_road = is_highway or "road" in terms
        if not any((is_airport, is_port, is_road)):
            return None, "Metric is not a supported proximity metric.", {}

        if is_airport or is_port:
            matrix = self._read_nearest_from_local_matrix(metric, location_name, context, is_port=is_port)
            if matrix:
                is_name_metric = (
                    str(getattr(metric, "data_type", "") or "").lower() == "string"
                    or str(getattr(metric, "unit", "") or "").strip().lower() == "name"
                    or str(getattr(metric, "scoring_type", "") or "").upper() == "NA"
                    or code in {"LOG-AIR-001", "LOG-CMP-001"}
                )
                unit = metric.expected_unit or metric.unit
                value = matrix["name"] if is_name_metric else round(float(matrix["distance_km"]), 2)
                candidate = ExtractedMetricValue(
                    location_name=location_name, metric_code=metric.metric_code,
                    metric_name=metric.metric_name, raw_value=value, unit=unit, year=None,
                    source_agency=metric.source_agency or "Configured LIDSS proximity dataset",
                    source_type=matrix["source_type"], source_document=matrix["source_title"],
                    source_url=matrix["source_url"], source_page_or_chunk=matrix["evidence"],
                    confidence_score=0.96, extraction_status="extracted",
                    explanation=(
                        f"Nearest facility resolved from the configured proximity matrix. "
                        f"The facility may be outside the selected {context.get('level', 'area')} boundary. "
                        f"{matrix['evidence']}"
                    ),
                    provenance=matrix["evidence"], geography_level=context.get("level"),
                    recovered_by_agent=True, recovery_agent="Agent 1 — Proximity Matrix Recovery",
                )
                validated = ExtractionValidator.validate_extracted_value(
                    candidate, metric, geography_context=context.get("level")
                )
                if validated.raw_value is not None and str(validated.extraction_status).lower() == "extracted":
                    audit = {
                        "geography_level": context.get("level"),
                        "state_name": context.get("state", ""),
                        "district_name": context.get("district", ""),
                        "providers": ["Configured local proximity matrix"],
                        "recovered_value": value, "unit": unit, "year": None,
                        "confidence_score": validated.confidence_score,
                        "source_url": matrix["source_url"],
                        "source_title": matrix["source_title"],
                        "source_type": matrix["source_type"],
                        "evidence_quote": matrix["evidence"],
                        "diagnostic": f"Nearest facility from local matrix: {matrix['name']} ({matrix['distance_km']:.2f} km).",
                    }
                    return validated, audit["diagnostic"], audit

        target = self._geocode_target(location_name, context)
        lat, lon = target["lat"], target["lon"]
        feature_label = "airport" if is_airport else "major port" if is_port else ("National Highway" if is_national_highway else "major road/highway")
        cache_key = (_normalize(location_name), _normalize(context.get("state", "")), feature_label)
        candidates = [dict(item) for item in self._nearby_cache.get(cache_key, [])]

        # Airport and major-port discovery is intentionally independent of Overpass.
        # Use an offline-capable catalogue first; Overpass is no longer a hard dependency.
        if not candidates and (is_airport or is_port):
            catalog_item = nearest_catalog_facility(lat, lon, "airport" if is_airport else "port")
            if catalog_item:
                candidates = [catalog_item]
                self._nearby_cache[cache_key] = [dict(catalog_item)]

        # Roads can use a locally cached GeoJSON network before public Overpass.
        if not candidates and is_road:
            local_road = nearest_road_from_geojson(lat, lon, national_highway=is_national_highway)
            if local_road:
                candidates = [local_road]
                self._nearby_cache[cache_key] = [dict(local_road)]

        if not candidates and is_airport:
            radius = 500000
            query = f"""
[out:json][timeout:20];
(
  nwr(around:{radius},{lat},{lon})[\"aeroway\"~\"^(airport|aerodrome)$\"][\"disused\"!~\"yes\"][\"abandoned\"!~\"yes\"];
);
out center tags;
"""
        elif not candidates and is_port:
            radius = 1800000
            query = f"""
[out:json][timeout:22];
(
  nwr(around:{radius},{lat},{lon})[\"harbour\"~\"^(yes|industrial)$\"];
  nwr(around:{radius},{lat},{lon})[\"landuse\"=\"port\"];
  nwr(around:{radius},{lat},{lon})[\"industrial\"=\"port\"];
  nwr(around:{radius},{lat},{lon})[\"seamark:type\"=\"harbour\"];
);
out center tags;
"""
        elif not candidates:
            radius = 50000
            highway_filter = '[\"ref\"~\"(^|;| )NH ?[0-9]+\",i]' if is_national_highway else '[\"highway\"~\"^(motorway|trunk|primary)$\"]'
            query = f"""
[out:json][timeout:20];
way(around:{radius},{lat},{lon}){highway_filter};
out geom tags;
"""

        if not candidates:
            # Large-radius Overpass queries are prone to server timeouts. Search
            # progressively from local to regional to national scale and stop as
            # soon as the requested feature class is found.
            radius_ladder = (
                [50000, 125000, 250000, 500000]
                if is_airport else
                [100000, 250000, 500000, 900000, 1800000]
                if is_port else
                [10000, 25000, 50000]
            )
            overpass_errors: List[str] = []
            for search_radius in radius_ladder:
                radius_query = re.sub(r"around:\d+,", f"around:{search_radius},", query)
                try:
                    elements = self._overpass_query(radius_query, timeout=18)
                except Exception as exc:
                    overpass_errors.append(f"{type(exc).__name__}: {str(exc)[:160]}")
                    logger.warning(
                        "Overpass search failed for %s at %skm radius: %s",
                        feature_label, round(search_radius / 1000), exc,
                    )
                    continue
                found_at_radius = []
                for element in elements:
                    tags = element.get("tags") or {}
                    name = str(tags.get("name") or tags.get("official_name") or tags.get("ref") or "").strip()
                    if not name:
                        continue
                    if is_port and not self._major_port_name(name):
                        continue
                    if is_national_highway and not re.search(r"\bNH\s*[-]?\s*\d+", str(tags.get("ref", name)), re.I):
                        continue
                    geometry = element.get("geometry") or []
                    if is_road and geometry:
                        distance, point = self._distance_to_geometry_km(lat, lon, geometry)
                    else:
                        point = self._overpass_element_point(element)
                        if not point:
                            continue
                        distance = self._haversine_km(lat, lon, point[0], point[1])
                    found_at_radius.append({
                        "name": name, "distance_km": distance,
                        "lat": point[0], "lon": point[1],
                        "osm_type": element.get("type", "way"),
                        "osm_id": element.get("id"),
                        "tags": tags,
                    })
                if found_at_radius:
                    candidates = found_at_radius
                    break
            self._nearby_cache[cache_key] = [dict(item) for item in candidates]
        if not candidates:
            errors = locals().get("overpass_errors", [])
            reason = (
                f"SOURCE_UNAVAILABLE: no Overpass endpoint returned data for {feature_label}; " + " | ".join(errors[:3])
                if errors else
                f"No matching {feature_label} was present in the available geographic catalogue/search area."
            )
            return None, reason, {
                "geography_level": context.get("level"),
                "state_name": context.get("state", ""),
                "district_name": context.get("district", ""),
                "geospatial_provider": "Local catalogue / OpenStreetMap fallback",
                "target_coordinates": {"lat": lat, "lon": lon},
                "candidate_count": 0,
                "source_errors": errors,
            }

        nearest = min(candidates, key=lambda item: item["distance_km"])
        is_name_metric = (
            str(getattr(metric, "data_type", "") or "").lower() == "string"
            or str(getattr(metric, "unit", "") or "").strip().lower() == "name"
            or str(getattr(metric, "scoring_type", "") or "").upper() == "NA"
            or code in {"LOG-AIR-001", "LOG-CMP-001"}
        )
        value: Any = nearest["name"] if is_name_metric else round(nearest["distance_km"], 2)
        unit = metric.expected_unit or metric.unit
        if not is_name_metric and str(unit).strip().lower() not in {"km", "kilometer", "kilometers"}:
            return None, f"Geospatial result is a distance in km but registry unit is {unit!r}; refusing unit conversion.", {
                "geography_level": context.get("level"),
                "geospatial_provider": "OpenStreetMap / Overpass",
            }

        osm_url = str(nearest.get("source_url") or (
            f"https://www.openstreetmap.org/{nearest.get('osm_type', 'node')}/{nearest.get('osm_id', '')}"
        ))
        evidence = str(nearest.get("evidence") or (
            f"Target area: {target['display_name']}. Nearest {feature_label}: {nearest['name']}. "
            f"Straight-line distance from representative area point: {nearest['distance_km']:.2f} km. "
            f"OSM object: {nearest.get('osm_type', 'unknown')}/{nearest.get('osm_id', 'unknown')}."
        ))
        candidate = ExtractedMetricValue(
            location_name=location_name,
            metric_code=metric.metric_code,
            metric_name=metric.metric_name,
            raw_value=value,
            unit=unit,
            year=None,
            source_agency=str(nearest.get("source", "OpenStreetMap contributors")),
            source_type=str(nearest.get("source_type", "Geospatial feature search")),
            source_document=str(nearest.get("source_title") or f"{nearest.get('provider', 'OpenStreetMap')} {feature_label}: {nearest['name']}"),
            source_url=osm_url,
            source_page_or_chunk=f"{nearest['osm_type']}/{nearest['osm_id']}",
            confidence_score=0.78,
            extraction_status="extracted",
            explanation=(
                f"Recovered using geospatial proximity search. The selected infrastructure may be outside "
                f"the target {context.get('level', 'area')} boundary. Distance is straight-line from the "
                f"geocoder's representative area point, not a road-route distance. {evidence}"
            ),
            nic_code="",
            provenance=evidence,
            geography_level=context.get("level"),
            recovered_by_agent=True,
            recovery_agent="Agent 1 — Geospatial Recovery",
        )
        validated = ExtractionValidator.validate_extracted_value(
            candidate, metric, geography_context=context.get("level")
        )
        if validated.raw_value is None or str(validated.extraction_status).lower() != "extracted":
            return None, f"Geospatial candidate failed LIDSS validation: {validated.explanation}", {
                "geospatial_provider": "OpenStreetMap / Overpass",
                "candidate_value": value, "candidate_source_url": osm_url,
                "candidate_evidence_quote": evidence,
            }

        audit = {
            "geography_level": context.get("level"),
            "state_name": context.get("state", ""),
            "district_name": context.get("district", ""),
            "providers": [str(nearest.get("provider", "OpenStreetMap Overpass"))],
            "geospatial_provider": str(nearest.get("provider", "OpenStreetMap / Overpass")),
            "target_coordinates": {"lat": lat, "lon": lon},
            "candidate_count": len(candidates),
            "recovered_value": value,
            "unit": unit,
            "year": None,
            "confidence_score": validated.confidence_score,
            "source_url": osm_url,
            "source_title": candidate.source_document,
            "source_type": candidate.source_type,
            "evidence_quote": evidence,
            "diagnostic": (
                f"Nearest {feature_label} found: {nearest['name']} at "
                f"{nearest['distance_km']:.2f} km straight-line distance using {nearest.get('provider', 'geospatial search')}."
            ),
        }
        return validated, audit["diagnostic"], audit


    def _recover_candidate(
        self, location_name: str, metric: MetricMetadata, nic_code: Optional[str],
    ) -> Tuple[Optional[ExtractedMetricValue], str, Dict[str, Any]]:
        context = self._location_context(location_name)
        metric_geo = str(getattr(metric, "geography_level", "") or getattr(metric, "level", "")).strip().lower()
        if not context["level"]:
            return None, "Target location is not present in the canonical LIDSS location master.", {
                "geography_level": "", "state_name": "", "district_name": "",
            }
        if self._is_proximity_metric(metric):
            candidate, diagnostic, geo_audit = self._find_nearby_infrastructure(metric, location_name, context)
            return candidate, diagnostic, geo_audit

        if metric_geo in {"state", "district"} and metric_geo.title() != context["level"]:
            return None, f"Metric is configured for {metric_geo.title()} geography, not {context['level']}.", {
                "geography_level": context["level"], "state_name": context["state"], "district_name": context["district"],
            }

        related_entity: Optional[str] = None
        related_audit: Dict[str, Any] = {}
        code = str(metric.metric_code).upper()
        metric_subject = _normalize(
            f"{getattr(metric, 'metric_name', '')} {getattr(metric, 'definition', '')}"
        )
        is_icd_or_cfs = any(term in metric_subject for term in (
            "inland container depot", "number of icds", " icd ",
            "container freight station", "number of cfss", " cfs ",
        ))
        if ((code.startswith("LOG-CMP-001-") and not is_icd_or_cfs)
                or (code.startswith("LOG-AIR-001-") and code != "LOG-AIR-001-1")):
            parent_code = "LOG-CMP-001" if code.startswith("LOG-CMP-001-") else "LOG-AIR-001"
            parent_name = "Closest Major Port" if parent_code == "LOG-CMP-001" else "Name of Airport"
            parent_metric = MetricMetadata(
                metric_code=parent_code, metric_name=parent_name,
                definition=f"Find the nearest {('major port' if parent_code == 'LOG-CMP-001' else 'operational airport')} to the selected area",
                unit="Name", expected_unit="Name", data_type="string",
                scoring_type="NA", geography_level="District",
                proximity_matrix_source=(
                    r"lidss_mvp\documents\uploads\port_distances (2).xlsx"
                    if parent_code == "LOG-CMP-001"
                    else r"lidss_mvp\documents\uploads\airport_distances.xlsx"
                ),
                source_url=(
                    r"lidss_mvp\documents\uploads\port_distances (2).xlsx"
                    if parent_code == "LOG-CMP-001"
                    else r"lidss_mvp\documents\uploads\airport_distances.xlsx"
                ),
            )
            parent_candidate, parent_diagnostic, related_audit = self._find_nearby_infrastructure(
                parent_metric, location_name, context
            )
            if parent_candidate is None:
                return None, f"Could not resolve the nearest related facility before extracting {metric.metric_name}: {parent_diagnostic}", related_audit
            related_entity = str(parent_candidate.raw_value)
            search_context = {
                "level": context["level"], "state": context.get("state", ""),
                "district": related_entity,
            }
            search_location = related_entity
        else:
            search_context = context
            search_location = location_name

        local_pages = self._load_configured_local_documents(metric)
        results, queries = self.multi_provider_search(metric, search_location, nic_code, search_context)
        audit = {
            "geography_level": context["level"],
            "state_name": context["state"],
            "district_name": context["district"],
            "related_entity": related_entity or "",
            "related_entity_resolution": related_audit,
            "search_queries": queries,
            "discovered_sources": results + [
                {"title": p["title"], "url": p["url"], "provider": p["provider"]}
                for p in local_pages
            ],
            "providers": sorted(
                {r.get("provider", "Unknown") for r in results}
                | {p.get("provider", "Unknown") for p in local_pages}
            ),
        }
        if not results and not local_pages:
            return None, "No public search results or readable configured local documents were discovered.", audit

        pages = local_pages + self._fetch_pages(results)
        audit["fetched_sources"] = [{
            "title": p["title"], "url": p["url"], "document_type": p["document_type"],
            "provider": p["provider"],
        } for p in pages]
        if not pages:
            return None, "Search discovered links, but no document could be downloaded and parsed.", audit

        aliases = [_normalize(alias) for alias in self._aliases(location_name)]
        metric_tokens = {
            token for token in _normalize(f"{metric.metric_name} {metric.metric_code}").split()
            if len(token) >= 4
        }
        state_token = _normalize(context.get("state", ""))
        def page_relevance(page: Dict[str, str]) -> Tuple[int, int, int]:
            content_norm = _normalize(page.get("content", ""))
            exact_location = int(any(alias and alias in content_norm for alias in aliases))
            if related_entity:
                exact_location = max(exact_location, int(_normalize(related_entity) in content_norm))
            metric_overlap = len(metric_tokens.intersection(content_norm.split()))
            state_match = int(bool(state_token and state_token in content_norm))
            return exact_location, state_match, metric_overlap
        pages.sort(key=page_relevance, reverse=True)

        prompt = self._prompt(
            location_name, metric, context, pages,
            self._aliases(related_entity) if related_entity else self._aliases(location_name),
            related_entity=related_entity,
        )
        try:
            schema = RecoveryPayload.model_json_schema()
            if self.llm_callable is ask_local_llm:
                raw = self.llm_callable(
                    prompt, response_schema=schema,
                    timeout_seconds=LLM_TIMEOUT_SECONDS,
                )
            else:
                raw = self.llm_callable(prompt)
            try:
                payload = RecoveryPayload.model_validate_json(raw)
            except (ValidationError, ValueError, TypeError, json.JSONDecodeError) as first_error:
                # One bounded schema-repair attempt. The model is given its own bad
                # response and exact validation errors; no fields are fabricated.
                repair_prompt = (
                    "Repair the following response into the required JSON schema. "
                    "Do not invent missing values. If evidence is insufficient, use null/empty fields and status missing.\n"
                    f"VALIDATION ERRORS: {str(first_error)[:1200]}\n"
                    f"INVALID RESPONSE: {str(raw)[:9000]}\n"
                    f"ORIGINAL EVIDENCE REQUEST: {prompt}"
                )
                if self.llm_callable is ask_local_llm:
                    repaired = self.llm_callable(
                        repair_prompt, response_schema=schema,
                        timeout_seconds=min(18.0, LLM_TIMEOUT_SECONDS),
                    )
                else:
                    repaired = self.llm_callable(repair_prompt)
                payload = RecoveryPayload.model_validate_json(repaired)
        except (ValidationError, ValueError, TypeError, json.JSONDecodeError) as exc:
            return None, f"Qwen response failed schema validation after one repair attempt: {type(exc).__name__}: {str(exc)[:240]}", audit
        except Exception as exc:
            return None, f"Qwen invocation failed: {type(exc).__name__}: {str(exc)[:240]}", audit

        audit["model_response"] = payload.model_dump(exclude={"extracted_value", "evidence_quote"})
        candidate_source_page = next(
            (page for page in pages if page["url"].rstrip("/") == payload.source_url.strip().rstrip("/")),
            None,
        )
        audit.update({
            "candidate_value": payload.extracted_value,
            "candidate_unit": payload.unit,
            "candidate_year": payload.year,
            "candidate_confidence_score": payload.confidence_score,
            "candidate_source_url": payload.source_url,
            "candidate_source_title": candidate_source_page["title"] if candidate_source_page else "",
            "candidate_evidence_quote": payload.evidence_quote,
            "candidate_geography_level": payload.geography_level,
        })
        candidate, diagnostic = self._verify_candidate(
            payload, location_name, metric, context, pages, nic_code,
            related_entity=related_entity,
        )
        if candidate is not None:
            audit.update({
                "recovered_value": candidate.raw_value,
                "unit": candidate.unit,
                "year": candidate.year,
                "confidence_score": candidate.confidence_score,
                "source_url": candidate.source_url,
                "source_title": candidate.source_document,
                "source_type": candidate.source_type,
                "evidence_quote": payload.evidence_quote,
            })
        return candidate, diagnostic, audit

    def recover_detailed(
        self, location_name: str, metric: MetricMetadata,
        nic_code: Optional[str] = None,
        failed_result: Optional[ExtractedMetricValue] = None,
        project_id: Optional[str] = None,
        attempt_id: Optional[str] = None,
    ) -> Tuple[Optional[ExtractedMetricValue], str]:
        """Run one auditable recovery attempt and preserve its final result in SQLite."""
        if failed_result is not None and not self.should_recover(failed_result):
            return None, "Primary extraction did not meet Agent 1 recovery trigger conditions."

        attempt_id = attempt_id or str(uuid.uuid4())
        started_at = datetime.now(timezone.utc).isoformat()
        context = self._location_context(location_name)
        base = {
            "attempt_id": attempt_id,
            "project_id": project_id or getattr(failed_result, "project_id", None) or "",
            "location_name": location_name,
            "state_name": context.get("state", ""),
            "district_name": context.get("district", ""),
            "geography_level": context.get("level", ""),
            "metric_code": metric.metric_code,
            "metric_name": metric.metric_name,
            "status": "RECOVERING",
            "unit": metric.expected_unit or metric.unit,
            "started_at": started_at,
        }
        if not self._persist_attempt_start(base):
            return None, "Recovery aborted: Agent 1 could not persist the audit record before starting."
        audit: Dict[str, Any] = {}
        deadline = time.monotonic() + RECOVERY_DEADLINE_SECONDS
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="agent1-parameter")
        future = executor.submit(self._recover_candidate, location_name, metric, nic_code)
        try:
            remaining = max(0.1, deadline - time.monotonic())
            candidate, diagnostic, audit = future.result(timeout=remaining)
            status = "RECOVERED" if candidate is not None else "MISSING"
            final = {
                **base,
                **audit,
                "status": status,
                "recovered_value": candidate.raw_value if candidate else None,
                "unit": candidate.unit if candidate else (metric.expected_unit or metric.unit),
                "year": candidate.year if candidate else None,
                "confidence_score": candidate.confidence_score if candidate else None,
                "source_url": candidate.source_url if candidate else "",
                "source_title": candidate.source_document if candidate else "",
                "diagnostic": diagnostic,
                "completed_at": datetime.now(timezone.utc).isoformat(),
            }
            if not self._persist_attempt_finish(attempt_id, final):
                return None, "Recovery result was not accepted because Agent 1 could not finalize its persistent audit record."
            return candidate, diagnostic
        except FuturesTimeoutError:
            future.cancel()
            diagnostic = f"Agent 1 exceeded the {int(RECOVERY_DEADLINE_SECONDS)}-second parameter deadline; marked MISSING and continued."
            self._persist_attempt_finish(attempt_id, {
                **base, **audit, "status": "MISSING", "recovered_value": None,
                "confidence_score": None, "source_url": "", "source_title": "",
                "diagnostic": diagnostic,
                "completed_at": datetime.now(timezone.utc).isoformat(),
            })
            return None, diagnostic
        except Exception as exc:
            diagnostic = f"Unexpected Agent 1 error: {type(exc).__name__}: {str(exc)[:240]}"
            self._persist_attempt_finish(attempt_id, {
                **base, "status": "MISSING", "diagnostic": diagnostic,
                "completed_at": datetime.now(timezone.utc).isoformat(),
                **audit,
            })
            logger.exception("Agent 1 recovery failed unexpectedly")
            return None, diagnostic
        finally:
            # Do not wait for a timed-out worker. It has no persistence authority;
            # only this request thread finalizes the audit record.
            executor.shutdown(wait=False, cancel_futures=True)

    @staticmethod
    def _persist_attempt_start(payload: Dict[str, Any]) -> bool:
        try:
            from src.database import create_agent1_attempt
            create_agent1_attempt(payload)
            return True
        except Exception:
            logger.exception("Could not persist Agent 1 attempt start")
            return False

    @staticmethod
    def _persist_attempt_finish(attempt_id: str, payload: Dict[str, Any]) -> bool:
        try:
            from src.database import update_agent1_attempt
            update_agent1_attempt(attempt_id, payload)
            return True
        except Exception:
            logger.exception("Could not persist Agent 1 attempt completion")
            return False

    def recover(
        self, location_name: str, metric: MetricMetadata,
        nic_code: Optional[str] = None,
        failed_result: Optional[ExtractedMetricValue] = None,
    ) -> Optional[ExtractedMetricValue]:
        candidate, _ = self.recover_detailed(location_name, metric, nic_code, failed_result)
        return candidate


# Backward-compatible singleton name used by server.py.
extraction_recovery_agent = ExtractionRecoveryAgent()
