"""District boundary lookup from configured GeoJSON."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

import json


from src.config import UPLOADS_DIR

DEFAULT_BOUNDARY_PATH = UPLOADS_DIR / "district_nwic.GeoJSON"


def find_district_feature(state: str, district: str, geojson_path: Path = DEFAULT_BOUNDARY_PATH) -> Optional[Dict[str, Any]]:
    if not geojson_path.exists():
        return None
    state_norm = (state or "").strip().lower()
    district_norm = (district or "").strip().lower()
    with geojson_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    for feature in data.get("features", []):
        props = {str(k).lower(): v for k, v in (feature.get("properties") or {}).items()}
        f_state_name = str(props.get("state_name") or props.get("st_nm") or "").strip().lower()
        f_state_code = str(props.get("state") or props.get("stcode") or "").strip().lower()
        f_dist = str(props.get("district") or props.get("district_name") or props.get("dist_nm") or props.get("dtname") or props.get("ds_name") or "").strip().lower()
        
        state_matches = (
            not state_norm
            or f_state_name == state_norm
            or f_state_code == state_norm
            or (state_norm in f_state_name and len(state_norm) > 3)
            or (f_state_name in state_norm and len(f_state_name) > 3)
        )
        dist_matches = (
            f_dist == district_norm
            or (district_norm in f_dist and len(district_norm) > 4)
            or (f_dist in district_norm and len(f_dist) > 4)
            or district_norm.replace(" ", "") == f_dist.replace(" ", "")
        )
        if state_matches and dist_matches:
            return feature
    return None

