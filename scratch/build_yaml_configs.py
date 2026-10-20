"""Script to build complete, production-grade YAML configurations for EY LIDSS."""

import json
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
CONFIG_DIR.mkdir(exist_ok=True, parents=True)

# 1. Load all groups
with open(ROOT / "src" / "ingestion" / "all_nic_groups.json", "r", encoding="utf-8") as f:
    groups_data = json.load(f)

# Group by division
groups_by_div = {}
for g in groups_data:
    d = g["division"].replace("DIV-", "")
    if d not in groups_by_div:
        groups_by_div[d] = []
    groups_by_div[d].append({
        "code": g["group_code"],
        "name": g["group_name"]
    })

# Section mapping
sections_def = [
    {"code": "A", "name": "Agriculture, forestry and fishing", "divisions": ["01", "02", "03"]},
    {"code": "B", "name": "Mining and quarrying", "divisions": ["05", "06", "07", "08", "09"]},
    {"code": "C", "name": "Manufacturing", "divisions": [f"{i:02d}" for i in range(10, 34)]},
    {"code": "D", "name": "Electricity, gas, steam and air conditioning supply", "divisions": ["35"]},
    {"code": "E", "name": "Water supply; sewerage, waste management and remediation activities", "divisions": ["36", "37", "38", "39"]},
    {"code": "F", "name": "Construction", "divisions": ["41", "42", "43"]},
    {"code": "G", "name": "Wholesale and retail trade; repair of motor vehicles and motorcycles", "divisions": ["45", "46", "47"]},
    {"code": "H", "name": "Transportation and storage", "divisions": ["49", "50", "51", "52", "53"]},
    {"code": "I", "name": "Accommodation and Food service activities", "divisions": ["55", "56"]},
    {"code": "J", "name": "Information and communication", "divisions": ["58", "59", "60", "61", "62", "63"]},
    {"code": "K", "name": "Financial and insurance activities", "divisions": ["64", "65", "66"]},
    {"code": "L", "name": "Real estate activities", "divisions": ["68"]},
    {"code": "M", "name": "Professional, scientific and technical activities", "divisions": ["69", "70", "71", "72", "73", "74", "75"]},
    {"code": "N", "name": "Administrative and support service activities", "divisions": ["77", "78", "79", "80", "81", "82"]},
    {"code": "O", "name": "Public administration and defence; compulsory social security", "divisions": ["84"]},
    {"code": "P", "name": "Education", "divisions": ["85"]},
    {"code": "Q", "name": "Human health and social work activities", "divisions": ["86", "87", "88"]},
    {"code": "R", "name": "Arts, entertainment and recreation", "divisions": ["90", "91", "92", "93"]},
    {"code": "S", "name": "Other service activities", "divisions": ["94", "95", "96"]},
    {"code": "T", "name": "Activities of households as employers; undifferentiated goods- and services-producing activities of households for own use", "divisions": ["97", "98"]},
    {"code": "U", "name": "Activities of extraterritorial organizations and bodies", "divisions": ["99"]}
]

