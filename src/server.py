"""EY LIDSS Enterprise Web Dashboard — FastAPI Server v3.0

Key capabilities:
- YAML-driven NIC hierarchy (no hardcoding)
- Server-Sent Events (SSE) for real-time extraction progress
- Sector-adaptive location columns
- Instant re-score on custom parameter addition / weight change
- Project detail page data
- Go-Live status endpoint
- Deterministic ASI Vol I extraction (no LLM API required)
"""

import send2trash
from dotenv.main import logger
import io
import os
import sys
import json
import re
import time
import asyncio
import socket
import threading
import multiprocessing
import uuid
from pathlib import Path
from typing import List, Dict, Any, Optional, AsyncGenerator
from datetime import datetime

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from src.ai_intelligence.ai_routes import router as ai_router
import math
import yaml
import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Body, Request, Form, File, UploadFile
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel


from src.models import sanitize_for_json

from src.database import (
    init_db, list_all_projects, get_project, create_project,
    save_project_state, get_all_locations, get_extracted_values, upsert_extracted_value,
    delete_project, save_uploaded_source_memory, get_uploaded_source_memory,
    get_agent1_attempts, get_latest_agent2_search
)
from src.ingestion.nic_parser import global_nic_parser
from src.extraction.parameter_registry import global_parameter_registry
from src.extraction.extraction_agent import ExtractionAgent
from src.extraction.retrieval import MetricRetriever
from src.extraction.validation import ExtractionValidator
from src.models import MetricMetadata, ExtractedMetricValue, Project, LocationRankResult
from src.scoring.scoring_engine import ScoringEngine
from src.scoring.ranking import LocationRanker
from src.scoring.scoring_service import CanonicalScoringService
from src.scoring.validator import CrossSystemValidator, ScoringValidationError
from src.reporting.ppt_generator import PPTReportGenerator

# ── Config Paths ──────────────────────────────────────────────────────────────
CONFIG_DIR = PROJECT_ROOT / "config"
STATIC_DIR = Path(__file__).parent / "ui" / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)


def load_yaml(name: str) -> dict:
    """Load a YAML config file by name from config/ directory."""
    fp = CONFIG_DIR / name
    if fp.exists():
        with open(fp, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    return {}


# ── App Setup ─────────────────────────────────────────────────────────────────
app = FastAPI(
    title="EY LIDSS Enterprise Dashboard",
    description="Location Intelligence Decision Support System",
    version="3.0.0"
)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(ai_router)

@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError):
    """Catch NaN/Inf JSON serialization errors and any other ValueErrors gracefully."""
    import logging
    logging.error(f"ValueError on {request.url}: {exc}")
    return JSONResponse(
        status_code=500,
        content={"detail": str(exc), "error": "Internal data serialization error"},
    )


@app.middleware("http")
async def add_no_cache_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.on_event("startup")
def startup():
    init_db(force_reload=False)


# ── Pydantic Schemas ───────────────────────────────────────────────────────────
class ProjectCreateReq(BaseModel):
    project_name: str
    sector_nic: Optional[str] = None
    sector_name: Optional[str] = None
    locations: Optional[List[str]] = None
    geography_level: Optional[str] = "State"


class ProjectUpdateReq(BaseModel):
    project_name: Optional[str] = None
    nic_code: Optional[str] = None
    sector_name: Optional[str] = None
    sector_family: Optional[str] = None
    geography_level: Optional[str] = None
    final_nic_level: Optional[str] = None
    selected_states: Optional[List[str]] = None
    selected_districts: Optional[List[str]] = None
    selected_locations: Optional[List[str]] = None
    custom_weights: Optional[Dict[str, float]] = None
    applied_parameters: Optional[List[str]] = None
    applied_weights: Optional[Dict[str, float]] = None
    is_configuration_applied: Optional[bool] = None


class ApplyParametersReq(BaseModel):
    project_id: str
    parameters: List[str]  # list of metric_codes
    weights: Dict[str, float]  # metric_code -> float percentage (0-100)


class CustomParamReq(BaseModel):
    project_id: str
    param_name: str
    category_name: str
    unit: str = "Score (0-10)"
    scoring_type: str = "QUAL"
    reference_value: float = 10.0
    weight: float = 0.05
    definition: Optional[str] = ""
    geography_level: Optional[str] = "State" # TODO: Add functionality to save geography level
    source_name: Optional[str] = "Custom Assessment Parameter"
    source_url: Optional[str] = ""
    reason_for_inclusion: Optional[str] = ""


class ScoringReq(BaseModel):
    project_id: str
    nic_code: str 
    locations: List[str]
    geography_level: Optional[str] = "State"
    custom_weights: Optional[Dict[str, float]] = None


class ExtractionReq(BaseModel):
    project_id: str
    nic_code: str
    sector_name: str
    sector_family: str
    locations: List[str]
    geography_level: Optional[str] = "State"


# ── Root: Serve SPA ────────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def serve_root():
    f = STATIC_DIR / "index.html"
    return HTMLResponse(f.read_text(encoding="utf-8") if f.exists() else "<h2>Loading...</h2>")


@app.get("/project/{project_id}", response_class=HTMLResponse)
async def serve_project_detail(project_id: str):
    """Serve the project detail page (same SPA handles routing via hash)."""
    f = STATIC_DIR / "index.html"
    return HTMLResponse(f.read_text(encoding="utf-8") if f.exists() else "<h2>Loading...</h2>")


# ══════════════════════════════════════════════════════════════════════════════
# 1. PROJECT APIs
# ══════════════════════════════════════════════════════════════════════════════
@app.get("/api/projects")
def api_list_projects():
    return {"projects": list_all_projects()}


@app.post("/api/projects")
def api_create_project(req: ProjectCreateReq):
    proj = create_project(
        project_name=req.project_name,
        sector_nic=req.sector_nic if req.sector_nic is not None else "",
        sector_name=req.sector_name if req.sector_name is not None else "Pending Classification",
        locations=req.locations
    )
    if req.geography_level:
        proj.geography_level = req.geography_level
        save_project_state(proj)
    return {"status": "success", "project": proj.model_dump()}


@app.get("/api/projects/{project_id}")
def api_get_project(project_id: str):
    proj = get_project(project_id)
    if not proj:
        raise HTTPException(404, f"Project '{project_id}' not found")
    return {"project": proj.model_dump()}


@app.delete("/api/projects/{project_id}")
def api_delete_project(project_id: str):
    """Permanently delete a project from SQLite database and memory."""
    deleted = delete_project(project_id)
    if not deleted:
        raise HTTPException(404, f"Project '{project_id}' not found or could not be deleted")
    return {"status": "success", "message": f"Project '{project_id}' permanently deleted."}


@app.get("/api/projects/{project_id}/detail")
def api_project_detail(project_id: str):
    """Full project detail page data: metadata + parameters + last scores."""
    proj = get_project(project_id)
    if not proj:
        raise HTTPException(404, f"Project '{project_id}' not found")

    has_nic = bool(proj.nic_code and proj.nic_code.strip() and proj.nic_code not in ("Pending Classification", "NULL"))
    if not has_nic:
        return sanitize_for_json({
            "project": proj.model_dump(),
            "parameters": [],
            "message": "NIC classification not yet selected for this project. Please select a sector in Stage 1."
        })

    nic = proj.nic_code.strip()
    try:
        params_df = global_parameter_registry.discover_parameters_df(nic, geography_level=proj.geography_level)
        if params_df.empty:
            params_df = global_parameter_registry.discover_parameters_df(nic, geography_level=None)
    except Exception as e:
        logger.warning(f"Error discovering parameters for {nic}: {e}")
        params_df = pd.DataFrame()

    # Merge custom weights from project (replace NaN with None first)
    params_list = params_df.where(params_df.notna(), other=None).to_dict(orient="records")
    for p in params_list:
        mc = p["metric_code"]
        if proj.custom_weights and mc in proj.custom_weights:
            p["current_weight"] = proj.custom_weights[mc]
        elif proj.applied_weights and mc in proj.applied_weights:
            p["current_weight"] = proj.applied_weights[mc]
        else:
            p["current_weight"] = p.get("default_weight", 0.0)

    return sanitize_for_json({
        "project": proj.model_dump(),
        "parameters": params_list,
        "last_scores": proj.summary_scores or {}
    })


