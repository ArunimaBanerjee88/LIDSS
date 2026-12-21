"""Deterministic GIS extraction for district-level road metrics."""

from __future__ import annotations
from asyncio import transports
from os import path
from asyncio import protocols
import math
import re
import pandas as pd 
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
import io
import json
import requests
import pandas as pd
from src.config import UPLOADS_DIR
from src.extraction.gis.district_boundary import DEFAULT_BOUNDARY_PATH, find_district_feature
from src.extraction.gis.road_network import DEFAULT_ROADS_PATH, load_and_clip_roads
from src.models import ExtractedMetricValue, MetricMetadata

BASE_DIR = Path(__file__).resolve().parents[3]


class GISExtractor:
    """
    GIS calculations for:
      - LOG-ROAD-001-5 : Number of National Highways through district
      - LOG-ROAD-001-6 : Length of National Highways through district
      - LOG-ROAD-001-7 : Total road density
      - LOG-CMP-001    : Nearest major port identification
      - LOG-AIR-001    : Nearest airport identification
      - LOG-AIR-001-1  : Distance to nearest airport

    Road extraction and airport/port proximity are intentionally isolated.
    Airport/port failures must never affect road GIS extraction.
    """


    # MAIN GIS ENTRY POINT

    @classmethod
    def extract(
        cls,
        location_name: str,
        metric: MetricMetadata,
        state: str = "",
        district: str = "",
        city: str = "",
        nic_code: str = "",
    ) -> ExtractedMetricValue:

        code = metric.metric_code
        district_name = district if district or state else location_name

        # AIRPORT / PORT PROXIMITI
        # These are deliberately handled before road processing.
        # If anything fails here, only that metric becomes missing.
        # Road metrics are completely unaffected.

        if code in {"LOG-CMP-001"}:
            return cls._extract_nearest_port(
                location_name=location_name,
                metric=metric,
                state=state,
                district=district_name,
                nic_code=nic_code,
            )

        if code in {"LOG-AIR-001", "LOG-AIR-001-1"}:
            return cls._extract_nearest_airport(
                location_name=location_name,
                metric=metric,
                state=state,
                district=district_name,
                nic_code=nic_code,
            )

        # ROAD GIS
        # ONLY LOG-ROAD-001-5 / 6 / 7 COME THROUGH HERE

        if code not in {
            "LOG-ROAD-001-5",
            "LOG-ROAD-001-6",
            "LOG-ROAD-001-7",
        }:
            return cls._missing(
                location_name,
                metric,
                nic_code,
                f"GIS metric {code} is not handled by GISExtractor",
            )

        # District boundary
        boundary_raw = str(
            getattr(metric, "gis_boundary_source", None)
            or ""
        ).strip()
        boundary_path = Path(boundary_raw) if boundary_raw else DEFAULT_BOUNDARY_PATH
        if not boundary_path.is_absolute():
            boundary_path = BASE_DIR / boundary_path

        if not boundary_path.exists():
            return cls._missing(
                location_name, metric, nic_code,
                f"Configured district boundary source not found: {boundary_path}"
            )

        feature = find_district_feature(
            state,
            district_name,
            geojson_path=boundary_path,
        )

        if not feature:
            return cls._missing(
                location_name,
                metric,
                nic_code,
                f"District boundary for {district_name}, {state} "
                f"not found at {boundary_path}",
            )

        # OSM road network
        roads_path_raw = (
            getattr(metric, "gis_roads_source", None)
            or getattr(metric, "roads_source", None)
            or ""
        ).strip()

        roads_path = Path(roads_path_raw) if roads_path_raw else DEFAULT_ROADS_PATH
        if not roads_path.is_absolute():
            roads_path = BASE_DIR / roads_path

        if not roads_path.exists():
            return cls._missing(
                location_name, metric, nic_code,
                f"Configured OSM road source not found: {roads_path}. "
                "Do not fall back to another geographic coverage file."
            )

        road_records, message = load_and_clip_roads(
            feature,
            roads_path=roads_path,
        )

        if not road_records:
            return cls._missing(
                location_name,
                metric,
                nic_code,
                message,
            )

        # LOG-ROAD-001-5
        # Number of National Highways through district
        if code == "LOG-ROAD-001-5":

            nh_by_ref = defaultdict(float)

            for rec in road_records:
                if not cls._is_national_highway(rec):
                    continue

                ref = cls._normalise_nh_ref(rec.get("ref"))

                if not ref:
                    continue

                nh_by_ref[ref] += float(
                    rec.get("length_km") or 0.0
                )

            value = float(
                len(
                    [
                        ref
                        for ref, km in nh_by_ref.items()
                        if km > 0
                    ]
                )
            )

            refs = ", ".join(
                f"{ref}: {km:.2f} km"
                for ref, km in sorted(nh_by_ref.items())
            )

            return cls._success(
                location_name=location_name,
                metric=metric,
                value=value,
                nic_code=nic_code,
                boundary_path=boundary_path,
                roads_path=roads_path,
                source_page_or_chunk=refs or "No National Highway found",
                message=message,
                district_name=district_name,
                state=state,
            )

        # LOG-ROAD-001-6
        # Total National Highway length through district

        if code == "LOG-ROAD-001-6":

            nh_by_ref = defaultdict(float)

            for rec in road_records:
                if not cls._is_national_highway(rec):
                    continue

                ref = cls._normalise_nh_ref(rec.get("ref"))

                if not ref:
                    continue

                nh_by_ref[ref] += float(
                    rec.get("length_km") or 0.0
                )

            value = float(sum(nh_by_ref.values()))

            refs = ", ".join(
                f"{ref}: {km:.2f} km"
                for ref, km in sorted(nh_by_ref.items())
            )

            return cls._success(
                location_name=location_name,
                metric=metric,
                value=value,
                nic_code=nic_code,
                boundary_path=boundary_path,
                roads_path=roads_path,
                source_page_or_chunk=refs or "No National Highway found",
                message=message,
                district_name=district_name,
                state=state,
            )

        # LOG-ROAD-001-7
        # Total road density
        # IMPORTANT:
        # This remains TOTAL clipped road length, not only NH.

        if code == "LOG-ROAD-001-7":

            total_road_km = sum(
                float(rec.get("length_km") or 0.0)
                for rec in road_records
            )

            area_sq_km = cls._district_area_sq_km(feature)

            if not area_sq_km or area_sq_km <= 0:
                return cls._missing(
                    location_name,
                    metric,
                    nic_code,
                    "District area could not be calculated",
                )

            value = (
                total_road_km
                / area_sq_km
                * 1000.0
            )

            return cls._success(
                location_name=location_name,
                metric=metric,
                value=value,
                nic_code=nic_code,
                boundary_path=boundary_path,
                roads_path=roads_path,
                source_page_or_chunk=(
                    f"Total clipped road length: "
                    f"{total_road_km:.2f} km; "
                    f"District area: "
                    f"{area_sq_km:.2f} km²"
                ),
                message=message,
                district_name=district_name,
                state=state,
            )

        # Safety fallback
        return cls._missing(
            location_name,
            metric,
            nic_code,
            f"GIS metric {code} is not mapped",
        )

    # ROAD HELPERS

    @staticmethod
    def _is_national_highway(record: Dict[str, Any]) -> bool:
        """
        Return True only for National Highway records.

        We deliberately do NOT count every road as an NH.
        """

        ref = str(record.get("ref") or "").strip().upper()
        highway = str(record.get("highway") or "").strip().upper()

        # Typical OSM references:
        # NH 44
        # NH44
        # NH-44
        # N.H.44
        if re.search(r"\bN\.?H\.?[\s\-\.]*\d+", ref):
            return True

        # Some datasets may identify the feature through the
        # highway field / name.
        if "NATIONAL HIGHWAY" in highway:
            return True

        if highway.startswith("NH"):
            return True

        return False

    @staticmethod
    def _normalise_nh_ref(ref: Any) -> Optional[str]:
        if ref is None:
            return None

        value = str(ref).strip().upper()

        if not value:
            return None

        match = re.search(
            r"\bN\.?H\.?[\s\-\.]*(\d+[A-Z]?)",
            value,
        )

        if not match:
            return None

        return f"NH {match.group(1)}"

    # AIRPORT
    @classmethod
    def _extract_nearest_airport(
        cls,
        location_name: str,
        metric: MetricMetadata,
        state: str,
        district: str,
        nic_code: str,
    ) -> ExtractedMetricValue:

        try:
            result = cls.resolve_nearest_airport(
                location_name=location_name,
                state=state,
                district=district,
                metric=metric,
                nic_code=nic_code,
            )

            if not result:
                return cls._missing(
                    location_name,
                    metric,
                    nic_code,
                    f"Nearest airport could not be resolved for "
                    f"{district}, {state}",
                )

            code = metric.metric_code

            if code == "LOG-AIR-001":
                value = result["name"]
                unit = "Name"

            elif code == "LOG-AIR-001-1":
                value = result["distance_km"]
                unit = metric.unit

            else:
                return cls._missing(
                    location_name,
                    metric,
                    nic_code,
                    f"Airport metric {code} is not mapped",
                )

            return ExtractedMetricValue(
                location_name=location_name,
                metric_code=metric.metric_code,
                metric_name=metric.metric_name,
                raw_value=value,
                unit=unit,
                year=datetime.now().year,
                source_agency=result.get(
                    "source_agency",
                    "Configured airport distance matrix",
                ),
                source_type="Excel",
                source_document=result.get(
                    "source_document",
                    "",
                ),
                source_url="",  
                source_page_or_chunk=(
                    f"Airport: {result['name']}; "
                    f"Distance from reference district: "
                    f"{result['distance_km']} km"
                ),
                confidence_score=0.95,
                extraction_status="extracted",
                explanation=(
                    f"Nearest airport resolved from the configured "
                    f"district-level airport distance matrix for "
                    f"{district + ', ' if district else ''}{state}."
                ),
                timestamp=datetime.now().strftime(
                    "%Y-%m-%d %H:%M:%S"
                ),
                nic_code=nic_code,
                provenance=(
                    f"District → nearest airport from Excel distance matrix; "
                    f"{district + ', ' if district else ''}{state}"
                ),
                geography_level="District" if district else "State",
            )

        except Exception as exc:
            print("\n========== AIRPORT EXTRACTION ERROR ==========")
            print(f"Metric: {metric.metric_code}")
            print(f"Location: {location_name}")
            print(f"State: {state}")
            print(f"District: {district}")
            print(f"ERROR TYPE: {type(exc).__name__}")
            print(f"ERROR: {exc}")
            import traceback
            traceback.print_exc()
            print("==============================================\n")

            return cls._missing(
                location_name,
                metric,
                nic_code,
                f"Airport distance matrix extraction failed: {exc}",
            )

        # except Exception as exc:
        #     return cls._missing(
        #         location_name,
        #         metric,
        #         nic_code,
        #         f"Airport distance matrix extraction failed: {exc}",
        #     )
            
    @classmethod
    def resolve_nearest_airport(
        cls,
        location_name: str,
        state: str,
        district: str,
        metric: MetricMetadata,
        nic_code: str = "",
    ) -> Optional[Dict[str, Any]]:

        # Leaf airport metrics do not carry the proximity matrix source.
        # Resolve the parent identification metric from the YAML registry.
        matrix_metric = metric

        if not getattr(metric, "proximity_matrix_source", ""):
            try:
                from src.extraction.parameter_registry import global_parameter_registry

                parent_metric = global_parameter_registry.get_metric(
                    "LOG-AIR-001",
                    nic_code,
                )

                if parent_metric:
                    matrix_metric = parent_metric

            except Exception:
                pass

        airports = cls._load_airport_candidates(matrix_metric)
        print("\n========== AIRPORT RESOLVER DEBUG ==========")
        print(f"Metric: {metric.metric_code}")
        print(f"State: {state}")
        print(f"District: {district}")
        print(f"Matrix source: {getattr(matrix_metric, 'proximity_matrix_source', '')}")
        print(f"Total airport candidates: {len(airports)}")
        print("============================================")
    
        if not airports:
            return None

        def normalize_geo(value: str) -> str:
            value = str(value or "").strip().lower()
            value = re.sub(r"[^a-z0-9]+", " ", value)
            return " ".join(value.split())

        state_norm = normalize_geo(state)
        district_norm = normalize_geo(district)

        matching_airports = [
            airport
            for airport in airports
            if normalize_geo(airport["state"]) == state_norm
            and normalize_geo(airport["district"]) == district_norm
        ]

        if not matching_airports and not district_norm:
            matching_airports = [airport for airport in airports
                                 if normalize_geo(airport["state"]) == state_norm]
            matching_airports.sort(key=lambda airport: (airport["distance_km"], airport["name"]))
        if not matching_airports:
            return None

        nearest = matching_airports[0]

        return {
            "name": nearest["name"],
            "distance_km": nearest["distance_km"],
            "source_url": nearest.get("source_url", ""),
            "source_document": nearest.get("source_document", ""),
            "source_agency": nearest.get(
                "source_agency",
                "Airports Authority of India / NHAI Road Logs",
            ),
        }

    # MAJOR PORT
    @classmethod
    def _extract_nearest_port(
        cls,
        location_name: str,
        metric: MetricMetadata,
        state: str,
        district: str,
        nic_code: str,
    ) -> ExtractedMetricValue:

        try:
            print("\n========== PORT EXTRACTION DEBUG ==========")
            print("Metric:", metric.metric_code)
            print("Metric name:", metric.metric_name)
            print("State:", state)
            print("District:", district)
            print(
                "Proximity source:",
                getattr(
                    metric,
                    "proximity_matrix_source",
                    "MISSING",
                ),
            )
            print("==========================================")
            
            result = cls.resolve_nearest_major_port(
                location_name=location_name,
                state=state,
                district=district,
                metric=metric,
                nic_code=nic_code,
            )


            if not result:
                return cls._missing(
                    location_name,
                    metric,
                    nic_code,
                    f"Nearest major port could not be resolved for "
                    f"{district}, {state}",
                )

            return ExtractedMetricValue(
                location_name=location_name,
                metric_code=metric.metric_code,
                metric_name=metric.metric_name,
                raw_value=result["name"],
                unit="Name",
                year=datetime.now().year,
                source_agency=result.get(
                    "source_agency",
                    "Configured major port distance matrix"
                ),
                source_type="Excel",
                source_document=result.get(
                    "source_document",
                    "",
                ),
                source_url="",
                source_page_or_chunk=(
                    f"Port: {result['name']}; "
                    f"Distance from reference district: "
                    f"{result['distance_km']} km"
                ),  
                confidence_score=0.95,
                extraction_status="extracted",
                explanation=(
                    f"Nearest major port resolved from the configured "
                    f"district-level port distance matrix for "
                    f"{district + ', ' if district else ''}{state}."
                ),

                timestamp=datetime.now().strftime(
                    "%Y-%m-%d %H:%M:%S"
                ),
                nic_code=nic_code,
                provenance=(
                    f"District → nearest major port from Excel distance matrix; "
                    f"{district + ', ' if district else ''}{state}"
                ),
                geography_level="District" if district else "State",
            )

        except Exception as exc:
            return cls._missing(
                location_name,
                metric,
                nic_code,
                f"Port distance matrix extraction failed: {exc}",
            )

    @classmethod
    def resolve_nearest_major_port(
        cls,
        location_name: str,
        state: str,
        district: str,  
        metric: MetricMetadata,
        nic_code: str = "",
    ) -> Optional[Dict[str, Any]]:

        # Leaf port metrics do not carry the proximity matrix source.
        # Resolve the parent identification metric from the YAML registry.
        matrix_metric = metric

        if not getattr(metric, "proximity_matrix_source", ""):
            try:
                from src.extraction.parameter_registry import global_parameter_registry

                parent_metric = global_parameter_registry.get_metric(
                    "LOG-CMP-001",
                    nic_code,
                )

                if parent_metric:
                    matrix_metric = parent_metric

            except Exception:
                pass

        # ports = cls._load_port_candidates(matrix_metric)

        # if not ports:
        #     return None
        ports = cls._load_port_candidates(matrix_metric)

        print("========== PORT RESOLVER ==========")
        print("Total candidates:", len(ports))
        print("Requested:", repr(state), repr(district))

        if ports:
            matches = [
                p for p in ports
                if str(p["state"]).strip().lower() == str(state).strip().lower()
                and str(p["district"]).strip().lower() == str(district).strip().lower()
            ]

            print("Exact matches:", len(matches))
            print("Matching rows:", matches[:3])

        if not ports:
            print("❌ PORT CANDIDATES EMPTY")

            return None

        def normalize_geo(value: str) -> str:
            value = str(value or "").strip().lower()
            value = re.sub(r"[^a-z0-9]+", " ", value)
            return " ".join(value.split())

        state_norm = normalize_geo(state)
        district_norm = normalize_geo(district)

        matching_ports = [
            port
            for port in ports
            if normalize_geo(port["state"]) == state_norm
            and normalize_geo(port["district"]) == district_norm
        ]
        print("Normalized state:", repr(state_norm))
        print("Normalized district:", repr(district_norm))
        print("Matching ports:", len(matching_ports))

        if not matching_ports and not district_norm:
            matching_ports = [port for port in ports
                              if normalize_geo(port["state"]) == state_norm]
            matching_ports.sort(key=lambda port: (port["distance_km"], port["name"]))
        if not matching_ports:
            print("[PORT] NO GEOGRAPHY MATCH")
            print("=========================================")
            return None

        print(
            "[PORT] MATCH FOUND:",
            matching_ports[0]["state"],
            matching_ports[0]["district"],
            "=>",
            matching_ports[0]["name"],
            matching_ports[0]["distance_km"],
        )
        print("=========================================")
        # if not matching_ports:
        #     return None

        nearest = matching_ports[0]

        return {
            "name": nearest["name"],
            "distance_km": nearest["distance_km"],
            "source_url": nearest.get("source_url", ""),
            "source_document": nearest.get("source_document", ""),
            "source_agency": nearest.get(
                "source_agency",
                "Govt of India - Basic Port Statistics 2024-25",
            ),
        }

    # COORDINATE SOURCE LOADERS

    @classmethod
    def _load_airport_candidates(
        cls,
        metric: MetricMetadata,
    ) -> List[Dict[str, Any]]:

        source = str(
            getattr(metric, "proximity_matrix_source", "")
            or ""
        ).strip()

        if not source:
            raise RuntimeError(
                f"PORT MATRIX SOURCE IS EMPTY for metric {metric.metric_code}"
            )
            #return []

        path = Path(source.replace("\\", "/"))

        if not path.is_absolute():
            project_root = Path(__file__).resolve().parents[3]

            candidates = [
                path,
                project_root / path,
            ]

            parts = path.parts

            if parts and parts[0].lower() == "lidss_mvp":
                candidates.append(
                project_root.joinpath(*parts[1:])
                )

            existing_path = next(
                (candidate for candidate in candidates if candidate.exists()),
                None,
            )

            if existing_path is None:
                return []

            path = existing_path

        if not path.exists():
            return []

        # if not path.is_absolute():
        #     if not path.exists():
        #         parts = path.parts

        #         if parts and parts[0].lower() == "lidss_mvp":
        #             path = Path.cwd().joinpath(*parts[1:])
        #         else:
        #             path = Path.cwd() / path

        # if not path.exists():
        #     return []

        try:
            df = pd.read_excel(
                path,
                sheet_name="AIRPORT_DISTANCE",
                header=4,
            )
        except Exception:
            return []

        if df.empty or "State" not in df.columns or "District" not in df.columns:
            return []

        candidates = []

        for _, row in df.iterrows():
            state = str(row["State"]).strip()
            district = str(row["District"]).strip()

            if not state or not district:
                continue

            distances = {}

            for column in df.columns:
                if column in {
                    "State",
                    "District",
                    "Nearest Airport",
                    "Distance to Nearest Airport (km)",
                }:
                    continue

                try:
                    value = float(row[column])
                except (TypeError, ValueError):
                    continue

                if pd.isna(value) or value < 0:
                    continue

                distances[str(column).strip()] = value

            if not distances:
                continue

            nearest_name, distance_km = min(
                distances.items(),
                key=lambda item: item[1],
            )

            candidates.append({
                "state": state,
                "district": district,
                "name": nearest_name,
                "distance_km": round(float(distance_km), 2),
                "source_document": str(path),
                "source_url": "",
                "source_agency": "Airports Authority of India / NHAI Road Logs",
            })

        return candidates

        
        
    @classmethod
    def _load_port_candidates(
        cls,
        metric: MetricMetadata,
    ) -> List[Dict[str, Any]]:

        source = str(
            getattr(metric, "proximity_matrix_source", "")
            or ""
        ).strip()

        if not source:
            return []

        path = Path(source.replace("\\", "/"))

        if not path.is_absolute():
            project_root = Path(__file__).resolve().parents[3]

            candidates = [
                path,
                project_root / path,
            ]

            parts = path.parts

            if parts and parts[0].lower() == "lidss_mvp":
                candidates.append(
                project_root.joinpath(*parts[1:])
                )

            existing_path = next(
                (candidate for candidate in candidates if candidate.exists()),
                None,
            )

            if existing_path is None:
                return []

            path = existing_path

        # if not path.exists():
        #     return []
        if not path.exists():
            print("[PORT] PORT FILE NOT FOUND")
            print("Resolved path:", path)
            print("Absolute path:", path.resolve())
            return []

        print("[PORT] PORT FILE FOUND")
        print("Resolved path:", path.resolve())

        try:
            df = pd.read_excel(
                path,
                sheet_name="PORT_DISTANCE",
                header=4,
            )

            print("[PORT] PORT EXCEL READ SUCCESS")
            print("Columns:", list(df.columns))
            print("Rows:", len(df))

        except Exception as exc:
            print("[PORT] PORT EXCEL READ FAILED")
            print("Error:", repr(exc))
            return []

        # if not path.is_absolute():
        #     if not path.exists():
        #         parts = path.parts

        #         if parts and parts[0].lower() == "lidss_mvp":
        #             path = Path.cwd().joinpath(*parts[1:])
        #         else:
        #             path = Path.cwd() / path

        # if not path.exists():
        #     return []

        # try:
        #     df = pd.read_excel(
        #         path,
        #         sheet_name="PORT_DISTANCE",
        #         header=4,
        #     )
        # except Exception:
        #     return []

        # if df.empty or "State" not in df.columns or "District" not in df.columns:
        #     return []
        if df.empty:
            print("[PORT] PORT DATAFRAME IS EMPTY")
            return []

        if "State" not in df.columns:
            print("[PORT] STATE COLUMN NOT FOUND")
            return []

        if "District" not in df.columns:
            print("[PORT] DISTRICT COLUMN NOT FOUND")
            return []

        print("[PORT] STATE + DISTRICT COLUMNS FOUND")
        print(
            "Sample geography:",
            df[["State", "District"]].head(10).to_dict("records")
        )

        candidates = []

        for _, row in df.iterrows():
            state = str(row["State"]).strip()
            district = str(row["District"]).strip()

            if not state or not district:
                continue

            distances = {}

            for column in df.columns:
                if column in {
                    "State",
                    "District",
                    "Nearest Port",
                    "Distance to Nearest Port (km)",
                }:
                    continue

                try:
                    value = float(row[column])
                except (TypeError, ValueError):
                    continue

                if pd.isna(value) or value < 0:
                    continue

                distances[str(column).strip()] = value

            if not distances:
                continue

            nearest_name, distance_km = min(
                distances.items(),
                key=lambda item: item[1],
            )

            candidates.append({
                "state": state,
                "district": district,
                "name": nearest_name,
                "distance_km": round(float(distance_km), 2),
                "source_document": str(path),
                "source_url": "",
                "source_agency": "Govt of India - Basic Port Statistics 2024-25",
            })

        return candidates

    @classmethod
    def _load_coordinate_candidates(
        cls,
        source_url: str,
        entity_type: str,
    ) -> List[Dict[str, Any]]:

        try:
            response = requests.get(
                source_url,
                timeout=60,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            response.raise_for_status()
        except Exception:
            return []

        content_type = response.headers.get("content-type", "").lower()
        url_lower = source_url.lower()

        # ---------------------------------------------------------
        # JSON / GeoJSON
        # ---------------------------------------------------------
        if (
            "json" in content_type
            or url_lower.endswith(".json")
            or url_lower.endswith(".geojson")
        ):
            try:
                data = response.json()

                if isinstance(data, dict) and data.get("type") == "FeatureCollection":
                    candidates = []

                    for feature in data.get("features", []):
                        props = feature.get("properties") or {}
                        geometry = feature.get("geometry") or {}

                        if geometry.get("type") != "Point":
                            continue

                        coords = geometry.get("coordinates") or []

                        if len(coords) < 2:
                            continue

                        lon = float(coords[0])
                        lat = float(coords[1])

                        name = (
                            props.get("name")
                            or props.get("Name")
                            or props.get("airport")
                            or props.get("Airport")
                            or props.get("port")
                            or props.get("Port")
                        )

                        if not name:
                            continue

                        candidates.append({
                            "name": str(name).strip(),
                            "latitude": lat,
                            "longitude": lon,
                            "source_url": source_url,
                            "source_document": source_url,
                        })

                    return cls._deduplicate_candidates(candidates)

                if isinstance(data, list):
                    return cls._parse_coordinate_records(
                        data,
                        source_url,
                        entity_type,
                    )

            except Exception:
                pass

        # ---------------------------------------------------------
        # CSV
        # ---------------------------------------------------------
        if "csv" in content_type or url_lower.endswith(".csv"):
            try:
                df = pd.read_csv(io.BytesIO(response.content))
                return cls._dataframe_coordinate_candidates(
                    df,
                    source_url,
                    entity_type,
                )
            except Exception:
                pass

        # ---------------------------------------------------------
        # Excel
        # ---------------------------------------------------------
        if (
            "spreadsheet" in content_type
            or url_lower.endswith(".xlsx")
            or url_lower.endswith(".xls")
        ):
            try:
                df = pd.read_excel(io.BytesIO(response.content))
                return cls._dataframe_coordinate_candidates(
                    df,
                    source_url,
                    entity_type,
                )
            except Exception:
                pass

        # ---------------------------------------------------------
        # HTML
        # ---------------------------------------------------------
        try:
            tables = pd.read_html(response.text)

            for df in tables:
                candidates = cls._dataframe_coordinate_candidates(
                    df,
                    source_url,
                    entity_type,
                )

                if candidates:
                    return candidates
        except Exception:
            pass

        # ---------------------------------------------------------
        # Plain text / HTML containing coordinates
        # ---------------------------------------------------------
        return cls._parse_coordinate_rows(
            response.text,
            source_url=source_url,
        )
    @classmethod
    def _dataframe_coordinate_candidates(
        cls,
        df: pd.DataFrame,
        source_url: str,
        entity_type: str,
    ) -> List[Dict[str, Any]]:

        if df is None or df.empty:
            return []

        df = df.copy()

        columns = {
            str(col).strip().lower(): col
            for col in df.columns
        }

        name_col = None
        lat_col = None
        lon_col = None

        for key, original in columns.items():

            if name_col is None and any(
                token in key
                for token in [
                    "airport name",
                    "airport",
                    "port name",
                    "port",
                    "name",
                ]
            ):
                name_col = original

            if lat_col is None and any(
                token in key
                for token in [
                    "latitude",
                    "lat",
                ]
            ):
                lat_col = original

            if lon_col is None and any(
                token in key
                for token in [
                    "longitude",
                    "lon",
                    "lng",
                ]
            ):
                lon_col = original

        if not name_col or not lat_col or not lon_col:
            return []

        candidates = []

        for _, row in df.iterrows():

            try:
                name = str(row[name_col]).strip()
                lat = float(row[lat_col])
                lon = float(row[lon_col])
            except Exception:
                continue

            if not name or name.lower() == "nan":
                continue

            if not (-90 <= lat <= 90):
                continue

            if not (-180 <= lon <= 180):
                continue

            candidates.append({
                "name": name,
                "latitude": lat,
                "longitude": lon,
                "source_url": source_url,
                "source_document": source_url,
            })

        return cls._deduplicate_candidates(candidates)


    @classmethod
    def _parse_coordinate_records(
        cls,
        records: List[Dict[str, Any]],
        source_url: str,
        entity_type: str,
    ) -> List[Dict[str, Any]]:

        candidates = []

        for record in records:

            if not isinstance(record, dict):
                continue

            name = (
                record.get("name")
                or record.get("Name")
                or record.get("airport")
                or record.get("Airport")
                or record.get("port")
                or record.get("Port")
            )

            lat = (
                record.get("latitude")
                or record.get("Latitude")
                or record.get("lat")
                or record.get("Lat")
            )

            lon = (
                record.get("longitude")
                or record.get("Longitude")
                or record.get("longitude_deg")
                or record.get("lon")
                or record.get("lng")
            )

            if not name or lat is None or lon is None:
                continue

            try:
                lat = float(lat)
                lon = float(lon)
            except Exception:
                continue

            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue

            candidates.append({
                "name": str(name).strip(),
                "latitude": lat,
                "longitude": lon,
                "source_url": source_url,
                "source_document": source_url,
            })

        return cls._deduplicate_candidates(candidates)

    @staticmethod
    def _deduplicate_candidates(
        candidates: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:

        unique = {}

        for item in candidates:

            key = (
                item["name"].strip().lower(),
                round(float(item["latitude"]), 6),
                round(float(item["longitude"]), 6),
            )

            unique[key] = item

        return list(unique.values())
    @classmethod
    def _parse_coordinate_rows(
        cls,
        content: str,
        source_url: str,
    ) -> List[Dict[str, Any]]:
        """
        Parse coordinate rows when the configured source exposes
        name + latitude + longitude as text/HTML.

        This intentionally does NOT invent coordinates.
        """

        candidates: List[Dict[str, Any]] = []

        # Coordinate formats such as:
        # 12.9716, 77.5946
        # Latitude: 12.9716 Longitude: 77.5946
        coordinate_pattern = re.compile(
            r"(?P<lat>-?\d{1,3}(?:\.\d+)?)"
            r"\s*[,;/]\s*"
            r"(?P<lon>-?\d{1,3}(?:\.\d+)?)"
        )

        for match in coordinate_pattern.finditer(content):

            try:
                latitude = float(match.group("lat"))
                longitude = float(match.group("lon"))
            except Exception:
                continue

            if not (-90 <= latitude <= 90):
                continue

            if not (-180 <= longitude <= 180):
                continue

            start = max(0, match.start() - 300)
            end = min(len(content), match.end() + 300)

            surrounding = re.sub(
                r"\s+",
                " ",
                content[start:end],
            ).strip()

            name = cls._extract_entity_name(
                surrounding
            )

            if not name:
                continue

            candidates.append(
                {
                    "name": name,
                    "latitude": latitude,
                    "longitude": longitude,
                    "source_url": source_url,
                    "source_document": source_url,
                }
            )

        # Remove duplicates.
        unique: Dict[tuple, Dict[str, Any]] = {}

        for item in candidates:
            key = (
                item["name"].strip().lower(),
                round(item["latitude"], 6),
                round(item["longitude"], 6),
            )
            unique[key] = item

        return list(unique.values())

    @staticmethod
    def _extract_entity_name(text: str) -> Optional[str]:
        """
        Best-effort extraction of the entity name surrounding
        a coordinate pair.

        If no usable name can be established, return None.
        """

        text = re.sub(
            r"<[^>]+>",
            " ",
            text,
        )

        text = re.sub(
            r"\s+",
            " ",
            text,
        ).strip()

        if not text:
            return None

        # Prefer text before coordinate.
        parts = re.split(
            r"[-–—|:;,]\s*",
            text,
        )

        for part in reversed(parts):
            part = part.strip()

            if len(part) < 3:
                continue

            if re.search(
                r"(latitude|longitude|coordinates?|"
                r"airport|arp|port)",
                part,
                re.IGNORECASE,
            ):
                return part[:200]

        return text[:200]

    # GEOMETRY
    @staticmethod
    def _feature_centroid(
        feature: Any,
    ) -> tuple[Optional[float], Optional[float]]:

        try:
            import geopandas as gpd
            from shapely.geometry import shape

            geometry = (
                feature["geometry"]
                if isinstance(feature, dict)
                else feature.geometry
            )

            gdf = gpd.GeoDataFrame(
                [{"geometry": shape(geometry)}],
                geometry="geometry",
                crs="EPSG:4326",
            )

            centroid = gdf.to_crs(
                "EPSG:7755"
            ).geometry.centroid.iloc[0]

            centroid_wgs84 = gpd.GeoSeries(
                [centroid],
                crs="EPSG:7755",
            ).to_crs(
                "EPSG:4326"
            ).iloc[0]

            return (
                float(centroid_wgs84.y),
                float(centroid_wgs84.x),
            )

        except Exception:
            return None, None

    @staticmethod
    def _district_area_sq_km(
        feature: dict,
    ) -> Optional[float]:

        try:
            import geopandas as gpd
            from shapely.geometry import shape

            gdf = gpd.GeoDataFrame(
                [
                    {
                        "geometry": shape(
                            feature["geometry"]
                        )
                    }
                ],
                geometry="geometry",
                crs="EPSG:4326",
            )

            return (
                float(
                    gdf.to_crs("EPSG:7755")
                    .geometry
                    .area
                    .iloc[0]
                )
                / 1_000_000.0
            )

        except Exception:
            return None

    @staticmethod
    def _distance_km(
        lat1: float,
        lon1: float,
        lat2: float,
        lon2: float,
    ) -> float:

        earth_radius_km = 6371.0

        p1 = math.radians(lat1)
        p2 = math.radians(lat2)

        dp = math.radians(lat2 - lat1)
        dl = math.radians(lon2 - lon1)

        a = (
            math.sin(dp / 2) ** 2
            + math.cos(p1)
            * math.cos(p2)
            * math.sin(dl / 2) ** 2
        )

        return (
            2
            * earth_radius_km
            * math.asin(math.sqrt(a))
        )

    # RESULT HELPERS

    @classmethod
    def _success(
        cls,
        location_name: str,
        metric: MetricMetadata,
        value: float,
        nic_code: str,
        boundary_path: Path,
        roads_path: Path,
        source_page_or_chunk: str,
        message: str,
        district_name: str,
        state: str,
    ) -> ExtractedMetricValue:

        return ExtractedMetricValue(
            location_name=location_name,
            metric_code=metric.metric_code,
            metric_name=metric.metric_name,
            raw_value=round(value, 2),
            unit=metric.unit,
            year=datetime.now().year,
            source_agency=(
                "OpenStreetMap / "
                "configured district boundary GeoJSON"
            ),
            source_type="GIS",
            source_document=(
                f"{boundary_path.name}; "
                f"{roads_path.name}"
            ),
            source_url=str(roads_path),
            source_page_or_chunk=source_page_or_chunk,
            confidence_score=0.95,
            extraction_status="extracted",
            explanation=(
                "District boundary identified; OSM road "
                "network loaded and clipped to district polygon. "
                f"{message}"
            ),
            timestamp=datetime.now().strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
            nic_code=nic_code,
            provenance=(
                f"GIS calculation using clipped district "
                f"geometry for {district_name}, {state}"
            ),
            geography_level="District",
        )

    @staticmethod
    def _missing(
        location_name: str,
        metric: MetricMetadata,
        nic_code: str,
        explanation: str,
    ) -> ExtractedMetricValue:

        return ExtractedMetricValue(
            location_name=location_name,
            metric_code=metric.metric_code,
            metric_name=metric.metric_name,
            raw_value=None,
            unit=metric.unit,
            year=datetime.now().year,
            source_agency="GIS",
            source_type="GIS",
            source_document="",
            source_url="",
            source_page_or_chunk="N/A",
            confidence_score=0.0,
            extraction_status="GIS_SOURCE_MISSING",
            explanation=(
                f"{explanation}. "
                "No GIS estimate was made."
            ),
            timestamp=datetime.now().strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
            nic_code=nic_code,
            provenance="GIS_SOURCE_MISSING",
            geography_level="District",
        )