# Map division to section and family
div_meta = {
    "01": ("A", "Crop and animal production, hunting and related service activities", "agriculture"),
    "02": ("A", "Forestry and logging", "agriculture"),
    "03": ("A", "Fishing and aquaculture", "agriculture"),
    "05": ("B", "Mining of coal and lignite", "mining"),
    "06": ("B", "Extraction of crude petroleum and natural gas", "mining"),
    "07": ("B", "Mining of metal ores", "mining"),
    "08": ("B", "Other mining and quarrying", "mining"),
    "09": ("B", "Mining support service activities", "mining"),
    "10": ("C", "Manufacture of food products", "manufacturing"),
    "11": ("C", "Manufacture of beverages", "manufacturing"),
    "12": ("C", "Manufacture of tobacco products", "manufacturing"),
    "13": ("C", "Manufacture of textiles", "manufacturing"),
    "14": ("C", "Manufacture of wearing apparel", "manufacturing"),
    "15": ("C", "Manufacture of leather and related products", "manufacturing"),
    "16": ("C", "Manufacture of wood and products of wood and cork, except furniture", "manufacturing"),
    "17": ("C", "Manufacture of paper and paper products", "manufacturing"),
    "18": ("C", "Printing and reproduction of recorded media", "manufacturing"),
    "19": ("C", "Manufacture of coke and refined petroleum products", "manufacturing"),
    "20": ("C", "Manufacture of chemicals and chemical products", "manufacturing"),
    "21": ("C", "Manufacture of pharmaceuticals, medicinal chemical and botanical products", "manufacturing"),
    "22": ("C", "Manufacture of rubber and plastics products", "manufacturing"),
    "23": ("C", "Manufacture of other non-metallic mineral products", "manufacturing"),
    "24": ("C", "Manufacture of basic metals", "manufacturing"),
    "25": ("C", "Manufacture of fabricated metal products, except machinery and equipment", "manufacturing"),
    "26": ("C", "Manufacture of computer, electronic and optical products", "manufacturing"),
    "27": ("C", "Manufacture of electrical equipment", "manufacturing"),
    "28": ("C", "Manufacture of machinery and equipment n.e.c.", "manufacturing"),
    "29": ("C", "Manufacture of motor vehicles, trailers and semi-trailers", "manufacturing"),
    "30": ("C", "Manufacture of other transport equipment", "manufacturing"),
    "31": ("C", "Manufacture of furniture", "manufacturing"),
    "32": ("C", "Other manufacturing", "manufacturing"),
    "33": ("C", "Repair and installation of machinery and equipment", "manufacturing"),
    "35": ("D", "Electricity, gas, steam and air conditioning supply", "energy"),
    "36": ("E", "Water collection, treatment and supply", "utilities"),
    "37": ("E", "Sewerage", "utilities"),
    "38": ("E", "Waste collection, treatment and disposal activities; materials recovery", "utilities"),
    "39": ("E", "Remediation activities and other waste management services", "utilities"),
    "41": ("F", "Construction of buildings", "construction"),
    "42": ("F", "Civil engineering", "construction"),
    "43": ("F", "Specialized construction activities", "construction"),
    "45": ("G", "Wholesale and retail trade and repair of motor vehicles and motorcycles", "trade"),
    "46": ("G", "Wholesale trade, except of motor vehicles and motorcycles", "trade"),
    "47": ("G", "Retail trade, except of motor vehicles and motorcycles", "trade"),
    "49": ("H", "Land transport and transport via pipelines", "logistics"),
    "50": ("H", "Water transport", "logistics"),
    "51": ("H", "Air transport", "logistics"),
    "52": ("H", "Warehousing and support activities for transportation", "logistics"),
    "53": ("H", "Postal and courier activities", "logistics"),
    "55": ("I", "Accommodation", "hospitality"),
    "56": ("I", "Food and beverage service activities", "hospitality"),
    "58": ("J", "Publishing activities", "media"),
    "59": ("J", "Motion picture, video and television programme production, sound recording and music publishing activities", "media"),
    "60": ("J", "Broadcasting and programming activities", "media"),
    "61": ("J", "Telecommunications", "it"),
    "62": ("J", "Computer programming, consultancy and related activities", "it"),
    "63": ("J", "Information service activities", "it"),
    "64": ("K", "Financial service activities, except insurance and pension funding", "finance"),
    "65": ("K", "Insurance, reinsurance and pension funding, except compulsory social security", "finance"),
    "66": ("K", "Activities auxiliary to financial service and insurance activities", "finance"),
    "68": ("L", "Real estate activities", "realestate"),
    "69": ("M", "Legal and accounting activities", "professional"),
    "70": ("M", "Activities of head offices; management consultancy activities", "professional"),
    "71": ("M", "Architectural and engineering activities; technical testing and analysis", "professional"),
    "72": ("M", "Scientific research and development", "professional"),
    "73": ("M", "Advertising and market research", "professional"),
    "74": ("M", "Other professional, scientific and technical activities", "professional"),
    "75": ("M", "Veterinary activities", "professional"),
    "77": ("N", "Rental and leasing activities", "admin"),
    "78": ("N", "Employment activities", "admin"),
    "79": ("N", "Travel agency, tour operator and other reservation service and related activities", "admin"),
    "80": ("N", "Security and investigation activities", "admin"),
    "81": ("N", "Services to buildings and landscape activities", "admin"),
    "82": ("N", "Office administrative, office support and other business support activities", "admin"),
    "84": ("O", "Public administration and defence; compulsory social security", "government"),
    "85": ("P", "Education", "education"),
    "86": ("Q", "Human health activities", "healthcare"),
    "87": ("Q", "Residential care activities", "healthcare"),
    "88": ("Q", "Social work activities without accommodation", "healthcare"),
    "90": ("R", "Creative, arts and entertainment activities", "arts"),
    "91": ("R", "Libraries, archives, museums and other cultural activities", "arts"),
    "92": ("R", "Gambling and betting activities", "arts"),
    "93": ("R", "Sports activities and amusement and recreation activities", "arts"),
    "94": ("S", "Activities of membership organizations", "services"),
    "95": ("S", "Repair of computers and personal and household goods", "services"),
    "96": ("S", "Other personal service activities", "services"),
    "97": ("T", "Activities of households as employers of domestic personnel", "households"),
    "98": ("T", "Undifferentiated goods- and services-producing activities of private households for own use", "households"),
    "99": ("U", "Activities of extraterritorial organizations and bodies", "extraterritorial")
}

