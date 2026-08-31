"""Dynamic Parameter Registry and Full Categorical Discovery Engine.

Dynamically discovers and registers the applicable Category -> Parameter Group -> Sub-Parameter -> Metric
hierarchy for any selected National Industrial Classification (NIC) division or class.
"""

from typing import List, Dict, Any, Optional
import pandas as pd
from src.models import MetricMetadata, NICNode
from src.ingestion.nic_parser import global_nic_parser


class ParameterRegistry:
    """Dynamic parameter registry resolving full cross-category evaluation criteria for any NIC code."""

    @classmethod
    def get_universal_base_metrics(cls) -> List[MetricMetadata]:
        """Return standardized infrastructure, manpower, regulatory, and incentive metrics."""
        return [
            # 1. LOGISTICS INFRASTRUCTURE (Road, Rail, Port, Airport, Warehousing)
            MetricMetadata(
                metric_code="LOG-ROA-001",
                category_code="LOG",
                category_name="Logistics Infrastructure",
                parameter_group="Road Connectivity",
                sub_parameter="Expressways & Highways",
                metric_name="National and State Highway Density",
                unit="km per 1000 sq km",
                scoring_type="H",
                level="State",
                default_weight=0.04,
                reference_value=160.0,
                data_type="float",
                expected_source_type="MoRTH Annual Report / Web Portal",
                extraction_prompt="Extract road and highway density in km per 1000 sq km for the state.",
                applicable_nic_codes=["*"]
            ),
            MetricMetadata(
                metric_code="LOG-RAI-001",
                category_code="LOG",
                category_name="Logistics Infrastructure",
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
            ),
            MetricMetadata(
                metric_code="LOG-POR-001",
                category_code="LOG",
                category_name="Logistics Infrastructure",
                parameter_group="Port Access",
                sub_parameter="Deepwater Ports",
                metric_name="Distance to nearest multi-cargo deepwater port",
                unit="km",
                scoring_type="L",
                level="Location",
                default_weight=0.04,
                reference_value=40.0,
                data_type="float",
                expected_source_type="Maritime Board / State Profile",
                extraction_prompt="Extract distance from industrial zone to nearest multi-cargo seaport or major inland container depot in km.",
                applicable_nic_codes=["*"]
            ),
            MetricMetadata(
                metric_code="LOG-AIR-001",
                category_code="LOG",
                category_name="Logistics Infrastructure",
                parameter_group="Air Connectivity",
                sub_parameter="Air Cargo Airport",
                metric_name="Distance to nearest commercial airport with air cargo facility",
                unit="km",
                scoring_type="L",
                level="Location",
                default_weight=0.03,
                reference_value=30.0,
                data_type="float",
                expected_source_type="AAI Report / State Fact Sheet",
                extraction_prompt="Extract distance to nearest international/domestic airport with cargo capability in km.",
                applicable_nic_codes=["*"]
            ),
            MetricMetadata(
                metric_code="LOG-WAR-001",
                category_code="LOG",
                category_name="Logistics Infrastructure",
                parameter_group="Warehousing",
                sub_parameter="Grade-A Supply",
                metric_name="Grade-A Warehousing Supply Availability",
                unit="Million sq ft",
                scoring_type="H",
                level="State",
                default_weight=0.03,
                reference_value=25.0,
                data_type="float",
                expected_source_type="Knight Frank / Logistics Report",
                extraction_prompt="Extract total Grade-A warehousing stock or available supply in million sq ft.",
                applicable_nic_codes=["*"]
            ),

            # 2. UTILITIES INFRASTRUCTURE (Electricity, Water, Captive, Renewable)
            MetricMetadata(
                metric_code="UTL-ELE-001",
                category_code="UTL",
                category_name="Utilities Infrastructure",
                parameter_group="Electricity",
                sub_parameter="Installed Capacity",
                metric_name="Total Installed Power Generation Capacity",
                unit="MW",
                scoring_type="H",
                level="State",
                default_weight=0.04,
                reference_value=45000.0,
                data_type="float",
                expected_source_type="CEA Report / Energy Outlook",
                extraction_prompt="Extract total installed utility power generation capacity in MW.",
                applicable_nic_codes=["*"]
            ),
            MetricMetadata(
                metric_code="UTL-ELE-002",
                category_code="UTL",
                category_name="Utilities Infrastructure",
                parameter_group="Electricity",
                sub_parameter="Grid Reliability",
                metric_name="Average Aggregate T&D and AT&C Loss",
                unit="%",
                scoring_type="L",
                level="State",
                default_weight=0.04,
                reference_value=12.0,
                data_type="float",
                expected_source_type="Ministry of Power / ICED NITI",
                extraction_prompt="Extract AT&C / transmission and distribution loss percentage.",
                applicable_nic_codes=["*"]
            ),
            MetricMetadata(
                metric_code="UTL-ELE-003",
                category_code="UTL",
                category_name="Utilities Infrastructure",
                parameter_group="Electricity",
                sub_parameter="Green Energy",
                metric_name="Renewable Power Share in Total Grid Capacity",
                unit="%",
                scoring_type="H",
                level="State",
                default_weight=0.03,
                reference_value=45.0,
                data_type="float",
                expected_source_type="MNRE / ICED NITI Aayog",
                extraction_prompt="Extract percentage share of renewable energy (solar, wind, hydro) in total installed grid capacity.",
                applicable_nic_codes=["*"]
            ),
            MetricMetadata(
                metric_code="UTL-ELE-004",
                category_code="UTL",
                category_name="Utilities Infrastructure",
                parameter_group="Electricity",
                sub_parameter="Captive Power",
                metric_name="Statewise Industrial Captive Power Capacity",
                unit="MW",
                scoring_type="H",
                level="State",
                default_weight=0.03,
                reference_value=7500.0,
                data_type="float",
                expected_source_type="State Energy Department",
                extraction_prompt="Extract industrial captive power generation capacity installed across manufacturing units in MW.",
                applicable_nic_codes=["*"]
            ),
            MetricMetadata(
                metric_code="UTL-WAT-001",
                category_code="UTL",
                category_name="Utilities Infrastructure",
                parameter_group="Water",
                sub_parameter="Groundwater Availability",
                metric_name="Annual Extractable Groundwater Resource",
                unit="Billion Cubic Metres (BCM)",
                scoring_type="H",
                level="State",
                default_weight=0.03,
                reference_value=25.0,
                data_type="float",
                expected_source_type="CGWB Dynamic Ground Water Report",
                extraction_prompt="Extract annual extractable groundwater resource in BCM.",
                applicable_nic_codes=["*"]
            ),
            MetricMetadata(
                metric_code="UTL-WAT-002",
                category_code="UTL",
                category_name="Utilities Infrastructure",
                parameter_group="Water",
                sub_parameter="Water Sustainability",
                metric_name="Stage of Groundwater Extraction",
                unit="%",
                scoring_type="L",
                level="State",
                default_weight=0.03,
                reference_value=55.0,
                data_type="float",
                expected_source_type="CGWB Assessment Report",
                extraction_prompt="Extract stage of groundwater extraction/development percentage.",
                applicable_nic_codes=["*"]
            ),

            # 3. MANPOWER ECOSYSTEM (Graduates, Wages, Industrial Peace)
            MetricMetadata(
                metric_code="MAN-LAB-001",
                category_code="MAN",
                category_name="Manpower Ecosystem",
                parameter_group="Technical Talent",
                sub_parameter="Graduates Pool",
                metric_name="Annual Engineering and ITI Diploma Graduates",
                unit="Graduates per year",
                scoring_type="H",
                level="State",
                default_weight=0.05,
                reference_value=200000.0,
                data_type="float",
                expected_source_type="AICTE Dashboard / NCVT",
                extraction_prompt="Extract annual technical, diploma, and engineering graduates count.",
                applicable_nic_codes=["*"]
            ),
            MetricMetadata(
                metric_code="MAN-WAG-001",
                category_code="MAN",
                category_name="Manpower Ecosystem",
                parameter_group="Labour Cost",
                sub_parameter="Industrial Wages",
                metric_name="Average Monthly Skilled Industrial Minimum Wage",
                unit="INR / Month",
                scoring_type="L",
                level="State",
                default_weight=0.04,
                reference_value=12500.0,
                data_type="float",
                expected_source_type="Labour Commissioner Notification",
                extraction_prompt="Extract statutory monthly minimum wage for skilled factory personnel in INR.",
                applicable_nic_codes=["*"]
            ),
            MetricMetadata(
                metric_code="MAN-REL-001",
                category_code="MAN",
                category_name="Manpower Ecosystem",
                parameter_group="Labour Relations",
                sub_parameter="Industrial Peace",
                metric_name="Industrial Relations Peace Rating (0-10)",
                unit="Score (0-10)",
                scoring_type="QUAL",
                level="State",
                default_weight=0.04,
                reference_value=9.0,
                data_type="float",
                expected_source_type="Labour Bureau Annual Survey",
                extraction_prompt="Extract industrial peace and low dispute risk score on a 0 to 10 scale.",
                applicable_nic_codes=["*"]
            ),

            # 4. REGULATORY & GOVERNMENT STRUCTURE (BRAP, Clearances, Land Readiness)
            MetricMetadata(
                metric_code="REG-EOD-001",
                category_code="REG",
                category_name="Regulatory and Government Structure",
                parameter_group="Ease of Doing Business",
                sub_parameter="BRAP Score",
                metric_name="State Business Reform Action Plan (BRAP) Compliance",
                unit="%",
                scoring_type="H",
                level="State",
                default_weight=0.05,
                reference_value=96.0,
                data_type="float",
                expected_source_type="DPIIT BRAP Assessment",
                extraction_prompt="Extract DPIIT BRAP implementation percentage or top-achiever compliance score.",
                applicable_nic_codes=["*"]
            ),
            MetricMetadata(
                metric_code="REG-SWS-001",
                category_code="REG",
                category_name="Regulatory and Government Structure",
                parameter_group="Single Window",
                sub_parameter="Clearance Speed",
                metric_name="Single Window Clearance Average Statutory Approval Time",
                unit="Days",
                scoring_type="L",
                level="State",
                default_weight=0.05,
                reference_value=22.0,
                data_type="float",
                expected_source_type="State Investor Facilitation Portal Audit",
                extraction_prompt="Extract average single window clearance and statutory approval duration in days.",
                applicable_nic_codes=["*"]
            ),
            MetricMetadata(
                metric_code="REG-LAN-001",
                category_code="REG",
                category_name="Regulatory and Government Structure",
                parameter_group="Land Allotment",
                sub_parameter="Land Bank Readiness",
                metric_name="Online Industrial Land Allotment GIS Readiness Rating",
                unit="Score (0-10)",
                scoring_type="QUAL",
                level="State",
                default_weight=0.04,
                reference_value=9.0,
                data_type="float",
                expected_source_type="Invest India Industrial Land Bank GIS",
                extraction_prompt="Extract computerized land allotment transparency and GIS mapping readiness score (0-10).",
                applicable_nic_codes=["*"]
            ),

            # 5. INCENTIVE ANALYSIS (Subsidies, Power Tariffs, Tax Reimbursements)
            MetricMetadata(
                metric_code="INC-CAP-001",
                category_code="INC",
                category_name="Incentive Analysis",
                parameter_group="Capital Subsidies",
                sub_parameter="Fixed Capital Subsidy",
                metric_name="Capital Investment Subsidy for Eligible Fixed Assets",
                unit="%",
                scoring_type="H",
                level="State",
                default_weight=0.04,
                reference_value=22.0,
                data_type="float",
                expected_source_type="State Industrial Policy",
                extraction_prompt="Extract headline capital subsidy percentage offered under state industrial policy.",
                applicable_nic_codes=["*"]
            ),
            MetricMetadata(
                metric_code="INC-POW-001",
                category_code="INC",
                category_name="Incentive Analysis",
                parameter_group="Power Tariff Concessions",
                sub_parameter="Tariff Rebate",
                metric_name="Industrial Power Tariff Subsidy per unit",
                unit="INR / kWh",
                scoring_type="H",
                level="State",
                default_weight=0.04,
                reference_value=2.20,
                data_type="float",
                expected_source_type="State Industrial Policy",
                extraction_prompt="Extract power tariff rebate or electricity subsidy in INR per kWh.",
                applicable_nic_codes=["*"]
            ),
            MetricMetadata(
                metric_code="INC-TAX-001",
                category_code="INC",
                category_name="Incentive Analysis",
                parameter_group="Tax Reimbursements",
                sub_parameter="SGST Reimbursement",
                metric_name="Net SGST Reimbursement Duration",
                unit="Years",
                scoring_type="H",
                level="State",
                default_weight=0.04,
                reference_value=10.0,
                data_type="float",
                expected_source_type="State Industrial Policy",
                extraction_prompt="Extract duration in years for net state GST (SGST) reimbursement/exemption.",
                applicable_nic_codes=["*"]
            )
        ]

    @classmethod
    def get_sector_specific_metrics(cls, nic_code: str) -> List[MetricMetadata]:
        """Dynamically generate domain-tailored ecosystem metrics based on selected NIC code."""
        norm_code = nic_code.replace("DIV-", "").replace("SEC-", "").strip()
        metrics = []

        # 1. Chemicals & Petrochemicals (NIC 20 / 201 / 2011 / 2012)
        if norm_code.startswith("20") or norm_code == "C":
            metrics.extend([
                MetricMetadata(
                    metric_code="MFG-CHM-001",
                    category_code="MFG",
                    category_name="Manufacturing Ecosystem",
                    parameter_group="Chemical Clusters",
                    sub_parameter="Feedstock & PCPIR",
                    metric_name="Petrochemical Investment Region & Chemical Feedstock Proximity",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    default_weight=0.04,
                    reference_value=9.0,
                    extraction_prompt="Extract chemical cluster maturity, pipeline network, and feedstock access score.",
                    applicable_nic_codes=["20", "201", "2011", "2012"]
                ),
                MetricMetadata(
                    metric_code="MFG-CHM-002",
                    category_code="MFG",
                    category_name="Manufacturing Ecosystem",
                    parameter_group="Environmental Compliance",
                    sub_parameter="Effluent Treatment (CETP)",
                    metric_name="Common Effluent Treatment Plant (CETP) Marine Discharge Capacity",
                    unit="MLD",
                    scoring_type="H",
                    default_weight=0.04,
                    reference_value=100.0,
                    extraction_prompt="Extract operational CETP treated industrial effluent discharge capacity in MLD.",
                    applicable_nic_codes=["20", "201", "2011"]
                )
            ])

        # 2. Glass & Non-Metallic Minerals (NIC 23 / 231 / 2310 / 239)
        elif norm_code.startswith("23"):
            metrics.extend([
                MetricMetadata(
                    metric_code="MFG-GLS-001",
                    category_code="MFG",
                    category_name="Manufacturing Ecosystem",
                    parameter_group="Raw Materials",
                    sub_parameter="Silica & Minerals",
                    metric_name="Proximity and Availability of Key Raw Materials (Silica Sand / Soda Ash)",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    default_weight=0.04,
                    reference_value=9.0,
                    extraction_prompt="Extract raw material availability and freight cost advantage score for glass sand and soda ash.",
                    applicable_nic_codes=["23", "231", "2310"]
                ),
                MetricMetadata(
                    metric_code="MFG-GLS-002",
                    category_code="MFG",
                    category_name="Manufacturing Ecosystem",
                    parameter_group="Thermal Energy",
                    sub_parameter="Natural Gas Grid",
                    metric_name="Industrial Natural Gas Pipeline Grid Connectivity",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    default_weight=0.04,
                    reference_value=9.0,
                    extraction_prompt="Extract natural gas pipeline grid accessibility and supply reliability score for furnace operations.",
                    applicable_nic_codes=["23", "231", "2310"]
                )
            ])

        # 3. Automotive & Transport Equipment (NIC 29 / 291 / 2910 / 30)
        elif norm_code.startswith("29") or norm_code.startswith("30"):
            metrics.extend([
                MetricMetadata(
                    metric_code="MFG-AUT-001",
                    category_code="MFG",
                    category_name="Manufacturing Ecosystem",
                    parameter_group="Auto Ancillaries",
                    sub_parameter="Tier-1/2 Suppliers",
                    metric_name="Automotive Component Vendor Ecosystem Maturity",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    default_weight=0.04,
                    reference_value=9.5,
                    extraction_prompt="Extract auto-component manufacturing base and precision engineering maturity score.",
                    applicable_nic_codes=["29", "291", "2910", "30"]
                ),
                MetricMetadata(
                    metric_code="MFG-AUT-002",
                    category_code="MFG",
                    category_name="Manufacturing Ecosystem",
                    parameter_group="Testing Infrastructure",
                    sub_parameter="NATRAX Track Proximity",
                    metric_name="Proximity to Automotive Test Tracks & R&D Homologation Hubs",
                    unit="km",
                    scoring_type="L",
                    default_weight=0.04,
                    reference_value=75.0,
                    extraction_prompt="Extract distance in km to nearest homologation or automotive testing track.",
                    applicable_nic_codes=["29", "291", "2910"]
                )
            ])

        # 4. Pharmaceuticals & Biotechnology (NIC 21 / 210 / 2100)
        elif norm_code.startswith("21"):
            metrics.extend([
                MetricMetadata(
                    metric_code="MFG-PHA-001",
                    category_code="MFG",
                    category_name="Manufacturing Ecosystem",
                    parameter_group="Pharma Clusters",
                    sub_parameter="USFDA Formulations",
                    metric_name="USFDA Approved Formulation & API Plant Cluster Density",
                    unit="Count",
                    scoring_type="H",
                    default_weight=0.04,
                    reference_value=50.0,
                    extraction_prompt="Extract count of USFDA / WHO-GMP approved pharmaceutical manufacturing facilities.",
                    applicable_nic_codes=["21", "210", "2100"]
                ),
                MetricMetadata(
                    metric_code="MFG-PHA-002",
                    category_code="MFG",
                    category_name="Manufacturing Ecosystem",
                    parameter_group="Cold Chain",
                    sub_parameter="Pharma Cold Chain",
                    metric_name="Pharma Cold Chain & Airport Temperature-Controlled Logistics Readiness",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    default_weight=0.04,
                    reference_value=9.0,
                    extraction_prompt="Extract pharma-grade temperature controlled logistics rating.",
                    applicable_nic_codes=["21", "210", "2100"]
                )
            ])

        # 5. Electronics & Semiconductors (NIC 26 / 261 / 2610 / 27)
        elif norm_code.startswith("26") or norm_code.startswith("27"):
            metrics.extend([
                MetricMetadata(
                    metric_code="MFG-ELE-001",
                    category_code="MFG",
                    category_name="Manufacturing Ecosystem",
                    parameter_group="Electronics Clusters",
                    sub_parameter="EMC 2.0 Parks",
                    metric_name="Electronics Manufacturing Cluster (EMC 2.0) Infrastructure Readiness",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    default_weight=0.04,
                    reference_value=9.2,
                    extraction_prompt="Extract electronics component ecosystem and clean-room utility availability score.",
                    applicable_nic_codes=["26", "261", "2610", "27"]
                ),
                MetricMetadata(
                    metric_code="MFG-ELE-002",
                    category_code="MFG",
                    category_name="Manufacturing Ecosystem",
                    parameter_group="Supply Chain",
                    sub_parameter="PCB & Assembly",
                    metric_name="PCB Fabrication and SMT Assembly Vendor Density Rating",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    default_weight=0.04,
                    reference_value=9.0,
                    extraction_prompt="Extract PCB vendor density rating on a 0 to 10 scale.",
                    applicable_nic_codes=["26", "261", "2610", "27"]
                )
            ])

        # 6. IT & Software Services (NIC 62 / 620 / 6201 / 63)
        elif norm_code.startswith("62") or norm_code.startswith("63"):
            metrics.extend([
                MetricMetadata(
                    metric_code="MFG-IT-001",
                    category_code="MFG",
                    category_name="Manufacturing Ecosystem",
                    parameter_group="Tech Ecosystem",
                    sub_parameter="STPI / IT Parks",
                    metric_name="Operational Grade-A IT Parks & SEZ Floor Stock",
                    unit="Million sq ft",
                    scoring_type="H",
                    default_weight=0.04,
                    reference_value=50.0,
                    extraction_prompt="Extract total Grade-A commercial IT office stock in million sq ft.",
                    applicable_nic_codes=["62", "620", "6201", "63"]
                ),
                MetricMetadata(
                    metric_code="MFG-IT-002",
                    category_code="MFG",
                    category_name="Manufacturing Ecosystem",
                    parameter_group="Telecom Infrastructure",
                    sub_parameter="Fiber & Tier-IV Data Centers",
                    metric_name="Tier-IV Data Center & Multi-Gigabit Fiber Grid Connectivity",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    default_weight=0.04,
                    reference_value=9.5,
                    extraction_prompt="Extract enterprise data center availability and submarine cable landing score.",
                    applicable_nic_codes=["62", "620", "6201", "63"]
                )
            ])

        # 7. General Industrial Default Fallback
        else:
            metrics.extend([
                MetricMetadata(
                    metric_code="MFG-CLU-001",
                    category_code="MFG",
                    category_name="Manufacturing Ecosystem",
                    parameter_group="Industrial Clusters",
                    sub_parameter="Supply Chain",
                    metric_name="Operational Industrial Parks and SEZs Count",
                    unit="Count",
                    scoring_type="H",
                    default_weight=0.04,
                    reference_value=120.0,
                    extraction_prompt="Extract number of operational industrial clusters, SEZs, or GIDC/MIDC/KIADB parks.",
                    applicable_nic_codes=["*"]
                ),
                MetricMetadata(
                    metric_code="MFG-ANC-001",
                    category_code="MFG",
                    category_name="Manufacturing Ecosystem",
                    parameter_group="Ancillary Base",
                    sub_parameter="Vendor Base",
                    metric_name="Supplier Ecosystem Density Rating",
                    unit="Score (0-10)",
                    scoring_type="QUAL",
                    default_weight=0.04,
                    reference_value=9.0,
                    extraction_prompt="Extract local tier-1 and tier-2 vendor maturity on a 0 to 10 scale.",
                    applicable_nic_codes=["*"]
                )
            ])

        return metrics

    @classmethod
    def get_asi_statistical_metrics(cls, nic_code: str) -> List[MetricMetadata]:
        """Dynamically generate Annual Survey of Industries (ASI Vol I 2023-24) census metrics."""
        norm_code = nic_code.replace("DIV-", "").replace("SEC-", "").strip()
        ref_fac = 1500.0 if not norm_code.startswith("20") else 4500.0
        ref_cap = 45000.0 if not norm_code.startswith("20") else 180000.0
        ref_out = 65000.0 if not norm_code.startswith("20") else 300000.0

        return [
            MetricMetadata(
                metric_code=f"ASI-FAC-001",
                category_code="MFG",
                category_name="Manufacturing Ecosystem",
                parameter_group="ASI Factory Base",
                sub_parameter="Operating Capacity",
                metric_name=f"ASI Operating Factories Census Base (NIC {norm_code})",
                unit="Count",
                scoring_type="H",
                level="State",
                default_weight=0.03,
                reference_value=ref_fac,
                data_type="float",
                expected_source_type="ASI Vol I 2023-24 (MoSPI)",
                extraction_prompt=f"Extract total count of operating registered factories from ASI Vol I for NIC {norm_code}.",
                applicable_nic_codes=[nic_code, norm_code]
            ),
            MetricMetadata(
                metric_code=f"ASI-CAP-001",
                category_code="MFG",
                category_name="Manufacturing Ecosystem",
                parameter_group="ASI Capital Stock",
                sub_parameter="Invested Capital",
                metric_name=f"ASI Invested Fixed Capital in Plant & Machinery (NIC {norm_code})",
                unit="Crore INR",
                scoring_type="H",
                level="State",
                default_weight=0.03,
                reference_value=ref_cap,
                data_type="float",
                expected_source_type="ASI Vol I 2023-24 (MoSPI)",
                extraction_prompt=f"Extract invested capital in plant & machinery in Crore INR from ASI Vol I for NIC {norm_code}.",
                applicable_nic_codes=[nic_code, norm_code]
            ),
            MetricMetadata(
                metric_code=f"ASI-OUT-001",
                category_code="MFG",
                category_name="Manufacturing Ecosystem",
                parameter_group="ASI Industrial Output",
                sub_parameter="Gross Output",
                metric_name=f"ASI Gross Industrial Output Value (NIC {norm_code})",
                unit="Crore INR",
                scoring_type="H",
                level="State",
                default_weight=0.03,
                reference_value=ref_out,
                data_type="float",
                expected_source_type="ASI Vol I 2023-24 (MoSPI)",
                extraction_prompt=f"Extract gross output value in Crore INR from ASI Vol I 2023-24 for NIC {norm_code}.",
                applicable_nic_codes=[nic_code, norm_code]
            )
        ]

    @classmethod
    def discover_parameters_for_nic(cls, nic_code: str) -> List[MetricMetadata]:
        """Full dynamic discovery: aggregates universal, sector-specific, and ASI metrics with normalized weights summing to 100%."""
        all_metrics: List[MetricMetadata] = []

        # 1. Base infrastructure metrics
        all_metrics.extend(cls.get_universal_base_metrics())

        # 2. Sector specific ecosystem metrics
        all_metrics.extend(cls.get_sector_specific_metrics(nic_code))

        # 3. ASI statistical metrics
        all_metrics.extend(cls.get_asi_statistical_metrics(nic_code))

        # Normalize default weights so sum equals exactly 1.0 (100%)
        total_w = sum(m.default_weight for m in all_metrics)
        if total_w > 0:
            for m in all_metrics:
                m.default_weight = round(m.default_weight / total_w, 4)

            # Reconcile any rounding residue
            res_diff = 1.0 - sum(m.default_weight for m in all_metrics)
            if abs(res_diff) > 1e-5:
                all_metrics[0].default_weight = round(all_metrics[0].default_weight + res_diff, 4)

        return all_metrics

    @classmethod
    def discover_parameters_df(cls, nic_code: str) -> pd.DataFrame:
        """Return discovered parameters as a standardized DataFrame."""
        metrics = cls.discover_parameters_for_nic(nic_code)
        rows = [m.model_dump() for m in metrics]
        return pd.DataFrame(rows)


# Singleton instance
global_parameter_registry = ParameterRegistry()
