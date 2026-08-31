"""Data models and schemas for LIDSS."""

from typing import Optional, List, Dict, Any, Literal
from pydantic import BaseModel, Field
from datetime import datetime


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
    selected_locations: List[str] = Field(default_factory=list)
    selected_categories: List[str] = Field(default_factory=list)
    custom_weights: Dict[str, float] = Field(default_factory=dict)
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
    power_reliability_rating: Optional[float] = 8.5
    land_availability_rating: Optional[float] = 8.5


class MetricMetadata(BaseModel):
    """Evaluation parameter metadata schema across all 6 core categories."""
    metric_code: str
    category_code: str
    category_name: str
    parameter_group: str
    sub_parameter: str
    metric_name: str
    unit: str
    scoring_type: Literal["H", "L", "QUAL", "NA"] = "H"
    level: str = "State"
    default_weight: float = 0.05
    reference_value: float = 100.0
    data_type: str = "float"
    expected_source_type: str = "Govt Report / Policy"
    extraction_prompt: str = ""
    source_priority: str = "High"
    is_active: bool = True
    applicable_nic_codes: List[str] = Field(default_factory=lambda: ["*"])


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
    source_type: str = "PDF"  # PDF, Excel, Web, Gazette, Repository
    source_document: str = "Unknown"
    source_page_or_chunk: str = "N/A"
    confidence_score: float = 0.0
    extraction_status: Literal["extracted", "missing", "ambiguous", "needs_review"] = "extracted"
    provenance: str = ""
    is_manual_override: bool = False
    explanation: str = ""
    timestamp: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


class ExtractedMetricValue(BaseModel):
    """Extracted metric result with provenance and review flags."""
    location_name: str
    metric_code: str
    metric_name: Optional[str] = None
    raw_value: Optional[float] = None
    unit: str = ""
    year: Optional[int] = None
    source_type: str = "PDF"
    source_document: str = "Unknown"
    source_page_or_chunk: str = "N/A"
    confidence_score: float = 0.0
    extraction_status: Literal["extracted", "missing", "ambiguous", "needs_review"] = "extracted"
    is_manual_override: bool = False
    explanation: str = ""
    timestamp: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    nic_code: str = ""
    provenance: str = ""
    project_id: Optional[str] = None


class MetricScoreResult(BaseModel):
    """Normalized scoring row with intermediate weight contribution and provenance."""
    location_name: str
    category_code: str
    category_name: str
    parameter_group: str
    sub_parameter: str
    metric_code: str
    metric_name: str
    scoring_type: str
    unit: str
    raw_value: Optional[float]
    reference_value: float
    normalized_score: float
    metric_weight: float
    weighted_score: float
    confidence_score: float
    extraction_status: str
    source_type: str = "PDF"
    source_document: str = "N/A"
    source_page_or_chunk: str = "N/A"
    is_manual_override: bool = False
    explanation: str = ""
    nic_code: str = ""
    provenance: str = ""


class LocationRankResult(BaseModel):
    """Aggregated benchmark ranking result with category breakdowns and drivers."""
    location_name: str
    rank: int
    total_score: float
    category_scores: Dict[str, float] = Field(default_factory=dict)
    top_strengths: List[Dict[str, Any]] = Field(default_factory=list)
    key_weaknesses: List[Dict[str, Any]] = Field(default_factory=list)
    average_confidence: float = 0.0
    missing_metrics_count: int = 0
    needs_review_count: int = 0
    recommendation_summary: str = ""
