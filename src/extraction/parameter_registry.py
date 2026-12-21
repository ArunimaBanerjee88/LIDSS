"""Dynamic Parameter Registry and Full Categorical Discovery Engine.

Dynamically discovers and registers the applicable Category -> Parameter Group -> Sub-Parameter -> Metric
hierarchy for any selected National Industrial Classification (NIC) division or class.
Supports dynamic sector-adaptive filtering and user-defined custom parameters.
"""

from typing import List, Dict, Any, Optional
import re
import pandas as pd
from src.models import MetricMetadata, NICNode
from src.ingestion.nic_parser import global_nic_parser


class ParameterRegistry:
    """Dynamic parameter registry resolving full cross-category evaluation criteria tailored to each sector."""

    # In-memory custom metrics store
    _custom_metrics: List[MetricMetadata] = []
    _yaml_families: Optional[Dict[str, Any]] = None

    @classmethod
    def _get_yaml_families(cls) -> Dict[str, Any]:
        """Lazy load and cache parameter_registry.yaml."""
        if cls._yaml_families is None:
            from pathlib import Path
            import yaml
            yaml_path = Path(__file__).resolve().parent.parent.parent / "config" / "parameter_registry.yaml"
            if yaml_path.exists():
                try:
                    with open(yaml_path, "r", encoding="utf-8") as f:
                        cfg = yaml.safe_load(f)
                        cls._yaml_families = cfg.get("parameter_families", {})
                except Exception:
                    cls._yaml_families = {}
            else:
                cls._yaml_families = {}
        return cls._yaml_families
    '''
    @classmethod
    def get_universal_base_metrics(cls, sector_type: str = "manufacturing") -> List[MetricMetadata]:
        """Return standardized infrastructure, manpower, regulatory, and incentive metrics tailored to sector type."""
        metrics = []

        # 1. LOGISTICS INFRASTRUCTURE
        metrics.append(MetricMetadata(
            metric_code="LOG-ROA-001",
            category_code="LOG",
            category_name="Logistics & Connectivity",
            parameter_group="Road Connectivity",
            sub_parameter="Expressways & Highways",
            metric_name="National and State Highway Density",
            unit="km per 1000 sq km",
            scoring_type="H",
            level="Both",
            default_weight=0.04,
            reference_value=160.0,
            data_type="float",
            expected_source_type="MoRTH Annual Report / Web Portal",
            extraction_prompt="Extract road and highway density in km per 1000 sq km for the state.",
            applicable_nic_codes=["*"]
        ))

        # Include Rail/DFC for Manufacturing, Logistics, Mining
        if sector_type in ["manufacturing", "logistics", "mining", "energy"]:
            metrics.append(MetricMetadata(
                metric_code="LOG-RAI-001",
                category_code="LOG",
                category_name="Logistics & Connectivity",
                parameter_group="Rail Connectivity",
                sub_parameter="Dedicated Freight Corridor",
                metric_name="Proximity to Dedicated Freight Corridor (DFC) & Railway Siding",
                unit="km",
                scoring_type="L",
                level="Location",
                default_weight=0.04,
                reference_value=25.0,
                data_type="float",
                expected_source_type="DFCCIL / State Industrial Report",
                extraction_prompt="Extract distance in km to nearest DFC feeder junction or rail freight terminal.",
                applicable_nic_codes=["*"]
            ))

        # Include Deepwater Ports for Export-oriented & Heavy Manufacturing & Logistics
        if sector_type in ["manufacturing", "logistics", "trade", "mining"]:
            metrics.append(MetricMetadata(
                metric_code="LOG-POR-001",
                category_code="LOG",
                category_name="Logistics & Connectivity",
                parameter_group="Port Access",
                sub_parameter="Deepwater Ports",
                metric_name="Distance to nearest multi-cargo deepwater seaport / ICD",
                unit="km",
                scoring_type="L",
                level="Location",
                default_weight=0.04,
                reference_value=40.0,
                data_type="float",
                expected_source_type="Maritime Board / State Profile",
                extraction_prompt="Extract distance to nearest seaport or major inland container depot in km.",
                applicable_nic_codes=["*"]
            ))

        # Commercial Airport Proximity (Crucial for Services, Education, IT, Pharma)
        metrics.append(MetricMetadata(
            metric_code="LOG-AIR-001",
            category_code="LOG",
            category_name="Logistics & Connectivity",
            parameter_group="Air Connectivity",
            sub_parameter="Commercial Airport",
            metric_name="Distance to nearest commercial international / domestic airport",
            unit="km",
            scoring_type="L",
            level="Location",
            default_weight=0.04,
            reference_value=30.0,
            data_type="float",
            expected_source_type="AAI Report / State Fact Sheet",
            extraction_prompt="Extract distance to nearest commercial airport in km.",
            applicable_nic_codes=["*"]
        ))

        # 2. UTILITIES INFRASTRUCTURE
        metrics.append(MetricMetadata(
            metric_code="UTL-ELE-001",
            category_code="UTL",
            category_name="Utilities Infrastructure",
            parameter_group="Electricity",
            sub_parameter="Installed Capacity",
            metric_name="Total Installed Power Generation Capacity",
            unit="MW",
            scoring_type="H",
            level="Both",
            default_weight=0.04,
            reference_value=45000.0,
            data_type="float",
            expected_source_type="CEA Report / Energy Outlook",
            extraction_prompt="Extract total installed utility power generation capacity in MW.",
            applicable_nic_codes=["*"]
        ))

        metrics.append(MetricMetadata(
            metric_code="UTL-ELE-002",
            category_code="UTL",
            category_name="Utilities Infrastructure",
            parameter_group="Electricity",
            sub_parameter="Grid Reliability",
            metric_name="Average Aggregate T&D and AT&C Loss",
            unit="%",
            scoring_type="L",
            level="Both",
            default_weight=0.04,
            reference_value=12.0,
            data_type="float",
            expected_source_type="Ministry of Power / ICED NITI",
            extraction_prompt="Extract AT&C / transmission and distribution loss percentage.",
            applicable_nic_codes=["*"]
        ))

        # Include Groundwater for Heavy Manufacturing & Agriculture only
        if sector_type in ["manufacturing", "agriculture", "chemicals"]:
            metrics.append(MetricMetadata(
                metric_code="UTL-WAT-001",
                category_code="UTL",
                category_name="Utilities Infrastructure",
                parameter_group="Water",
                sub_parameter="Groundwater Availability",
                metric_name="Annual Extractable Groundwater Resource",
                unit="Billion Cubic Metres (BCM)",
                scoring_type="H",
                level="Both",
                default_weight=0.03,
                reference_value=25.0,
                data_type="float",
                expected_source_type="CGWB Dynamic Ground Water Report",
                extraction_prompt="Extract annual extractable groundwater resource in BCM.",
                applicable_nic_codes=["*"]
            ))

        # 3. MANPOWER ECOSYSTEM
        metrics.append(MetricMetadata(
            metric_code="MAN-LAB-001",
            category_code="MAN",
            category_name="Manpower Ecosystem",
            parameter_group="Technical Talent",
            sub_parameter="Graduates Pool",
            metric_name="Annual Technical & Higher Education Graduates Pool",
            unit="Graduates per year",
            scoring_type="H",
            level="Both",
            default_weight=0.05,
            reference_value=200000.0,
            data_type="float",
            expected_source_type="AICTE Dashboard / NCVT",
            extraction_prompt="Extract annual technical, diploma, and higher graduates count.",
            applicable_nic_codes=["*"]
        ))

        metrics.append(MetricMetadata(
            metric_code="MAN-WAG-001",
            category_code="MAN",
            category_name="Manpower Ecosystem",
            parameter_group="Labour Cost",
            sub_parameter="Wages",
            metric_name="Average Monthly Skilled Minimum Wage",
            unit="INR / Month",
            scoring_type="L",
            level="Both",
            default_weight=0.04,
            reference_value=12500.0,
            data_type="float",
            expected_source_type="Labour Commissioner Notification",
            extraction_prompt="Extract statutory monthly minimum wage for skilled personnel in INR.",
            applicable_nic_codes=["*"]
        ))

        # 4. REGULATORY & GOVERNMENT STRUCTURE
        metrics.append(MetricMetadata(
            metric_code="REG-EOD-001",
            category_code="REG",
            category_name="Regulatory & Approvals",
            parameter_group="Ease of Doing Business",
            sub_parameter="BRAP Score",
            metric_name="State Business Reform Action Plan (BRAP) Compliance",
            unit="%",
            scoring_type="H",
            level="Both",
            default_weight=0.05,
            reference_value=96.0,
            data_type="float",
            expected_source_type="DPIIT BRAP Assessment",
            extraction_prompt="Extract DPIIT BRAP implementation percentage.",
            applicable_nic_codes=["*"]
        ))

        metrics.append(MetricMetadata(
            metric_code="REG-SWS-001",
            category_code="REG",
            category_name="Regulatory & Approvals",
            parameter_group="Single Window",
            sub_parameter="Clearance Speed",
            metric_name="Single Window Clearance Statutory Approval Turnaround",
            unit="Days",
            scoring_type="L",
            level="Both",
            default_weight=0.05,
            reference_value=22.0,
            data_type="float",
            expected_source_type="State Investor Facilitation Portal",
            extraction_prompt="Extract average single window clearance approval duration in days.",
            applicable_nic_codes=["*"]
        ))

        metrics.append(MetricMetadata(
            metric_code="REG-LAN-001",
            category_code="REG",
            category_name="Regulatory & Approvals",
            parameter_group="Land Allotment",
            sub_parameter="Land Bank Readiness",
            metric_name="Institutional / Industrial Land Bank GIS Readiness Rating",
            unit="Score (0-10)",
            scoring_type="QUAL",
            level="Both",
            default_weight=0.04,
            reference_value=9.0,
            data_type="float",
            expected_source_type="Invest India Industrial Land Bank GIS",
            extraction_prompt="Extract land allotment transparency and GIS mapping readiness score (0-10).",
            applicable_nic_codes=["*"]
        ))

        # 5. INCENTIVE ANALYSIS
        metrics.append(MetricMetadata(
            metric_code="INC-CAP-001",
            category_code="INC",
            category_name="Incentives & Subsidies",
            parameter_group="Capital Subsidies",
            sub_parameter="Fixed Capital Subsidy",
            metric_name="Capital Investment Subsidy / Infrastructure Grants",
            unit="%",
            scoring_type="H",
            level="Both",
            default_weight=0.05,
            reference_value=22.0,
            data_type="float",
            expected_source_type="State Industrial / Sector Policy",
            extraction_prompt="Extract headline capital subsidy percentage under state policy.",
            applicable_nic_codes=["*"]
        ))

        metrics.append(MetricMetadata(
            metric_code="INC-POW-001",
            category_code="INC",
            category_name="Incentives & Subsidies",
            parameter_group="Tariff Concessions",
            sub_parameter="Tariff Rebate",
            metric_name="Industrial / Commercial Power Tariff Subsidy per unit",
            unit="INR / kWh",
            scoring_type="H",
            level="Both",
            default_weight=0.04,
            reference_value=2.20,
            data_type="float",
            expected_source_type="State Policy",
            extraction_prompt="Extract power tariff rebate in INR per kWh.",
            applicable_nic_codes=["*"]
        ))

        return metrics
    '''
    '''
    @classmethod
    def get_sector_specific_metrics(cls, nic_code: str) -> List[MetricMetadata]:
        """Dynamically generate domain-tailored metrics based on selected NIC code."""
        norm_code = nic_code.replace("DIV-", "").replace("SEC-", "").strip()
        metrics = []

        # 1. EDUCATION SECTOR (NIC 85 / Section Q)
        if norm_code.startswith("85") or norm_code == "Q":
            metrics.extend([
                MetricMetadata(
                    metric_code="EDU-INS-001",
                    category_code="MFG",
                    category_name="Sector Ecosystem",
                    parameter_group="Higher Education Institutions",
                    sub_parameter="Universities & Colleges Density",
                    metric_name="College Density per Lakh Eligible Population (18-23 Years)",
                    unit="Colleges / Lakh Population",
                    scoring_type="H",
                    level="Both",
                    geography_level="Both",
                    default_weight=0.06,
                    reference_value=50.0,
                    benchmark_source="All India Survey on Higher Education (AISHE) National Average" or "AICTE",
                    source_agency="Ministry of Education (MoE)",
                    source_url="https://aishe.gov.in" or "https://facilities.aicte-india.org/",
                    canonical_source_url="https://aishe.gov.in" or "https://facilities.aicte-india.org/",
                    extraction_prompt="Extract college density per lakh population from AISHE 2022-23 Table 34.",
                    applicable_nic_codes=["85", "851", "852", "853", "854", "855", "856", "Q"]
                ),
                MetricMetadata(
                    metric_code="EDU-FAC-001",
                    category_code="MFG",
                    category_name="Sector Ecosystem",
                    parameter_group="Academic Faculty",
                    sub_parameter="Doctoral & Faculty Pool",
                    metric_name="Higher Academic Faculty & Researcher Density Rating",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    level="Both",
                    geography_level="Both",
                    default_weight=0.05,
                    reference_value=9.0,
                    benchmark_source="UGC Faculty & Research Assessment Benchmark",
                    source_agency="University Grants Commission (UGC)",
                    source_url="https://ugc.gov.in",
                    canonical_source_url="https://ugc.gov.in",
                    extraction_prompt="Extract faculty availability, PhD talent, and academic research reputation score.",
                    applicable_nic_codes=["85", "854", "Q"]
                ),
                MetricMetadata(
                    metric_code="EDU-DIG-001",
                    category_code="MFG",
                    category_name="Sector Ecosystem",
                    parameter_group="Digital Infrastructure",
                    sub_parameter="Optical Fiber Grid",
                    metric_name="Institutional High-Speed Gigabit Fiber & EdTech Connectivity Rating",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    level="Both",
                    geography_level="Both",
                    default_weight=0.05,
                    reference_value=9.5,
                    benchmark_source="TRAI Broadband Readiness Index Benchmark",
                    source_agency="Telecom Regulatory Authority of India (TRAI)",
                    source_url="https://trai.gov.in",
                    canonical_source_url="https://trai.gov.in",
                    extraction_prompt="Extract digital broadband fiber penetration and smart campus infrastructure rating.",
                    applicable_nic_codes=["85", "Q"]
                ),
                MetricMetadata(
                    metric_code="INC-EDU-001",
                    category_code="INC",
                    category_name="Incentives & Subsidies",
                    parameter_group="Skill Development Grants",
                    sub_parameter="Vocational Subsidies",
                    metric_name="State Skill Development & Educational Infrastructure Subsidy",
                    unit="%",
                    scoring_type="H",
                    level="Both",
                    geography_level="Both",
                    default_weight=0.05,
                    reference_value=25.0,
                    benchmark_source="Ministry of Skill Development & Entrepreneurship Policy Guidelines",
                    source_agency="Ministry of Skill Development & Entrepreneurship (MSDE)",
                    source_url="https://msde.gov.in",
                    canonical_source_url="https://msde.gov.in",
                    extraction_prompt="Extract state grants and financial support percentage for new educational institutions.",
                    applicable_nic_codes=["85", "Q"]
                )
            ])

        # 2. IT & TELECOM (NIC 61, 62, 63 / Section K, J)
        elif norm_code.startswith("61") or norm_code.startswith("62") or norm_code.startswith("63") or norm_code in ["J", "K"]:
            metrics.extend([
                MetricMetadata(
                    metric_code="IT-OFF-001",
                    category_code="MFG",
                    category_name="Sector Ecosystem",
                    parameter_group="IT Parks",
                    sub_parameter="Grade-A Office Stock",
                    metric_name="Operational Grade-A Commercial IT Parks Floor Space",
                    unit="Million sq ft",
                    scoring_type="H",
                    level="Both",
                    geography_level="Both",
                    default_weight=0.06,
                    reference_value=50.0,
                    benchmark_source="MeitY IT Parks and SEZ Directory Benchmark",
                    source_agency="Ministry of Electronics and Information Technology (MeitY)",
                    source_url="https://meity.gov.in",
                    canonical_source_url="https://meity.gov.in",
                    extraction_prompt="Extract total Grade-A commercial IT office stock in million sq ft.",
                    applicable_nic_codes=["62", "621", "622", "63", "K"]
                ),
                MetricMetadata(
                    metric_code="IT-FIB-001",
                    category_code="MFG",
                    category_name="Sector Ecosystem",
                    parameter_group="Digital Infrastructure",
                    sub_parameter="Tier-IV Data Centers",
                    metric_name="Tier-IV Hyperscale Data Center & Fiber Network Rating",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    level="Both",
                    geography_level="Both",
                    default_weight=0.06,
                    reference_value=9.5,
                    benchmark_source="National Broadband Mission Data Center Readiness Index",
                    source_agency="Department of Telecommunications (DoT)",
                    source_url="https://dot.gov.in",
                    canonical_source_url="https://dot.gov.in",
                    extraction_prompt="Extract enterprise data center availability and submarine cable landing score.",
                    applicable_nic_codes=["62", "63", "K"]
                )
            ])

        # 3. CHEMICALS & PETROCHEMICALS (NIC 20 / Section C)
        elif norm_code.startswith("20") or norm_code.startswith("19"):
            metrics.extend([
                MetricMetadata(
                    metric_code="MFG-CHM-001",
                    category_code="MFG",
                    category_name="Sector Ecosystem",
                    parameter_group="Chemical Clusters",
                    sub_parameter="Feedstock & PCPIR",
                    metric_name="Petrochemical Investment Region & Chemical Feedstock Proximity",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    level="Both",
                    geography_level="Both",
                    default_weight=0.05,
                    reference_value=9.0,
                    benchmark_source="Department of Chemicals and Petrochemicals PCPIR Guidelines",
                    source_agency="Department of Chemicals and Petrochemicals (DCPC)",
                    source_url="https://chemicals.gov.in",
                    canonical_source_url="https://chemicals.gov.in",
                    extraction_prompt="Extract chemical cluster maturity, pipeline network, and feedstock access score.",
                    applicable_nic_codes=["20", "201", "2011", "2012"]
                ),
                MetricMetadata(
                    metric_code="MFG-CHM-002",
                    category_code="MFG",
                    category_name="Sector Ecosystem",
                    parameter_group="Environmental Compliance",
                    sub_parameter="Effluent Treatment (CETP)",
                    metric_name="Common Effluent Treatment Plant (CETP) Marine Discharge Capacity",
                    unit="MLD",
                    scoring_type="H",
                    level="Both",
                    geography_level="Both",
                    default_weight=0.05,
                    reference_value=100.0,
                    benchmark_source="CPCB Comprehensive Environmental Pollution Index (CEPI) Standard",
                    source_agency="Central Pollution Control Board (CPCB)",
                    source_url="https://cpcb.nic.in",
                    canonical_source_url="https://cpcb.nic.in",
                    extraction_prompt="Extract operational CETP treated industrial effluent discharge capacity in MLD.",
                    applicable_nic_codes=["20", "201", "2011"]
                )
            ])

        # 4. GLASS & NON-METALLIC MINERALS (NIC 23 / Section C)
        elif norm_code.startswith("23"):
            metrics.extend([
                MetricMetadata(
                    metric_code="MFG-GLS-001",
                    category_code="MFG",
                    category_name="Sector Ecosystem",
                    parameter_group="Raw Materials",
                    sub_parameter="Silica & Minerals",
                    metric_name="Proximity and Availability of Raw Materials (Silica Sand / Soda Ash)",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    level="Both",
                    geography_level="Both",
                    default_weight=0.05,
                    reference_value=9.0,
                    benchmark_source="Indian Bureau of Mines Minerals Yearbook Non-Metallic Minerals",
                    source_agency="Indian Bureau of Mines (IBM)",
                    source_url="https://ibm.gov.in",
                    canonical_source_url="https://ibm.gov.in",
                    extraction_prompt="Extract raw material availability score for glass sand and soda ash.",
                    applicable_nic_codes=["23", "231", "2310"]
                ),
                MetricMetadata(
                    metric_code="MFG-GLS-002",
                    category_code="MFG",
                    category_name="Sector Ecosystem",
                    parameter_group="Thermal Energy",
                    sub_parameter="Natural Gas Grid",
                    metric_name="Industrial Natural Gas Pipeline Grid Connectivity Rating",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    level="Both",
                    geography_level="Both",
                    default_weight=0.05,
                    reference_value=9.0,
                    benchmark_source="PNGRB National Gas Grid Authorization Status",
                    source_agency="Petroleum and Natural Gas Regulatory Board (PNGRB)",
                    source_url="https://pngrb.gov.in",
                    canonical_source_url="https://pngrb.gov.in",
                    extraction_prompt="Extract natural gas pipeline grid accessibility and supply reliability score.",
                    applicable_nic_codes=["23", "231", "2310"]
                )
            ])

        # 5. AUTOMOTIVE & TRANSPORT (NIC 29, 30 / Section C)
        elif norm_code.startswith("29") or norm_code.startswith("30"):
            metrics.extend([
                MetricMetadata(
                    metric_code="MFG-AUT-001",
                    category_code="MFG",
                    category_name="Sector Ecosystem",
                    parameter_group="Auto Ancillaries",
                    sub_parameter="Tier-1/2 Suppliers",
                    metric_name="Automotive Component Vendor Ecosystem Maturity Rating",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    level="Both",
                    geography_level="Both",
                    default_weight=0.05,
                    reference_value=9.5,
                    benchmark_source="Automotive Mission Plan Tier-1/2 Cluster Benchmark",
                    source_agency="Ministry of Heavy Industries",
                    source_url="https://heavyindustries.gov.in",
                    canonical_source_url="https://heavyindustries.gov.in",
                    extraction_prompt="Extract auto-component manufacturing base and precision engineering maturity score.",
                    applicable_nic_codes=["29", "291", "2910", "30"]
                )
            ])

        # 6. HEALTHCARE (NIC 86 / Section R)
        elif norm_code.startswith("86") or norm_code == "R":
            metrics.extend([
                MetricMetadata(
                    metric_code="HLT-MED-001",
                    category_code="MFG",
                    category_name="Sector Ecosystem",
                    parameter_group="Healthcare Infrastructure",
                    sub_parameter="Tertiary Hospitals",
                    metric_name="Tertiary Care Hospitals & Super-Specialty Medical Beds",
                    unit="Count",
                    scoring_type="H",
                    level="Both",
                    geography_level="Both",
                    default_weight=0.06,
                    reference_value=45000.0,
                    benchmark_source="National Health Profile (NHP) Tertiary Bed Capacity",
                    source_agency="Ministry of Health and Family Welfare (MoHFW)",
                    source_url="https://mohfw.gov.in",
                    canonical_source_url="https://mohfw.gov.in",
                    extraction_prompt="Extract tertiary care hospital beds and medical college density.",
                    applicable_nic_codes=["86", "861", "R"]
                )
            ])

        # 7. LOGISTICS & TRANSPORT (NIC 49-53 / Section H)
        elif norm_code.startswith("49") or norm_code.startswith("52") or norm_code == "H":
            metrics.extend([
                MetricMetadata(
                    metric_code="LOG-WAR-001",
                    category_code="LOG",
                    category_name="Logistics & Connectivity",
                    parameter_group="Warehousing",
                    sub_parameter="Grade-A Supply",
                    metric_name="Grade-A Warehousing & Logistics Parks Stock Availability",
                    unit="Million sq ft",
                    scoring_type="H",
                    level="Both",
                    geography_level="Both",
                    default_weight=0.06,
                    reference_value=25.0,
                    benchmark_source="Logistics Ease Across Different States (LEADS) Report Benchmark",
                    source_agency="Department for Promotion of Industry and Internal Trade (DPIIT)",
                    source_url="https://dpiit.gov.in",
                    canonical_source_url="https://dpiit.gov.in",
                    data_type="float",
                    expected_source_type="Logistics Report",
                    extraction_prompt="Extract total Grade-A warehousing stock in million sq ft.",
                    applicable_nic_codes=["52", "H"]
                )
            ])

        # 8. GENERAL INDUSTRIAL FALLBACK
        else:
            metrics.extend([
                MetricMetadata(
                    metric_code="MFG-CLU-001",
                    category_code="MFG",
                    category_name="Sector Ecosystem",
                    parameter_group="Industrial Clusters",
                    sub_parameter="Supply Chain",
                    metric_name="Operational Industrial Parks, SEZs and Cluster Base",
                    unit="Count",
                    scoring_type="H",
                    level="Both",
                    geography_level="Both",
                    default_weight=0.05,
                    reference_value=120.0,
                    benchmark_source="DPIIT Industrial Park Rating System (IPRS) 2.0 Benchmark",
                    source_agency="Department for Promotion of Industry and Internal Trade (DPIIT)",
                    source_url="https://dpiit.gov.in",
                    canonical_source_url="https://dpiit.gov.in",
                    extraction_prompt="Extract number of operational industrial clusters, SEZs, or GIDC/MIDC parks.",
                    applicable_nic_codes=["*"]
                )
            ])

        return metrics
    '''
    '''
    @classmethod
    def get_asi_statistical_metrics(cls, nic_code: str, sector_type: str = "manufacturing") -> List[MetricMetadata]:
        """Dynamically generate ASI census metrics for manufacturing/industrial divisions."""
        if sector_type not in ["manufacturing", "mining", "chemicals", "automotive"]:
            return []

        norm_code = nic_code.replace("DIV-", "").replace("SEC-", "").strip()
        ref_fac = 1500.0 if not norm_code.startswith("20") else 4500.0
        ref_cap = 45000.0 if not norm_code.startswith("20") else 180000.0
        ref_out = 65000.0 if not norm_code.startswith("20") else 300000.0

        return [
            MetricMetadata(
                metric_code="ASI-FAC-001",
                category_code="MFG",
                category_name="Sector Ecosystem",
                parameter_group="ASI Factory Base",
                sub_parameter="Operating Capacity",
                metric_name=f"ASI Operating Factories Census Base (NIC {norm_code})",
                unit="Count",
                scoring_type="H",
                level="Both",
                geography_level="Both",
                default_weight=0.04,
                reference_value=ref_fac,
                benchmark_source="Annual Survey of Industries (ASI) Vol I 2023-24 Summary Results Table 1",
                source_agency="Ministry of Statistics and Programme Implementation (MoSPI)",
                source_url="https://mospi.gov.in",
                canonical_source_url="https://mospi.gov.in",
                data_type="float",
                expected_source_type="ASI Vol I 2023-24 (MoSPI)",
                extraction_prompt=f"Extract total count of operating registered factories from ASI Vol I for NIC {norm_code}.",
                applicable_nic_codes=[nic_code, norm_code]
            ),
            MetricMetadata(
                metric_code="ASI-CAP-001",
                category_code="MFG",
                category_name="Sector Ecosystem",
                parameter_group="ASI Capital Stock",
                sub_parameter="Invested Capital",
                metric_name=f"ASI Invested Fixed Capital in Plant & Machinery (NIC {norm_code})",
                unit="Crore INR",
                scoring_type="H",
                level="Both",
                geography_level="Both",
                default_weight=0.04,
                reference_value=ref_cap,
                benchmark_source="Annual Survey of Industries (ASI) Vol I 2023-24 Summary Results Table 1",
                source_agency="Ministry of Statistics and Programme Implementation (MoSPI)",
                source_url="https://mospi.gov.in",
                canonical_source_url="https://mospi.gov.in",
                data_type="float",
                expected_source_type="ASI Vol I 2023-24 (MoSPI)",
                extraction_prompt=f"Extract invested capital in plant & machinery in Crore INR from ASI Vol I for NIC {norm_code}.",
                applicable_nic_codes=[nic_code, norm_code]
            ),
            MetricMetadata(
                metric_code="ASI-OUT-001",
                category_code="MFG",
                category_name="Sector Ecosystem",
                parameter_group="ASI Industrial Output",
                sub_parameter="Gross Output",
                metric_name=f"ASI Gross Industrial Output Value (NIC {norm_code})",
                unit="Crore INR",
                scoring_type="H",
                level="Both",
                geography_level="Both",
                default_weight=0.04,
                reference_value=ref_out,
                benchmark_source="Annual Survey of Industries (ASI) Vol I 2023-24 Summary Results Table 2",
                source_agency="Ministry of Statistics and Programme Implementation (MoSPI)",
                source_url="https://mospi.gov.in",
                canonical_source_url="https://mospi.gov.in",
                data_type="float",
                expected_source_type="ASI Vol I 2023-24 (MoSPI)",
                extraction_prompt=f"Extract gross output value in Crore INR from ASI Vol I 2023-24 for NIC {norm_code}.",
                applicable_nic_codes=[nic_code, norm_code]
            )
        ]
    '''

    @classmethod
    def _detect_sector_type(cls, nic_code: str) -> str:
        """Helper to classify NIC code into broad sector category using global_nic_parser."""
        from src.ingestion.nic_parser import global_nic_parser
        return global_nic_parser.detect_sector_family(nic_code)

    @classmethod
    def add_custom_metric(cls, metric: MetricMetadata):
        """Allow user to dynamically add a custom evaluation factor."""
        cls._custom_metrics.append(metric)

    @classmethod
    def _normalize_nic_code(cls, nic_code: str) -> str:
        """Normalize UI NIC labels to section/division/group/class code text."""
        return str(nic_code or "").replace("DIV-", "").replace("SEC-", "").replace("GRP-", "").replace("CLS-", "").strip()

    @classmethod
    def _applicability_matches(cls, nic_code: str, applicable_codes: Any, sector_type: str) -> bool:
        """Check YAML applicability without substituting unrelated defaults."""
        norm = cls._normalize_nic_code(nic_code)
        if not applicable_codes:
            return False
        if not isinstance(applicable_codes, list):
            applicable_codes = [applicable_codes]

        section_aliases = {
            "manufacturing": "C",
            "chemicals": "C",
            "automotive": "C",
            "agriculture": "A",
            "mining": "B",
            "logistics": "H",
            "it": "J",
            "it_telecom": "J",
            "education": "Q",
            "healthcare": "R",
        }
        selected_section = norm.upper() if len(norm) == 1 and norm.isalpha() else section_aliases.get(sector_type, "")
        digit_match = re.match(r"^(\d+)", norm)
        selected_div = None
        if digit_match:
            digits = digit_match.group(1)
            selected_div = int(digits[:2]) if len(digits) >= 2 else int(digits)

        for raw in applicable_codes:
            code = str(raw).strip()
            if not code:
                continue
            code_upper = code.upper()
            if code == "*" or code_upper == "ALL":
                return True
            if selected_section and code_upper == selected_section:
                return True
            if norm and code_upper == norm.upper():
                return True
            if selected_div is not None:
                range_match = re.match(r"^(\d{1,2})\s*-\s*(\d{1,2})$", code)
                if range_match and int(range_match.group(1)) <= selected_div <= int(range_match.group(2)):
                    return True
                if code.isdigit() and norm.startswith(code):
                    return True
        return False

    @classmethod
    def _parse_float(cls, value: Any, default: float = 0.0) -> float:
        if value is None or value == "":
            return default
        try:
            return float(str(value).replace(",", "").replace("%", "").strip())
        except (TypeError, ValueError):
            return default

    @classmethod
    def _metric_from_yaml(cls, p: Dict[str, Any], cat: Dict[str, Any], nic_code: str) -> MetricMetadata:
        """Map a YAML leaf/identity parameter to the runtime metadata model."""
        cat_name = cat.get("name", "Sector Ecosystem")
        raw_stype = p.get("scoring_type", "H")
        stype = "NA" if isinstance(raw_stype, str) and raw_stype.strip().lower() in ("not applicable", "n/a") else raw_stype
        metric_code = p.get("metric_code", "GEN-001")
        source_url = p.get("source_url") or ""
        extraction_method = p.get("extraction_method") or ""
        source_configured = bool(source_url or str(extraction_method).strip().lower() == "gis")
        is_grouping = str(stype).upper() == "NA"

        score_type = p.get("score_type") or stype
        return MetricMetadata(
            metric_code=metric_code,
            category_code=cat.get("code", "ECO"),
            category_name=cat_name,
            parameter_group=p.get("parameter_group", cat_name),
            sub_parameter=p.get("sub_parameter") or p.get("name") or "Metric",
            metric_name=p.get("name", "Metric"),
            definition=p.get("definition", "") or "",
            unit=p.get("unit", "Score (0-10)") or "",
            scoring_type=stype,
            score_type=score_type,
            level=p.get("geography_level", "State"),
            geography_level=p.get("geography_level", "State"),
            default_weight=cls._parse_float(p.get("default_weight"), 0.0) if not is_grouping else 0.0,
            current_weight=cls._parse_float(p.get("current_weight"), 0.0) if not is_grouping else 0.0,
            reference_value=cls._parse_float(p.get("reference_value"), 0.0),
            benchmark_source=p.get("benchmark_source", "") or "",
            source_agency=p.get("source_agency") or "",
            source_name=p.get("source_name") or p.get("source_hint") or "",
            source_url=source_url,
            canonical_source_url=p.get("canonical_score_url") or p.get("canonical_source_url") or source_url,
            proximity_matrix_source=p.get("proximity_matrix_source") or "",
            source_type=p.get("source_type") or "",
            expected_document=p.get("expected_document") or "",
            expected_table=p.get("expected_table") or "",
            extraction_method=extraction_method,
            data_year=p.get("data_year"),
            source_status=p.get("source_status") or p.get("sourcee_status") or ("configured" if source_configured else "source_not_configured"),
            reason_for_inclusion=p.get("reason_for_inclusion", p.get("reson_for_inclusion", "")) or "",
            extraction_guideline=p.get("extraction_guideline", "") or "",
            expected_source_type=p.get("source_type") or "",
            extraction_prompt=f"Extract {p.get('name', metric_code)} for NIC {cls._normalize_nic_code(nic_code)}",
            applicable_nic_codes=[str(x) for x in p.get("applicable_nic_codes", [])],
            hierarchy_path=[
                cat_name,
                p.get("parameter_group") or cat_name,
                p.get("sub_parameter") or p.get("name") or "Metric",
                p.get("name") or p.get("metric_code") or "Metric",
            ],
            is_grouping_metric=is_grouping,
            is_extractable=not is_grouping,
            source_configured=source_configured,
        )

    @classmethod
    def discover_parameters_for_nic(cls, nic_code: str, geography_level: Optional[str] = None) -> List[MetricMetadata]:
        """Full dynamic discovery: loads directly from YAML configuration files, then overlays custom metrics with normalized weights."""
        if not nic_code or not str(nic_code).strip() or str(nic_code).strip() in ("Pending Classification", "NULL"):
            raise ValueError(f"Valid NIC code is required for parameter discovery, got '{nic_code}'")

        sector_type = cls._detect_sector_type(nic_code)
        norm_code = cls._normalize_nic_code(nic_code)
        all_metrics: List[MetricMetadata] = []

        # Load from cached YAML families
        families = cls._get_yaml_families()
        loaded_from_yaml = False

        if families:
            fam_data = families.get(sector_type)
            if not fam_data and sector_type in ["chemicals", "automotive"]:
                fam_data = families.get("manufacturing")
            if not fam_data and sector_type == "it_telecom":
                fam_data = families.get("it")

            # Every non-Manufacturing family explicitly inherits the unchanged
            # Manufacturing baseline declared in parameter_registry.yaml.  The
            # local family then contributes only its sector-specific leaves.
            # Inherited metrics intentionally bypass their original NIC-C
            # applicability filter; otherwise deleting duplicated sector copies
            # would make the shared metrics disappear outside Manufacturing.
            inherited_metric_codes = set()
            inherited_family = fam_data.get("inherits") if fam_data else None
            if inherited_family:
                inherited_data = families.get(str(inherited_family), {})
                inherited_categories = list(inherited_data.get("categories", []))
                local_categories = list(fam_data.get("categories", []))
                inherited_metric_codes = {
                    str(parameter.get("metric_code", ""))
                    for category in inherited_categories
                    for parameter in category.get("parameters", [])
                    if parameter.get("metric_code")
                }
                fam_data = {
                    **fam_data,
                    "categories": inherited_categories + local_categories,
                }

            if fam_data and "categories" in fam_data:
                for cat in fam_data["categories"]:
                    cat_name = cat.get("name", "Sector Ecosystem")
                    cat_code = cat.get("code", "ECO")
                    for p in cat.get("parameters", []):
                        applicable = p.get("applicable_nic_codes", [])
                        is_inherited = str(p.get("metric_code", "")) in inherited_metric_codes
                        if not is_inherited and not cls._applicability_matches(nic_code, applicable, sector_type):
                            continue
                        # Map YAML 'Not applicable' to 'NA' for identification-only parameters
                        raw_stype = p.get("scoring_type", "H")
                        if isinstance(raw_stype, str) and raw_stype.strip().lower() in ("not applicable", "n/a"):
                            stype_val = "NA"
                        else:
                            stype_val = raw_stype

                        # Parse Indian-format reference values (e.g. "4,08,558" → 408558.0)
                        raw_ref = p.get("reference_value", 0.0)
                        try:
                            ref_val = float(str(raw_ref).replace(",", "")) if raw_ref not in (None, "") else 0.0
                        except (ValueError, TypeError):
                            ref_val = 0.0

                        # Read weights from YAML; null → 0.0.
                        # Identification-only params have null weights in YAML, which is correct (no scoring).
                        raw_dw = p.get("default_weight")
                        raw_cw = p.get("current_weight")
                        yaml_default_weight = float(raw_dw) if raw_dw is not None else 0.0
                        yaml_current_weight = float(raw_cw) if raw_cw is not None else 0.0

                        all_metrics.append(MetricMetadata(
                                    metric_code=p.get("metric_code", "GEN-001"),
                                    category_code=cat_code,
                                    category_name=cat_name,
                                    parameter_group=p.get("parameter_group", cat_name),
                                    sub_parameter=p.get("sub_parameter") or p.get("name") or "Metric",
                                    metric_name=p.get("name", "Metric"),
                                    definition=p.get("definition", ""),
                                    unit=p.get("unit", "Score (0-10)"),
                                    scoring_type=stype_val,
                                    level=p.get("geography_level", "State"),
                                    geography_level=p.get("geography_level", "State"),
                                    default_weight=yaml_default_weight,
                                    current_weight=yaml_current_weight,
                                    reference_value=ref_val,
                                    benchmark_source=p.get("benchmark_source") or "",
                                    source_agency=p.get("source_agency") or "",
                                    source_name=p.get("source_name") or p.get("source_hint", ""),
                                    source_url=p.get("source_url") or "",
                                    canonical_source_url=p.get("canonical_score_url") or p.get("canonical_source_url") or p.get("source_url") or "",
                                    proximity_matrix_source=p.get("proximity_matrix_source") or "",
                                    source_type=p.get("source_type", "Govt Report / Policy"),
                                    expected_document=p.get("expected_document") or "",
                                    expected_table=p.get("expected_table") or "",
                                    extraction_method=p.get("extraction_method") or "",
                                    data_year=p.get("data_year"),
                                    source_status=p.get("source_status") or p.get("sourcee_status") or ("configured" if (p.get("source_url") or p.get("extraction_method") == "gis") else "source_not_configured"),
                                    reason_for_inclusion=p.get("reason_for_inclusion") or p.get("reson_for_inclusion") or "",
                                    extraction_guideline=p.get("extraction_guideline") or "",
                                    expected_source_type=p.get("source_type", "Govt Report / Policy"),
                                    extraction_prompt=f"Extract {p.get('name')} for NIC {norm_code}",
                                    applicable_nic_codes=[str(x) for x in p.get("applicable_nic_codes", [])],
                                    hierarchy_path=[
                                        cat_name,
                                        p.get("parameter_group") or cat_name,
                                        p.get("sub_parameter") or p.get("name") or "Metric",
                                        p.get("name") or p.get("metric_code") or "Metric",
                                    ],
                                    #hierarchy_path=[cat_name, p.get("parameter_group", cat_name), p.get("sub_parameter", p.get("name", "Metric")), p.get("name", "Metric")],
                                    is_grouping_metric=(str(stype_val).upper() == "NA"),
                                    is_extractable=(str(stype_val).upper() != "NA"),
                                    source_configured=bool(p.get("source_url") or p.get("extraction_method") == "gis")
                                ))
                loaded_from_yaml = len(all_metrics) > 0


        # Fallback to programmatic registry if YAML wasn't loaded
        # if not loaded_from_yaml:
        #     all_metrics.extend(cls.get_universal_base_metrics(sector_type))

        # Always ensure sector-specific and ASI statistical metrics are merged
        existing_codes = {m.metric_code for m in all_metrics}
        '''
        for sm in cls.get_sector_specific_metrics(nic_code):
            if sm.metric_code not in existing_codes:
                all_metrics.append(sm)
                existing_codes.add(sm.metric_code)
        for am in cls.get_asi_statistical_metrics(nic_code, sector_type):
            if am.metric_code not in existing_codes:
                all_metrics.append(am)
                existing_codes.add(am.metric_code) '''

        # Append User-added custom metrics
        for cm in cls._custom_metrics:
            if "*" in cm.applicable_nic_codes or nic_code in cm.applicable_nic_codes:
                all_metrics.append(cm)

        # Filter by geography level if specified (strict State vs District isolation)
        if geography_level:
            geo_req = str(geography_level).strip().lower()
            filtered = []
            for m in all_metrics:
                m_geo = str(m.geography_level or m.level or "State").strip().lower()
                if geo_req == "state":
                    if m_geo in ["state", "both"]:
                        filtered.append(m)
                elif geo_req == "district":
                    if m_geo in ["district", "both", "location"]:
                        filtered.append(m)
                elif geo_req in ["both", "state_district", "all", "state vs state & district vs district", "hierarchical"]:
                    filtered.append(m)
                else:
                    filtered.append(m)
            all_metrics = filtered

        # Strict deduplication: ensure no duplicate metric codes can ever exist across any Division or Group
        seen_codes = set()
        deduped_metrics = []
        for m in all_metrics:
            if m.metric_code not in seen_codes:
                seen_codes.add(m.metric_code)
                deduped_metrics.append(m)

        return deduped_metrics

    @classmethod
    def discover_parameters(cls, nic_code: str, geography_level: Optional[str] = None) -> List[MetricMetadata]:
        """Convenience alias for discover_parameters_for_nic."""
        return cls.discover_parameters_for_nic(nic_code=nic_code, geography_level=geography_level)

    @classmethod
    def get_metric(cls, metric_code: str, nic_code: str) -> Optional[MetricMetadata]:
        """Fetch a specific metric definition by code."""
        metrics = cls.discover_parameters_for_nic(nic_code)
        for m in metrics:
            if m.metric_code == metric_code:
                return m
        return None

    @classmethod
    def discover_parameters_df(cls, nic_code: str, geography_level: Optional[str] = None) -> pd.DataFrame:
        """Return discovered parameters as a standardized DataFrame."""
        metrics = cls.discover_parameters_for_nic(nic_code, geography_level=geography_level)
        rows = [m.model_dump() for m in metrics]
        return pd.DataFrame(rows)


# Singleton instance
global_parameter_registry = ParameterRegistry()