# Build divisions list
divisions_list = []
for d_code, (sec, d_name, s_fam) in div_meta.items():
    grps = groups_by_div.get(d_code, [])
    # If no groups in JSON, provide a default 3-digit group
    if not grps:
        grps = [{"code": f"{d_code}0", "name": f"General activities of {d_name}"}]
    divisions_list.append({
        "code": d_code,
        "name": d_name,
        "section": sec,
        "sector_family": s_fam,
        "groups": grps
    })

nic_sectors_yaml = {
    "version": "NIC-2025-Official",
    "provenance": "Ministry of Statistics and Programme Implementation (MoSPI) Gazette",
    "sections": sections_def,
    "divisions": divisions_list
}

with open(CONFIG_DIR / "nic_sectors.yaml", "w", encoding="utf-8") as f:
    yaml.dump(nic_sectors_yaml, f, allow_unicode=True, sort_keys=False)

print("Generated config/nic_sectors.yaml")


# 2. Parameter Registry YAML
parameter_registry_yaml = {
    "version": "3.0.0",
    "description": "Sector-Adaptive Parameter Registry for EY LIDSS",
    "parameter_families": {
        "manufacturing": {
            "categories": [
                {
                    "name": "Logistics & Connectivity",
                    "code": "LOG",
                    "parameters": [
                        {"metric_code": "LOG-ROA-001", "name": "National and State Highway Density", "unit": "km / 1000 sq km", "scoring_type": "H", "reference_value": 160.0, "default_weight": 0.05, "source_hint": "MoRTH Annual Report / State Fact Sheet"},
                        {"metric_code": "LOG-RAI-001", "name": "Proximity to Dedicated Freight Corridor (DFC)", "unit": "km", "scoring_type": "L", "reference_value": 25.0, "default_weight": 0.05, "source_hint": "DFCCIL Alignment Map / State Industrial Profile"},
                        {"metric_code": "LOG-POR-001", "name": "Distance to Multi-Cargo Deepwater Seaport / ICD", "unit": "km", "scoring_type": "L", "reference_value": 40.0, "default_weight": 0.05, "source_hint": "Maritime Board / Port Authority Data"},
                        {"metric_code": "LOG-AIR-001", "name": "Distance to Commercial Cargo Airport", "unit": "km", "scoring_type": "L", "reference_value": 30.0, "default_weight": 0.04, "source_hint": "AAI Cargo Operations / State Industrial Profile"}
                    ]
                },
                {
                    "name": "Utilities Infrastructure",
                    "code": "UTL",
                    "parameters": [
                        {"metric_code": "UTL-POW-001", "name": "Industrial Power Reliability & Supply Hours", "unit": "Hours / Day", "scoring_type": "H", "reference_value": 24.0, "default_weight": 0.06, "source_hint": "CEA Power Supply Report / State Electricity Board"},
                        {"metric_code": "UTL-POW-002", "name": "Industrial Electricity Tariff", "unit": "Rs. per kWh", "scoring_type": "L", "reference_value": 6.20, "default_weight": 0.06, "source_hint": "State Electricity Regulatory Commission (SERC)"},
                        {"metric_code": "UTL-POW-003", "name": "Aggregate Technical & Commercial (AT&C) Loss", "unit": "Percentage (%)", "scoring_type": "L", "reference_value": 11.5, "default_weight": 0.04, "source_hint": "PFC / Ministry of Power UDAY Portal"},
                        {"metric_code": "UTL-WAT-001", "name": "Industrial Bulk Water Supply Availability", "unit": "Score (0-10)", "scoring_type": "QUAL", "reference_value": 10.0, "default_weight": 0.05, "source_hint": "State Industrial Development Corporation (SIDC)"}
                    ]
                },
                {
                    "name": "Sector Ecosystem",
                    "code": "MFG",
                    "parameters": [
                        {"metric_code": "MFG-ASI-001", "name": "Operating Working Factories (ASI 2023-24)", "unit": "Factory Count", "scoring_type": "H", "reference_value": 28000.0, "default_weight": 0.07, "source_hint": "ASI Vol I 2023-24 Table 1 (MoSPI)"},
                        {"metric_code": "MFG-ASI-002", "name": "Invested Fixed Capital in Manufacturing", "unit": "Rs. Crore", "scoring_type": "H", "reference_value": 350000.0, "default_weight": 0.07, "source_hint": "ASI Vol I 2023-24 Table 1 (MoSPI)"},
                        {"metric_code": "MFG-ASI-003", "name": "Gross Value of Industrial Output", "unit": "Rs. Crore", "scoring_type": "H", "reference_value": 1200000.0, "default_weight": 0.06, "source_hint": "ASI Vol I 2023-24 Table 2 (MoSPI)"},
                        {"metric_code": "MFG-CLU-001", "name": "Dedicated Industrial Clusters & Vendor Depth", "unit": "Score (0-10)", "scoring_type": "QUAL", "reference_value": 10.0, "default_weight": 0.06, "source_hint": "DPIIT Industrial Park Rating System (IPRS)"}
                    ]
                },
                {
                    "name": "Manpower Ecosystem",
                    "code": "MAN",
                    "parameters": [
                        {"metric_code": "MAN-SKI-001", "name": "Annual Technical / ITI & Diploma Graduates", "unit": "Graduates / Year", "scoring_type": "H", "reference_value": 85000.0, "default_weight": 0.06, "source_hint": "AICTE / NCVT Technical Education Directorate"},
                        {"metric_code": "MAN-WAG-001", "name": "Average Daily Wage Rate for Industrial Workers", "unit": "Rs. per Day", "scoring_type": "L", "reference_value": 380.0, "default_weight": 0.05, "source_hint": "Labour Bureau Annual Report / State Wage Gazette"},
                        {"metric_code": "MAN-REL-001", "name": "Industrial Relations & Dispute Resolution Track", "unit": "Score (0-10)", "scoring_type": "QUAL", "reference_value": 10.0, "default_weight": 0.05, "source_hint": "Ministry of Labour & Employment Statistics"}
                    ]
                },
                {
                    "name": "Regulatory & Approvals",
                    "code": "REG",
                    "parameters": [
                        {"metric_code": "REG-SWS-001", "name": "Statutory Single-Window Clearance Turnaround", "unit": "Calendar Days", "scoring_type": "L", "reference_value": 30.0, "default_weight": 0.07, "source_hint": "Business Reforms Action Plan (BRAP) DPIIT"},
                        {"metric_code": "REG-LAN-001", "name": "GIS-Mapped Industrial Land Availability", "unit": "Score (0-10)", "scoring_type": "QUAL", "reference_value": 10.0, "default_weight": 0.06, "source_hint": "India Industrial Land Bank (IILB)"}
                    ]
                },
                {
                    "name": "Incentives & Subsidies",
                    "code": "INC",
                    "parameters": [
                        {"metric_code": "INC-CAP-001", "name": "State Capital Investment Subsidy on Fixed Assets", "unit": "Percentage (%)", "scoring_type": "H", "reference_value": 25.0, "default_weight": 0.06, "source_hint": "State Industrial Policy 2020-2025"},
                        {"metric_code": "INC-GST-001", "name": "Net State GST (SGST) Reimbursement Duration", "unit": "Years", "scoring_type": "H", "reference_value": 10.0, "default_weight": 0.04, "source_hint": "State Industrial Incentives Notification"}
                    ]
                }
            ]
        },
        "education": {
            "categories": [
                {
                    "name": "Academic Ecosystem",
                    "code": "ACAD",
                    "parameters": [
                        {"metric_code": "EDU-UNI-001", "name": "Total Recognized Universities & Higher Ed Institutes", "unit": "Institutions", "scoring_type": "H", "reference_value": 85.0, "default_weight": 0.12, "source_hint": "AISHE Report (Ministry of Education)"},
                        {"metric_code": "EDU-ENR-001", "name": "Gross Higher Education Student Enrollment", "unit": "Lakh Students", "scoring_type": "H", "reference_value": 32.0, "default_weight": 0.12, "source_hint": "AISHE Statistical Report 2022-23"},
                        {"metric_code": "EDU-NAAC-001", "name": "Percentage of NAAC / NBA Accredited Institutions", "unit": "Percentage (%)", "scoring_type": "H", "reference_value": 65.0, "default_weight": 0.10, "source_hint": "NAAC National Quality Roster"}
                    ]
                },
                {
                    "name": "Faculty & Talent",
                    "code": "TAL",
                    "parameters": [
                        {"metric_code": "EDU-FAC-001", "name": "Student to Qualified Faculty Ratio", "unit": "Ratio (Students/Faculty)", "scoring_type": "L", "reference_value": 18.0, "default_weight": 0.12, "source_hint": "UGC Norms / State Higher Education Council"},
                        {"metric_code": "EDU-PHD-001", "name": "Doctoral / PhD Scholars Produced Annually", "unit": "Scholars / Year", "scoring_type": "H", "reference_value": 3500.0, "default_weight": 0.10, "source_hint": "UGC Annual Statistics"}
                    ]
                },
                {
                    "name": "Connectivity & Social Infrastructure",
                    "code": "SOC",
                    "parameters": [
                        {"metric_code": "EDU-AIR-001", "name": "Distance to Major Airport for Outstation Students", "unit": "km", "scoring_type": "L", "reference_value": 35.0, "default_weight": 0.08, "source_hint": "Airport Authority of India"},
                        {"metric_code": "EDU-HOS-001", "name": "Student Housing / Hostel Bed Availability", "unit": "Score (0-10)", "scoring_type": "QUAL", "reference_value": 10.0, "default_weight": 0.08, "source_hint": "State Higher Education Department Survey"},
                        {"metric_code": "EDU-BRO-001", "name": "Campus Fiber High-Speed Internet Penetration", "unit": "Percentage (%)", "scoring_type": "H", "reference_value": 90.0, "default_weight": 0.08, "source_hint": "TRAI State Telecom Report"}
                    ]
                },
                {
                    "name": "Regulatory & Policy Support",
                    "code": "POL",
                    "parameters": [
                        {"metric_code": "EDU-REG-001", "name": "Private University Bill & Single Window Fast-Track", "unit": "Calendar Days", "scoring_type": "L", "reference_value": 45.0, "default_weight": 0.10, "source_hint": "State Private Universities Directorate"},
                        {"metric_code": "EDU-INC-001", "name": "Concessional Institutional Land Allocation Support", "unit": "Score (0-10)", "scoring_type": "QUAL", "reference_value": 10.0, "default_weight": 0.10, "source_hint": "State Land Allotment Policy for Education"}
                    ]
                }
            ]
        },
        "healthcare": {
            "categories": [
                {
                    "name": "Medical Infrastructure",
                    "code": "MED",
                    "parameters": [
                        {"metric_code": "HLT-BED-001", "name": "Hospital Beds per Lakh Population", "unit": "Beds / Lakh", "scoring_type": "H", "reference_value": 220.0, "default_weight": 0.15, "source_hint": "National Health Profile (NHP) MoHFW"},
                        {"metric_code": "HLT-DOC-001", "name": "Registered Allopathic Doctors per 10,000 Population", "unit": "Doctors / 10k", "scoring_type": "H", "reference_value": 12.0, "default_weight": 0.15, "source_hint": "National Medical Commission (NMC)"},
                        {"metric_code": "HLT-COL-001", "name": "Medical Colleges & Nursing Training Institutes", "unit": "Institutions", "scoring_type": "H", "reference_value": 45.0, "default_weight": 0.12, "source_hint": "Ministry of Health & Family Welfare Directory"}
                    ]
                },
                {
                    "name": "Critical Utilities & Safety",
                    "code": "UTL",
                    "parameters": [
                        {"metric_code": "HLT-POW-001", "name": "Healthcare Facility 100% Uninterrupted Power Feeder", "unit": "Score (0-10)", "scoring_type": "QUAL", "reference_value": 10.0, "default_weight": 0.12, "source_hint": "State DISCOM Essential Feeders Report"},
                        {"metric_code": "HLT-OXY-001", "name": "Medical Oxygen Generation & Cryogenic Storage Capacity", "unit": "MT / Day", "scoring_type": "H", "reference_value": 850.0, "default_weight": 0.10, "source_hint": "State Medical Services Corporation"}
                    ]
                },
                {
                    "name": "Connectivity & Emergency Response",
                    "code": "EMG",
                    "parameters": [
                        {"metric_code": "HLT-AMB-001", "name": "Average Emergency Ambulance Response Time", "unit": "Minutes", "scoring_type": "L", "reference_value": 15.0, "default_weight": 0.12, "source_hint": "National Health Mission 108 Operations"},
                        {"metric_code": "HLT-AIR-001", "name": "Air Ambulance & Heli-pad Proximity", "unit": "km", "scoring_type": "L", "reference_value": 20.0, "default_weight": 0.08, "source_hint": "State Disaster Management Authority"}
                    ]
                },
                {
                    "name": "Government Subsidies & Approvals",
                    "code": "GOV",
                    "parameters": [
                        {"metric_code": "HLT-VGF-001", "name": "Viability Gap Funding (VGF) for Multi-Speciality Hospitals", "unit": "Percentage (%)", "scoring_type": "H", "reference_value": 30.0, "default_weight": 0.08, "source_hint": "State Health Infrastructure Policy"},
                        {"metric_code": "HLT-NABH-001", "name": "Single-Window NABH Clearance Fast-Track", "unit": "Calendar Days", "scoring_type": "L", "reference_value": 30.0, "default_weight": 0.08, "source_hint": "State Directorate of Health Services"}
                    ]
                }
            ]
        },
        "it": {
            "categories": [
                {
                    "name": "Digital & Tech Ecosystem",
                    "code": "TECH",
                    "parameters": [
                        {"metric_code": "IT-COM-001", "name": "Registered IT / ITES & Software Exporting Units", "unit": "Companies", "scoring_type": "H", "reference_value": 4500.0, "default_weight": 0.15, "source_hint": "STPI / NASSCOM State IT Report"},
                        {"metric_code": "IT-SEZ-001", "name": "Operational IT SEZ & Grade-A Tech Parks Space", "unit": "Million Sq Ft", "scoring_type": "H", "reference_value": 65.0, "default_weight": 0.12, "source_hint": "Ministry of Commerce SEZ Division"},
                        {"metric_code": "IT-FIB-001", "name": "Submarine Cable Landing & Terabit Fiber Density", "unit": "Score (0-10)", "scoring_type": "QUAL", "reference_value": 10.0, "default_weight": 0.10, "source_hint": "TRAI / BharatNet Optical Network Roster"}
                    ]
                },
                {
                    "name": "Engineering & Tech Talent",
                    "code": "TAL",
                    "parameters": [
                        {"metric_code": "IT-ENG-001", "name": "Annual Computer Science & IT Engineering Graduates", "unit": "Graduates / Year", "scoring_type": "H", "reference_value": 65000.0, "default_weight": 0.15, "source_hint": "AICTE Technical Education Directory"},
                        {"metric_code": "IT-SAL-001", "name": "Average IT Entry-Level Annual Compensation", "unit": "Rs. Lakh / Year", "scoring_type": "L", "reference_value": 5.50, "default_weight": 0.10, "source_hint": "NASSCOM Industry Salary Survey"},
                        {"metric_code": "IT-ATT-001", "name": "Tech Talent Attrition Rate", "unit": "Percentage (%)", "scoring_type": "L", "reference_value": 14.0, "default_weight": 0.10, "source_hint": "State IT Workforce Analytics"}
                    ]
                },
                {
                    "name": "Power & Connectivity",
                    "code": "INF",
                    "parameters": [
                        {"metric_code": "IT-POW-001", "name": "Dual-Grid Power Feeder Uptime for Data Centers", "unit": "Percentage (%)", "scoring_type": "H", "reference_value": 99.99, "default_weight": 0.12, "source_hint": "State DISCOM Data Center Roster"},
                        {"metric_code": "IT-AIR-001", "name": "Distance to International Airport with Direct Tech Hub Links", "unit": "km", "scoring_type": "L", "reference_value": 25.0, "default_weight": 0.08, "source_hint": "AAI Flight Operations"}
                    ]
                },
                {
                    "name": "State IT Policy & Fiscal Support",
                    "code": "POL",
                    "parameters": [
                        {"metric_code": "IT-SUB-001", "name": "Power Tariff Subsidy for Tech Parks & Data Centers", "unit": "Rs. per Unit Discount", "scoring_type": "H", "reference_value": 2.00, "default_weight": 0.08, "source_hint": "State Data Center & IT Policy 2021-26"}
                    ]
                }
            ]
        },
        "logistics": {
            "categories": [
                {
                    "name": "Multimodal Freight Infrastructure",
                    "code": "FRT",
                    "parameters": [
                        {"metric_code": "LOG-DFC-001", "name": "Distance to Dedicated Freight Corridor (DFC) Yard", "unit": "km", "scoring_type": "L", "reference_value": 20.0, "default_weight": 0.15, "source_hint": "DFCCIL Alignment Profile"},
                        {"metric_code": "LOG-ICD-001", "name": "Operational Multi-Modal Logistics Parks (MMLP) & ICDs", "unit": "Facilities", "scoring_type": "H", "reference_value": 15.0, "default_weight": 0.15, "source_hint": "MoRTH Logistics Division"},
                        {"metric_code": "LOG-EXP-001", "name": "Access to 6-Lane Access-Controlled Expressways", "unit": "km", "scoring_type": "L", "reference_value": 10.0, "default_weight": 0.12, "source_hint": "NHAI PM Gati Shakti NMP"}
                    ]
                },
                {
                    "name": "Warehousing & Supply Chain Assets",
                    "code": "WAR",
                    "parameters": [
                        {"metric_code": "LOG-GRD-001", "name": "Grade-A Automated Warehousing Stock Available", "unit": "Million Sq Ft", "scoring_type": "H", "reference_value": 25.0, "default_weight": 0.15, "source_hint": "JLL / Knight Frank India Logistics Report"},
                        {"metric_code": "LOG-CLD-001", "name": "Cold Chain Storage Infrastructure Capacity", "unit": "Thousand MT", "scoring_type": "H", "reference_value": 350.0, "default_weight": 0.10, "source_hint": "National Cold Chain Development Portal (NCCD)"}
                    ]
                },
                {
                    "name": "Turnaround & Operating Efficiency",
                    "code": "EFF",
                    "parameters": [
                        {"metric_code": "LOG-TRN-001", "name": "Average Freight Terminal / Port Gate Turnaround Time", "unit": "Hours", "scoring_type": "L", "reference_value": 18.0, "default_weight": 0.12, "source_hint": "Logistics Ease Across Different States (LEADS)"},
                        {"metric_code": "LOG-EWY-001", "name": "E-Way Bill & RFID Electronic Toll Passing Rate", "unit": "Percentage (%)", "scoring_type": "H", "reference_value": 98.0, "default_weight": 0.10, "source_hint": "GSTN / NPCI FASTag Clearing Data"}
                    ]
                },
                {
                    "name": "Policy & Capital Support",
                    "code": "POL",
                    "parameters": [
                        {"metric_code": "LOG-CAP-001", "name": "Capital Subsidy for Logistics Park Infrastructure", "unit": "Percentage (%)", "scoring_type": "H", "reference_value": 20.0, "default_weight": 0.11, "source_hint": "State Logistics & Warehousing Policy"}
                    ]
                }
            ]
        }
    }
}