@app.post("/api/projects/{project_id}/save")
def api_save_project(project_id: str, req: ProjectUpdateReq):
    proj = get_project(project_id)
    if not proj:
        raise HTTPException(404, f"Project '{project_id}' not found")
    if req.project_name is not None:
        proj.project_name = req.project_name
    if req.nic_code is not None:
        proj.nic_code = req.nic_code
        proj.sector_id = req.nic_code
    if req.sector_name is not None:
        proj.sector_name = req.sector_name
    if req.geography_level is not None:
        proj.geography_level = req.geography_level
    if req.final_nic_level is not None:
        proj.final_nic_level = req.final_nic_level
    if req.selected_states is not None:
        proj.selected_states = req.selected_states
    if req.selected_districts is not None:
        proj.selected_districts = req.selected_districts
    if req.selected_locations is not None:
        proj.selected_locations = req.selected_locations
    if req.custom_weights is not None:
        proj.custom_weights = req.custom_weights
    if req.applied_parameters is not None:
        proj.applied_parameters = req.applied_parameters
    if req.applied_weights is not None:
        proj.applied_weights = req.applied_weights
    if req.is_configuration_applied is not None:
        proj.is_configuration_applied = req.is_configuration_applied
    save_project_state(proj)
    return {"status": "success", "project": proj.model_dump()}


@app.post("/api/projects/{project_id}/apply-parameters")
def api_apply_parameters(project_id: str, req: ApplyParametersReq):
    """Explicitly validate weights sum to 100.0, freeze parameters and weights, and invalidate stale scores."""
    proj = get_project(project_id)
    if not proj:
        raise HTTPException(404, f"Project '{project_id}' not found")

    # Validate weights sum to exactly 100.0 (tolerance 0.05)
    total_w = sum(float(w) for w in req.weights.values())
    if abs(total_w - 100.0) > 0.05:
        raise HTTPException(400, f"Total weight must equal exactly 100.0% (Current total: {total_w:.2f}%). Please adjust your weights before applying.")

    proj.applied_parameters = req.parameters
    proj.applied_weights = req.weights
    proj.custom_weights = req.weights
    proj.is_configuration_applied = True
    proj.scoring_timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    # Invalidate stale scores to enforce explicit recalculation
    proj.summary_scores = {}
    save_project_state(proj)

    return {
        "status": "success",
        "message": f"Successfully validated and frozen {len(req.parameters)} parameters with 100.0% total weight allocation.",
        "project": proj.model_dump()
    }


# ══════════════════════════════════════════════════════════════════════════════
# 2. NIC HIERARCHY APIs (YAML-backed, no Class dropdown)
# ══════════════════════════════════════════════════════════════════════════════
@app.get("/api/nic/sections")
def api_nic_sections():
    """All 22 NIC-2025 Sections (A to V)."""
    cfg = load_yaml("nic_sectors.yaml")
    sections_raw = cfg.get("sections", [])
    # Fall back to parser if YAML not ready yet
    if not sections_raw:
        nodes = global_nic_parser.get_sections()
        return {"sections": [n.model_dump() for n in nodes]}
    out = []
    for s in sections_raw:
        out.append({"nic_code": s["code"], "nic_name": s["name"], "level": "Section"})
    return {"sections": sorted(out, key=lambda x: x["nic_code"])}


@app.get("/api/nic/divisions")
def api_nic_divisions(section: Optional[str] = None):
    """Divisions filtered by section code, YAML-backed."""
    cfg = load_yaml("nic_sectors.yaml")
    divs_raw = cfg.get("divisions", [])
    if not divs_raw:
        nodes = global_nic_parser.get_divisions(section_code=section)
        return {"divisions": [n.model_dump() for n in nodes]}
    out = []
    for d in divs_raw:
        sec = d.get("section", "")
        if section and str(sec).strip().upper() != str(section).strip().upper():
            continue
        out.append({
            "nic_code": f"DIV-{d['code']}",
            "nic_name": d["name"],
            "level": "Division",
            "sector_family": d.get("sector_family", "manufacturing"),
            "parent_code": f"SEC-{d.get('section', '')}"
        })
    return {"divisions": sorted(out, key=lambda x: x["nic_code"])}


@app.get("/api/nic/groups")
def api_nic_groups(division: Optional[str] = None):
    """Groups (3-digit) filtered by division — no class level exposed."""
    cfg = load_yaml("nic_sectors.yaml")
    divs_raw = cfg.get("divisions", [])
    # Normalize division code: strip DIV- prefix
    div_key = (division or "").replace("DIV-", "").strip()

    if not divs_raw:
        nodes = global_nic_parser.get_groups(parent_div_code=division)
        return {"groups": [n.model_dump() for n in nodes]}

    out = []
    for d in divs_raw:
        if div_key and str(d.get("code", "")).strip() != div_key:
            continue
        for g in d.get("groups", []):
            out.append({
                "nic_code": str(g["code"]),
                "nic_name": g["name"],
                "level": "Group",
                "parent_code": f"DIV-{d['code']}",
                "sector_family": d.get("sector_family", "manufacturing")
            })
    return {"groups": sorted(out, key=lambda x: x["nic_code"])}


@app.get("/api/nic/classes")
def api_nic_classes(group: Optional[str] = None):
    """4-digit NIC classes filtered by 3-digit group code from official NIC-2025 Gazette."""
    cls_file = PROJECT_ROOT / "src" / "ingestion" / "all_nic_classes.json"
    if not cls_file.exists():
        return {"classes": []}
    try:
        with open(cls_file, "r", encoding="utf-8") as f:
            classes_data = json.load(f)
    except Exception:
        return {"classes": []}

    if group:
        clean_grp = group.replace("GRP-", "").replace("DIV-", "").strip()
        filtered = [c for c in classes_data if str(c.get("group_code", "")).strip() == clean_grp]
        return {"classes": filtered}
    return {"classes": classes_data}


@app.get("/api/nic/sector-family")
def api_sector_family(nic_code: str):
    """Look up sector family for a NIC code (section, division, group, or 4-digit class)."""
    cfg = load_yaml("nic_sectors.yaml")
    divs_raw = cfg.get("divisions", [])
    sections_raw = cfg.get("sections", [])
    clean = nic_code.replace("DIV-", "").replace("SEC-", "").replace("CLS-", "").replace("GRP-", "").strip().upper()
    
    # Check sections first
    for s in sections_raw:
        if str(s.get("code", "")).strip().upper() == clean:
            sec_divs = s.get("divisions", [])
            if sec_divs:
                first_div = str(sec_divs[0]).strip()
                for d in divs_raw:
                    if str(d.get("code", "")).strip() == first_div:
                        return {"sector_family": d.get("sector_family", "manufacturing")}
            sec_map = {
                "A": "agriculture", "B": "mining", "C": "manufacturing",
                "D": "energy", "E": "utilities", "F": "construction",
                "G": "trade", "H": "logistics", "I": "hospitality",
                "J": "it", "K": "finance", "L": "realestate",
                "M": "professional", "N": "admin", "O": "government",
                "P": "education", "Q": "healthcare", "R": "arts",
                "S": "services", "T": "households", "U": "extraterritorial"
            }
            if clean in sec_map:
                return {"sector_family": sec_map[clean]}

    div_prefix = clean[:2] if len(clean) >= 2 else clean

    # Check exact division-level or group-level match first
    for d in divs_raw:
        if str(d.get("code", "")).strip() == clean or str(d.get("code", "")).strip() == div_prefix:
            return {"sector_family": d.get("sector_family", "manufacturing")}
        for g in d.get("groups", []):
            if str(g.get("code", "")).strip() == clean or str(g.get("code", "")) == clean[:3]:
                return {"sector_family": d.get("sector_family", "manufacturing")}

    # Fallback to general classifier from NIC parser (no parameter registry involvement)
    return {"sector_family": global_nic_parser.detect_sector_family(nic_code)}


