"""Deterministic source-driven ETL for configured official PDF/HTML metrics."""
from __future__ import annotations
from pandas.core.computation import pytables
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, Optional
import pandas as pd
from src.extraction.source_fetcher import global_source_fetcher, OfficialSourceFetcher
from src.models import ExtractedMetricValue, MetricMetadata


class DeterministicSourceExtractor:
    """Extract metric values only from configured official source metadata."""

    @staticmethod
    def source_not_configured(location_name: str, metric: MetricMetadata, nic_code: str = "") -> ExtractedMetricValue:
        return ExtractedMetricValue(
            location_name=location_name,
            metric_code=metric.metric_code,
            metric_name=metric.metric_name,
            raw_value=None,
            unit=metric.unit,
            year=metric.data_year,
            source_agency=metric.source_agency,
            source_type=metric.source_type,
            source_document=metric.expected_document or metric.source_name or "SOURCE_NOT_CONFIGURED",
            source_url=metric.canonical_source_url or metric.source_url or "",
            source_page_or_chunk=metric.expected_table or "SOURCE_NOT_CONFIGURED",
            confidence_score=0.0,
            extraction_status="SOURCE_NOT_CONFIGURED",
            explanation=(
                f"Source metadata is not configured for {metric.metric_code}. "
                "No fallback dataset or guessed value was used."
            ),
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            nic_code=nic_code,
            provenance="SOURCE_NOT_CONFIGURED",
            geography_level=metric.geography_level,
        )

    @classmethod
    def extract(cls, location_name: str, metric: MetricMetadata, nic_code: str = "") -> ExtractedMetricValue:
        source_url = (metric.canonical_source_url or metric.source_url or "").strip()
        method = (metric.extraction_method or "").strip().lower()
        if not source_url:
            return cls.source_not_configured(location_name, metric, nic_code)

        clean_source_url = source_url.split("?")[0].lower()

        if clean_source_url.endswith(".csv") and metric.metric_code in {
            "LOG-ROAD-001-1", "LOG-ROAD-001-2", "LOG-ROAD-001-3", "LOG-ROAD-001-4"
        }:
            return cls._extract_road_csv(location_name, metric, nic_code, source_url)

        if clean_source_url.endswith((".xlsx", ".xls")):
            return cls._extract_from_xlsx(
                location_name=location_name,
                metric=metric,
                nic_code=nic_code,
                source_url=source_url,
            )

        if method in {
            "url_extractor",
            "html_table_extractor",
            "official_web_adapter",
            "excel_table_extractor",
        } or not clean_source_url.endswith(".pdf"):
            return cls._extract_from_url(
                location_name,
                metric,
                nic_code,
                source_url,
            )

        return cls._extract_from_pdf(
            location_name,
            metric,
            nic_code,
            source_url,
        )

    @classmethod
    def _extract_road_csv(cls, location_name: str, metric: MetricMetadata,
                          nic_code: str, source_url: str) -> ExtractedMetricValue:
        """Read the exact state and road measure from the configured BRS CSV."""
        columns = {
            "LOG-ROAD-001-1": "National Highways",
            "LOG-ROAD-001-2": "Road Density per 1000 Sq. Km - National Highways",
            "LOG-ROAD-001-3": "State Highways",
            "LOG-ROAD-001-4": "Road Density per 1000 Sq. Km - State Highways",
        }
        path = global_source_fetcher.download_file(source_url)
        if path is None:
            return cls._result(location_name, metric, nic_code, None, source_url,
                               "Configured road CSV unavailable", None)
        try:
            table = pd.read_csv(path)
            column = columns[metric.metric_code]
            if column not in table.columns or "Name of the States" not in table.columns:
                raise ValueError(f"Expected road CSV columns missing: {column}")
            key = lambda value: re.sub(r"[^a-z0-9]", "", str(value).lower())
            matches = table[table["Name of the States"].map(key) == key(location_name)]
            if len(matches) != 1:
                raise ValueError(f"Expected one state row, found {len(matches)}")
            value = pd.to_numeric(matches.iloc[0][column], errors="coerce")
            if pd.isna(value) or value < 0:
                raise ValueError("State value is missing or invalid")
            return cls._result(location_name, metric, nic_code, float(value), source_url,
                               f"BRS 2018-19 CSV; state={location_name}; column={column}", str(path))
        except (ValueError, KeyError, pd.errors.ParserError) as exc:
            return cls._result(location_name, metric, nic_code, None, source_url,
                               f"Road CSV lookup failed: {exc}", str(path))

    @classmethod
    def _extract_from_url(cls, location_name: str, metric: MetricMetadata, nic_code: str, source_url: str) -> ExtractedMetricValue:
        fetched = global_source_fetcher.fetch_url(source_url)
        tables = OfficialSourceFetcher.parse_html_tables(fetched.get("content", ""))
        value, source_ref = cls._find_value_in_tables(location_name, metric, tables)
        if value is None:
            value, source_ref = cls._find_value_in_text(location_name, metric, fetched.get("content", ""))

        return cls._result(location_name, metric, nic_code, value, source_url, source_ref, fetched.get("file_path"))

    @classmethod
    def _extract_from_xlsx(
        cls,
        location_name: str,
        metric: MetricMetadata,
        nic_code: str,
        source_url: str,
    ) -> ExtractedMetricValue:
        """Deterministically extract a configured metric from an XLSX workbook.

        Supports both common workbook layouts used by LIDSS:
        1. Row-oriented tables: State/District/Entity + metric columns.
        2. Matrix tables: State/District + Metric row + entity columns.

        The workbook itself decides the sheet/layout. No port-only, airport-only,
        electricity-only, or water-only restriction is applied here. The YAML
        source_url remains the routing/source-of-truth boundary.
        """

        target = cls._safe_filename(metric, source_url)
        xlsx_path = global_source_fetcher.download_file(
            source_url,
            target_filename=target,
        )

        if not xlsx_path:
            return cls._result(
                location_name,
                metric,
                nic_code,
                None,
                source_url,
                "Download failed",
                None,
            )

        try:
            excel = pd.ExcelFile(xlsx_path)
        except Exception as exc:
            return cls._result(
                location_name,
                metric,
                nic_code,
                None,
                source_url,
                f"XLSX workbook could not be opened: {exc}",
                str(xlsx_path),
            )

        def normalize(value: Any) -> str:
            if value is None:
                return ""
            text = str(value).strip().lower()
            if text in {"nan", "none", "nat"}:
                return ""
            text = text.replace("&", " and ")
            text = re.sub(r"[\u2010-\u2015]", "-", text)
            text = re.sub(r"[\(\)\[\]{}:,./\\_%-]+", " ", text)
            text = re.sub(r"[^a-z0-9]+", " ", text)
            return re.sub(r"\s+", " ", text).strip()

        def tokens(value: Any) -> set[str]:
            return {
                t for t in normalize(value).split()
                if len(t) >= 3
            }

        metric_name = normalize(getattr(metric, "metric_name", ""))
        location_norm = normalize(location_name)
        geography = normalize(getattr(metric, "geography_level", "") or "district")

        is_str_metric = (
            str(getattr(metric, "data_type", "") or "").strip().lower() == "string"
            or str(getattr(metric, "unit", "") or "").strip().lower() in {"name", "status"}
            or str(getattr(metric, "scoring_type", "") or "").strip().upper() == "NA"
            or str(getattr(metric, "score_type", "") or "").strip().upper() == "NA"
            or str(getattr(metric, "metric_code", "")).strip().startswith("UTL-WARE-00")
        )

        # Entity aliases used across the supplied airport/port workbooks.
        alias_groups = [
            {"bengaluru urban", "bangalore urban", "bengaluru", "bangalore", "kempegowda intl blr", "kempegowda international airport", "bengaluru airport", "bangalore airport", "blr"},
            {"kolkata", "calcutta", "netaji subhash chandra bose intl ccu", "netaji subhash chandra bose international airport", "kolkata airport", "ccu"},
            {"chennai", "madras", "chennai intl maa", "chennai international airport", "chennai airport", "maa"},
            {"indira gandhi intl del", "indira gandhi international airport", "delhi airport", "del"},
            {"chhatrapati shivaji maharaj intl bom", "mumbai airport", "bom"},
            {"rajiv gandhi intl hyd", "hyderabad airport", "hyd"},
            {"cochin intl cok", "cochin international airport", "kochi airport", "cok"},
            {"chennai port", "chennai"},
            {"cochin port", "cochin", "kochi port", "kochi"},
            {"deendayal port kandla", "deendayal port", "kandla port"},
            {"jnpa nhava sheva", "jnpa", "jawaharlal nehru port", "nhava sheva"},
            {"paradip port", "paradip"},
            {"smpa kolkata ds", "syama prasad mookerjee port", "kolkata dock system", "kolkata port"},
            {"mormugao port", "mormugao"},
            {"mumbai port", "mumbai"},
            {"visakhapatnam port", "visakhapatnam", "vizag port"},
            {"kamarajar port ennore", "kamarajar port", "ennore port"},
            {"v o chidambaranar port", "v o c port", "voc port", "tuticorin port"},
            {"new mangalore port", "new mangalore"},
            {"smpa haldia dc", "smpa haldia d c", "haldia dock complex", "haldia dock complex hdc", "haldia port"},
        ]
        alias_groups = [{normalize(x) for x in group} for group in alias_groups]

        def entity_matches(candidate: Any) -> bool:
            c = normalize(candidate)
            if not c or not location_norm:
                return False
            if c == location_norm:
                return True
            if location_norm in c or c in location_norm:
                return True
            for group in alias_groups:
                if location_norm in group and c in group:
                    return True
            # Airport/port code/name overlap, e.g. BLR in a longer label.
            lt = tokens(location_name)
            ct = tokens(candidate)
            if lt and ct and len(lt & ct) >= max(1, min(2, len(lt))):
                return True
            return False

        # Metric aliases are intentionally generic. Exact/near-exact YAML names
        # remain highest priority; workbook labels may add units or FY suffixes.
        def metric_score(candidate: Any) -> int:
            c = normalize(candidate)
            if not c or not metric_name:
                return 0
            if c == metric_name:
                return 1000
            if metric_name in c or c in metric_name:
                return 800
            mt = tokens(metric_name)
            ct = tokens(candidate)
            if not mt or not ct:
                return 0
            overlap = len(mt & ct)
            if overlap == 0:
                return 0
            # Ignore generic words that appear in many metrics.
            generic = {"number", "total", "annual", "current", "installed", "capacity", "groundwater", "water", "resource", "power"}
            meaningful = (mt - generic) & (ct - generic)
            score = overlap * 50 + len(meaningful) * 75
            return score if overlap >= min(2, len(mt)) else 0

        def choose_header(path: str, sheet_name: str) -> Optional[int]:
            """Find the real table header instead of assuming row 5 forever."""
            best_header = None
            best_score = -1
            # Score column *labels*, not arbitrary occurrences of words such as
            # "State" or "District".  A data row can contain both words (for
            # example its geography-level value) and previously beat the real
            # header row in long-format workforce workbooks.
            structural_labels = {
                "state", "state name", "state ut name", "district", "district name",
                "parameter", "parameter name", "metric", "metric name", "metric value",
                "value", "unit", "geography level", "airport name", "port name",
                "major port name", "performance parameter metric",
                "official government source reference",
            }
            for header in range(0, 10):
                try:
                    probe = pd.read_excel(path, sheet_name=sheet_name, header=header, nrows=8)
                except Exception:
                    continue
                cols = [normalize(c) for c in probe.columns]
                text = " ".join(cols)
                exact_structural = sum(1 for c in cols if c in structural_labels)
                score = exact_structural * 6
                if any(c in {"district", "district name"} for c in cols):
                    score += 4
                if any(c in {"state", "state name", "state ut name"} for c in cols):
                    score += 3
                if any(c in {"metric", "metric name", "metric value", "parameter", "parameter name",
                             "performance parameter metric"} for c in cols):
                    score += 5
                if any(c in {"airport name", "port name", "major port name"} for c in cols):
                    score += 5
                if any(metric_score(c) > 0 for c in cols):
                    score += 8
                non_unnamed = sum(1 for c in cols if not c.startswith("unnamed") and len(c) > 2)
                score += non_unnamed
                if metric_score(text) > 0:
                    score += 2
                if score > best_score:
                    best_score = score
                    best_header = header
            return best_header if best_score > 0 else None

        sheets: list[tuple[str, pd.DataFrame]] = []
        for sheet_name in excel.sheet_names:
            header = choose_header(str(xlsx_path), sheet_name)
            if header is None:
                continue
            try:
                df = pd.read_excel(
                    xlsx_path,
                    sheet_name=sheet_name,
                    header=header,
                ).dropna(how="all")
                if df.empty:
                    continue
                df.columns = [str(c).strip() for c in df.columns]
                sheets.append((sheet_name, df))
            except Exception:
                continue

        if not sheets:
            return cls._result(
                location_name,
                metric,
                nic_code,
                None,
                source_url,
                "No readable tabular worksheet found",
                str(xlsx_path),
            )

        # ---------- 0. EXACT LONG-FORMAT MATCH ----------
        # Prefer an exact YAML parameter label before any fuzzy row/matrix
        # interpretation.  This is the lossless path for supplied workbooks
        # whose rows are (State, District, Parameter Name, Metric Value).
        for sheet_name, df in sheets:
            columns_by_name = {normalize(col): col for col in df.columns}
            param_col = next((columns_by_name[key] for key in (
                "parameter name", "metric name", "parameter", "metric",
                "performance parameter metric",
            ) if key in columns_by_name), None)
            value_col = next((columns_by_name[key] for key in (
                "metric value", "metric value data", "value",
            ) if key in columns_by_name), None)
            district_col = next((columns_by_name[key] for key in (
                "district", "district name",
            ) if key in columns_by_name), None)
            state_col = next((columns_by_name[key] for key in (
                "state", "state name", "state ut name",
            ) if key in columns_by_name), None)
            entity_col = district_col if geography in {"district", "both"} else state_col
            entity_col = entity_col or district_col or state_col
            if param_col is None or value_col is None or entity_col is None:
                continue
            for idx, row in df.iterrows():
                if normalize(row.get(param_col)) != metric_name or not entity_matches(row.get(entity_col)):
                    continue
                raw = row.get(value_col)
                value = cls._coerce_xlsx_value_str(raw) if is_str_metric else cls._coerce_xlsx_value(raw)
                if value is not None:
                    return cls._result(
                        location_name, metric, nic_code, value, source_url,
                        f"Sheet '{sheet_name}' | exact parameter '{row.get(param_col)}' | entity '{row.get(entity_col)}'",
                        str(xlsx_path),
                    )

        # ---------- 1. ROW-ORIENTED WORKBOOKS ----------
        # Examples: AIRPORT_WISE_METRICS and District_Groundwater_Dashboard.
        row_candidates: list[tuple[int, str, pd.DataFrame, Any, Any]] = []

        for sheet_name, df in sheets:
            cols = list(df.columns)
            norm_cols = {normalize(c): c for c in cols}

            # Metric columns: all columns except metadata/entity columns.
            metric_cols: list[tuple[int, Any]] = []
            for col in cols:
                score = metric_score(col)
                if score >= 50:
                    metric_cols.append((score, col))

            if not metric_cols:
                continue

            # Determine which entity column should drive the lookup.
            entity_cols: list[tuple[int, Any]] = []
            for col in cols:
                n = normalize(col)
                score = 0
                if n in {"airport name", "major port name", "port name", "district name"}:
                    score += 100
                if "district" in n:
                    score += 80 if geography in {"district", "both"} else 20
                if "state" in n or "ut name" in n:
                    score += 80 if geography in {"state", "both"} else 10
                if "airport" in n or "port" in n:
                    score += 60
                if score:
                    entity_cols.append((score, col))

            if not entity_cols:
                continue

            # Try strongest metric/entity combination first.
            for mscore, metric_col in sorted(metric_cols, reverse=True):
                for escore, entity_col in sorted(entity_cols, reverse=True):
                    matches = [idx for idx, value in df[entity_col].items() if entity_matches(value)]
                    if not matches:
                        continue

                    # Prefer an exact metric match and an exact entity match.
                    for idx in matches:
                        raw = df.loc[idx, metric_col]
                        value = cls._coerce_xlsx_value_str(raw) if is_str_metric else cls._coerce_xlsx_value(raw)
                        if value is not None:
                            row_candidates.append((mscore + escore, sheet_name, df, metric_col, idx))
                            break

        if row_candidates:
            row_candidates.sort(key=lambda x: x[0], reverse=True)
            _, sheet_name, df, metric_col, idx = row_candidates[0]
            value = cls._coerce_xlsx_value_str(df.loc[idx, metric_col]) if is_str_metric else cls._coerce_xlsx_value(df.loc[idx, metric_col])
            return cls._result(
                location_name,
                metric,
                nic_code,
                value,
                source_url,
                f"Sheet '{sheet_name}' | entity row | metric column '{metric_col}'",
                str(xlsx_path),
            )

        # ---------- 2. MATRIX WORKBOOKS ----------
        # Examples: AIRPORT_PERFORMANCE_MATRIX and PORT_PERFORMANCE_MATRIX.
        for sheet_name, df in sheets:
            cols = list(df.columns)
            metric_col = None
            for col in cols:
                n = normalize(col)
                if "performance parameter" in n or n in {"metric", "metric name", "parameter metric"}:
                    metric_col = col
                    break
            if metric_col is None:
                # Generic fallback: a column with high metric similarity.
                candidates = [(metric_score(c), c) for c in cols]
                candidates = [(s, c) for s, c in candidates if s >= 50]
                if candidates:
                    metric_col = max(candidates, key=lambda x: x[0])[1]
            if metric_col is None:
                continue

            entity_cols = [c for c in cols if c != metric_col]
            # Remove obvious metadata columns; the remaining named columns can be entities.
            entity_cols = [
                c for c in entity_cols
                if normalize(c) not in {"state", "state ut name", "district", "district name", "unit"}
            ]

            matching_entities = [c for c in entity_cols if entity_matches(c)]
            if not matching_entities:
                continue

            # Strongest entity match first.
            entity_col = max(
                matching_entities,
                key=lambda c: 1000 if normalize(c) == location_norm else len(tokens(c) & tokens(location_name)),
            )

            metric_rows = []
            for idx, value in df[metric_col].items():
                score = metric_score(value)
                if score:
                    metric_rows.append((score, idx))

            if not metric_rows:
                continue

            metric_rows.sort(reverse=True)
            best_score, best_idx = metric_rows[0]
            raw_value = df.loc[best_idx, entity_col]
            value = cls._coerce_xlsx_value_str(raw_value) if is_str_metric else cls._coerce_xlsx_value(raw_value)
            if value is None:
                continue

            return cls._result(
                location_name,
                metric,
                nic_code,
                value,
                source_url,
                f"Sheet '{sheet_name}' | metric row '{df.loc[best_idx, metric_col]}' | entity column '{entity_col}'",
                str(xlsx_path),
            )

        # ---------- 3. LONG-FORMAT WORKBOOKS ----------
        # Examples: WORKFORCE_SKILL_MATRIX, ECONOMIC_PERFORMANCE_MATRIX,
        #           REGULATORY_INCENTIVE_MATRIX, WAREHOUSING_PERFORMANCE_MATRIX.
        # Layout: one row per (entity × metric). Columns = State, District, Parameter Name, Unit,
        #         Geography Level, Metric Value / Metric Value / Data, Source.
        for sheet_name, df in sheets:
            cols = list(df.columns)

            # Locate the "parameter/metric name" column.
            param_col = None
            for col in cols:
                n = normalize(col)
                if n in {"parameter name", "performance parameter metric", "parameter metric name",
                          "performance parameter   metric"}:
                    param_col = col
                    break
                # Broader: any column whose header contains 'parameter' and 'metric'
                if ("parameter" in n and "metric" in n) or ("performance" in n and "parameter" in n):
                    param_col = col
                    break
            if param_col is None:
                # Try: a column whose header is exactly "metric" or contains "parameter"
                for col in cols:
                    n = normalize(col)
                    if n in {"parameter", "metric"}:
                        param_col = col
                        break
                    if "parameter" in n and "name" in n:
                        param_col = col
                        break
            if param_col is None:
                continue

            # Locate the "metric value" column.
            value_col = None
            for col in cols:
                n = normalize(col)
                if n in {"metric value", "value", "metric value data"}:
                    value_col = col
                    break
                if "metric" in n and "value" in n:
                    value_col = col
                    break
            if value_col is None:
                continue

            # Locate the best entity column (District > State).
            long_entity_col = None
            for col in cols:
                n = normalize(col)
                if "district" in n:
                    long_entity_col = col
                    break
            if long_entity_col is None:
                for col in cols:
                    n = normalize(col)
                    if "state" in n:
                        long_entity_col = col
                        break
            if long_entity_col is None:
                continue

            # Find rows where entity matches AND parameter/metric name matches.
            best_val = None
            best_param_score = 0
            for idx, row in df.iterrows():
                if not entity_matches(row.get(long_entity_col)):
                    continue
                row_param = row.get(param_col)
                sc = metric_score(row_param)
                if sc > 0 and sc > best_param_score:
                    raw = row.get(value_col)
                    candidate = cls._coerce_xlsx_value_str(raw) if is_str_metric else cls._coerce_xlsx_value(raw)
                    if candidate is not None:
                        best_val = candidate
                        best_param_score = sc

            if best_val is not None:
                return cls._result(
                    location_name,
                    metric,
                    nic_code,
                    best_val,
                    source_url,
                    f"Sheet '{sheet_name}' | long-format | param col '{param_col}' | value col '{value_col}'",
                    str(xlsx_path),
                )

        return cls._result(
            location_name,
            metric,
            nic_code,
            None,
            source_url,
            f"No deterministic XLSX match for location '{location_name}' and metric '{metric.metric_name}'",
            str(xlsx_path),
        )

    @staticmethod
    def _coerce_xlsx_value(value: Any) -> Optional[float]:
        """Convert an XLSX cell to a numeric value, including TRUE/FALSE."""
        if value is None:
            return None
        try:
            if pd.isna(value):
                return None
        except Exception:
            pass

        if isinstance(value, bool):
            return 1.0 if value else 0.0

        text = str(value).strip()
        if not text:
            return None

        if text.lower() == "true":
            return 1.0
        if text.lower() == "false":
            return 0.0

        text = text.replace(",", "").replace("%", "").strip()
        try:
            return float(text)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _coerce_xlsx_value_str(value: Any) -> Optional[str]:
        """Return XLSX cell value as a clean string (for data_type: string metrics)."""
        if value is None:
            return None
        try:
            if pd.isna(value):
                return None
        except Exception:
            pass
        text = str(value).strip().replace("\u2212", "-")
        return text if text and text.lower() not in {"nan", "none", "nat", ""} else None

    @classmethod
    def _extract_from_pdf(
        cls,
        location_name: str,
        metric: MetricMetadata,
        nic_code: str,
        source_url: str
    ) -> ExtractedMetricValue:

        target = cls._safe_filename(metric, source_url)

        pdf_path = global_source_fetcher.download_file(
            source_url,
            target_filename=target
        )

        if not pdf_path:
            return cls._result(
                location_name,
                metric,
                nic_code,
                None,
                source_url,
                "Download failed",
                None
            )

        value, source_ref = cls._find_value_in_pdf_tables(
            pdf_path=Path(pdf_path),
            location_name=location_name,
            metric=metric
        )

        return cls._result(
            location_name,
            metric,
            nic_code,
            value,
            source_url,
            source_ref,
            str(pdf_path)
        )

    @classmethod
    def _find_value_in_pdf_tables(
        cls,
        pdf_path: Path,
        location_name: str,
        metric: MetricMetadata
    ) -> tuple[Optional[float], str]:

        try:
            import pdfplumber

            expected_table = (
                str(getattr(metric, "expected_table", "") or "")
                .strip()
            )

            metric_code = str(
                getattr(metric, "metric_code", "") or ""
            ).strip()

            metric_name = str(
                getattr(metric, "metric_name", "") or ""
            ).strip()

            data_year = str(
                getattr(metric, "data_year", "") or ""
            ).strip()

            # ---------------------------------------------------------
            # NORMALIZATION
            # ---------------------------------------------------------

            def normalize(value: Any) -> str:
                text = str(value or "").lower()

                text = text.replace("\n", " ")
                text = text.replace("\r", " ")

                text = re.sub(
                    r"[\u2010-\u2015]",
                    "-",
                    text
                )

                text = re.sub(
                    r"\s+",
                    " ",
                    text
                )

                return text.strip()

            expected_table_norm = normalize(expected_table)
            location_norm = normalize(location_name)
            metric_name_norm = normalize(metric_name)

            # ---------------------------------------------------------
            # YEAR
            # ---------------------------------------------------------

            target_year = data_year

            if not target_year:

                if "fy(25)" in metric_name_norm or "fy25" in metric_name_norm:
                    target_year = "2024-25"

                elif "fy(24)" in metric_name_norm or "fy24" in metric_name_norm:
                    target_year = "2023-24"

                elif "fy(23)" in metric_name_norm or "fy23" in metric_name_norm:
                    target_year = "2023-2024"

                elif "fy(22)" in metric_name_norm or "fy22" in metric_name_norm:
                    target_year = "2021-22"

            target_year = normalize(target_year)

            print(
                "\n========== STRICT PDF TABLE EXTRACTION =========="
            )
            print(f"Metric code: {metric_code}")
            print(f"Metric name: {metric_name}")
            print(f"Expected table: {expected_table}")
            print(f"Target year: {target_year}")
            print(f"Target entity: {location_name}")
            print("=================================================")

            # ---------------------------------------------------------
            # TABLE IDENTIFIER
            # Example:
            # Table 9 - Major Port-wise Container Traffic handled
            # ---------------------------------------------------------

            table_number = None

            table_match = re.search(
                r"\btable\s+(\d+)\b",
                expected_table_norm
            )

            if table_match:
                table_number = table_match.group(1)

            # ---------------------------------------------------------
            # YEAR ALIASES
            # ---------------------------------------------------------

            year_aliases = set()

            if target_year:

                year_aliases.add(target_year)

                year_match = re.match(
                    r"(\d{4})-(\d{2,4})",
                    target_year
                )

                if year_match:

                    start_year = year_match.group(1)
                    end_part = year_match.group(2)

                    end_year = (
                        end_part
                        if len(end_part) == 4
                        else start_year[:2] + end_part
                    )

                    year_aliases.update({
                        f"{start_year}-{end_part}",
                        f"{start_year}/{end_part}",
                        f"{start_year}/{end_year}",
                        f"fy {start_year}-{end_part}",
                        f"fy{start_year}-{end_part}",
                    })

            # ---------------------------------------------------------
            # PORT NAME ALIASES
            # Only normalization / official naming variants.
            # No numeric guessing.
            # ---------------------------------------------------------

            port_aliases = {
                "spm kolkata (kds)": [
                    "spm kolkata (kds)",
                    "syama prasad mookerjee port",
                    "syama prasad mukherjee port",
                    "kolkata dock system",
                    "kds"
                ],
                "jnpa (nhava sheva)": [
                    "jnpa (nhava sheva)",
                    "jawaharlal nehru port",
                    "jawaharlal nehru port authority",
                    "jnpa"
                ],
                "deendayal port (kandla)": [
                    "deendayal port",
                    "deendayal port authority",
                    "kandla"
                ],
                "kamarajar port (ennore)": [
                    "kamarajar port",
                    "kamarajar port authority",
                    "ennore"
                ],
                "v.o. chidambaranar port": [
                    "v.o. chidambaranar port",
                    "v.o. chidambaranar port authority",
                    "voc port"
                ],
                "new mangalore port": [
                    "new mangalore port",
                    "new mangalore port authority"
                ],
                "haldia dock complex (hdc)": [
                    "haldia dock complex", "haldia dock complex (hdc)",
                    "smpa haldia d.c", "smpa haldia dc", "haldia dock complex (h.d.c.)"
                ],
                "cochin port": [
                    "cochin port",
                    "cochin port authority"
                ],
                "mormugao port": [
                    "mormugao port",
                    "mormugao port authority"
                ],
                "mumbai port": [
                    "mumbai port",
                    "mumbai port authority"
                ],
                "visakhapatnam port": [
                    "visakhapatnam port",
                    "visakhapatnam port authority"
                ],
                "paradip port": [
                    "paradip port",
                    "paradip port authority"
                ],
                "chennai port": [
                    "chennai port",
                    "chennai port authority"
                ],
            }

            entity_aliases = port_aliases.get(
                location_norm,
                [location_norm]
            )

            entity_aliases = [
                normalize(x)
                for x in entity_aliases
                if normalize(x)
            ]

            # ---------------------------------------------------------
            # NUMERIC PARSER
            # ---------------------------------------------------------

            def numeric_value(value: Any) -> Optional[float]:

                if value is None:
                    return None

                text = str(value).strip()

                if not text:
                    return None

                # Remove commas.
                text = text.replace(",", "")

                matches = re.findall(
                    r"(?<!\w)(-?\d+(?:\.\d+)?)(?!\w)",
                    text
                )

                for match in matches:

                    try:
                        number = float(match)
                    except ValueError:
                        continue

                    # Never treat years as metric values.
                    if number in {
                        2020,
                        2021,
                        2022,
                        2023,
                        2024,
                        2025,
                        2026
                    }:
                        continue

                    return number

                return None

            # ---------------------------------------------------------
            # OPEN PDF
            # ---------------------------------------------------------

            with pdfplumber.open(pdf_path) as pdf:

                for page_number, page in enumerate(
                    pdf.pages,
                    start=1
                ):

                    page_text = normalize(
                        page.extract_text() or ""
                    )

                    # -------------------------------------------------
                    # STRICT TABLE CHECK
                    # -------------------------------------------------

                    table_number_match = True

                    if table_number:
                        table_number_match = bool(
                            re.search(
                                rf"\btable\s+{re.escape(table_number)}\b",
                                page_text
                            )
                        )

                    if not table_number_match:
                        continue

                    # -------------------------------------------------
                    # TABLE TITLE CHECK
                    # -------------------------------------------------

                    expected_tokens = [
                        normalize(token)
                        for token in re.findall(
                            r"[A-Za-z]{4,}",
                            expected_table_norm
                        )
                    ]

                    expected_tokens = [
                        token
                        for token in expected_tokens
                        if token not in {
                            "table",
                            "major",
                            "ports"
                        }
                    ]

                    title_hits = sum(
                        token in page_text
                        for token in expected_tokens
                    )

                    # Require meaningful title evidence.
                    if expected_tokens and title_hits < 2:
                        continue

                    print(
                        f"✅ EXPECTED TABLE PAGE FOUND: "
                        f"page {page_number}"
                    )

                    tables = page.extract_tables()

                    for table_index, raw_table in enumerate(
                        tables or [],
                        start=1
                    ):

                        if not raw_table or len(raw_table) < 2:
                            continue

                        # -------------------------------------------------
                        # FIND YEAR COLUMN
                        # -------------------------------------------------

                        year_column_index = None

                        # Search first few rows because PDF headers
                        # can span multiple rows.
                        for row in raw_table[:4]:

                            for col_index, cell in enumerate(row):

                                cell_norm = normalize(cell)

                                if any(
                                    alias in cell_norm
                                    for alias in year_aliases
                                ):
                                    year_column_index = col_index
                                    break

                            if year_column_index is not None:
                                break

                        if year_column_index is None:
                            continue

                        # -------------------------------------------------
                        # FIND EXACT ENTITY ROW
                        # -------------------------------------------------

                        matching_rows = []

                        for row_index, row in enumerate(
                            raw_table[1:],
                            start=1
                        ):

                            row_text = normalize(
                                " ".join(
                                    str(cell or "")
                                    for cell in row
                                )
                            )

                            matched_alias = None

                            for alias in entity_aliases:

                                if alias and alias in row_text:
                                    matched_alias = alias
                                    break

                            if matched_alias:
                                matching_rows.append(
                                    (
                                        row_index,
                                        row,
                                        matched_alias
                                    )
                                )

                        if len(matching_rows) != 1:

                            if len(matching_rows) > 1:
                                print(
                                    f"⚠️ AMBIGUOUS ENTITY: "
                                    f"{location_name} "
                                    f"on page {page_number}, "
                                    f"table {table_index}"
                                )

                            continue

                        row_index, matched_row, matched_alias = (
                            matching_rows[0]
                        )

                        # -------------------------------------------------
                        # GET VALUE FROM EXACT YEAR COLUMN
                        # -------------------------------------------------

                        if (
                            year_column_index
                            >= len(matched_row)
                        ):
                            continue

                        raw_value = matched_row[
                            year_column_index
                        ]

                        value = numeric_value(raw_value)

                        if value is None:
                            continue

                        print(
                            f"✅ STRICT MATCH: "
                            f"{location_name} | "
                            f"page={page_number} | "
                            f"table={table_index} | "
                            f"year={target_year} | "
                            f"value={value}"
                        )

                        return (
                            value,
                            (
                                f"Page {page_number}, "
                                f"Table {table_index}, "
                                f"Expected source table: "
                                f"{expected_table}, "
                                f"Entity: {location_name}, "
                                f"Year: {target_year}"
                            )
                        )

            return (
                None,
                (
                    f"STRICT EXTRACTION FAILED: "
                    f"Could not uniquely locate "
                    f"'{location_name}' in "
                    f"'{expected_table}' for "
                    f"'{target_year}'"
                )
            )

        except Exception as exc:

            return (
                None,
                f"PDF table extraction failed: {exc}"
            )

    @staticmethod
    def _safe_filename(metric: MetricMetadata, source_url: str) -> str:
        clean_url = source_url.lower().split("?")[0]
        if clean_url.endswith(".pdf"):
            suffix = ".pdf"
        elif clean_url.endswith(".xlsx"):
            suffix = ".xlsx"
        elif clean_url.endswith(".xls"):
            suffix = ".xls"
        else:
            suffix = ".bin"
        clean_code = re.sub(r"[^A-Za-z0-9_.-]+", "_", metric.metric_code)
        return f"{clean_code}{suffix}"

    @classmethod
    def _location_tokens(cls, location_name: str, metric: MetricMetadata) -> Iterable[str]:
        yield location_name
        for attr in ("source_name", "expected_table", "expected_document"):
            value = getattr(metric, attr, "") or ""
            if value:
                yield value

    @classmethod
    def _find_value_in_tables(
        cls,
        location_name: str,
        metric: MetricMetadata,
        tables: Iterable[pd.DataFrame]
    ) -> tuple[Optional[float], str]:

        expected_table = (metric.expected_table or "").lower().strip()

        # Tokens for the requested entity/location.
        location_terms = [
            t.lower()
            for t in re.findall(r"[A-Za-z0-9]+", location_name)
            if len(t) > 2
        ]

        # Metric terms.
        metric_terms = [
            t.lower()
            for t in re.findall(r"[A-Za-z]{4,}", metric.metric_name)
        ]

        # Year-specific targeting.
        metric_name = str(metric.metric_name or "").lower()

        target_year = str(
            getattr(metric, "data_year", "") or ""
        ).strip()

        if not target_year:
            if "fy(25)" in metric_name or "fy25" in metric_name:
                target_year = "2024-2025"
            elif "fy(24)" in metric_name or "fy24" in metric_name:
                target_year = "2023-2024"
            elif "fy(23)" in metric_name or "fy23" in metric_name:
                target_year = "2022-2023"
            elif "fy(22)" in metric_name or "fy22" in metric_name:
                target_year = "2021-2022"
            else:
                target_year = None

        # Process every extracted table independently.
        for table_idx, df in enumerate(tables or []):

            if df is None or df.empty:
                continue

            # 1. Prefer the configured expected table.
            table_text = " ".join(
                [str(c) for c in df.columns]
                + [str(x) for x in df.head(10).values.flatten()]
            ).lower()

            if expected_table:
                expected_tokens = [
                    t.lower()
                    for t in re.findall(r"[A-Za-z0-9]+", expected_table)
                    if len(t) >= 3
                ]

                if expected_tokens:
                    matched_tokens = sum(
                        token in table_text
                        for token in expected_tokens
                    )

                    if matched_tokens < min(3, len(expected_tokens)):
                        continue

            # 2. Identify the correct year column.
            selected_column = None
            year_aliases = set()

            if target_year:
                start_year = target_year.split("-")[0]

                try:
                    end_year = target_year.split("-")[1]
                except IndexError:
                    end_year = ""

                if end_year:
                    end_short = end_year[-2:]

                    year_aliases = {
                        target_year,
                        f"{start_year}-{end_year}",
                        f"{start_year}-{end_short}",
                        f"{start_year}/{end_short}",
                        f"{start_year}/{end_year}",
                        f"fy {start_year}-{end_short}",
                        f"fy {start_year}-{end_year}",
                        f"fy{start_year}-{end_short}",
                        f"fy{start_year}-{end_year}",
                    }

                    year_aliases = {
                        re.sub(r"[\u2010-\u2015]", "-", x.lower().strip())
                        for x in year_aliases
                    }

            if year_aliases:
                for col in df.columns:
                    col_text = str(col).lower().strip()

                    col_text = re.sub(
                        r"[\u2010-\u2015]",
                        "-",
                        col_text,
                    )

                    col_text = re.sub(
                        r"\s+",
                        " ",
                        col_text,
                    )

                    if any(alias in col_text for alias in year_aliases):
                        selected_column = col
                        break

            # ------------------------------------------------------------
            # 3. FIND EXACT ENTITY ROW
            # ------------------------------------------------------------
            # For port metrics the location_name passed here is the
            # resolved nearest-port name, e.g.:
            #   Chennai Port
            #   SPM Kolkata (KDS)
            #
            # Never select a row merely because it contains a similar
            # metric word or an unrelated number.
            # ------------------------------------------------------------

            best_row = None
            best_score = 0

            normalized_location = re.sub(
                r"[^a-z0-9]+",
                " ",
                location_name.lower()
            ).strip()

            location_terms = [
                token
                for token in normalized_location.split()
                if len(token) > 2
            ]

            for row_idx, row in df.iterrows():

                row_text = " ".join(
                    str(v) for v in row.values
                )

                row_normalized = re.sub(
                    r"[^a-z0-9]+",
                    " ",
                    row_text.lower()
                ).strip()

                # Exact entity phrase match gets highest priority.
                if normalized_location and normalized_location in row_normalized:
                    score = 1000
                else:
                    matched_location_terms = sum(
                        token in row_normalized
                        for token in location_terms
                    )

                    if matched_location_terms == 0:
                        continue

                    score = matched_location_terms * 100

                if score > best_score:
                    best_score = score
                    best_row = row

            if best_row is None:
                return (
                    None,
                    f"STRICT EXTRACTION FAILED: entity "
                    f"'{location_name}' not found in expected table "
                    f"'{metric.expected_table}'"
                )

            # 4. Extract ONLY from the requested year column.
            if selected_column is not None:
                cell = best_row[selected_column]

                value = cls._pick_numeric([cell])

                if value is not None:
                    return (
                        value,
                        f"Table {table_idx + 1}, "
                        f"entity row matched, column '{selected_column}'"
                    )

            return (
                None,
                f"STRICT EXTRACTION FAILED: year column "
                f"'{target_year}' not found for entity "
                f"'{location_name}' in '{metric.expected_table}'"
            )

            # 5. If headers were flattened by PDF extraction,
            # inspect row values using the metric year.
        #     if target_year:

        #         row_values = list(best_row.values)
        #         numeric_values = []

        #         for value in row_values:
        #             number = cls._pick_numeric([value])

        #             if number is not None:
        #                 numeric_values.append(number)

        #         # Do NOT blindly return the first number.
        #         if len(numeric_values) > 1:
        #             return (
        #                 None,
        #                 f"Table {table_idx + 1}: "
        #                 f"matching entity found but year column "
        #                 f"'{target_year}' could not be identified"
        #             )

        #     # 6. For non-year metrics, use the single numeric cell only.
        #     numeric_values = []

        #     for value in best_row.values:
        #         number = cls._pick_numeric([value])

        #         if number is not None:
        #             numeric_values.append(number)

        #     if len(numeric_values) == 1:
        #         return (
        #             numeric_values[0],
        #             f"Table {table_idx + 1}, matching entity row"
        #         )

        # return None, "No unambiguous matching table row/column"


    @classmethod
    def _find_value_in_text(
        cls,
        location_name: str,
        metric: MetricMetadata,
        text: str
    ) -> tuple[Optional[float], str]:

        if not text:
            return None, "No source text"

        location_terms = [
            t.lower()
            for t in re.findall(r"[A-Za-z0-9]+", location_name)
            if len(t) > 2
        ]

        metric_terms = [
            t.lower()
            for t in re.findall(r"[A-Za-z]{4,}", metric.metric_name)
        ]

        metric_name = str(metric.metric_name or "").lower()

        target_year = None

        if "fy(25)" in metric_name or "fy25" in metric_name:
            target_year = "2024-2025"
        elif "fy(24)" in metric_name or "fy24" in metric_name:
            target_year = "2023-2024"
        elif "fy(23)" in metric_name or "fy23" in metric_name:
            target_year = "2022-2023"

        for line_no, line in enumerate(text.splitlines(), start=1):

            lower = line.lower()

            location_hit = (
                not location_terms
                or sum(token in lower for token in location_terms) >= 1
            )

            metric_hit = (
                not metric_terms
                or sum(token in lower for token in metric_terms) >= 2
            )

            if not (location_hit and metric_hit):
                continue

            # For FY-specific metrics, require the requested year
            # to appear in the same text context.
            if target_year:
                year_hit = (
                    f"fy{target_year}" in lower
                    or f"fy ({target_year})" in lower
                    or f"20{target_year}" in lower
                )

                if not year_hit:
                    continue

            numbers = []

            for match in re.findall(
                r"(?<!\w)([0-9]+(?:,[0-9]+)*(?:\.[0-9]+)?)(?!\w)",
                line
            ):
                number = float(match.replace(",", ""))

                if number not in {
                    2020, 2021, 2022, 2023,
                    2024, 2025, 2026
                }:
                    numbers.append(number)

            # Only accept a text line when there is exactly one
            # unambiguous numeric value.
            if len(numbers) == 1:
                return numbers[0], f"Text line {line_no}"

        return None, "No unambiguous matching text line"

    @classmethod
    def _find_value_in_pdf_text(cls, pdf_path: Path, location_name: str, metric: MetricMetadata) -> tuple[Optional[float], str]:
        try:
            import pdfplumber

            with pdfplumber.open(pdf_path) as pdf:
                for page_idx, page in enumerate(pdf.pages, start=1):
                    value, ref = cls._find_value_in_text(location_name, metric, page.extract_text() or "")
                    if value is not None:
                        return value, f"Page {page_idx}, {ref}"
        except Exception as exc:
            return None, f"PDF text extraction failed: {exc}"
        return None, "No matching PDF text"

    @staticmethod
    def _pick_numeric(values: Iterable[Any]) -> Optional[float]:
        for value in values:
            for match in re.findall(r"(?<!\w)([0-9]+(?:,[0-9]+)*(?:\.[0-9]+)?)(?!\w)", str(value)):
                try:
                    number = float(match.replace(",", ""))
                except ValueError:
                    continue
                if number in {2020, 2021, 2022, 2023, 2024, 2025, 2026}:
                    continue
                return number
        return None

    @staticmethod
    def _result(
        location_name: str,
        metric: MetricMetadata,
        nic_code: str,
        value: Optional[float],
        source_url: str,
        source_ref: str,
        cached_path: Optional[str],
    ) -> ExtractedMetricValue:
        if value is not None:
            status = "extracted"
            confidence = 0.95
        elif source_ref == "Download failed":
            status = "missing"
            confidence = 0.0
        else:
            status = "needs_review"
            confidence = 0.0
        return ExtractedMetricValue(
            location_name=location_name,
            metric_code=metric.metric_code,
            metric_name=metric.metric_name,
            raw_value=value,
            unit=metric.unit,
            year=OfficialSourceFetcher.extract_dynamic_year(url=source_url, document_name=metric.expected_document or metric.source_name),
            source_agency=metric.source_agency,
            source_type=metric.source_type,
            source_document=metric.expected_document or metric.source_name or Path(cached_path or source_url).name,
            source_url=source_url,
            source_page_or_chunk=source_ref,
            confidence_score=confidence,
            extraction_status=status,
            explanation=(
                f"Deterministic ETL {'extracted' if value is not None else 'could not locate'} "
                f"{metric.metric_code} from configured official source."
            ),
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            nic_code=nic_code,
            provenance=f"{metric.source_agency or metric.source_name} | {source_url} | {source_ref}",
            geography_level=metric.geography_level,
        )