with open(CONFIG_DIR / "parameter_registry.yaml", "w", encoding="utf-8") as f:
    yaml.dump(parameter_registry_yaml, f, allow_unicode=True, sort_keys=False)

print("Generated config/parameter_registry.yaml")


# 3. Location Schema YAML
location_schema_yaml = {
    "version": "3.0.0",
    "description": "Sector-Adaptive Location Table Attribute Schema for EY LIDSS",
    "default_columns": [
        {"name": "location_name", "label": "Location / Hub", "source_doc": "Master Directory"},
        {"name": "state", "label": "State", "source_doc": "Master Directory"},
        {"name": "tier", "label": "Industrial Tier", "source_doc": "Master Directory"},
        {"name": "region", "label": "Region", "source_doc": "Master Directory"}
    ],
    "sector_columns": {
        "manufacturing": [
            {"name": "industrial_corridor", "label": "Industrial Corridor", "source_doc": "DPIIT Corridor Alignment"},
            {"name": "major_port_access", "label": "Deepwater Port / Access", "source_doc": "State Maritime Board"},
            {"name": "rail_connectivity", "label": "DFC Rail Siding", "source_doc": "DFCCIL Siding Network"},
            {"name": "airport_proximity_km", "label": "Cargo Airport (km)", "source_doc": "State Industrial Profile"},
            {"name": "power_reliability_rating", "label": "Power Rating (0-10)", "source_doc": "India Energy Outlook 2021"}
        ],
        "education": [
            {"name": "industrial_corridor", "label": "Education Hub / Corridor", "source_doc": "State Higher Education Roster"},
            {"name": "airport_proximity_km", "label": "Airport Access (km)", "source_doc": "State Profile"},
            {"name": "rail_connectivity", "label": "Inter-City Rail Hub", "source_doc": "Indian Railways Network"},
            {"name": "power_reliability_rating", "label": "Campus Power & Fiber Rating", "source_doc": "State Fact Sheet 2024-25"}
        ],
        "healthcare": [
            {"name": "industrial_corridor", "label": "Medi-City / Health Cluster", "source_doc": "State Health Mission"},
            {"name": "airport_proximity_km", "label": "Emergency Airport (km)", "source_doc": "AAI Air Ambulance Directory"},
            {"name": "rail_connectivity", "label": "Patient Transit Rail Hub", "source_doc": "State Profile"},
            {"name": "power_reliability_rating", "label": "Hospital Power Reliability", "source_doc": "State Fact Sheet 2024-25"}
        ],
        "it": [
            {"name": "industrial_corridor", "label": "IT / Tech Corridor", "source_doc": "State Electronics & IT Mission"},
            {"name": "airport_proximity_km", "label": "Intl Airport Proximity (km)", "source_doc": "State Profile"},
            {"name": "rail_connectivity", "label": "Metro / Urban Transit Line", "source_doc": "Urban Transport Directorate"},
            {"name": "power_reliability_rating", "label": "Data Center Power Rating", "source_doc": "State Electricity Board"}
        ],
        "logistics": [
            {"name": "industrial_corridor", "label": "National Freight Corridor", "source_doc": "PM Gati Shakti NMP"},
            {"name": "major_port_access", "label": "Port Terminal / Inland Depot", "source_doc": "Maritime Board / Concor"},
            {"name": "rail_connectivity", "label": "Freight Yard / DFC Link", "source_doc": "DFCCIL Rail Network"},
            {"name": "airport_proximity_km", "label": "Air Cargo Terminal (km)", "source_doc": "AAI Cargo Wing"}
        ]
    }
}