# ══════════════════════════════════════════════════════════════════════════════
# 3. LOCATIONS API — SECTOR-ADAPTIVE
# ══════════════════════════════════════════════════════════════════════════════
@app.get("/api/locations")
def api_locations(region: Optional[str] = None, level: Optional[str] = None,
                  sector_family: Optional[str] = None, selected_states: Optional[str] = None):
    """Return the approved State and District selector catalog."""
    df = get_all_locations(level_filter=level if level and level != "All" else None)
    approved = load_yaml("location_selection.yaml")
    aliases = {
        "SPS Nellore": "Nellore",
        "Kachchh (Gandhidham/Kandla)": "Kutch",
        "Chhatrapati Sambhajinagar": "Chhatrapati Sambhaji Nagar",
    }
    approved_rows = []
    for state, districts in approved.items():
        state_rows = df[(df["state"] == state) & (df["level"] == "State")]
        if not state_rows.empty:
            approved_rows.append((state_rows.iloc[0].name, state))
        for display_name in districts:
            base_name = aliases.get(display_name, display_name.split(" (")[0])
            candidates = {base_name.casefold(), f"{base_name} District".casefold()}
            matches = df[(df["state"] == state) & (df["level"] == "District") &
                         (df["location_name"].str.casefold().isin(candidates))]
            if not matches.empty:
                approved_rows.append((matches.iloc[0].name, display_name))
    df = df.loc[[index for index, _ in approved_rows]].copy()
    df["display_name"] = [label for _, label in approved_rows]
    if region and region != "All Regions":
        df = df[df["region"] == region]

    # If selected_states is provided (e.g. for filtering districts belonging only to chosen states)
    if selected_states:
        states_list = [s.strip().lower() for s in selected_states.split(",") if s.strip()]
        if states_list:
            df = df[df["state"].str.lower().isin(states_list)]

    # Load location schema for active sector family
    schema_cfg = load_yaml("location_schema.yaml")
    default_cols = [c["name"] for c in schema_cfg.get("default_columns", [])]
    sector_col_defs = schema_cfg.get("sector_columns", {}).get(sector_family or "manufacturing", [])
    sector_col_names = [c["name"] for c in sector_col_defs]
    visible_cols = default_cols + sector_col_names

    # Always include essential columns regardless
    always_include = [
        "location_id", "location_name", "display_name", "state", "district", "level", "tier", "region",
        "industrial_corridor", "major_port_access", "rail_connectivity",
        "airport_proximity_km", "power_reliability_rating", "land_availability_rating",
        "nearest_port_name", "nearest_port_km", "alternative_port_name", "alternative_port_km",
        "port_comparison_summary", "port_source_name", "port_source_url",
        "power_rating_source", "power_rating_description",
        "feeder_uptime_pct", "atc_loss_pct", "outage_deficit_pct"
    ]
    all_cols = list(dict.fromkeys(always_include + visible_cols))
    existing_cols = [c for c in all_cols if c in df.columns]

    clean_locs_df = df[existing_cols].where(pd.notnull(df[existing_cols]), None)
    return sanitize_for_json({
        "locations": clean_locs_df.to_dict(orient="records"),
        "schema": {
            "columns": [c for c in sector_col_defs],
            "sector_family": sector_family or "manufacturing"
        }
    })


# ══════════════════════════════════════════════════════════════════════════════
# 4. PARAMETER REGISTRY — YAML-DRIVEN
# ══════════════════════════════════════════════════════════════════════════════
@app.get("/api/parameters")
#It gets the correct parameters/metrics for a selected NIC code and project, applies the project's custom weights if they exist, and sends the parameters back to the frontend.
def api_parameters(nic_code: str, project_id: Optional[str] = None, geography_level: Optional[str] = None):
    """Return sector-adaptive parameters from YAML registry, merged with project custom weights."""
    if not nic_code or not nic_code.strip() or nic_code in ("Pending Classification", "NULL"):
        return {"status": "Error", "message": "NIC Code is not valid"}
    active_nic = nic_code
    proj = get_project(project_id) if project_id else None
    geo_level = geography_level or (proj.geography_level if proj else None)
    params_df = global_parameter_registry.discover_parameters_df(active_nic, geography_level=geo_level)
    if params_df.empty:
        params_df = global_parameter_registry.discover_parameters_df(active_nic, geography_level=None)
    if params_df.empty:
        return {"status":"Error","message":"No parameters found for this NIC Code"}

    # Replace NaN/Inf with None before converting to dict
    params = params_df.where(params_df.notna(), other=None).to_dict(orient="records")

    # Overlay project custom weights if project_id given
    if proj and proj.custom_weights:
        for p in params:
            mc = p["metric_code"]
            if mc in proj.custom_weights:
                p["current_weight"] = proj.custom_weights[mc]
            else:
                p["current_weight"] = p.get("default_weight", 0.0)

    # Add is_identification_only flag: True for scoring_type == "NA" (YAML "Not applicable")
    # These parameters display as text only — no weight input, no scoring contribution
    for p in params:
        stype = str(p.get("scoring_type", "H")).strip().upper()
        p["is_identification_only"] = (stype == "NA")

    return sanitize_for_json({"parameters": params, "count": len(params)})



@app.post("/api/parameters/custom")
def api_add_custom_param(req: CustomParamReq):
    """Add custom parameter and instantly return updated leaderboard preview."""
    cat_code_map = {
        "Logistics & Connectivity": "LOG",
        "Utilities Infrastructure": "UTL",
        "Sector Ecosystem": "MFG",
        "Manpower Ecosystem": "MAN",
        "Regulatory & Approvals": "REG",
        "Incentives & Subsidies": "INC"
    }
    metric = MetricMetadata(
        metric_code=f"CUST-{abs(hash(req.param_name)) % 9000 + 1000:04d}",
        category_code=cat_code_map.get(req.category_name, "MFG"),
        category_name=req.category_name,
        parameter_group="Custom Factors",
        sub_parameter="User-Defined",
        metric_name=req.param_name,
        unit=req.unit,
        scoring_type=req.scoring_type,
        default_weight=req.weight,
        reference_value=req.reference_value,
        applicable_nic_codes=["*"]
    )
    global_parameter_registry.add_custom_metric(metric)

    # Update project custom weights
    proj = get_project(req.project_id)
    if proj:
        if proj.custom_weights is None:
            proj.custom_weights = {}
        proj.custom_weights[metric.metric_code] = req.weight
        save_project_state(proj)

    return {"status": "success", "metric": metric.model_dump()}


# ══════════════════════════════════════════════════════════════════════════════
# 4b. OFFICIAL PUBLIC DATA SOURCES CATALOG & REFRESH
# ══════════════════════════════════════════════════════════════════════════════
@app.get("/api/sources/status")
def api_sources_status():
    """Return status, reachability, and catalog of all registered official public data sources."""
    from src.extraction.adapters.registry import global_adapter_registry
    from src.extraction.source_fetcher import global_source_fetcher
    sources = global_adapter_registry.get_sources_status()
    cache_stats = global_source_fetcher.get_cache_stats()
    return {
        "sources": sources,
        "cache_stats": cache_stats,
        "total_sources": len(sources),
        "total_metrics_covered": sum(s.get("metric_count", 0) for s in sources)
    }


@app.post("/api/sources/refresh")
def api_sources_refresh():
    """Test reachability and refresh official public sources."""
    from src.extraction.adapters.registry import global_adapter_registry
    results = []
    for adapter in global_adapter_registry._adapters:
        ok, msg = adapter.check_reachability()
        results.append({
            "adapter_name": adapter.adapter_name,
            "agency_name": adapter.agency_name,
            "canonical_url": adapter.canonical_url,
            "reachable": ok,
            "status_message": msg
        })
    return {"status": "refreshed", "results": results}


# ══════════════════════════════════════════════════════════════════════════════
# 5. EXTRACTION — SSE STREAMING PROGRESS
# ══════════════════════════════════════════════════════════════════════════════
_extraction_runs = {}
_extraction_runs_lock = threading.Lock()


def _is_excel_metric(metric):
    from urllib.parse import urlsplit
    sources = [getattr(metric, field, "") or "" for field in ("source_url", "canonical_source_url")]
    return any(urlsplit(source.replace("\\", "/")).path.lower().endswith((".xlsx", ".xls", ".xlsm", ".csv")) for source in sources) or str(getattr(metric, "extraction_method", "")).lower() in {"excel_table_extractor", "csv_table_extractor"}


def _extract_pair_worker(connection, metric_data, location, nic_code, sector_name):
    """Isolate blocking retrieval/extraction so Stop can terminate it."""
    try:
        metric = MetricMetadata(**metric_data)
        context = [] if _is_excel_metric(metric) else MetricRetriever().retrieve_context_for_metric(
            location_name=location, metric=metric, nic_code=nic_code, sector_name=sector_name
        )
        result = ExtractionAgent().extract_metric(
            location_name=location, metric=metric, context_passages=context,
            nic_code=nic_code, sector_name=sector_name
        )
        connection.send((True, result.model_dump()))
    except Exception as exc:
        connection.send((False, f"{type(exc).__name__}: {exc}"))
    finally:
        connection.close()


