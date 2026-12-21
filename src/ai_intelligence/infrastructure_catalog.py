"""Offline-first Indian infrastructure catalogue for LIDSS Agent 1.

Airport coordinates are refreshed from the public OurAirports CSV when reachable;
a small curated fallback keeps airport discovery independent of Overpass.
Major-port coordinates are a local reference catalogue. Performance statistics
(passengers, cargo, container throughput, capacity, etc.) must still be extracted
from the metric's configured source document and verified by Qwen + validators.

Distances are geodesic straight-line estimates from the resolved administrative
representative point. They are not road-route distances.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import math
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import requests

logger = logging.getLogger(__name__)

OURAIRPORTS_CSV = "https://raw.githubusercontent.com/davidmegginson/ourairports-data/main/airports.csv"
OURAIRPORTS_SOURCE = "https://ourairports.com/data/"
PORTS_SOURCE = "https://shipmin.gov.in/"

# Emergency offline seed. Coordinates are approximate reference coordinates;
# the live OurAirports catalogue is preferred whenever it can be refreshed.
AIRPORT_SEED = [
    ("Kempegowda International Airport", "Bengaluru", 13.1986, 77.7066, "VOBL"),
    ("Hindustan Airport", "Bengaluru", 12.9499, 77.6682, "VOBG"),
    ("Mysore Airport", "Mysuru", 12.2300, 76.6550, "VOMY"),
    ("Shivamogga Airport", "Shivamogga", 13.8570, 75.6180, "VOSH"),
    ("Hubli Airport", "Hubballi", 15.3617, 75.0849, "VOHB"),
    ("Belagavi Airport", "Belagavi", 15.8593, 74.6183, "VOBM"),
    ("Mangaluru International Airport", "Mangaluru", 12.9613, 74.8901, "VOML"),
    ("Chennai International Airport", "Chennai", 12.9941, 80.1709, "VOMM"),
    ("Tirupati Airport", "Tirupati", 13.6325, 79.5433, "VOTP"),
    ("Rajiv Gandhi International Airport", "Hyderabad", 17.2403, 78.4294, "VOHS"),
    ("Coimbatore International Airport", "Coimbatore", 11.0300, 77.0434, "VOCB"),
    ("Cochin International Airport", "Kochi", 10.1520, 76.4019, "VOCI"),
    ("Kannur International Airport", "Kannur", 11.9186, 75.5472, "VOKN"),
    ("Goa International Airport", "Dabolim", 15.3808, 73.8314, "VOGO"),
    ("Manohar International Airport", "Mopa", 15.7443, 73.8606, "VOGA"),
    ("Pune Airport", "Pune", 18.5821, 73.9197, "VAPO"),
    ("Chhatrapati Shivaji Maharaj International Airport", "Mumbai", 19.0896, 72.8656, "VABB"),
    ("Indira Gandhi International Airport", "Delhi", 28.5562, 77.1000, "VIDP"),
    ("Netaji Subhas Chandra Bose International Airport", "Kolkata", 22.6547, 88.4467, "VECC"),
    ("Sardar Vallabhbhai Patel International Airport", "Ahmedabad", 23.0772, 72.6347, "VAAH"),
    ("Jaipur International Airport", "Jaipur", 26.8242, 75.8122, "VIJP"),
    ("Lucknow Chaudhary Charan Singh International Airport", "Lucknow", 26.7606, 80.8893, "VILK"),
    ("Biju Patnaik International Airport", "Bhubaneswar", 20.2444, 85.8178, "VEBS"),
    ("Visakhapatnam Airport", "Visakhapatnam", 17.7212, 83.2245, "VOVZ"),
    ("Sri Guru Ram Dass Jee International Airport", "Amritsar", 31.7096, 74.7973, "VIAR"),
    ("Dr. Babasaheb Ambedkar International Airport", "Nagpur", 21.0922, 79.0472, " VANP".strip()),
]

# Major ports; this is an entity locator only, not a performance dataset.
PORT_SEED = [
    ("Deendayal Port (Kandla)", 23.0333, 70.2167),
    ("Mumbai Port", 18.9400, 72.8400),
    ("Jawaharlal Nehru Port (JNPA)", 18.9500, 72.9500),
    ("Mormugao Port", 15.4000, 73.8000),
    ("New Mangalore Port", 12.9260, 74.8330),
    ("Cochin Port", 9.9700, 76.2700),
    ("V.O. Chidambaranar Port (Tuticorin)", 8.7642, 78.1348),
    ("Chennai Port", 13.1000, 80.3000),
    ("Kamarajar Port (Ennore)", 13.2500, 80.3400),
    ("Visakhapatnam Port", 17.6868, 83.2185),
    ("Paradip Port", 20.2644, 86.6735),
    ("Syama Prasad Mookerjee Port (Kolkata/Haldia)", 22.0000, 88.0000),
]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(min(1.0, max(0.0, a))))


def _airport_seed() -> List[Dict[str, Any]]:
    return [
        {"name": n, "city": city, "lat": lat, "lon": lon, "iata": code,
         "osm_type": "catalog", "osm_id": code,
         "source": "LIDSS offline airport seed", "source_url": OURAIRPORTS_SOURCE,
         "source_type": "Open airport catalogue reference"}
        for n, city, lat, lon, code in AIRPORT_SEED
    ]


def load_airports(cache_dir: Optional[Path] = None, timeout: float = 7.0) -> Tuple[List[Dict[str, Any]], str]:
    """Load Indian airports from OurAirports CSV; fall back to bundled seed offline."""
    cache_dir = cache_dir or Path(os.getenv("LIDSS_DATA_CACHE", "data/cache"))
    cache_file = cache_dir / "ourairports_airports.csv"
    raw: Optional[str] = None
    try:
        response = requests.get(OURAIRPORTS_CSV, timeout=(3.0, timeout), headers={"User-Agent": "LIDSS/1.0 infrastructure catalog"})
        response.raise_for_status()
        if len(response.content) > 25 * 1024 * 1024:
            raise ValueError("OurAirports CSV exceeded 25 MB safety limit")
        raw = response.content.decode("utf-8-sig", errors="replace")
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(raw, encoding="utf-8")
    except Exception as exc:
        logger.info("OurAirports refresh unavailable; using cache/seed: %s", exc)
        if cache_file.is_file():
            try:
                raw = cache_file.read_text(encoding="utf-8")
            except OSError:
                raw = None
    if raw:
        rows: List[Dict[str, Any]] = []
        try:
            for row in csv.DictReader(io.StringIO(raw)):
                if row.get("iso_country") != "IN" or row.get("closed", "").lower() == "yes":
                    continue
                if row.get("scheduled_service", "").lower() != "yes":
                    continue
                try:
                    lat, lon = float(row["latitude_deg"]), float(row["longitude_deg"])
                except (KeyError, TypeError, ValueError):
                    continue
                name = (row.get("name") or "").strip()
                if not name:
                    continue
                rows.append({
                    "name": name, "city": (row.get("municipality") or "").strip(),
                    "lat": lat, "lon": lon, "iata": (row.get("iata_code") or "").strip(),
                    "icao": (row.get("ident") or "").strip(), "source": "OurAirports",
                    "source_url": OURAIRPORTS_SOURCE, "source_type": "Open airport catalogue",
                })
            if rows:
                return rows, "OurAirports"
        except Exception as exc:
            logger.warning("Could not parse OurAirports CSV: %s", exc)
    return _airport_seed(), "LIDSS offline airport seed (fallback)"


def _normalise_infrastructure_record(record: Dict[str, Any], kind: str) -> Dict[str, Any]:
    """Guarantee the common record contract consumed by recovery_agent.py.

    Catalogue records are not OSM objects, so use stable catalogue identifiers
    rather than requiring OSM-specific fields to exist in the source dataset.
    """
    item = dict(record)
    name = str(item.get("name") or item.get("official_name") or "Unknown facility").strip()
    stable_id = (
        str(item.get("osm_id") or item.get("icao") or item.get("iata") or "").strip()
        or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        or "unknown"
    )
    # Do not use setdefault for schema-critical identity fields: setdefault
    # leaves an existing None/empty value untouched. Some OSM/GeoJSON feeds
    # include these keys with null values, which caused KeyError downstream.
    item["name"] = name
    item["osm_type"] = str(item.get("osm_type") or "catalog").strip() or "catalog"
    item["osm_id"] = str(item.get("osm_id") or stable_id).strip() or stable_id
    item["provider"] = str(item.get("provider") or "LIDSS infrastructure catalogue")
    item["source"] = str(item.get("source") or item["provider"])
    item["source_title"] = str(item.get("source_title") or item["provider"])
    item["source_type"] = str(item.get("source_type") or f"{kind.title()} infrastructure catalogue")
    item["source_url"] = str(item.get("source_url") or (OURAIRPORTS_SOURCE if kind == "airport" else PORTS_SOURCE))
    item["evidence"] = str(item.get("evidence") or f"Facility identity resolved from {item['provider']}: {name}.")
    return item


def nearest_catalog_facility(lat: float, lon: float, kind: str) -> Optional[Dict[str, Any]]:
    """Return nearest airport/major port using a non-Overpass catalogue."""
    kind = kind.lower().strip()
    if kind == "airport":
        records, provider = load_airports()
    elif kind == "port":
        records = [
            {"name": name, "lat": plat, "lon": plon, "osm_type": "catalog",
             "osm_id": re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"),
             "source": "LIDSS major-port reference catalogue",
             "source_url": PORTS_SOURCE, "source_type": "Major-port entity reference"}
            for name, plat, plon in PORT_SEED
        ]
        provider = "LIDSS major-port reference catalogue"
    else:
        return None
    if not records:
        return None
    ranked = []
    for item in records:
        try:
            facility_lat = float(item["lat"])
            facility_lon = float(item["lon"])
        except (KeyError, TypeError, ValueError):
            logger.warning("Skipping malformed %s catalogue record: %r", kind, item)
            continue
        if not (-90 <= facility_lat <= 90 and -180 <= facility_lon <= 180):
            logger.warning("Skipping out-of-range %s coordinates: %r", kind, item)
            continue
        distance = haversine_km(lat, lon, facility_lat, facility_lon)
        ranked.append((distance, item))
    if not ranked:
        return None
    distance, selected = min(ranked, key=lambda pair: pair[0])
    selected = _normalise_infrastructure_record(selected, kind)
    # Keep a stable object identifier and the same identity fields returned by
    # the Overpass adapter. recovery_agent.py consumes osm_type/osm_id when it
    # builds source_page_or_chunk; omitting them caused KeyError: 'osm_type'.
    identity = (
        str(selected.get("icao") or selected.get("iata") or "").strip()
        or re.sub(r"[^a-z0-9]+", "-", str(selected["name"]).lower()).strip("-")
    )
    return {
        **selected,
        "distance_km": round(distance, 2),
        "provider": provider,
        "osm_type": "catalog",
        "osm_id": identity,
        "source_title": selected.get("source_title") or provider,
        "evidence": (
            f"Nearest {kind}: {selected['name']}; coordinates {selected['lat']:.5f}, {selected['lon']:.5f}; "
            f"target representative coordinates {lat:.5f}, {lon:.5f}; geodesic straight-line distance {distance:.2f} km."
        ),
    }


def nearest_road_from_geojson(lat: float, lon: float, national_highway: bool = False) -> Optional[Dict[str, Any]]:
    """Read a user-supplied GeoJSON road network without requiring Overpass.

    Configure LIDSS_ROADS_GEOJSON to a local FeatureCollection. Features should
    include properties.name and, for NH-only queries, properties.ref (e.g. NH 48).
    """
    path_value = os.getenv("LIDSS_ROADS_GEOJSON", "").strip()
    if not path_value:
        return None
    path = Path(path_value).expanduser()
    if not path.is_file() or path.stat().st_size > 300 * 1024 * 1024:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Road GeoJSON could not be read: %s", exc)
        return None

    def point_segment_distance(a: Tuple[float, float], b: Tuple[float, float]) -> Tuple[float, Tuple[float, float]]:
        # Local equirectangular projection is sufficiently accurate for nearest-road ranking.
        sx = 111.32 * math.cos(math.radians(lat)); sy = 111.32
        ax, ay = (a[0] - lon) * sx, (a[1] - lat) * sy
        bx, by = (b[0] - lon) * sx, (b[1] - lat) * sy
        dx, dy = bx - ax, by - ay
        denom = dx * dx + dy * dy
        t = 0.0 if denom == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / denom))
        px, py = ax + t * dx, ay + t * dy
        return math.hypot(px, py), (lon + px / sx, lat + py / sy)

    best = None
    for feature in data.get("features", []):
        props = feature.get("properties") or {}
        name = str(props.get("name") or props.get("ref") or "").strip()
        ref = str(props.get("ref") or name).strip()
        if not name:
            continue
        if national_highway and not __import__("re").search(r"\bNH\s*[- ]?\d+", ref, __import__("re").I):
            continue
        geom = feature.get("geometry") or {}
        coords = geom.get("coordinates") or []
        lines: Iterable[List[Any]]
        if geom.get("type") == "LineString":
            lines = [coords]
        elif geom.get("type") == "MultiLineString":
            lines = coords
        else:
            continue
        for line in lines:
            for a, b in zip(line, line[1:]):
                distance, nearest = point_segment_distance((float(a[0]), float(a[1])), (float(b[0]), float(b[1])))
                candidate = {
                    "name": name, "ref": ref, "distance_km": round(distance, 2),
                    "lat": nearest[1], "lon": nearest[0], "provider": "Local GeoJSON road network",
                    # Match the normalized feature schema used by recovery_agent.
                    "osm_type": "geojson-feature",
                    "osm_id": str(feature.get("id") or ref or name),
                    "source_url": path.resolve().as_uri(), "source_type": "Local road network GeoJSON",
                    "source_title": path.name,
                    "evidence": f"Nearest road feature {name} ({ref}); GeoJSON source {path.name}; approximate straight-line distance {distance:.2f} km.",
                }
                if best is None or candidate["distance_km"] < best["distance_km"]:
                    best = candidate
    return _normalise_infrastructure_record(best, "road") if best else None
