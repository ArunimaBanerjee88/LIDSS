# Script to enrich parameter registry
import yaml
from pathlib import Path

def generate():
    registry = {
        "version": "3.1.0",
        "description": "Sector-Adaptive Parameter Registry for EY LIDSS with 16-field Metadata Schema and Zero-Default Weights",
        "parameter_families": {
            "manufacturing": {
                "categories": [
                    {
                        "name": "Logistics & Connectivity",
                        "code": "LOG",
                        "parameters": [
                            {
                                "metric_code": "LOG-ROA-001",
                                "name": "National & State Highway Density",
                                "parameter_group": "Road Infrastructure",
                                "sub_parameter": "Expressway & Highway Network",
                                "definition": "Total length of operational National and State Highways per 1,000 sq km of state surface area.",
                                "unit": "km / 1000 sq km",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 160.0,
                                "source_name": "Ministry of Road Transport and Highways (MoRTH) Annual Report",
                                "source_url": "https://morth.nic.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "High highway density ensures rapid distribution of finished goods and seamless inbound movement of industrial inputs.",
                                "extraction_guideline": "Extract total surfaced NH/SH lane-km divided by state geographical area in thousands of sq km.",
                                "applicable_nic_codes": ["C", "*"]
                            },
                            {
                                "metric_code": "LOG-RAI-001",
                                "name": "Proximity to Dedicated Freight Corridor (DFC)",
                                "parameter_group": "Rail Infrastructure",
                                "sub_parameter": "Freight Rail Corridor",
                                "definition": "Radial distance in kilometers from candidate site/district centroid to nearest operational Dedicated Freight Corridor junction or rail freight siding.",
                                "unit": "km",
                                "scoring_type": "L",
                                "geography_level": "District",
                                "default_weight": 0.0,
                                "reference_value": 25.0,
                                "source_name": "Dedicated Freight Corridor Corporation of India (DFCCIL)",
                                "source_url": "https://dfccil.com",
                                "source_type": "Govt Portal",
                                "reason_for_inclusion": "Close access to DFC dramatically reduces inter-state freight transit times and lowers logistics costs per container.",
                                "extraction_guideline": "Measure road distance from site coordinates or district industrial node to the nearest DFC station/feeder terminal.",
                                "applicable_nic_codes": ["C", "*"]
                            },
                            {
                                "metric_code": "LOG-POR-001",
                                "name": "Distance to Commercial Seaport / Inland Container Depot (ICD)",
                                "parameter_group": "Maritime & Port Logistics",
                                "sub_parameter": "Port Access",
                                "definition": "Distance in kilometers to the nearest operational major/non-major commercial seaport or functional Inland Container Depot.",
                                "unit": "km",
                                "scoring_type": "L",
                                "geography_level": "Both",
                                "default_weight": 0.0,
                                "reference_value": 40.0,
                                "source_name": "Indian Ports Association (IPA) & Maritime Board",
                                "source_url": "https://ipa.nic.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Crucial for export-oriented manufacturing and raw material containerized import flows.",
                                "extraction_guideline": "Calculate direct freight route distance to nearest multi-cargo port or dry port terminal.",
                                "applicable_nic_codes": ["C", "*"]
                            },
                            {
                                "metric_code": "LOG-AIR-001",
                                "name": "Distance to Commercial Cargo Airport",
                                "parameter_group": "Air Connectivity",
                                "sub_parameter": "Air Cargo Terminal",
                                "definition": "Distance in kilometers to the nearest commercial airport with dedicated bonded air cargo operations.",
                                "unit": "km",
                                "scoring_type": "L",
                                "geography_level": "Both",
                                "default_weight": 0.0,
                                "reference_value": 30.0,
                                "source_name": "Airports Authority of India (AAI)",
                                "source_url": "https://www.aai.aero",
                                "source_type": "Govt Portal",
                                "reason_for_inclusion": "High-value, time-critical manufacturing (electronics, pharmaceuticals, precision parts) relies on rapid air logistics.",
                                "extraction_guideline": "Road transit distance from candidate site to operational commercial passenger/cargo runway.",
                                "applicable_nic_codes": ["C", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Utilities Infrastructure",
                        "code": "UTL",
                        "parameters": [
                            {
                                "metric_code": "UTL-ELE-001",
                                "name": "Total Installed Power Generation Capacity",
                                "parameter_group": "Power Utility",
                                "sub_parameter": "Grid Capacity",
                                "definition": "Total installed electricity generation capacity (thermal, hydro, nuclear, and renewables) across utilities in Megawatts (MW).",
                                "unit": "MW",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 45000.0,
                                "source_name": "Central Electricity Authority (CEA) Installed Capacity Report",
                                "source_url": "https://cea.nic.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Ensures the state grid has sufficient headroom and surplus capacity to support heavy continuous manufacturing loads.",
                                "extraction_guideline": "Extract utility installed generation MW from CEA monthly executive summary table.",
                                "applicable_nic_codes": ["C", "*"]
                            },
                            {
                                "metric_code": "UTL-POW-002",
                                "name": "Average HT Industrial Power Tariff",
                                "parameter_group": "Power Utility",
                                "sub_parameter": "Tariff Economics",
                                "definition": "Average High Tension (HT) base commercial tariff per kilowatt-hour (kWh) applicable to industrial consumers.",
                                "unit": "Rs. per kWh",
                                "scoring_type": "L",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 6.2,
                                "source_name": "State Electricity Regulatory Commission (SERC) Tariff Orders",
                                "source_url": "https://powermin.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Power is a primary operating cost component in continuous process and heavy manufacturing plants.",
                                "extraction_guideline": "Compute weighted average base industrial energy rate excluding temporary fuel surcharges.",
                                "applicable_nic_codes": ["C", "*"]
                            },
                            {
                                "metric_code": "UTL-POW-003",
                                "name": "Aggregate Technical & Commercial (AT&C) Loss",
                                "parameter_group": "Power Utility",
                                "sub_parameter": "Grid Reliability",
                                "definition": "Total technical transmission and distribution losses combined with commercial collection inefficiency expressed as a percentage.",
                                "unit": "%",
                                "scoring_type": "L",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 11.5,
                                "source_name": "Ministry of Power UDAY Portal & Power Finance Corporation (PFC)",
                                "source_url": "https://powermin.gov.in",
                                "source_type": "Govt Portal",
                                "reason_for_inclusion": "Low AT&C loss directly correlates with DISCOM financial stability and high quality of continuous power delivery.",
                                "extraction_guideline": "Extract annual AT&C loss percentage from official Ministry of Power DISCOM performance reports.",
                                "applicable_nic_codes": ["C", "*"]
                            },
                            {
                                "metric_code": "UTL-WAT-001",
                                "name": "Annual Extractable Groundwater Resource",
                                "parameter_group": "Water Resources",
                                "sub_parameter": "Groundwater Headroom",
                                "definition": "Dynamic annual extractable groundwater resource in Billion Cubic Metres (BCM) assessed by the Central Ground Water Board.",
                                "unit": "Billion Cubic Metres (BCM)",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 25.0,
                                "source_name": "Central Ground Water Board (CGWB) Dynamic Assessment",
                                "source_url": "https://cgwb.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Manufacturing plants requiring substantial process water depend on safe, sustainable groundwater headroom.",
                                "extraction_guideline": "Extract state dynamic replenishable extractable resource from CGWB annual assessment table.",
                                "applicable_nic_codes": ["C", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Sector Ecosystem",
                        "code": "MFG",
                        "parameters": [
                            {
                                "metric_code": "ASI-FAC-001",
                                "name": "Operating Working Factories (ASI 2023-24)",
                                "parameter_group": "Manufacturing Base",
                                "sub_parameter": "Factory Count",
                                "definition": "Total registered and operating factory units reported under the Annual Survey of Industries Vol I 2023-24.",
                                "unit": "Count",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 28000.0,
                                "source_name": "Ministry of Statistics and Programme Implementation (MoSPI) ASI Vol I",
                                "source_url": "https://www.mospi.gov.in",
                                "source_type": "Census / Official Survey",
                                "reason_for_inclusion": "Signifies critical mass of formal industrial operations, robust supplier density, and technical support services.",
                                "extraction_guideline": "Extract total operating factories from ASI Vol I 2023-24 Table 1 Statement.",
                                "applicable_nic_codes": ["C", "*"]
                            },
                            {
                                "metric_code": "ASI-CAP-001",
                                "name": "Invested Fixed Capital in Manufacturing",
                                "parameter_group": "Manufacturing Base",
                                "sub_parameter": "Capital Investment",
                                "definition": "Total invested fixed capital in plant, machinery, and factory assets expressed in Crore INR.",
                                "unit": "Rs. Crore",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 850000.0,
                                "source_name": "MoSPI ASI Vol I 2023-24 Table 1",
                                "source_url": "https://www.mospi.gov.in",
                                "source_type": "Census / Official Survey",
                                "reason_for_inclusion": "Reflects modernization, capital deepening, and scale of industrial commitments.",
                                "extraction_guideline": "Extract fixed capital value from ASI Table 1 column (Fixed Capital Rs. Lakh converted to Crore).",
                                "applicable_nic_codes": ["C", "*"]
                            },
                            {
                                "metric_code": "ASI-OUT-001",
                                "name": "Gross Value of Industrial Output",
                                "parameter_group": "Manufacturing Base",
                                "sub_parameter": "Output Scale",
                                "definition": "Total gross economic value of industrial output produced by working factories in Crore INR.",
                                "unit": "Rs. Crore",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 1500000.0,
                                "source_name": "MoSPI ASI Vol I 2023-24 Table 2",
                                "source_url": "https://www.mospi.gov.in",
                                "source_type": "Census / Official Survey",
                                "reason_for_inclusion": "Demonstrates product market absorption, turnover velocity, and industrial output vitality.",
                                "extraction_guideline": "Extract gross output in Crore INR from ASI Vol I Table 2.",
                                "applicable_nic_codes": ["C", "*"]
                            },
                            {
                                "metric_code": "MFG-CLU-001",
                                "name": "Dedicated Industrial Clusters & Vendor Depth",
                                "parameter_group": "Ecosystem Depth",
                                "sub_parameter": "Vendor Ecosystem",
                                "definition": "Qualitative maturity assessment of component suppliers, testing laboratories, and common tool rooms in proximity.",
                                "unit": "Score (0-10)",
                                "scoring_type": "QUAL",
                                "geography_level": "Both",
                                "default_weight": 0.0,
                                "reference_value": 10.0,
                                "source_name": "DPIIT Industrial Park Rating System (IPRS) Report",
                                "source_url": "https://brap.dpiit.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Mature vendor ecosystems eliminate supply-chain bottlenecks and enable just-in-time component sourcing.",
                                "extraction_guideline": "Assess cluster rating from DPIIT IPRS framework across internal infrastructure and external connectivity.",
                                "applicable_nic_codes": ["C", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Manpower Ecosystem",
                        "code": "MAN",
                        "parameters": [
                            {
                                "metric_code": "MAN-SKI-001",
                                "name": "Annual Technical ITI & Polytechnic Graduates",
                                "parameter_group": "Skill Supply",
                                "sub_parameter": "Technical Workforce",
                                "definition": "Total number of students graduating annually from state-approved ITIs, polytechnics, and diploma engineering institutes.",
                                "unit": "Graduates / Year",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 85000.0,
                                "source_name": "AICTE & Directorate General of Training (DGT)",
                                "source_url": "https://www.aicte-india.org",
                                "source_type": "Govt Portal",
                                "reason_for_inclusion": "Provides a sustainable pipeline of skilled shopfloor technicians, operators, and maintenance staff.",
                                "extraction_guideline": "Aggregate annual pass-out numbers from AICTE and DGT state-wise intake tables.",
                                "applicable_nic_codes": ["C", "*"]
                            },
                            {
                                "metric_code": "MAN-WAG-001",
                                "name": "Average Statutory Minimum Daily Wage for Skilled Workers",
                                "parameter_group": "Labor Economics",
                                "sub_parameter": "Wage Rates",
                                "definition": "Statutory minimum daily wage rate prescribed by the state labor department for skilled industrial workers.",
                                "unit": "Rs. per Day",
                                "scoring_type": "L",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 450.0,
                                "source_name": "Labour Bureau Minimum Wages Notification",
                                "source_url": "https://labourbureau.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Direct baseline determinant of operating labor expenses across heavy and light manufacturing plants.",
                                "extraction_guideline": "Extract notified skilled industrial worker minimum wage rate from official state wage notifications.",
                                "applicable_nic_codes": ["C", "*"]
                            },
                            {
                                "metric_code": "MAN-REL-001",
                                "name": "Industrial Relations Stability & Dispute Track Record",
                                "parameter_group": "Labor Climate",
                                "sub_parameter": "Labor Harmony",
                                "definition": "Index evaluating incidence of strikes, lockouts, and mandatory conciliation turnaround time in days.",
                                "unit": "Score (0-10)",
                                "scoring_type": "QUAL",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 10.0,
                                "source_name": "Ministry of Labour and Employment Annual Survey",
                                "source_url": "https://labour.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Stable industrial relations mitigate risks of plant shutdowns, trade union unrest, and production interruptions.",
                                "extraction_guideline": "Evaluate ratio of man-days lost to total industrial workforce from Labour Ministry tables.",
                                "applicable_nic_codes": ["C", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Regulatory & Approvals",
                        "code": "REG",
                        "parameters": [
                            {
                                "metric_code": "REG-SWS-001",
                                "name": "Statutory Single-Window Clearance Turnaround",
                                "parameter_group": "Ease of Doing Business",
                                "sub_parameter": "Statutory Clearances",
                                "definition": "Average calendar days taken to obtain consolidated pre-establishment approvals via the state single-window portal.",
                                "unit": "Calendar Days",
                                "scoring_type": "L",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 30.0,
                                "source_name": "National Single Window System (NSWS) / DPIIT",
                                "source_url": "https://www.nsws.gov.in",
                                "source_type": "Govt Portal",
                                "reason_for_inclusion": "Shorter approval turnaround directly compresses commercial construction lead time and mitigates project cost overruns.",
                                "extraction_guideline": "Calculate average statutory turnaround days across factory license, fire NOC, and building approval.",
                                "applicable_nic_codes": ["C", "*"]
                            },
                            {
                                "metric_code": "REG-EOD-001",
                                "name": "Business Reforms Action Plan (BRAP) Compliance",
                                "parameter_group": "Regulatory Reform",
                                "sub_parameter": "BRAP Rating",
                                "definition": "State compliance percentage under DPIIT Business Reforms Action Plan assessment framework.",
                                "unit": "%",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 98.0,
                                "source_name": "DPIIT Business Reforms Action Plan Assessment",
                                "source_url": "https://brap.dpiit.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Demonstrates government proactiveness, transparent digital inspections, and streamlined compliance.",
                                "extraction_guideline": "Extract official top-achiever implementation score from latest DPIIT BRAP release.",
                                "applicable_nic_codes": ["C", "*"]
                            },
                            {
                                "metric_code": "REG-LAN-001",
                                "name": "GIS-Mapped Industrial Land Bank Availability",
                                "parameter_group": "Land Procurement",
                                "sub_parameter": "Plot Availability",
                                "definition": "Maturity score of demarcated, encumbrance-free industrial plots mapped on the India Industrial Land Bank (IILB) portal.",
                                "unit": "Score (0-10)",
                                "scoring_type": "QUAL",
                                "geography_level": "Both",
                                "default_weight": 0.0,
                                "reference_value": 10.0,
                                "source_name": "India Industrial Land Bank (IILB) DPIIT",
                                "source_url": "https://indiaindustriallandbank.gov.in",
                                "source_type": "Govt Portal",
                                "reason_for_inclusion": "Immediate availability of government-acquired land with statutory zoning eliminates title litigation risks.",
                                "extraction_guideline": "Assess acreage of available contiguous plots with clear trunk utility infrastructure from IILB.",
                                "applicable_nic_codes": ["C", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Incentives & Subsidies",
                        "code": "INC",
                        "parameters": [
                            {
                                "metric_code": "INC-CAP-001",
                                "name": "Capital Investment Subsidy on Eligible Fixed Assets",
                                "parameter_group": "Fiscal Policy",
                                "sub_parameter": "Capex Subsidy",
                                "definition": "Government capital grant percentage reimbursed on qualified plant, machinery, and civil structures for large industrial projects.",
                                "unit": "%",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 25.0,
                                "source_name": "State Industrial Policy (2020-2029)",
                                "source_url": "https://www.investindia.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Substantially enhances upfront project internal rate of return (IRR) and lowers debt service burden.",
                                "extraction_guideline": "Review notified state industrial policy scheme for standard large/mega manufacturing units.",
                                "applicable_nic_codes": ["C", "*"]
                            },
                            {
                                "metric_code": "INC-TAX-001",
                                "name": "Net State GST (SGST) Reimbursement Duration",
                                "parameter_group": "Fiscal Policy",
                                "sub_parameter": "Tax Reimbursement",
                                "definition": "Maximum tenure in years during which eligible net SGST paid on intra-state sales is reimbursed to the unit.",
                                "unit": "Years",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 10.0,
                                "source_name": "State Industrial Incentives Gazette",
                                "source_url": "https://www.investindia.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Provides recurring cash-flow buffer during initial operational ramp-up phase.",
                                "extraction_guideline": "Extract SGST incentive duration clause from current state industrial policy document.",
                                "applicable_nic_codes": ["C", "*"]
                            }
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
                            {
                                "metric_code": "EDU-UNI-001",
                                "name": "Total Recognized Universities & Higher Ed Institutes",
                                "parameter_group": "Higher Education Base",
                                "sub_parameter": "University Count",
                                "definition": "Count of Central, State, Deemed, and Private Universities recognized by the University Grants Commission.",
                                "unit": "Count",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 85.0,
                                "source_name": "All India Survey on Higher Education (AISHE)",
                                "source_url": "https://aishe.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Indicates regional academic stature, competitive peer institutions, and collaboration opportunities.",
                                "extraction_guideline": "Extract total university count from official AISHE annual statistical tables.",
                                "applicable_nic_codes": ["85", "Q", "*"]
                            },
                            {
                                "metric_code": "EDU-ENR-001",
                                "name": "Gross Higher Education Student Enrollment",
                                "parameter_group": "Student Population",
                                "sub_parameter": "Enrollment Scale",
                                "definition": "Total student enrollment across undergraduate, postgraduate, and diploma programs in Lakhs.",
                                "unit": "Lakh Students",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 32.0,
                                "source_name": "AISHE Statistical Report 2022-23",
                                "source_url": "https://aishe.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Ensures immediate catchment market of eligible applicants for prospective educational institutions.",
                                "extraction_guideline": "Extract total student enrolment from AISHE state chapter tables.",
                                "applicable_nic_codes": ["85", "Q", "*"]
                            },
                            {
                                "metric_code": "EDU-NAAC-001",
                                "name": "Percentage of NAAC / NBA Accredited Institutions",
                                "parameter_group": "Academic Quality",
                                "sub_parameter": "Accreditation Share",
                                "definition": "Percentage of higher educational institutions in the state holding valid NAAC or NBA quality accreditation.",
                                "unit": "%",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 65.0,
                                "source_name": "National Assessment and Accreditation Council (NAAC)",
                                "source_url": "https://www.naac.gov.in",
                                "source_type": "Govt Portal",
                                "reason_for_inclusion": "Reflects adherence to high educational and pedagogical standards in the location.",
                                "extraction_guideline": "Calculate accredited colleges divided by total eligible colleges in state.",
                                "applicable_nic_codes": ["85", "Q", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Faculty & Talent",
                        "code": "TAL",
                        "parameters": [
                            {
                                "metric_code": "EDU-FAC-001",
                                "name": "Student to Qualified Faculty Ratio",
                                "parameter_group": "Teaching Quality",
                                "sub_parameter": "Student Faculty Ratio",
                                "definition": "Average ratio of enrolled students to full-time qualified teaching faculty in colleges.",
                                "unit": "Ratio",
                                "scoring_type": "L",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 18.0,
                                "source_name": "UGC & AISHE Statistical Digest",
                                "source_url": "https://aishe.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Lower ratios guarantee superior classroom attention and personalized mentorship.",
                                "extraction_guideline": "Divide total enrolled students by total regular faculty from AISHE state summary.",
                                "applicable_nic_codes": ["85", "Q", "*"]
                            },
                            {
                                "metric_code": "EDU-PHD-001",
                                "name": "Doctoral PhD Scholars Produced Annually",
                                "parameter_group": "Research Output",
                                "sub_parameter": "Doctoral Intake",
                                "definition": "Annual number of doctoral degrees awarded across science, humanities, and engineering faculties.",
                                "unit": "Scholars / Year",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 3500.0,
                                "source_name": "UGC Annual Statistical Report",
                                "source_url": "https://www.ugc.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Supplies experienced faculty and principal investigators for funded research projects.",
                                "extraction_guideline": "Extract PhD awards from UGC higher education statistical yearbook.",
                                "applicable_nic_codes": ["85", "Q", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Connectivity & Social Infrastructure",
                        "code": "SOC",
                        "parameters": [
                            {
                                "metric_code": "EDU-AIR-001",
                                "name": "Distance to Commercial Airport for Outstation Students",
                                "parameter_group": "Accessibility",
                                "sub_parameter": "Air Access",
                                "definition": "Distance in kilometers to the nearest commercial domestic/international airport.",
                                "unit": "km",
                                "scoring_type": "L",
                                "geography_level": "Both",
                                "default_weight": 0.0,
                                "reference_value": 35.0,
                                "source_name": "Airports Authority of India (AAI)",
                                "source_url": "https://www.aai.aero",
                                "source_type": "Govt Portal",
                                "reason_for_inclusion": "Attracts outstation and international students who require reliable flight transit.",
                                "extraction_guideline": "Measure road transit distance from campus location to nearest airport.",
                                "applicable_nic_codes": ["85", "Q", "*"]
                            },
                            {
                                "metric_code": "EDU-BRO-001",
                                "name": "Fiber High-Speed Internet Penetration",
                                "parameter_group": "Digital Access",
                                "sub_parameter": "Broadband Penetration",
                                "definition": "Percentage of educational and commercial zones equipped with high-speed FTTH broadband.",
                                "unit": "%",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 90.0,
                                "source_name": "Telecom Regulatory Authority of India (TRAI)",
                                "source_url": "https://www.trai.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Vital for digital libraries, hybrid lectures, research databases, and administrative operations.",
                                "extraction_guideline": "Extract state wireline broadband penetration statistics from quarterly TRAI report.",
                                "applicable_nic_codes": ["85", "Q", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Regulatory & Policy Support",
                        "code": "POL",
                        "parameters": [
                            {
                                "metric_code": "EDU-REG-001",
                                "name": "Private University Fast-Track Bill Approval Days",
                                "parameter_group": "Statutory Approvals",
                                "sub_parameter": "University Chartering",
                                "definition": "Average timeline in days taken for legislative chartering and gazette notification of private university statutes.",
                                "unit": "Calendar Days",
                                "scoring_type": "L",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 45.0,
                                "source_name": "State Directorate of Higher Education",
                                "source_url": "Source URL unavailable / needs verification",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Enables new private higher education initiatives to establish legally without administrative holdups.",
                                "extraction_guideline": "Review state statutory timeline guidelines for processing sponsoring body private university bills.",
                                "applicable_nic_codes": ["85", "Q", "*"]
                            },
                            {
                                "metric_code": "EDU-INC-001",
                                "name": "Institutional Land Allotment Concession Support",
                                "parameter_group": "Fiscal & Land Policy",
                                "sub_parameter": "Institutional Land Allotment",
                                "definition": "Policy rating of state concessions, lease terms, and institutional reserve land allocations.",
                                "unit": "Score (0-10)",
                                "scoring_type": "QUAL",
                                "geography_level": "Both",
                                "default_weight": 0.0,
                                "reference_value": 10.0,
                                "source_name": "State Industrial Development Corporation (SIDC) Land Regulations",
                                "source_url": "Source URL unavailable / needs verification",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Substantially lowers initial capital land acquisition costs for university campuses.",
                                "extraction_guideline": "Review state industrial & social infrastructure land allotment manual for institutional concessions.",
                                "applicable_nic_codes": ["85", "Q", "*"]
                            }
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
                            {
                                "metric_code": "HLT-BED-001",
                                "name": "Hospital Beds per Lakh Population",
                                "parameter_group": "Capacity",
                                "sub_parameter": "Bed Density",
                                "definition": "Total public and private registered hospital beds per 100,000 population.",
                                "unit": "Beds / Lakh",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 220.0,
                                "source_name": "National Health Profile (NHP) / MoHFW",
                                "source_url": "https://www.mohfw.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Indicates baseline clinical capacity and highlights under-served districts ripe for expansion.",
                                "extraction_guideline": "Extract hospital bed statistics from latest National Health Profile state tables.",
                                "applicable_nic_codes": ["86", "R", "*"]
                            },
                            {
                                "metric_code": "HLT-DOC-001",
                                "name": "Registered Allopathic Doctors per 10,000 Population",
                                "parameter_group": "Clinical Talent",
                                "sub_parameter": "Physician Density",
                                "definition": "Count of registered medical practitioners holding MBBS or higher qualifications per 10,000 residents.",
                                "unit": "Doctors / 10k",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 12.0,
                                "source_name": "National Medical Commission (NMC)",
                                "source_url": "https://www.nmc.org.in",
                                "source_type": "Govt Portal",
                                "reason_for_inclusion": "Clinical specialists and resident physicians are the backbone of hospitals and diagnostic clinics.",
                                "extraction_guideline": "Extract state-wise doctor registration registry numbers from NMC annual summary.",
                                "applicable_nic_codes": ["86", "R", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Critical Utilities & Safety",
                        "code": "UTL",
                        "parameters": [
                            {
                                "metric_code": "HLT-POW-001",
                                "name": "Healthcare Facility Dedicated Dual-Feeder Power Reliability",
                                "parameter_group": "Utilities",
                                "sub_parameter": "Critical Power",
                                "definition": "Availability of dedicated express power feeders for hospital ICU and operating theater complexes.",
                                "unit": "Score (0-10)",
                                "scoring_type": "QUAL",
                                "geography_level": "Both",
                                "default_weight": 0.0,
                                "reference_value": 10.0,
                                "source_name": "State Electricity Distribution Companies (DISCOMs)",
                                "source_url": "https://powermin.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Hospitals require uninterrupted electricity without voltage sag to protect life-saving equipment.",
                                "extraction_guideline": "Assess availability of dual independent 11kV/33kV feeder lines from local DISCOM standards.",
                                "applicable_nic_codes": ["86", "R", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Connectivity & Emergency Response",
                        "code": "EMG",
                        "parameters": [
                            {
                                "metric_code": "HLT-AMB-001",
                                "name": "Average Emergency Ambulance Response Time",
                                "parameter_group": "Emergency Logistics",
                                "sub_parameter": "Response Time",
                                "definition": "Average time in minutes from call dispatch to ambulance arrival at the incident site.",
                                "unit": "Minutes",
                                "scoring_type": "L",
                                "geography_level": "District",
                                "default_weight": 0.0,
                                "reference_value": 15.0,
                                "source_name": "National Health Mission 108 Emergency Response System",
                                "source_url": "https://nhm.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Rapid patient transport within the golden hour dramatically improves emergency medical outcomes.",
                                "extraction_guideline": "Extract published 108/102 emergency response metrics from state health department audits.",
                                "applicable_nic_codes": ["86", "R", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Government Subsidies & Approvals",
                        "code": "GOV",
                        "parameters": [
                            {
                                "metric_code": "HLT-VGF-001",
                                "name": "Viability Gap Funding (VGF) for Multi-Speciality Hospitals",
                                "parameter_group": "Incentives",
                                "sub_parameter": "Capex Grant",
                                "definition": "Percentage capital subsidy offered by state/central governments for establishing hospitals in Tier-2/3 towns.",
                                "unit": "%",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 30.0,
                                "source_name": "Ministry of Finance Infrastructure VGF Scheme",
                                "source_url": "https://www.pppinindia.gov.in",
                                "source_type": "Govt Portal",
                                "reason_for_inclusion": "Improves economic viability of tertiary care healthcare investments in underserved regions.",
                                "extraction_guideline": "Review notified PPP VGF subsidy scheme percentage from state health policy.",
                                "applicable_nic_codes": ["86", "R", "*"]
                            }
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
                            {
                                "metric_code": "IT-COM-001",
                                "name": "Registered IT / ITES & Software Exporting Units",
                                "parameter_group": "Tech Base",
                                "sub_parameter": "Company Count",
                                "definition": "Total registered IT, ITES, and SaaS exporting companies active in the state.",
                                "unit": "Companies",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 4500.0,
                                "source_name": "Software Technology Parks of India (STPI) & NASSCOM",
                                "source_url": "https://www.stpi.in",
                                "source_type": "Govt Portal",
                                "reason_for_inclusion": "Indicates tech agglomeration economies, peer networks, and enterprise client proximity.",
                                "extraction_guideline": "Extract registered units from STPI annual statistical directory.",
                                "applicable_nic_codes": ["62", "63", "K", "*"]
                            },
                            {
                                "metric_code": "IT-SEZ-001",
                                "name": "Operational IT SEZ & Grade-A Tech Parks Space",
                                "parameter_group": "Real Estate",
                                "sub_parameter": "Commercial Stock",
                                "definition": "Total operational Grade-A IT SEZ and commercial office stock in Million Sq Ft.",
                                "unit": "Million Sq Ft",
                                "scoring_type": "H",
                                "geography_level": "Both",
                                "default_weight": 0.0,
                                "reference_value": 65.0,
                                "source_name": "Ministry of Commerce & Industry SEZ Division",
                                "source_url": "https://sezindia.nic.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Ready commercial office space ensures rapid operational deployment for IT teams.",
                                "extraction_guideline": "Sum certified operational built-up IT SEZ space from Department of Commerce data.",
                                "applicable_nic_codes": ["62", "63", "K", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Engineering & Tech Talent",
                        "code": "TAL",
                        "parameters": [
                            {
                                "metric_code": "IT-ENG-001",
                                "name": "Annual Computer Science & IT Engineering Graduates",
                                "parameter_group": "Talent Pipeline",
                                "sub_parameter": "Engineering Talent",
                                "definition": "Total B.Tech/B.E., M.Tech, and MCA graduates passing out annually from AICTE-approved colleges.",
                                "unit": "Graduates / Year",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 65000.0,
                                "source_name": "All India Council for Technical Education (AICTE)",
                                "source_url": "https://www.aicte-india.org",
                                "source_type": "Govt Portal",
                                "reason_for_inclusion": "Provides a sustained, scalable pool of entry-level software developers, QA, and data engineers.",
                                "extraction_guideline": "Extract CS/IT intake and completion data from AICTE state-wise dashboard.",
                                "applicable_nic_codes": ["62", "63", "K", "*"]
                            },
                            {
                                "metric_code": "IT-ATT-001",
                                "name": "Tech Talent Annual Attrition Rate",
                                "parameter_group": "Retention",
                                "sub_parameter": "Attrition Rate",
                                "definition": "Annual voluntary employee attrition percentage observed across regional technology centers.",
                                "unit": "%",
                                "scoring_type": "L",
                                "geography_level": "Both",
                                "default_weight": 0.0,
                                "reference_value": 14.0,
                                "source_name": "NASSCOM State IT Workforce Analytics",
                                "source_url": "https://nasscom.in",
                                "source_type": "Industry Body Survey",
                                "reason_for_inclusion": "Lower turnover minimizes re-hiring expenses, onboarding lag, and institutional knowledge loss.",
                                "extraction_guideline": "Extract annual regional IT attrition benchmark from NASSCOM talent study.",
                                "applicable_nic_codes": ["62", "63", "K", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Power & Connectivity",
                        "code": "INF",
                        "parameters": [
                            {
                                "metric_code": "IT-POW-001",
                                "name": "Dual-Grid Power Feeder Uptime for Data Centers",
                                "parameter_group": "Power Quality",
                                "sub_parameter": "Uptime",
                                "definition": "Measured annual electrical grid reliability and uptime for designated enterprise data center zones.",
                                "unit": "%",
                                "scoring_type": "H",
                                "geography_level": "Both",
                                "default_weight": 0.0,
                                "reference_value": 99.99,
                                "source_name": "State Electricity Distribution Companies (DISCOMs)",
                                "source_url": "https://powermin.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Mission-critical computing infrastructure requires 99.99% continuous power reliability.",
                                "extraction_guideline": "Extract published feeder SAIDI/SAIFI uptime figures from DISCOM data center service orders.",
                                "applicable_nic_codes": ["62", "63", "K", "*"]
                            },
                            {
                                "metric_code": "IT-AIR-001",
                                "name": "Distance to International Airport with Direct Tech Hub Flights",
                                "parameter_group": "Global Mobility",
                                "sub_parameter": "Airport Distance",
                                "definition": "Road distance in kilometers to the nearest international airport operating regular non-stop services to major business hubs.",
                                "unit": "km",
                                "scoring_type": "L",
                                "geography_level": "Both",
                                "default_weight": 0.0,
                                "reference_value": 25.0,
                                "source_name": "Airports Authority of India (AAI)",
                                "source_url": "https://www.aai.aero",
                                "source_type": "Govt Portal",
                                "reason_for_inclusion": "Executive mobility and international client travel are essential for global tech operations.",
                                "extraction_guideline": "Compute highway road distance from IT park cluster to the international terminal.",
                                "applicable_nic_codes": ["62", "63", "K", "*"]
                            }
                        ]
                    },
                    {
                        "name": "State IT Policy & Fiscal Support",
                        "code": "POL",
                        "parameters": [
                            {
                                "metric_code": "IT-SUB-001",
                                "name": "Power Tariff Concession for IT Parks & Data Centers",
                                "parameter_group": "Fiscal Incentives",
                                "sub_parameter": "Electricity Subsidy",
                                "definition": "Statutory tariff concession in INR per kWh provided to recognized IT/ITES/Data Center units.",
                                "unit": "Rs. per kWh",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 2.0,
                                "source_name": "State Data Center & IT Policy",
                                "source_url": "https://www.investindia.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Significantly curbs operating power overheads for power-intensive IT computing operations.",
                                "extraction_guideline": "Review effective state IT policy tariff discount clauses.",
                                "applicable_nic_codes": ["62", "63", "K", "*"]
                            }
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
                            {
                                "metric_code": "LOG-DFC-001",
                                "name": "Distance to Dedicated Freight Corridor (DFC) Yard",
                                "parameter_group": "Freight Corridor",
                                "sub_parameter": "DFC Proximity",
                                "definition": "Distance in kilometers to the nearest operational Dedicated Freight Corridor rail yard or loading terminal.",
                                "unit": "km",
                                "scoring_type": "L",
                                "geography_level": "Both",
                                "default_weight": 0.0,
                                "reference_value": 20.0,
                                "source_name": "DFCCIL Railway Freight Network Map",
                                "source_url": "https://dfccil.com",
                                "source_type": "Govt Portal",
                                "reason_for_inclusion": "Direct proximity enables high-speed rail container transportation with heavy axle loads.",
                                "extraction_guideline": "Road transit distance from warehouse hub to DFC freight terminal.",
                                "applicable_nic_codes": ["49", "50", "51", "52", "53", "H", "*"]
                            },
                            {
                                "metric_code": "LOG-ICD-001",
                                "name": "Operational Multi-Modal Logistics Parks (MMLP) & ICDs",
                                "parameter_group": "Hub Capacity",
                                "sub_parameter": "MMLP Count",
                                "definition": "Number of operational Multi-Modal Logistics Parks and Inland Container Depots within the regional economic zone.",
                                "unit": "Count",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 15.0,
                                "source_name": "Ministry of Road Transport and Highways (MoRTH) Logistics Division",
                                "source_url": "https://morth.nic.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Availability of customs clearance and multi-modal switching yards accelerates cargo distribution.",
                                "extraction_guideline": "Count recognized MMLP and ICD facilities operating in the state.",
                                "applicable_nic_codes": ["49", "52", "H", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Warehousing & Supply Chain Assets",
                        "code": "WAR",
                        "parameters": [
                            {
                                "metric_code": "LOG-GRD-001",
                                "name": "Grade-A Automated Warehousing Stock Available",
                                "parameter_group": "Warehouse Assets",
                                "sub_parameter": "Grade-A Stock",
                                "definition": "Total operational Grade-A compliant warehousing floor space in Million Sq Ft.",
                                "unit": "Million Sq Ft",
                                "scoring_type": "H",
                                "geography_level": "Both",
                                "default_weight": 0.0,
                                "reference_value": 25.0,
                                "source_name": "Logistics Ease Across Different States (LEADS) Report",
                                "source_url": "https://dpiit.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Grade-A facilities with automated sortation and high plinth heights ensure high throughput operations.",
                                "extraction_guideline": "Extract audited Grade-A warehousing stock figures from official LEADS reports.",
                                "applicable_nic_codes": ["52", "H", "*"]
                            },
                            {
                                "metric_code": "LOG-CLD-001",
                                "name": "Cold Chain Storage Infrastructure Capacity",
                                "parameter_group": "Cold Chain",
                                "sub_parameter": "Cold Storage Capacity",
                                "definition": "Certified temperature-controlled cold storage capacity in Thousand Metric Tonnes (MT).",
                                "unit": "Thousand MT",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 350.0,
                                "source_name": "National Centre for Cold-chain Development (NCCD)",
                                "source_url": "https://nccd.gov.in",
                                "source_type": "Govt Portal",
                                "reason_for_inclusion": "Critical for pharmaceutical, perishable food, and chemical cold chain distribution integrity.",
                                "extraction_guideline": "Extract sanctioned cold storage capacity numbers from NCCD database.",
                                "applicable_nic_codes": ["52", "H", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Turnaround & Operating Efficiency",
                        "code": "EFF",
                        "parameters": [
                            {
                                "metric_code": "LOG-TRN-001",
                                "name": "Average Freight Terminal Gate Turnaround Time",
                                "parameter_group": "Efficiency",
                                "sub_parameter": "Turnaround Time",
                                "definition": "Average total dwelling and turnaround hours for freight trucks at logistics terminals and port gates.",
                                "unit": "Hours",
                                "scoring_type": "L",
                                "geography_level": "Both",
                                "default_weight": 0.0,
                                "reference_value": 18.0,
                                "source_name": "DPIIT LEADS Logistics Performance Assessment",
                                "source_url": "https://dpiit.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Shorter truck turnaround times maximize fleet utilization and eliminate detention surcharges.",
                                "extraction_guideline": "Extract dwell and gate turnaround hours from DPIIT LEADS assessment.",
                                "applicable_nic_codes": ["49", "52", "H", "*"]
                            }
                        ]
                    },
                    {
                        "name": "Policy & Capital Support",
                        "code": "POL",
                        "parameters": [
                            {
                                "metric_code": "LOG-CAP-001",
                                "name": "Capital Subsidy for Logistics Park Infrastructure",
                                "parameter_group": "Incentives",
                                "sub_parameter": "Park Subsidy",
                                "definition": "State capital subsidy percentage reimbursable on eligible civil and internal infrastructure costs for logistics parks.",
                                "unit": "%",
                                "scoring_type": "H",
                                "geography_level": "State",
                                "default_weight": 0.0,
                                "reference_value": 20.0,
                                "source_name": "State Logistics & Warehousing Policy",
                                "source_url": "https://www.investindia.gov.in",
                                "source_type": "Govt Report / Policy",
                                "reason_for_inclusion": "Provides financial incentives that offset land development and warehouse construction costs.",
                                "extraction_guideline": "Extract capital subsidy ceiling and percentage from state logistics policy gazette.",
                                "applicable_nic_codes": ["52", "H", "*"]
                            }
                        ]
                    }
                ]
            }
        }
    }
    target = Path("config/parameter_registry.yaml")
    with open(target, "w", encoding="utf-8") as f:
        yaml.dump(registry, f, sort_keys=False, allow_unicode=True, width=120)
    print("Enriched parameter registry generated at:", target)

if __name__ == "__main__":
    generate()