async def _run_cancellable_pair(run, metric, location, nic_code, sector_name):
    parent, child = multiprocessing.get_context("spawn").Pipe(duplex=False)
    process = multiprocessing.get_context("spawn").Process(
        target=_extract_pair_worker,
        args=(child, metric.model_dump(), location, nic_code, sector_name),
    )
    try:
        if run["stop"].is_set():
            raise asyncio.CancelledError()
        run["process"] = process
        process.start()
        child.close()
        deadline = asyncio.get_running_loop().time() + 180
        while process.is_alive() and not parent.poll():
            if run["stop"].is_set():
                raise asyncio.CancelledError()
            if asyncio.get_running_loop().time() >= deadline:
                raise TimeoutError("Parameter extraction exceeded 180 seconds")
            await asyncio.sleep(0.15)
        if run["stop"].is_set():
            raise asyncio.CancelledError()
        if not parent.poll():
            raise RuntimeError(f"Extraction worker ended without a result for {location}: {metric.metric_code}")
        ok, payload = parent.recv()
        if not ok:
            raise RuntimeError(payload)
        return ExtractedMetricValue(**payload)
    finally:
        if process.is_alive():
            process.terminate()
        if process.pid is not None:
            process.join(timeout=2)
        parent.close()
        child.close()
        run["process"] = None


@app.post("/api/pipeline/extract/stop")
def api_stop_extraction(project_id: str):
    with _extraction_runs_lock:
        run = _extraction_runs.get(project_id)
        if not run:
            return {"stopped": False, "message": "No extraction is running for this project."}
        run["stop"].set()
        process = run.get("process")
        if process is not None and process.is_alive():
            process.terminate()
    return {"stopped": True, "message": "Extraction stopped. Completed values remain saved."}


@app.get("/api/pipeline/extract/stream")
async def api_extract_stream(
    project_id: str,
    nic_code: str,
    sector_name: str,
    sector_family: Optional[str] = None,
    locations: str = "",  # comma-separated
    parameters: Optional[str] = Query(None)  # comma-separated metric codes
):
    """Server-Sent Events stream for real-time extraction progress."""
    loc_list = [l.strip() for l in locations.split(",") if l.strip()] #coverst loccation into a list if locations come in 

    with _extraction_runs_lock:
        if project_id in _extraction_runs:
            raise HTTPException(409, "Extraction is already running for this project.")
        run = {"stop": threading.Event(), "process": None}
        _extraction_runs[project_id] = run

    def send(event_type: str, data: dict):
        payload = json.dumps({"event": event_type, **data})
        return f"event: {event_type}\ndata: {payload}\n\n"

    async def event_stream() -> AsyncGenerator[str, None]:

        try:
            async for event in extract_events():
                yield event
        except asyncio.CancelledError:
            yield send("stopped", {"message": "Extraction stopped. Completed values remain saved."})
        finally:
            process = run.get("process")
            if process is not None and process.is_alive():
                process.terminate()
                process.join(timeout=2)
            with _extraction_runs_lock:
                if _extraction_runs.get(project_id) is run:
                    del _extraction_runs[project_id]

    async def extract_events() -> AsyncGenerator[str, None]:
        yield send("status", {"message": "Initialising extraction pipeline...", "progress": 2})
        await asyncio.sleep(0.1)

        proj = get_project(project_id)
        geo_level = proj.geography_level if proj and proj.geography_level else "Error"
       
        # check if the geo_level is "Error"
        if geo_level == "Error":
            yield send("error", {"message": "Error: Project or geography level not found", "progress": 0})
            return

        params_df = global_parameter_registry.discover_parameters_df(
            nic_code,
            geography_level=geo_level
        )

        # Strictly filter to selected parameters first
        if parameters:
            chosen_codes = [
                p.strip()
                for p in parameters.split(",")
                if p.strip()
            ]

            params_df = params_df[
                params_df["metric_code"].isin(chosen_codes)
            ]

        elif proj and proj.applied_parameters:
            params_df = params_df[
                params_df["metric_code"].isin(proj.applied_parameters)
            ]
    

        # ------------------------------------------------------------
        # IDENTIFICATION-ONLY PROXIMITY METRICS
        # ------------------------------------------------------------
        # These two metrics are always required by the extraction UI.
        # They are District-level identification metrics and have no weight.
        # Do not depend on project geography level or DB location-level matching.
        # ------------------------------------------------------------

        identification_codes = {
            "LOG-CMP-001",
            "LOG-AIR-001",
            "UTL-WARE-001",
            "UTL-WARE-002",
        }

        district_params_df = global_parameter_registry.discover_parameters_df(
            nic_code,
            geography_level="District"
        )

        if not district_params_df.empty:

            identification_df = district_params_df[
                district_params_df["metric_code"].isin(identification_codes)
            ].copy()

            if not identification_df.empty:

                existing_codes = set(
                    params_df["metric_code"].astype(str)
                )

                identification_df = identification_df[
                    ~identification_df["metric_code"].isin(existing_codes)
                ]

                if not identification_df.empty:
                    params_df = pd.concat(
                        [
                            params_df,
                            identification_df
                        ],
                        ignore_index=True
                    )

        print(
            "IDENTIFICATION METRICS LOADED:",
            sorted(
                set(params_df["metric_code"].astype(str))
                & identification_codes
            )
        )
        # params_df = global_parameter_registry.discover_parameters_df(nic_code, geography_level=geo_level)
        # ------------------------------------------------------------
