"""Data models and schemas for LIDSS."""

import math
from typing import Optional, List, Dict, Any, Literal
from pydantic import BaseModel, Field, field_validator
from datetime import datetime


def sanitize_for_json(obj: Any) -> Any:
    """Recursively convert float NaN/Inf/numpy NaN/pandas NA to None or valid Python primitives."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        return {str(k): sanitize_for_json(v) for k, v in obj.items()}
    elif isinstance(obj, (list, tuple, set)):
        return [sanitize_for_json(v) for v in obj]
    elif isinstance(obj, (float, int)):
        if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
            return None
        return obj
    elif hasattr(obj, "item") and callable(getattr(obj, "item")):
        try:
            val = obj.item()
            if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
                return None
            return sanitize_for_json(val)
        except Exception:
            return None
    elif hasattr(obj, "model_dump") and callable(getattr(obj, "model_dump")):
        return sanitize_for_json(obj.model_dump())
    try:
        import pandas as pd
        if pd.isna(obj) and not isinstance(obj, (str, bool)):
            return None
    except Exception:
        pass
    return obj


class Sector(BaseModel):
    """Sector master representation for backward compatibility."""
    sector_id: str
    nic_code: str
    division: str
    sector_name: str
    description: str = ""
    category: str = "Manufacturing"


class Project(BaseModel):
    """Assessment project session container ensuring end-to-end state continuity."""
    project_id: str
    project_name: str
    sector_id: Optional[str] = None
    nic_code: Optional[str] = None
    sector_name: Optional[str] = None
    geography_level: Optional[str] = "State"
    final_nic_level: Optional[str] = "Division"
    selected_states: List[str] = Field(default_factory=list)
    selected_districts: List[str] = Field(default_factory=list)
    selected_locations: List[str] = Field(default_factory=list)
    selected_categories: List[str] = Field(default_factory=list)
    custom_weights: Dict[str, float] = Field(default_factory=dict)
    applied_parameters: List[str] = Field(default_factory=list)
    applied_weights: Dict[str, float] = Field(default_factory=dict)
    is_configuration_applied: bool = False
    scoring_timestamp: Optional[str] = None
    summary_scores: Dict[str, Any] = Field(default_factory=dict)
    ppt_report_path: Optional[str] = None
    status: str = "In Progress"
    created_at: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    updated_at: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))



class NICNode(BaseModel):
    """Structured National Industrial Classification node covering all Sections, Divisions, Groups, Classes."""
    nic_code: str
    nic_name: str
    level: Literal["Section", "Division", "Group", "Class", "Sub-Class"] = "Division"
    section_code: Optional[str] = None
    section_name: Optional[str] = None
    parent_code: Optional[str] = None
    description: str = ""
    source_document: str = "NIC_2025_Final.pdf"
    source_page_or_chunk: str = "Page 1"
    provenance: str = "MoSPI Official National Industrial Classification Standard"


class Location(BaseModel):
    """State or District candidate location with infrastructure connectivity attributes."""
    location_id: str
    location_name: str
    state: str
    district: Optional[str] = None
    level: Literal["State", "District", "Corridor"] = "State"
    tier: str = "Tier-1 Industrial"
    region: str = "Western"
    industrial_corridor: Optional[str] = None
    major_port_access: Optional[str] = None
    rail_connectivity: Optional[str] = None
    airport_proximity_km: Optional[float] = None
    power_reliability_rating: Optional[float] = None
    land_availability_rating: Optional[float] = None
    nearest_port_name: Optional[str] = ""
    nearest_port_km: Optional[float] = 0.0
    alternative_port_name: Optional[str] = ""
    alternative_port_km: Optional[float] = 0.0
    port_comparison_summary: Optional[str] = ""
    port_source_name: Optional[str] = "Indian Ports Association (Sagarmala / IPA National Maritime Portal)"
    port_source_url: Optional[str] = "https://ipa.nic.in"
    power_rating_source: Optional[str] = "Central Electricity Authority (CEA) / NITI Aayog SECI"
    power_rating_description: Optional[str] = "Measures continuous industrial feeder uptime (>99.5%) and AT&C loss stability to eliminate costly diesel generator OPEX."
    feeder_uptime_pct: Optional[float] = 99.0
    atc_loss_pct: Optional[float] = 12.0
    outage_deficit_pct: Optional[float] = 0.1


ExtractionStatus = Literal[
    "extracted",
    "missing",
    "ambiguous",
    "needs_review",
    "unverified",
    "SOURCE_NOT_CONFIGURED",
    "GIS_SOURCE_MISSING",
    "NOT_APPLICABLE",
]


class MetricMetadata(BaseModel):
    """Evaluation parameter metadata schema across all 6 core categories with full provenance and explainability."""
    metric_code: str
    category_code: str = "GEN"
    category_name: str = "General"
    parameter_group: str = "General Parameters"
    sub_parameter: str = "Standard Metric"
    metric_name: str
    definition: str = ""
    unit: str
    expected_unit: Optional[str] = None
    scoring_type: Literal["H", "L", "QUAL", "NA"] = "H"
    score_type: Optional[str] = None
    scoring_direction: Optional[Literal["H", "L", "QUAL", "NA"]] = None
    level: Optional[str] = None
    geography_level: Optional[str] = None
    default_weight: Optional[float] = None
    current_weight: float | None = None
    reference_value: Optional[float] = None 
    benchmark_source: str = ""
    source_agency: str = ""
    authoritative_source: Optional[str] = None
    source_name: str = ""
    source_url: str = ""
    canonical_source_url: str = ""
    proximity_matrix_source: str = ""
    source_type: str = "Govt Reports"
    expected_document: str = ""
    expected_table: str = ""
    evidence_requirement: Optional[str] = None
    extraction_method: str = "official_web_adapter"
    data_year: Optional[int] = None  # Optional, as data might be for a specific year
    source_status: str = ""  # verified, reachable_missing_metric, unverified
    reason_for_inclusion: str = ""
    extraction_guideline: str = ""
    data_type: str = ""
    expected_type: Optional[str] = None
    expected_source_type: str = "Govt Reports"
    extraction_prompt: str = ""
    source_priority: str = ""
    is_active: bool = True
    applicable_nic_codes: List[str] = Field(default_factory=lambda: ["*"])
    hierarchy_path: List[str] = Field(default_factory=list)
    is_grouping_metric: bool = False
    is_extractable: bool = True
    source_configured: bool = True

    def model_post_init(self, __context: Any) -> None:
        """Sync aliases to ensure strict Data Contract compliance."""
        if not self.expected_unit:
            self.expected_unit = self.unit
        if not self.score_type:
            self.score_type = self.scoring_type
        if not self.scoring_direction:
            self.scoring_direction = self.scoring_type
        if not self.authoritative_source:
            self.authoritative_source = self.source_agency or self.source_name
        if not self.canonical_source_url:
            self.canonical_source_url = self.source_url
        if not self.expected_type:
            self.expected_type = self.data_type
        if not self.evidence_requirement:
            self.evidence_requirement = f"{self.expected_document} - {self.expected_table}" if self.expected_document else "Official Statistical Census / Portal"

    @field_validator(
        "source_agency", "source_name", "source_url", "canonical_source_url",
        "source_type", "expected_document", "expected_table", "extraction_method",
        "source_status", "reason_for_inclusion", "extraction_guideline",
        "expected_source_type", "benchmark_source", "definition",
        mode="before"
    )
    @classmethod
    def clean_nullable_strings(cls, v):
        if v is None:
            return ""
        return str(v)

    @field_validator("scoring_type", "score_type", mode="before")
    @classmethod
    def normalize_scoring_type(cls, v):
        """Map YAML 'Not applicable' to 'NA' before Pydantic literal validation.

        The parameter_registry.yaml uses 'Not applicable' for identification-only
        fields (e.g. 'Closest Major Port', 'Name of Airport') that must never
        receive a weight or participate in scoring.
        """
        if isinstance(v, str) and v.strip().lower() in ("not applicable", "n/a"):
            return "NA"
        return v

    @field_validator("data_year", mode="before")
    @classmethod
    def clean_data_year(cls, v):
        if v is None:
            return None
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return None
        try:
            return int(v)
        except Exception:
            return None



class StructuredEvidence(BaseModel):
    """Structured evidence trace supporting extracted metric values from PDFs, Excel, and Web sources."""
    evidence_id: Optional[str] = None
    project_id: Optional[str] = None
    nic_code: str = ""
    location_name: str = ""
    category_code: str = ""
    parameter_group: str = ""
    sub_parameter: str = ""
    metric_code: str = ""
    metric_name: str = ""
    extracted_value: Optional[float] = None
    unit: str = ""
    year: Optional[int] = None
    source_agency: str = ""
    source_type: str = "Govt Report"  # PDF, Excel, Web, Gazette, Repository
    source_document: str = "Unknown"
    source_url: str = ""
    source_page_or_chunk: str = "N/A"
    confidence_score: float = 0.0
    extraction_status: ExtractionStatus = "Need Verification"
    provenance: str = ""
    is_manual_override: bool = False
    explanation: str = ""
    timestamp: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


class ExtractedMetricValue(BaseModel):
    """Extracted metric result with provenance and review flags."""
    location_name: str
    metric_code: str
    metric_name: Optional[str] = None
    raw_value: Optional[Any] = None
    unit: str = ""
    year: Optional[int] = None
    source_agency: str = ""
    source_type: str = "Govt Report"
    source_document: str = "Unknown"
    source_url: str = ""
    source_page_or_chunk: str = "N/A"
    confidence_score: float = 0.0
    extraction_status: ExtractionStatus = "Need Verification"
    is_manual_override: bool = False
    explanation: str = ""
    timestamp: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    nic_code: str = ""
    provenance: str = ""
    project_id: Optional[str] = None
    geography_level: Optional[str] = None 
    benchmark_value: Optional[float] = None
    benchmark_source: str = ""
    recovered_by_agent: bool = False
    recovery_agent: Optional[str] = None

    def model_post_init(self, __context: Any) -> None:
        pass


class MetricScoreResult(BaseModel):
    """Normalized scoring row with intermediate weight contribution and provenance."""
    location_name: str
    category_code: str
    category_name: str
    parameter_group: str
    sub_parameter: str
    metric_code: str
    metric_name: str
    definition: str = ""
    scoring_type: str
    geography_level: str = "State"
    unit: str
    raw_value: Optional[float]
    reference_value: float
    normalized_score: float
    metric_weight: float
    effective_weight: float = 0.0
    weighted_score: float
    confidence_score: float
    extraction_status: str
    source_agency: str = ""
    source_type: str = "Govt Report"
    source_document: str = "N/A"
    source_name: str = ""
    source_url: str = ""
    source_page_or_chunk: str = "N/A"
    data_year: Optional[int] = None
    reason_for_inclusion: str = ""
    is_manual_override: bool = False
    explanation: str = ""
    nic_code: str = ""
    provenance: str = ""
    formula_applied: str = ""
    math_trace: str = ""


class LocationRankResult(BaseModel):
    """Aggregated benchmark ranking result with category breakdowns and drivers."""
    location_name: str
    rank: int
    total_score: float
    geography_level: str = "State"
    victory_margin: float = 0.0
    data_coverage_pct: float = 100.0
    valid_parameters_count: int = 0
    missing_parameters_count: int = 0
    total_applicable_parameters_count: int = 0
    category_scores: Dict[str, float] = Field(default_factory=dict)
    category_explanations: Dict[str, List[Dict[str, Any]]] = Field(default_factory=dict)
    top_strengths: List[Dict[str, Any]] = Field(default_factory=list)
    key_weaknesses: List[Dict[str, Any]] = Field(default_factory=list)
    top_positive_parameters: List[Dict[str, Any]] = Field(default_factory=list)
    top_negative_parameters: List[Dict[str, Any]] = Field(default_factory=list)
    na_metrics: List[str] = Field(default_factory=list)
    average_confidence: float = 0.0
    missing_metrics_count: int = 0
    needs_review_count: int = 0
    excluded_metrics: List[Dict[str, Any]] = Field(default_factory=list)
    mathematical_proof: str = ""
    recommendation_summary: str = ""
    # Sub-category (parameter_group) rollup: {category_name: {parameter_group: {earned, max}}}
    subcategory_scores: Dict[str, Dict[str, Dict[str, float]]] = Field(default_factory=dict)