with open(CONFIG_DIR / "location_schema.yaml", "w", encoding="utf-8") as f:
    yaml.dump(location_schema_yaml, f, allow_unicode=True, sort_keys=False)

print("Generated config/location_schema.yaml")


# 4. Scoring Rules YAML
scoring_rules_yaml = {
    "version": "3.0.0",
    "description": "Deterministic Scoring Formulas and Governance Rules for EY LIDSS",
    "formulas": {
        "H": {
            "description": "Higher is Better — Normalized to benchmark reference value",
            "formula": "min(10.0, 10.0 * (actual / reference))",
            "cap": 10.0,
            "floor": 0.0
        },
        "L": {
            "description": "Lower is Better — Inverse normalized to benchmark reference value",
            "formula": "min(10.0, 10.0 * (reference / actual))",
            "cap": 10.0,
            "floor": 0.0
        },
        "QUAL": {
            "description": "Qualitative Score — Direct bounded rating on 0.0 to 10.0 scale",
            "formula": "min(10.0, max(0.0, actual))",
            "cap": 10.0,
            "floor": 0.0
        }
    },
    "ranking_tiers": [
        {"label": "Tier-1: Strongly Recommended", "min_score": 7.5, "color": "#16A34A", "badge": "🥇"},
        {"label": "Tier-2: Recommended with Conditions", "min_score": 5.5, "color": "#F59E0B", "badge": "🥈"},
        {"label": "Tier-3: Watch List / Further Diligence", "min_score": 0.0, "color": "#DC2626", "badge": "⚠️"}
    ],
    "weight_normalization": {
        "enforce_sum": 1.0,
        "tolerance": 0.001,
        "auto_normalize_on_save": True
    },
    "asi_census_mappings": {
        "table_1_metrics": ["Operating Factories", "Fixed Capital Invested", "Productive Capital"],
        "table_2_metrics": ["Gross Value of Output", "Net Value Added", "Wages & Salaries"],
        "source_document": "ASI Vol I 2023-24 (1).pdf",
        "publisher": "Ministry of Statistics and Programme Implementation (MoSPI)"
    }
}

with open(CONFIG_DIR / "scoring_rules.yaml", "w", encoding="utf-8") as f:
    yaml.dump(scoring_rules_yaml, f, allow_unicode=True, sort_keys=False)

print("Generated config/scoring_rules.yaml")
print("ALL CONFIG FILES GENERATED SUCCESSFULLY!")
