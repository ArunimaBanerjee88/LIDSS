"""Robust OSM road loading and district clipping for LIDSS."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

from src.config import UPLOADS_DIR


# OSM road network uploaded/configured inside the LIDSS uploads directory.
DEFAULT_ROADS_PATH = UPLOADS_DIR / "southern-zone-260921.osm.pbf"


def _find_line_layer(roads_path: Path) -> str | None:
    """Find the OSM line layer without requiring Fiona."""

    try:
        import pyogrio

        layers = pyogrio.list_layers(roads_path)
        names = [str(row[0]) for row in layers]

        # Prefer the standard OSM road layer names.
        for name in names:
            if name.lower() in {"lines", "line", "roads", "road"}:
                return name

        # Fallback: any layer containing line/road.
        for name in names:
            if "line" in name.lower() or "road" in name.lower():
                return name

    except Exception:
        return None

    return None


def _metric_crs_from_geometry(geometry) -> str:
    """
    Select a local UTM CRS from the district centroid.

    This is used only for calculating road lengths in metres/km.
    India is in the northern hemisphere.
    """

    centroid = geometry.centroid

    zone = int((centroid.x + 180) // 6) + 1
    zone = max(1, min(60, zone))

    return f"EPSG:{32600 + zone}"


def load_and_clip_roads(
    district_feature: Dict[str, Any],
    roads_path: Path = DEFAULT_ROADS_PATH,
) -> Tuple[List[Dict[str, Any]], str]:
    """
    Load OSM road line features, clip them to the selected
    district polygon and calculate their lengths.

    Parameters
    ----------
    district_feature:
        GeoJSON Feature representing the selected district.

    roads_path:
        Path to the OSM .osm.pbf road network.

    Returns
    -------
    records, provenance
    """

    # ------------------------------------------------------------------
    # 1. Validate OSM source
    # ------------------------------------------------------------------

    if not roads_path.exists():
        return [], f"OSM road network not found at {roads_path}"

    # ------------------------------------------------------------------
    # 2. Load GIS dependencies
    # ------------------------------------------------------------------

    try:
        import geopandas as gpd
        from shapely.geometry import shape

    except Exception as exc:
        return [], f"GIS dependencies missing: {exc}"

    # ------------------------------------------------------------------
    # 3. Convert GeoJSON district geometry to Shapely polygon
    # ------------------------------------------------------------------

    try:
        polygon = shape(district_feature["geometry"])

        if polygon.is_empty:
            return [], "District polygon is empty"

        if not polygon.is_valid:
            polygon = polygon.buffer(0)

        if polygon.is_empty:
            return [], "District polygon became empty after geometry repair"

        boundary_gdf = gpd.GeoDataFrame(
            [{"geometry": polygon}],
            geometry="geometry",
            crs="EPSG:4326",
        )

        # --------------------------------------------------------------
        # 4. Detect OSM line layer dynamically
        # --------------------------------------------------------------

        layer = _find_line_layer(roads_path)

        if not layer:
            return [], (
                f"No readable OSM line layer found in: {roads_path}. "
                "Tried pyogrio."
            )

        # --------------------------------------------------------------
        # 5. Read only the district bounding box first
        # --------------------------------------------------------------

        try:
            roads = gpd.read_file(
                roads_path,
                layer=layer,
                bbox=polygon.bounds,
            )

        except Exception:
            # Some GDAL/Fiona configurations do not support bbox
            # filtering for the source. Fall back to the full layer.
            roads = gpd.read_file(
                roads_path,
                layer=layer,
            )

        if roads.empty:
            return [], f"OSM line layer '{layer}' is empty"

        # --------------------------------------------------------------
        # 6. Make sure the road network has a CRS
        # --------------------------------------------------------------

        if roads.crs is None:
            roads = roads.set_crs("EPSG:4326")

        roads = roads.to_crs("EPSG:4326")

        # --------------------------------------------------------------
        # 7. Keep only OSM highway features
        # --------------------------------------------------------------

        if "highway" not in roads.columns:
            return [], (
                "OSM line layer does not contain the "
                "'highway' attribute"
            )

        roads = roads[
            roads["highway"].notna()
        ].copy()

        if roads.empty:
            return [], (
                "OSM source contains no tagged highway features"
            )

        # --------------------------------------------------------------
        # 8. Clip OSM roads to exact district boundary
        # --------------------------------------------------------------

        try:
            clipped = gpd.clip(
                roads,
                boundary_gdf,
            )

        except Exception as exc:
            return [], (
                f"District road clipping failed: {exc}"
            )

        if clipped.empty:
            return [], (
                "No OSM highway geometries intersect "
                "the district polygon"
            )

        # --------------------------------------------------------------
        # 9. Convert clipped roads to a metric CRS
        # --------------------------------------------------------------

        metric_crs = _metric_crs_from_geometry(
            polygon
        )

        clipped_metric = clipped.to_crs(
            metric_crs
        )

        # --------------------------------------------------------------
        # 10. Identify OSM attributes
        # --------------------------------------------------------------

        ref_col = (
            "ref"
            if "ref" in clipped_metric.columns
            else None
        )

        records: List[Dict[str, Any]] = []

        # --------------------------------------------------------------
        # 11. Calculate clipped road lengths
        # --------------------------------------------------------------

        for idx, row in clipped_metric.iterrows():

            geometry = row.geometry

            if geometry is None:
                continue

            if geometry.is_empty:
                continue

            length_km = (
                float(geometry.length) / 1000.0
            )

            if length_km <= 0:
                continue

            ref = (
                str(
                    row.get(ref_col, "")
                    or ""
                ).strip()
                if ref_col
                else ""
            )

            name = str(
                row.get("name", "")
                or ""
            ).strip()

            highway = str(
                row.get("highway", "")
                or ""
            ).strip()

            records.append(
                {
                    "ref": (
                        ref
                        or name
                        or f"road-{idx}"
                    ),
                    "highway": highway,
                    "name": name,
                    "length_km": length_km,
                }
            )

        # --------------------------------------------------------------
        # 12. Final validation
        # --------------------------------------------------------------

        if not records:
            return [], (
                "Clipping produced no measurable "
                "road geometries"
            )

        return records, (
            f"OSM layer '{layer}' clipped to "
            f"district polygon; lengths calculated "
            f"in {metric_crs}"
        )

    except Exception as exc:
        return [], (
            f"GIS road loading/clipping failed: {exc}"
        )