# FORCE IDENTIFICATION METRICS TO RUN FIRST
# ------------------------------------------------------------

        identification_priority = {
            "LOG-CMP-001": 0,
            "LOG-AIR-001": 1,
        }

        params_df["_extraction_priority"] = (
            params_df["metric_code"]
            .astype(str)
            .map(lambda code: identification_priority.get(code, 2))
        )

        params_df = (
            params_df
            .sort_values(
                by="_extraction_priority",
                kind="stable"
            )
            .drop(columns=["_extraction_priority"])
            .reset_index(drop=True)
        )
        # # Strictly filter params_df to only chosen parameters
        # if parameters:
        #     chosen_codes = [p.strip() for p in parameters.split(",") if p.strip()]
        #     params_df = params_df[params_df["metric_code"].isin(chosen_codes)] #keep only parameters the user selected 
        # elif proj and proj.applied_parameters:
        #     params_df = params_df[params_df["metric_code"].isin(proj.applied_parameters)]

        total = len(loc_list) * len(params_df)
        yield send("status", {"message": f"Loaded {len(params_df)} {geo_level}-applicable parameters for {len(loc_list)} locations", "progress": 8})
        await asyncio.sleep(0.1)

        agent = ExtractionAgent()
        retriever = MetricRetriever()
        validator = ExtractionValidator()

        done = 0
        results = []

        for _, p_row in params_df.iterrows():
            if run["stop"].is_set():
                raise asyncio.CancelledError()

            metric_obj = MetricMetadata(**p_row.to_dict())
            print(
                f"\n========== PROCESSING METRIC ==========\n"
                f"Code: {metric_obj.metric_code}\n"
                f"Name: {metric_obj.metric_name}\n"
                f"======================================="
            )

            yield send("metric_start", {
                "metric_code": metric_obj.metric_code,
                "metric_name": metric_obj.metric_name,
                "message": f"Extracting: {metric_obj.metric_name}"
            })

            for loc in loc_list:
                if run["stop"].is_set():
                    raise asyncio.CancelledError()

                yield send("location_start", {
                    "location": loc,
                    "message": f"Processing {metric_obj.metric_name}: {loc}"
                })
                await asyncio.sleep(0.05)

                try:
                    res = await _run_cancellable_pair(run, metric_obj, loc, nic_code, sector_name)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    res = ExtractedMetricValue(
                        location_name=loc, metric_code=metric_obj.metric_code,
                        metric_name=metric_obj.metric_name, raw_value=None, unit=metric_obj.unit,
                        confidence_score=0.0, extraction_status="missing", nic_code=nic_code,
                        explanation=f"Extraction failed for this parameter; continuing: {type(exc).__name__}: {exc}",
                    )

                res.project_id = project_id

                # Identification-only metrics must preserve text values.
                is_identification = (
                    str(metric_obj.metric_code).strip() in {
                        "LOG-CMP-001",
                        "LOG-AIR-001"
                    }
                    or str(getattr(metric_obj, "scoring_type", "") or "").strip().upper() == "NA"
                    or str(getattr(metric_obj, "data_type", "") or "").strip().lower() == "string"
                    or str(getattr(metric_obj, "unit", "") or "").strip().lower() == "name"
                )

                if is_identification:
                    # Preserve the existing text-identification behavior.
                    val_res = res
                    if val_res.raw_value is not None and str(val_res.raw_value).strip():
                        val_res.extraction_status = "extracted"
                    else:
                        val_res.extraction_status = "missing"
                else:
                    try:
                        val_res = validator.validate_extracted_value(res, metric_obj)
                    except Exception as exc:
                        val_res = res.model_copy(update={"raw_value": None, "confidence_score": 0.0,
                            "extraction_status": "missing", "explanation": f"Validation failed; continuing: {type(exc).__name__}: {exc}"})

                if run["stop"].is_set():
                    raise asyncio.CancelledError()
                upsert_extracted_value(val_res)


                results.append(val_res.model_dump())

                done += 1

                prog = int(
                    10 + (done / max(total, 1)) * 75
                )

                yield send("metric_done", {
                    "location": loc,
                    "location_name": loc,
                    "metric_code": metric_obj.metric_code,
                    "metric_name": metric_obj.metric_name,
                    "raw_value": val_res.raw_value,
                    "unit": val_res.unit,
                    "status": val_res.extraction_status,
                    "extraction_status": val_res.extraction_status,
                    "source_status": val_res.extraction_status,
                    "benchmark_value": getattr(
                        metric_obj,
                        "benchmark_value",
                        None
                    ),
                    "source_agency": getattr(
                        val_res,
                        "source_agency",
                        ""
                    ),
                    "source_url": getattr(
                        val_res,
                        "source_url",
                        ""
                    ),
                    "source_document": getattr(
                        val_res,
                        "source_document",
                        ""
                    ),
                    "source_page_or_chunk": getattr(
                        val_res,
                        "source_page_or_chunk",
                        ""
                    ),
                    "confidence_score": getattr(
                        val_res,
                        "confidence_score",
                        0.0
                    ),
                    "year": getattr(
                        val_res,
                        "year",
                        None
                    ),
                    "provenance": getattr(
                        val_res,
                        "provenance",
                        ""
                    ),
                    "recovered_by_agent": False,
                    "recovery_agent": None
                })        

        if run["stop"].is_set():
            raise asyncio.CancelledError()
        # Auto-score after extraction using CanonicalScoringService
        yield send("status", {"message": "Computing composite scores with canonical scoring service...", "progress": 88})
        await asyncio.sleep(0.1)

        custom_weights = proj.custom_weights if proj else {}
        assessment = CanonicalScoringService.compute_assessment(
            locations=loc_list,
            nic_code=nic_code,
            geography_level=geo_level,
            custom_weights=custom_weights,
            project_id=proj.project_id if proj else None,
            params_df=params_df,
            scoring_method="diminishing_returns",
            run_validation=False
        )
        summary_df = assessment["summary_df"]
        rank_results = assessment["rank_results"]

        yield send("scoring_done", {
            "progress": 96,
            "leaderboard": summary_df.to_dict(orient="records"),
            "rank_results": [r.model_dump() for r in rank_results],
            "message": "Scoring complete!"
        })
        await asyncio.sleep(0.05)
        yield send("complete", {"progress": 100, "total_records": len(results), "message": "Pipeline complete"})

    return StreamingResponse(event_stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/pipeline/extracted")
def api_get_extracted(project_id: Optional[str] = None, locations: Optional[str] = None):
    """Fetch all extracted records for specified locations or project."""
    loc_list = [l.strip() for l in locations.split(",") if l.strip()] if locations else None
    df = get_extracted_values(loc_list, project_id=project_id)
    records = df.where(pd.notnull(df), None).to_dict(orient="records") if not df.empty else []
    return sanitize_for_json({"records": records, "count": len(records)})


class PortYearSearchRequest(BaseModel):
    project_id: str
    locations: List[str]


class RecentDataSearchRequest(PortYearSearchRequest):
    metric_codes: List[str]


@app.post("/api/pipeline/recent-data/search")
async def api_search_recent_data(request: RecentDataSearchRequest):
    """Manually search Y and Y+1 official reporting periods for selected metrics."""
    from src.ai_intelligence.ollama_service import get_ollama_health
    from src.ai_intelligence.recent_data_discovery import discover_recent_data

    health = get_ollama_health()
    if not health.get("model_installed"):
        raise HTTPException(status_code=503, detail=health.get("message", "Local Qwen is unavailable"))
    project = get_project(request.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    allowed_locations = set(project.selected_locations or [])
    locations = list(dict.fromkeys(request.locations))
    if not locations or len(locations) > 20 or any(location not in allowed_locations for location in locations):
        raise HTTPException(status_code=400, detail="Select up to 20 locations belonging to this project")
    selected_codes = list(dict.fromkeys(code.strip() for code in request.metric_codes if code.strip()))
    allowed_codes = {
        metric.metric_code for metric in global_parameter_registry.discover_parameters_for_nic(project.nic_code)
    }
    if not selected_codes or any(code not in allowed_codes for code in selected_codes):
        raise HTTPException(status_code=400, detail="Select valid extraction-table parameters before searching")

    semaphore = asyncio.Semaphore(3)

    async def search_location(location: str):
        async with semaphore:
            return await asyncio.to_thread(
                discover_recent_data, location, project.nic_code, request.project_id, selected_codes,
            )

    raw_results = await asyncio.gather(*(search_location(location) for location in locations))
    results = []
    for result in raw_results:
        for record in result["records"]:
            upsert_extracted_value(record)
        results.append({**result, "records": [record.model_dump() for record in result["records"]]})
    return sanitize_for_json({"results": results})


@app.post("/api/pipeline/port-traffic/search")
async def api_search_port_traffic(request: PortYearSearchRequest):
    """Discover subsequent FY values for the selected locations and save cited results."""
    from src.ai_intelligence.port_year_discovery import discover_port_years
    from src.ai_intelligence.ollama_service import get_ollama_health

    health = get_ollama_health()
    if not health.get("model_installed"):
        raise HTTPException(status_code=503, detail=health.get("message", "Local Qwen is unavailable"))

    project = get_project(request.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    allowed = set(project.selected_locations or [])
    locations = list(dict.fromkeys(request.locations))
    if not locations or any(location not in allowed for location in locations):
        raise HTTPException(status_code=400, detail="Select locations belonging to this project")
    if len(locations) > 20:
        raise HTTPException(status_code=400, detail="Search at most 20 locations at a time")
    results = []
    for location in locations:
        result = await asyncio.to_thread(discover_port_years, location, project.nic_code, request.project_id)
        for record in result["records"]:
            upsert_extracted_value(record)
        results.append({**result, "records": [record.model_dump() for record in result["records"]]})
    return sanitize_for_json({"results": results})


@app.post("/api/pipeline/capacity-expansion/search")
async def api_search_capacity_expansion(request: PortYearSearchRequest):
    """Research the selected ports and airports; only cited facts enter extraction."""
    from src.ai_intelligence.capacity_worker import run_capacity_search
    from src.ai_intelligence.ollama_service import get_ollama_health

    health = get_ollama_health()
    if not health.get("model_installed"):
        raise HTTPException(status_code=503, detail=health.get("message", "Local Qwen is unavailable"))

    project = get_project(request.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    allowed = set(project.selected_locations or [])
    locations = list(dict.fromkeys(request.locations))
    if not locations or len(locations) > 20 or any(location not in allowed for location in locations):
        raise HTTPException(status_code=400, detail="Select up to 20 locations belonging to this project")
    results = []
    for location in locations:
        for kind in ("port", "airport"):
            try:
                code = "LOG-CMP-001-EXP" if kind == "port" else "LOG-AIR-001-10"
                metric = global_parameter_registry.get_metric(code, project.nic_code or "")
                if metric and _is_excel_metric(metric):
                    results.append({"location": location, "kind": kind, "record": None,
                                    "message": "Excel source configured; spreadsheet extraction only. Ollama skipped."})
                    continue
                result = await run_capacity_search(location, request.project_id, project.nic_code or "", kind)
                record = result.pop("record")
                if record:
                    record = ExtractedMetricValue(**record)
                    upsert_extracted_value(record)
                results.append({**result, "record": record.model_dump() if record else None})
            except Exception as exc:
                results.append({"location": location, "kind": kind, "facility": None, "record": None,
                                "message": f"Search failed: {type(exc).__name__}"})
    return sanitize_for_json({"results": results})


# Agent 1 observability: durable attempt history and actual local model health.
@app.get("/api/agent1/attempts")
def api_agent1_attempts(
    project_id: Optional[str] = None,
    location_name: Optional[str] = None,
    metric_code: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
):
    rows = get_agent1_attempts(
        project_id=project_id,
        location_name=location_name,
        metric_code=metric_code,
        limit=limit,
    )
    return sanitize_for_json({"attempts": rows, "count": len(rows)})


@app.get("/api/agent1/health")
def api_agent1_health():
    from src.ai_intelligence.ollama_service import get_ollama_health
    health = get_ollama_health()
    health["recovery_agent"] = "available"
    return sanitize_for_json(health)


# ══════════════════════════════════════════════════════════════════════════════
@app.post("/api/extraction/resolve-metric")
async def api_resolve_metric(
    location_name: str = Form(...),
    metric_code: str = Form(...),
    project_id: Optional[str] = Form(None),
    nic_code: Optional[str] = Form(None),
    source_url: Optional[str] = Form(None),
    source_document: Optional[str] = Form(None),
    manual_value: Optional[str] = Form(None),
    manual_numeric_value: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None)
):
    """Allow user to upload a source document or provide official URL/data to resolve an excluded metric."""
    upload_dir = Path("documents/uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)

    if not nic_code or not str(nic_code).strip() or str(nic_code).strip() in ("Pending Classification", "NULL"):
        raise HTTPException(400, "Valid NIC code is required to resolve metrics. Please select a sector in Stage 1.")

    clean_nic = str(nic_code).strip()
    doc_name = source_document or ""
    file_path = None
    if file and file.filename:
        doc_name = file.filename
        file_path = upload_dir / file.filename
        content_bytes = await file.read()
        file_path.write_bytes(content_bytes)

    metric_meta = global_parameter_registry.get_metric(metric_code, nic_code=clean_nic)
    if not metric_meta:
        df = global_parameter_registry.discover_parameters_df(clean_nic)
        m_row = df[df["metric_code"] == metric_code]
        if not m_row.empty:
            metric_meta = MetricMetadata(**m_row.iloc[0].to_dict())
        else:
            raise HTTPException(404, f"Metric code '{metric_code}' not found in registry for NIC '{clean_nic}'.")


    extracted_val = None
    input_val = manual_value if (manual_value is not None and str(manual_value).strip()) else manual_numeric_value
    if input_val is not None and str(input_val).strip():
        try:
            clean_str = str(input_val).strip().replace(",", "").replace("%", "").replace("₹", "").replace("INR", "").strip()
            extracted_val = float(clean_str)
        except Exception as e:
            raise HTTPException(400, f"Could not parse numeric value '{input_val}': {e}")
    else:
        # Automated extraction from uploaded file or portal URL
        passages = []
        if file_path and file_path.exists():
            from src.ingestion.document_loader import DocumentLoader
            passages = DocumentLoader.load_file(file_path)
        elif source_url:
            from src.extraction.source_fetcher import OfficialSourceFetcher
            passages = OfficialSourceFetcher.fetch_portal_page(source_url)

        if passages:
            # 1. Try LLM extraction if configured
            agent = ExtractionAgent()
            if agent.has_llm:
                try:
                    res = agent._extract_with_llm(
                        location_name=location_name,
                        metric=metric_meta,
                        passages=passages,
                        nic_code=nic_code
                    )
                    if res.raw_value is not None:
                        extracted_val = float(res.raw_value)
                except Exception:
                    pass

            # 2. Precision text search across loaded passages
            if extracted_val is None:
                combined_text = "\n".join([str(p.get("content", "")) for p in passages if isinstance(p, dict)])
                loc_lower = location_name.lower()
                metric_tokens = [t.lower() for t in metric_meta.metric_name.split() if len(t) > 3]

                best_val = None
                for line in combined_text.splitlines():
                    l_lower = line.lower()
                    if loc_lower in l_lower or any(tok in l_lower for tok in metric_tokens):
                        # Match numbers
                        found_nums = re.findall(r"(?<!\w)(?:₹|INR|\$)?\s*([0-9]+(?:,[0-9]+)*(?:\.[0-9]+)?)\s*(?:%|cr|crore|lakh|km|mw|gwh)?(?!\w)", line, re.IGNORECASE)
                        for fn in found_nums:
                            try:
                                candidate = float(fn.replace(",", ""))
                                if candidate in [2020, 2021, 2022, 2023, 2024, 2025, 2026] and "year" not in metric_meta.unit.lower():
                                    continue
                                best_val = candidate
                                break
                            except ValueError:
                                continue
                    if best_val is not None:
                        break
                if best_val is not None:
                    extracted_val = best_val

        if extracted_val is None:
            raise HTTPException(400, f"Could not automatically extract a numeric value for '{metric_meta.metric_name}' from the provided source. Please enter the verified numeric value manually.")

    import math
    if extracted_val is None or not math.isfinite(extracted_val):
        raise HTTPException(400, "Enter a finite numeric value.")
    manual_only = input_val is not None and not file and not source_url

    # Save to persistent user uploaded sources memory
    save_uploaded_source_memory(
        location_name=location_name,
        metric_code=metric_code,
        source_type="Uploaded Document" if file else "Official Portal URL",
        source_name=doc_name or (file.filename if file else "Portal URL"),
        file_path_or_url=str(file_path) if file_path else (source_url or ""),
        extracted_value=extracted_val,
        unit=metric_meta.unit
    )

    # Dynamic confidence scoring based on ingestion channel
    if file and file.filename:
        calc_confidence = 0.95
    elif source_url and (source_url.startswith("http://") or source_url.startswith("https://")):
        calc_confidence = 0.92
    else:
        calc_confidence = 0.88

    from src.extraction.source_fetcher import OfficialSourceFetcher
    dyn_year = OfficialSourceFetcher.extract_dynamic_year(url=source_url, document_name=doc_name)
    ext_obj = ExtractedMetricValue(
        location_name=location_name,
        metric_code=metric_code,
        metric_name=metric_meta.metric_name,
        raw_value=extracted_val,
        unit=metric_meta.unit,
        year=dyn_year,
        source_agency="User supplied value" if manual_only else "User-Verified Official Source / Document Ingestion",
        source_type="Uploaded Document" if file else "Official Portal URL",
        source_document=doc_name or ("User supplied numeric input" if manual_only else "Verified User Upload"),
        source_url=source_url or "",
        source_page_or_chunk="User Uploaded Verification Section",
        confidence_score=calc_confidence,
        extraction_status="extracted",
        is_manual_override=True,
        explanation=f"Value {extracted_val} {metric_meta.unit} verified from user-provided source '{doc_name}'",
        nic_code=clean_nic,
        provenance=f"User Verified Evidence - {doc_name}",
        project_id=project_id
    )

    validator = ExtractionValidator()
    validated = validator.validate_extracted_value(ext_obj, metric_meta)
    if validated.raw_value is None or validated.extraction_status in {"missing", "needs_review", "unverified"}:
        raise HTTPException(400, validated.explanation or "Value did not pass validation")
    upsert_extracted_value(validated)

    return sanitize_for_json({
        "status": "success",
        "message": f"Successfully extracted and validated {metric_meta.metric_name} for {location_name}: {extracted_val} {metric_meta.unit}",
        "raw_value": validated.raw_value,
        "extraction_status": validated.extraction_status,
        "extracted": validated.model_dump()
    })


@app.get("/api/extraction/source-memory")
def api_get_source_memory(location_name: str, metric_code: str):
    """Fetch remembered user-uploaded source metadata for a location and metric."""
    memory = get_uploaded_source_memory(location_name, metric_code)
    return sanitize_for_json({"status": "success", "memory": memory})


# ══════════════════════════════════════════════════════════════════════════════
@app.post("/api/pipeline/score")
def api_score(req: ScoringReq):
    """Instant score compute — called after weight change or custom param add."""
    all_locs_df = get_all_locations()
    cand_info = all_locs_df[all_locs_df["location_name"].isin(req.locations)]
    geo_level = req.geography_level or "State"
    is_hierarchical_req = str(geo_level).strip().lower() in ["both", "state_district", "state vs state & district vs district", "hierarchical"]

    if not cand_info.empty:
        levels = cand_info["level"].unique()
        if len(levels) > 1 and not is_hierarchical_req:
            raise HTTPException(400, f"Cannot mix State-level and District-level locations in the same assessment leaderboard. Found mixed levels: {list(levels)}. Please select either States only, Districts only, or Option 3 (State vs State & District vs District).")
        if not is_hierarchical_req:
            geo_level = str(levels[0])

    params_df = global_parameter_registry.discover_parameters_df(req.nic_code, geography_level=geo_level)
    extracted_df = get_extracted_values(req.locations, project_id=req.project_id)

    proj = get_project(req.project_id)
    weights = req.custom_weights if req.custom_weights else (proj.applied_weights if proj and proj.applied_weights else (proj.custom_weights if proj else {}))

    try:
        assessment = CanonicalScoringService.compute_assessment(
            locations=req.locations,
            nic_code=req.nic_code,
            geography_level=geo_level,
            custom_weights=weights or {},
            project_id=req.project_id,
            params_df=params_df,
            extracted_df=extracted_df,
            scoring_method="diminishing_returns",
            run_validation=False
        )
    except ScoringValidationError as sve:
        raise HTTPException(500, f"Scoring validation failed: {str(sve)}")

    if assessment.get("is_hierarchical"):
        st_res = assessment["state_assessment"]
        dst_res = assessment["district_assessment"]

        st_summary = st_res["summary_df"].where(pd.notnull(st_res["summary_df"]), None).to_dict(orient="records")
        st_cats = st_res["category_pivot"].reset_index().where(pd.notnull(st_res["category_pivot"].reset_index()), 0.0).to_dict(orient="records")
        st_scored = st_res["scored_df"].where(pd.notnull(st_res["scored_df"]), None).to_dict(orient="records")

        dst_summary = dst_res["summary_df"].where(pd.notnull(dst_res["summary_df"]), None).to_dict(orient="records")
        dst_cats = dst_res["category_pivot"].reset_index().where(pd.notnull(dst_res["category_pivot"].reset_index()), 0.0).to_dict(orient="records")
        dst_scored = dst_res["scored_df"].where(pd.notnull(dst_res["scored_df"]), None).to_dict(orient="records")

        return sanitize_for_json({
            "status": "success",
            "geography_level": "State vs State & District vs District",
            "is_hierarchical": True,
            "state_assessment": {
                "leaderboard": st_summary,
                "category_scores": st_cats,
                "scored_table": st_scored,
                "rank_results": [r.model_dump() for r in st_res["rank_results"]],
                "head_to_head": st_res["head_to_head"],
                "top_location": st_res["rank_results"][0].location_name if st_res["rank_results"] else ""
            },
            "district_assessment": {
                "leaderboard": dst_summary,
                "category_scores": dst_cats,
                "scored_table": dst_scored,
                "rank_results": [r.model_dump() for r in dst_res["rank_results"]],
                "head_to_head": dst_res["head_to_head"],
                "top_location": dst_res["rank_results"][0].location_name if dst_res["rank_results"] else ""
            },
            "leaderboard": dst_summary,
            "category_scores": dst_cats,
            "scored_table": dst_scored,
            "rank_results": [r.model_dump() for r in dst_res["rank_results"]],
            "head_to_head": dst_res["head_to_head"],
            "top_location": dst_res["rank_results"][0].location_name if dst_res["rank_results"] else "",
            "failed_parameters": assessment.get("failed_parameters", [])
        })

    summary_df = assessment["summary_df"]
    category_pivot = assessment["category_pivot"]
    scored_df = assessment["scored_df"]
    rank_results = assessment["rank_results"]
    head_to_head = assessment["head_to_head"]

    clean_summary = summary_df.where(pd.notnull(summary_df), None).to_dict(orient="records")
    clean_cats = category_pivot.reset_index().where(pd.notnull(category_pivot.reset_index()), 0.0).to_dict(orient="records")
    clean_scored = scored_df.where(pd.notnull(scored_df), None).to_dict(orient="records")

    return sanitize_for_json({
        "status": "success",
        "geography_level": geo_level,
        "leaderboard": clean_summary,
        "category_scores": clean_cats,
        "scored_table": clean_scored,
        "rank_results": [r.model_dump() for r in rank_results],
        "head_to_head": head_to_head,
        "validation_report": assessment.get("validation_report", {}),
        "failed_parameters": assessment.get("failed_parameters", [])
    })


# ══════════════════════════════════════════════════════════════════════════════
# AGENT 2 — POST-RANKING INDUSTRIAL SITE DUE DILIGENCE
# ══════════════════════════════════════════════════════════════════════════════
def _resolve_agent2_winner(project: Project, requested_level: Optional[str]) -> Dict[str, Any]:
    """Recompute Rank #1 server-side; never trust a browser-supplied winner."""
    if not project.nic_code or not project.selected_locations:
        raise HTTPException(400, "Complete sector and candidate selection before activating Agent 2")
    locations_df = get_all_locations()
    selected_df = locations_df[locations_df["location_name"].isin(project.selected_locations)].copy()
    if selected_df.empty:
        raise HTTPException(400, "Selected project locations are not present in the location master")

    requested = str(requested_level or "").strip().title()
    if requested not in {"State", "District"}:
        levels = [str(value).title() for value in selected_df["level"].dropna().unique()]
        if len(levels) != 1:
            raise HTTPException(400, "Choose State or District recommendation before activating Agent 2")
        requested = levels[0]
    scope_df = selected_df[selected_df["level"].astype(str).str.lower() == requested.lower()]
    if scope_df.empty:
        raise HTTPException(400, f"This project has no selected {requested.lower()} candidates")
    candidate_locations = scope_df["location_name"].astype(str).tolist()
    params_df = global_parameter_registry.discover_parameters_df(
        project.nic_code, geography_level=requested,
    )
    extracted_df = get_extracted_values(candidate_locations, project_id=project.project_id)
    weights = project.applied_weights or project.custom_weights or {}
    try:
        assessment = CanonicalScoringService.compute_assessment(
            locations=candidate_locations,
            nic_code=project.nic_code,
            geography_level=requested,
            custom_weights=weights,
            project_id=project.project_id,
            params_df=params_df,
            extracted_df=extracted_df,
            scoring_method="diminishing_returns",
            run_validation=False,
        )
    except ScoringValidationError as exc:
        raise HTTPException(500, f"Agent 2 could not verify the ranking: {exc}") from exc
    rank_results = assessment.get("rank_results") or []
    if not rank_results:
        raise HTTPException(400, "Calculate recommendation and ranking before activating Agent 2")
    top = rank_results[0]
    winner_name = top.location_name
    winner_rows = scope_df[scope_df["location_name"] == winner_name]
    if winner_rows.empty:
        raise HTTPException(500, "Rank #1 does not match the selected location master")
    winner = winner_rows.iloc[0].to_dict()
    state_name = str(winner.get("state") or (winner_name if requested == "State" else "")).strip()
    district_name = str(winner.get("district") or (winner_name if requested == "District" else "")).strip()
    return {
        "winner_location": winner_name,
        "geography_level": requested,
        "state_name": state_name,
        "district_name": district_name,
        "total_score": float(top.total_score),
        "rank": int(top.rank),
    }


@app.get("/api/agent2/site-search/stream")
async def api_agent2_site_search_stream(
    project_id: str,
    geography_level: Optional[str] = Query(None),
):
    """Stream Agent 2 discovery, Qwen extraction, and evidence-gated site selection."""
    from src.ai_intelligence.ollama_service import get_ollama_health
    from src.ai_intelligence.site_recommendation_agent import site_recommendation_agent

    project = get_project(project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    health = get_ollama_health()
    if not health.get("model_installed"):
        raise HTTPException(503, health.get("message", "Local Ollama Qwen is unavailable"))
    scope = _resolve_agent2_winner(project, geography_level)

    async def event_stream() -> AsyncGenerator[str, None]:
        queue: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def emit(event_type: str, data: Dict[str, Any]):
            loop.call_soon_threadsafe(queue.put_nowait, (event_type, data))

        def sse(event_type: str, data: Dict[str, Any]) -> str:
            return f"event: {event_type}\ndata: {json.dumps(sanitize_for_json(data))}\n\n"

        yield sse("winner_verified", {
            **scope,
            "message": (
                f"Server verified {scope['winner_location']} as Rank #1 "
                f"for the {scope['geography_level'].lower()} assessment."
            ),
        })
        task = asyncio.create_task(asyncio.to_thread(
            site_recommendation_agent.research,
            project_id=project.project_id,
            winner_location=scope["winner_location"],
            geography_level=scope["geography_level"],
            state_name=scope["state_name"],
            district_name=scope["district_name"],
            sector_name=project.sector_name or "",
            nic_code=project.nic_code or "",
            progress=emit,
        ))
        terminal_sent = False
        while not task.done() or not queue.empty():
            try:
                event_type, data = await asyncio.wait_for(queue.get(), timeout=10.0)
                terminal_sent = terminal_sent or event_type in {"complete", "failed"}
                yield sse(event_type, data)
            except asyncio.TimeoutError:
                yield sse("heartbeat", {"message": "Agent 2 is still checking official evidence."})
        try:
            result = await task
            if not terminal_sent:
                yield sse("complete", {"result": result})
        except Exception as exc:
            if not terminal_sent:
                yield sse("failed", {
                    "message": f"Agent 2 failed: {type(exc).__name__}: {str(exc)[:240]}"
                })

    return StreamingResponse(
        event_stream(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/agent2/eligibility")
def api_agent2_eligibility(project_id: str, geography_level: Optional[str] = None):
    """Preflight Agent 2 with a fresh server-side winner and Ollama health check."""
    from src.ai_intelligence.ollama_service import get_ollama_health

    project = get_project(project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    scope = _resolve_agent2_winner(project, geography_level)
    health = get_ollama_health()
    return sanitize_for_json({
        "eligible": bool(health.get("model_installed")),
        "scope": scope,
        "ollama": health,
    })


@app.get("/api/agent2/latest")
def api_agent2_latest(project_id: str, geography_level: Optional[str] = None):
    """Load the newest durable Agent 2 result for the recommendation page."""
    project = get_project(project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    result = get_latest_agent2_search(project_id, geography_level)
    return sanitize_for_json({"search": result})


# ══════════════════════════════════════════════════════════════════════════════
# 7. REPORTS — PPT & PDF DOWNLOAD
# ══════════════════════════════════════════════════════════════════════════════
@app.post("/api/reports/tables/xlsx")
def api_download_tables_xlsx(payload: Dict[str, Any] = Body(...)):
    """Export the tables currently rendered in Stage 5 or Stage 7."""
    tables = payload.get("tables")
    if not isinstance(tables, list) or not tables or len(tables) > 60:
        raise HTTPException(400, "Select at least one table to export.")
    workbook = Workbook()
    workbook.remove(workbook.active)
    used_names = set()
    for index, table in enumerate(tables, 1):
        if not isinstance(table, dict):
            raise HTTPException(400, "Invalid table payload.")
        headers, rows = table.get("headers"), table.get("rows")
        if not isinstance(headers, list) or not isinstance(rows, list) or len(headers) > 100 or len(rows) > 10000:
            raise HTTPException(400, "Invalid table dimensions.")
        name = re.sub(r"[\\/*?:\[\]]", " ", str(table.get("name") or f"Table {index}"))[:31].strip() or f"Table {index}"
        base = name
        suffix = 2
        while name.lower() in used_names:
            name = f"{base[:27]} {suffix}"
            suffix += 1
        used_names.add(name.lower())
        sheet = workbook.create_sheet(name)
        for row_index, values in enumerate([headers, *rows], 1):
            if not isinstance(values, list) or len(values) > 100:
                raise HTTPException(400, "Invalid table row.")
            for column_index, value in enumerate(values, 1):
                text_value = str(value if value is not None else "")[:32000]
                # Keep UI text literal; a displayed value must never become a formula.
                if text_value.lstrip().startswith(("=", "+", "-", "@")):
                    text_value = "'" + text_value
                cell = sheet.cell(row_index, column_index, text_value)
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if row_index == 1:
                    cell.fill = PatternFill("solid", fgColor="1E2A38")
                    cell.font = Font(name="Arial", size=10, bold=True, color="FFE600")
                else:
                    cell.font = Font(name="Arial", size=10, color="1E293B")
            if row_index == 1:
                sheet.row_dimensions[1].height = 32
        sheet.freeze_panes = "A2"
        if headers:
            sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(1, len(rows) + 1)}"
        for column_index, heading in enumerate(headers, 1):
            width = max(len(str(heading)), *(len(str(row[column_index - 1])) for row in rows if column_index <= len(row)), 12)
            sheet.column_dimensions[get_column_letter(column_index)].width = min(width + 3, 48)
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    return StreamingResponse(output, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": "attachment; filename=Atlass_AI_tables.xlsx"})


@app.get("/api/reports/ppt/{project_id}")
def api_download_ppt(project_id: str):
    """Generate & download comprehensive 15+ slide EY PowerPoint."""
    proj = get_project(project_id)
    if not proj:
        raise HTTPException(404, "Project not found")

    if not proj.nic_code or not proj.nic_code.strip() or proj.nic_code in ("Pending Classification", "NULL"):
        raise HTTPException(400, "Project does not have a valid NIC code selected. Please select a sector in Stage 1 before downloading reports.")

    if not proj.selected_locations:
        raise HTTPException(400, "No candidate locations selected for this project. Please select candidate locations in Stage 2 before downloading reports.")

    nic = proj.nic_code.strip()
    loc_list = proj.selected_locations
    geo_level = proj.geography_level or "State"
    weights = proj.applied_weights if proj.applied_weights else (proj.custom_weights or {})

    assessment = CanonicalScoringService.compute_assessment(
        locations=loc_list,
        nic_code=nic,
        geography_level=geo_level,
        custom_weights=weights,
        project_id=proj.project_id,
        scoring_method="diminishing_returns",
        run_validation=False
    )
    summary_df = assessment["summary_df"]
    category_pivot = assessment["category_pivot"]
    scored_df = assessment["scored_df"]
    rank_results = assessment["rank_results"]

    buf = PPTReportGenerator.generate_presentation(
        project_name=proj.project_name,
        sector_name=proj.sector_name or f"Sector NIC-{nic}",
        nic_code=nic,
        summary_df=summary_df,
        category_df=category_pivot,
        scored_df=scored_df,
        rank_results=rank_results,
        project_id=proj.project_id
    )
    filename = f"EY_LIDSS_{proj.project_id}.pptx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@app.get("/api/reports/pdf/{project_id}")
def api_download_pdf(project_id: str):
    """Generate & download comprehensive A4 EY PDF report."""
    proj = get_project(project_id)
    if not proj:
        raise HTTPException(404, "Project not found")

    if not proj.nic_code or not proj.nic_code.strip() or proj.nic_code in ("Pending Classification", "NULL"):
        raise HTTPException(400, "Project does not have a valid NIC code selected. Please select a sector in Stage 1 before downloading reports.")

    if not proj.selected_locations:
        raise HTTPException(400, "No candidate locations selected for this project. Please select candidate locations in Stage 2 before downloading reports.")

    try:
        from src.reporting.pdf_generator import PDFReportGenerator
        nic = proj.nic_code.strip()
        loc_list = proj.selected_locations
        geo_level = proj.geography_level or "State"
        weights = proj.applied_weights if proj.applied_weights else (proj.custom_weights or {})

        assessment = CanonicalScoringService.compute_assessment(
            locations=loc_list,
            nic_code=nic,
            geography_level=geo_level,
            custom_weights=weights,
            project_id=proj.project_id,
            scoring_method="diminishing_returns",
            run_validation=False
        )
        summary_df = assessment["summary_df"]
        category_pivot = assessment["category_pivot"]
        scored_df = assessment["scored_df"]
        rank_results = assessment["rank_results"]

        buf = PDFReportGenerator.generate_pdf(
            project_name=proj.project_name,
            sector_name=proj.sector_name or f"Sector NIC-{nic}",
            nic_code=nic,
            summary_df=summary_df,
            category_df=category_pivot,
            scored_df=scored_df,
            rank_results=rank_results,
            project_id=proj.project_id
        )

        filename = f"EY_LIDSS_{proj.project_id}.pdf"
        return StreamingResponse(buf, media_type="application/pdf",
                                 headers={"Content-Disposition": f"attachment; filename={filename}"})
    except ImportError:
        raise HTTPException(500, "PDF generator not yet configured. Use PPT download instead.")


# ══════════════════════════════════════════════════════════════════════════════
# 8. GO-LIVE STATUS
# ══════════════════════════════════════════════════════════════════════════════
@app.get("/api/system/status")
def api_system_status():
    """Return server status including LAN IP and Go-Live mode."""
    try:
        lan_ip = socket.gethostbyname(socket.gethostname())
    except Exception:
        lan_ip = "127.0.0.1"
    return {
        "status": "running",
        "version": "3.0.0",
        "lan_ip": lan_ip,
        "lan_url": f"http://{lan_ip}:8000",
        "local_url": "http://127.0.0.1:8000",
        "go_live_mode": os.getenv("LIDSS_GO_LIVE", "false") == "true",
        "timestamp": datetime.now().isoformat()
    }
