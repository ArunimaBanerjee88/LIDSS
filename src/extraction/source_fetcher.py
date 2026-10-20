"""Official Web Data Ingestion & Caching Layer for EY LIDSS.

Provides deterministic, resilient HTTP/HTTPS fetching of official government portals,
downloading and caching public PDFs, Excel/CSV datasets, and HTML tables with
full cryptographic provenance and audit metadata.
"""

import os
import json
import hashlib
import re
from io import StringIO
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple
from datetime import datetime

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import urllib3
import pandas as pd

# Suppress TLS verification warnings for government domains with self-signed / missing intermediate CAs
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Cache directories
BASE_DIR = Path(__file__).resolve().parent.parent.parent
CACHE_DIR = BASE_DIR / "data" / "cache"
SOURCES_CACHE_DIR = CACHE_DIR / "sources"
METADATA_FILE = CACHE_DIR / "metadata.json"

# Ensure directories exist
SOURCES_CACHE_DIR.mkdir(parents=True, exist_ok=True)


class OfficialSourceFetcher:
    """Enterprise ingestion client for official government websites, datasets, and publications."""

    DEFAULT_USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/128.0.0.0 Safari/537.36"
    )

    def __init__(self, timeout: int = 12):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": self.DEFAULT_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/pdf,application/vnd.ms-excel,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        })

        # Configure resilient retry strategy
        retry_strategy = Retry(
            total=3,
            backoff_factor=0.5,
            status_forcelist=[429, 500, 502, 503, 504],
            raise_on_status=False
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

        self.metadata = self._load_metadata()

    def _load_metadata(self) -> Dict[str, Any]:
        """Load persistent cache metadata index."""
        if METADATA_FILE.exists():
            try:
                with open(METADATA_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    def _save_metadata(self):
        """Persist cache metadata index."""
        try:
            with open(METADATA_FILE, "w", encoding="utf-8") as f:
                json.dump(self.metadata, f, indent=2)
        except Exception:
            pass

    @staticmethod
    def _url_hash(url: str) -> str:
        """Deterministic 16-char hash for URL caching."""
        return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]

    @classmethod
    def extract_dynamic_year(cls, url: Optional[str] = None, document_name: Optional[str] = None) -> int:
        """Dynamically extract publication/data year from document name, headers, or URL without hardcoding."""
        current_year = datetime.now().year
        combined = f"{document_name or ''} {url or ''}"
        fy_match = re.search(r'20(\d{2})[-–](\d{2})', combined)
        if fy_match:
            end_yy = int(fy_match.group(2))
            return 2000 + end_yy
        year_matches = re.findall(r'\b(20[1-3][0-9])\b', combined)
        if year_matches:
            years = [int(y) for y in year_matches]
            return max(years)
        return current_year

    def check_reachability(self, url: str) -> Tuple[bool, int, str]:
        """Verify if an official source URL is currently reachable."""
        try:
            resp = self.session.head(url, timeout=self.timeout, allow_redirects=True, verify=False)
            if resp.status_code in [200, 301, 302, 403]:  # Some govt portals return 403 on HEAD but 200 on GET
                if resp.status_code == 403:
                    get_resp = self.session.get(url, timeout=self.timeout, verify=False, stream=True)
                    return get_resp.status_code == 200, get_resp.status_code, "OK" if get_resp.status_code == 200 else f"HTTP {get_resp.status_code}"
                return True, resp.status_code, "OK"
            return False, resp.status_code, f"HTTP {resp.status_code}"
        except requests.exceptions.SSLError as e:
            return False, 0, f"SSL Handshake Error: {str(e)[:60]}"
        except requests.exceptions.Timeout:
            return False, 0, "Connection Timeout (>12s)"
        except Exception as e:
            return False, 0, f"Network Error: {str(e)[:60]}"

    def fetch_url(self, url: str, force_refresh: bool = False) -> Dict[str, Any]:
        """Fetch an official public webpage or API endpoint with local caching."""
        h = self._url_hash(url)
        cache_entry = self.metadata.get(h)
        cached_file = SOURCES_CACHE_DIR / f"{h}.html"

        if not force_refresh and cache_entry and cached_file.exists():
            try:
                content = cached_file.read_text(encoding="utf-8")
                return {
                    "url": url,
                    "final_url": cache_entry.get("final_url", url),
                    "status_code": 200,
                    "content": content,
                    "is_cached": True,
                    "retrieved_at": cache_entry.get("retrieved_at", ""),
                    "content_hash": cache_entry.get("content_hash", ""),
                    "file_path": str(cached_file)
                }
            except Exception:
                pass

        try:
            resp = self.session.get(url, timeout=self.timeout, verify=False, allow_redirects=True)
            status = resp.status_code
            final_url = resp.url
            content = resp.text
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            c_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()

            if status == 200:
                cached_file.write_text(content, encoding="utf-8")
                self.metadata[h] = {
                    "url": url,
                    "final_url": final_url,
                    "retrieved_at": now_str,
                    "content_hash": c_hash,
                    "content_type": resp.headers.get("Content-Type", "text/html"),
                    "file_name": f"{h}.html",
                    "status_code": 200
                }
                self._save_metadata()

            return {
                "url": url,
                "final_url": final_url,
                "status_code": status,
                "content": content,
                "is_cached": False,
                "retrieved_at": now_str,
                "content_hash": c_hash,
                "file_path": str(cached_file) if status == 200 else None
            }
        except Exception as e:
            return {
                "url": url,
                "final_url": url,
                "status_code": 0,
                "content": "",
                "error": str(e),
                "is_cached": False,
                "retrieved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "content_hash": "",
                "file_path": None
            }

    def download_file(self, url: str, target_filename: Optional[str] = None, force_refresh: bool = False) -> Optional[Path]:
        """Download a public PDF, XLSX, or CSV file from an official portal to the local cache."""
        h = self._url_hash(url)
        ext = ".bin"
        clean_url = url.split("?")[0].lower()
        if clean_url.endswith(".pdf"):
            ext = ".pdf"
        elif clean_url.endswith(".xlsx"):
            ext = ".xlsx"
        elif clean_url.endswith(".xls"):
            ext = ".xls"
        elif clean_url.endswith(".csv"):
            ext = ".csv"

        filename = target_filename or f"{h}{ext}"
        target_path = SOURCES_CACHE_DIR / filename

        # 1. Check local documents/uploads first for verified government publications
        url_basename = Path(url.split("?")[0]).name
        local_candidates = [
            BASE_DIR / "documents" / "uploads" / url_basename,
            BASE_DIR / "documents" / "uploads" / filename,
        ]
        if target_filename:
            local_candidates.append(BASE_DIR / "documents" / "uploads" / target_filename)
        for cand in local_candidates:
            if cand.exists():
                return cand

        if not force_refresh and target_path.exists():
            return target_path

        try:
            resp = self.session.get(url, timeout=30, verify=False, stream=True, allow_redirects=True)
            if resp.status_code == 200:
                with open(target_path, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=65536):
                        if chunk:
                            f.write(chunk)

                with open(target_path, "rb") as f:
                    c_hash = hashlib.sha256(f.read()).hexdigest()

                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self.metadata[h] = {
                    "url": url,
                    "final_url": resp.url,
                    "retrieved_at": now_str,
                    "content_hash": c_hash,
                    "content_type": resp.headers.get("Content-Type", ""),
                    "file_name": filename,
                    "status_code": 200
                }
                self._save_metadata()
                return target_path
            return None
        except Exception:
            return None

    @staticmethod
    def parse_html_tables(html_text: str) -> List[pd.DataFrame]:
        """Parse all HTML tables from text into pandas DataFrames."""
        if not html_text or "<table" not in html_text.lower():
            return []
        try:
            return pd.read_html(StringIO(html_text), flavor="lxml")
        except Exception:
            try:
                return pd.read_html(StringIO(html_text))
            except Exception:
                return []

    @staticmethod
    def parse_excel_tables(file_path: Path) -> Dict[str, pd.DataFrame]:
        """Read all sheets from an Excel file into a dictionary of DataFrames."""
        if not file_path.exists():
            return {}
        try:
            return pd.read_excel(file_path, sheet_name=None)
        except Exception:
            return {}

    @staticmethod
    def parse_csv_table(file_path: Path) -> Optional[pd.DataFrame]:
        """Read a CSV file into a pandas DataFrame."""
        if not file_path.exists():
            return None
        try:
            return pd.read_csv(file_path)
        except Exception:
            return None

    @staticmethod
    def extract_pdf_tables(pdf_path: Path, page_numbers: Optional[List[int]] = None) -> List[pd.DataFrame]:
        """Extract structured tables from PDF pages using pdfplumber."""
        if not pdf_path.exists():
            return []
        tables_df = []
        try:
            import pdfplumber
            with pdfplumber.open(pdf_path) as pdf:
                pages_to_read = page_numbers if page_numbers else range(1, len(pdf.pages) + 1)
                for p_num in pages_to_read:
                    if 1 <= p_num <= len(pdf.pages):
                        page = pdf.pages[p_num - 1]
                        extracted = page.extract_tables()
                        for tbl in extracted:
                            if tbl and len(tbl) > 1:
                                headers = [str(c).replace("\n", " ").strip() if c is not None else f"col_{i}" for i, c in enumerate(tbl[0])]
                                df = pd.DataFrame(tbl[1:], columns=headers)
                                tables_df.append(df)
        except Exception:
            pass
        return tables_df

    def get_cache_stats(self) -> Dict[str, Any]:
        """Return summary of cached documents and retrieval timestamps."""
        files = list(SOURCES_CACHE_DIR.glob("*"))
        total_size = sum(f.stat().st_size for f in files if f.is_file())
        return {
            "cached_files_count": len(files),
            "total_cache_size_mb": round(total_size / (1024 * 1024), 2),
            "tracked_urls_count": len(self.metadata),
            "cache_dir": str(SOURCES_CACHE_DIR)
        }

    def clear_cache(self):
        """Clear all local cached documents and reset metadata."""
        for f in SOURCES_CACHE_DIR.glob("*"):
            try:
                if f.is_file():
                    f.unlink()
            except Exception:
                pass
        self.metadata = {}
        self._save_metadata()


# Global singleton
global_source_fetcher = OfficialSourceFetcher()
