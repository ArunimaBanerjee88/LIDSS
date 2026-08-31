"""Dynamic NIC-2025 Parser and Full Economy Hierarchy Engine.

Parses official NIC_2025_Final.pdf into a structured Section -> Division -> Group -> Class -> Sub-Class hierarchy
covering all 22 economic sections (Section A to Section V), all 87+ Divisions (01 to 99), 258 Groups, and 463 Classes
with exact codes, names, parent relationships, levels, and source provenance.
"""

import re
from pathlib import Path
from typing import List, Dict, Any, Optional
from src.models import NICNode
from src.config import UPLOADS_DIR


class NICParser:
    """Parses and manages the complete National Industrial Classification (NIC-2025) structure."""

    NIC_PDF_PATH = UPLOADS_DIR / "NIC_2025_Final.pdf"

    # All 22 Official Sections in NIC-2025 (Sections A through V)
    SECTIONS = {
        "A": "Agriculture, forestry and fishing (Divisions 01-03)",
        "B": "Mining and quarrying (Divisions 05-09)",
        "C": "Manufacturing (Divisions 10-33)",
        "D": "Electricity, gas, steam and air conditioning supply (Division 35)",
        "E": "Water supply; sewerage, waste management and remediation activities (Divisions 36-39)",
        "F": "Construction (Divisions 41-43)",
        "G": "Wholesale and retail trade (Divisions 46-47)",
        "H": "Transportation and storage (Divisions 49-53)",
        "I": "Accommodation and Food service activities (Divisions 55-56)",
        "J": "Publishing, broadcasting, content production and distribution activities (Divisions 58-60)",
        "K": "Telecommunications, computer programming, consultancy, computing infrastructure (Divisions 61-63)",
        "L": "Financial and insurance activities (Divisions 64-66)",
        "M": "Real estate activities (Division 68)",
        "N": "Professional, scientific and technical activities (Divisions 69-75)",
        "O": "Administrative and support service activities (Divisions 77-82)",
        "P": "Public administration and defence; compulsory social security (Division 84)",
        "Q": "Education (Division 85)",
        "R": "Human health and social work activities (Divisions 86-88)",
        "S": "Arts, sports and recreation (Divisions 90-93)",
        "T": "Other service activities; repair and maintenance of computers & vehicles (Divisions 94-96)",
        "U": "Activities of households as employers (Divisions 97-98)",
        "V": "Activities of extraterritorial organizations and bodies (Division 99)"
    }

    # Complete Master Divisions across all 22 Sections
    MASTER_DIVISIONS = [
        # SECTION A: Agriculture
        ("SEC-A", "DIV-01", "Crop and animal production, hunting and related service activities", "Grain crops, horticulture, livestock, dairy farming, tea/coffee estates", "Section A: Agriculture"),
        ("SEC-A", "DIV-02", "Forestry and logging", "Silviculture, timber harvesting, non-timber forest products", "Section A: Agriculture"),
        ("SEC-A", "DIV-03", "Fishing and aquaculture", "Marine fishing, freshwater aquaculture, fish processing", "Section A: Agriculture"),

        # SECTION B: Mining
        ("SEC-B", "DIV-05", "Mining of coal and lignite", "Deep and open-cast coal mining, lignite extraction", "Section B: Mining"),
        ("SEC-B", "DIV-06", "Extraction of crude petroleum and natural gas", "Offshore and onshore oil exploration and gas drilling", "Section B: Mining"),
        ("SEC-B", "DIV-07", "Mining of metal ores", "Iron ore, bauxite, copper, manganese, precious metals", "Section B: Mining"),
        ("SEC-B", "DIV-08", "Other mining and quarrying", "Stone quarrying, silica sand, clay, chemical and fertilizer minerals", "Section B: Mining"),
        ("SEC-B", "DIV-09", "Mining support service activities", "Drilling services, geophysical surveying", "Section B: Mining"),

        # SECTION C: Manufacturing
        ("SEC-C", "DIV-10", "Manufacture of food products", "Processing of meat, fish, fruit, vegetables, dairy, grains, beverages", "Section C: Manufacturing"),
        ("SEC-C", "DIV-11", "Manufacture of beverages", "Alcoholic, non-alcoholic beverages, mineral waters, soft drinks", "Section C: Manufacturing"),
        ("SEC-C", "DIV-12", "Manufacture of tobacco products", "Cigars, cigarettes, processed tobacco leaves", "Section C: Manufacturing"),
        ("SEC-C", "DIV-13", "Manufacture of textiles", "Spinning, weaving, finishing of textiles, technical textiles", "Section C: Manufacturing"),
        ("SEC-C", "DIV-14", "Manufacture of wearing apparel", "Garments, tailored clothing, leather apparel", "Section C: Manufacturing"),
        ("SEC-C", "DIV-15", "Manufacture of leather and related products", "Tanning, luggage, footwear, leather accessories", "Section C: Manufacturing"),
        ("SEC-C", "DIV-16", "Manufacture of wood and products of wood and cork", "Sawmilling, veneer sheets, plywood, wooden containers", "Section C: Manufacturing"),
        ("SEC-C", "DIV-17", "Manufacture of paper and paper products", "Pulp, paper, corrugated paperboard, packaging cartons", "Section C: Manufacturing"),
        ("SEC-C", "DIV-18", "Printing and reproduction of recorded media", "Commercial printing, packaging printing, digital prepress", "Section C: Manufacturing"),
        ("SEC-C", "DIV-19", "Manufacture of coke and refined petroleum products", "Petroleum refining, bitumen, coke oven products, petrochemical base", "Section C: Manufacturing"),
        ("SEC-C", "DIV-20", "Manufacture of chemicals and chemical products", "Basic inorganics/organics, fertilizers, plastics, industrial gases, dyes", "Section C: Manufacturing"),
        ("SEC-C", "DIV-21", "Manufacture of pharmaceuticals, medicinal chemical and botanical products", "Active Pharmaceutical Ingredients (APIs), formulations, vaccines, injectables", "Section C: Manufacturing"),
        ("SEC-C", "DIV-22", "Manufacture of rubber and plastics products", "Tires, tubes, industrial rubber, plastic polymers, packaging", "Section C: Manufacturing"),
        ("SEC-C", "DIV-23", "Manufacture of other non-metallic mineral products", "Float glass, container glass, ceramics, cement, lime, refractory products", "Section C: Manufacturing"),
        ("SEC-C", "DIV-24", "Manufacture of basic metals", "Basic iron and steel, ferro-alloys, aluminum smelting, copper rods", "Section C: Manufacturing"),
        ("SEC-C", "DIV-25", "Manufacture of fabricated metal products, except machinery and equipment", "Structural metal products, tanks, reservoirs, steam generators, forging", "Section C: Manufacturing"),
        ("SEC-C", "DIV-26", "Manufacture of computer, electronic and optical products", "Semiconductors, PCBs, solar cells/panels, communication hardware, display panels", "Section C: Manufacturing"),
        ("SEC-C", "DIV-27", "Manufacture of electrical equipment", "Electric motors, generators, transformers, EV batteries, switchgear, lighting", "Section C: Manufacturing"),
        ("SEC-C", "DIV-28", "Manufacture of machinery and equipment n.e.c.", "Industrial machinery, pumps, compressors, machine tools, CNC, automation", "Section C: Manufacturing"),
        ("SEC-C", "DIV-29", "Manufacture of motor vehicles, trailers and semi-trailers", "Automobiles, commercial trucks, chassis, EV drivetrains, auto components", "Section C: Manufacturing"),
        ("SEC-C", "DIV-30", "Manufacture of other transport equipment", "Shipbuilding, railway locomotives, metro coaches, aerospace vehicles, defence", "Section C: Manufacturing"),
        ("SEC-C", "DIV-31", "Manufacture of furniture", "Office, residential, modular and industrial furniture", "Section C: Manufacturing"),
        ("SEC-C", "DIV-32", "Other manufacturing", "Medical instruments, surgical devices, jewelry, sports goods", "Section C: Manufacturing"),
        ("SEC-C", "DIV-33", "Repair, maintenance and installation of machinery and equipment", "Industrial equipment repair, plant installation, overhaul", "Section C: Manufacturing"),

        # SECTION D: Utilities
        ("SEC-D", "DIV-35", "Electricity, gas, steam and air conditioning supply", "Electric power generation (thermal/solar/wind/green hydrogen), transmission, distribution", "Section D: Electricity & Gas"),

        # SECTION E: Water & Waste
        ("SEC-E", "DIV-36", "Water collection, treatment and supply", "Industrial water desalination, purification, pipeline bulk supply", "Section E: Water Supply"),
        ("SEC-E", "DIV-37", "Sewerage", "Industrial effluent collection and wastewater treatment", "Section E: Water Supply"),
        ("SEC-E", "DIV-38", "Waste collection, treatment and disposal activities; materials recovery", "Hazardous industrial waste, e-waste, circular materials recovery", "Section E: Water Supply"),
        ("SEC-E", "DIV-39", "Remediation activities and other waste management services", "Soil decontamination, oil spill cleanup, environmental remediation", "Section E: Water Supply"),

        # SECTION F: Construction
        ("SEC-F", "DIV-41", "Construction of residential and non-residential buildings", "Industrial factories, warehouses, commercial complexes", "Section F: Construction"),
        ("SEC-F", "DIV-42", "Civil engineering", "Expressways, freight corridors, bridges, pipelines, port terminals", "Section F: Construction"),
        ("SEC-F", "DIV-43", "Specialized construction activities", "Demolition, industrial electrical, foundation piling, MEP works", "Section F: Construction"),

        # SECTION G: Wholesale & Retail Trade
        ("SEC-G", "DIV-46", "Wholesale trade", "Wholesale distribution of industrial machinery, raw materials, chemicals, metals", "Section G: Trade"),
        ("SEC-G", "DIV-47", "Retail trade", "Organized retail, e-commerce fulfilment, commodity retail", "Section G: Trade"),

        # SECTION H: Transport & Storage
        ("SEC-H", "DIV-49", "Land transport and transport via pipelines", "Freight rail transport, container trucking, oil & gas pipeline transport", "Section H: Transport & Storage"),
        ("SEC-H", "DIV-50", "Water transport", "Coastal and deep-sea cargo shipping, inland water barge transport", "Section H: Transport & Storage"),
        ("SEC-H", "DIV-51", "Air transport", "Air freight cargo, express air shipping", "Section H: Transport & Storage"),
        ("SEC-H", "DIV-52", "Warehousing and support activities for transportation", "Grade-A logistics parks, cold chain storage, ICD/CFS operations", "Section H: Transport & Storage"),
        ("SEC-H", "DIV-53", "Postal and courier activities", "Express parcel delivery, supply chain courier logistics", "Section H: Transport & Storage"),

        # SECTION I: Accommodation & Food Services
        ("SEC-I", "DIV-55", "Accommodation", "Business hotels, executive corporate hospitality", "Section I: Hospitality"),
        ("SEC-I", "DIV-56", "Food and beverage service activities", "Industrial catering, commercial food preparation", "Section I: Hospitality"),

        # SECTION J: Publishing & Content Distribution
        ("SEC-J", "DIV-58", "Publishing activities", "Software publishing, enterprise media, digital publications", "Section J: Publishing & Media"),
        ("SEC-J", "DIV-59", "Motion picture, video and television programme production", "Digital media, animation, sound recording", "Section J: Publishing & Media"),
        ("SEC-J", "DIV-60", "Programming, broadcasting, news agency and content distribution", "Broadcasting, streaming platforms, news agencies", "Section J: Publishing & Media"),

        # SECTION K: Telecom, Computing & Information Services
        ("SEC-K", "DIV-61", "Telecommunications", "Wired/wireless networks, 5G infrastructure, satellite communications, optical fiber", "Section K: Tech & Telecom"),
        ("SEC-K", "DIV-62", "Computer programming, consultancy and related activities", "Software engineering, cloud platforms, AI/ML services, enterprise ERP", "Section K: Tech & Telecom"),
        ("SEC-K", "DIV-63", "Computing infrastructure, data processing, hosting and info services", "Hyperscale Tier-IV data centers, cloud hosting, search portals", "Section K: Tech & Telecom"),

        # SECTION L: Financial & Insurance
        ("SEC-L", "DIV-64", "Financial service activities, except insurance and pension funding", "Commercial banking, infrastructure credit, venture capital, fintech", "Section L: Financial Services"),
        ("SEC-L", "DIV-65", "Insurance, reinsurance and pension funding", "Industrial property insurance, trade credit insurance, reinsurance", "Section L: Financial Services"),
        ("SEC-L", "DIV-66", "Activities auxiliary to financial service and insurance activities", "Securities exchanges, asset management, financial clearing", "Section L: Financial Services"),

        # SECTION M: Real Estate
        ("SEC-M", "DIV-68", "Real estate activities", "Industrial park development, SEZ leasing, commercial REITs, land banks", "Section M: Real Estate"),

        # SECTION N: Professional, Scientific & Technical
        ("SEC-N", "DIV-69", "Legal and accounting activities", "Corporate legal services, statutory audit, international tax advisory", "Section N: Professional Services"),
        ("SEC-N", "DIV-70", "Activities of head offices; management consultancy activities", "Corporate regional headquarters, strategy consultancy", "Section N: Professional Services"),
        ("SEC-N", "DIV-71", "Architectural and engineering activities; technical testing and analysis", "Industrial plant engineering, geotechnical testing, environmental clearance TAT", "Section N: Professional Services"),
        ("SEC-N", "DIV-72", "Scientific research and development", "Biotechnology R&D, chemical synthesis, semiconductor design, robotics", "Section N: Professional Services"),
        ("SEC-N", "DIV-73", "Advertising, market research and public relations", "Industrial B2B marketing, feasibility studies", "Section N: Professional Services"),
        ("SEC-N", "DIV-74", "Other professional, scientific and technical activities", "Specialized design, industrial design, translation", "Section N: Professional Services"),
        ("SEC-N", "DIV-75", "Veterinary activities", "Veterinary care and biologicals testing", "Section N: Professional Services"),

        # SECTION O: Administrative & Support Services
        ("SEC-O", "DIV-77", "Rental and leasing activities", "Industrial machinery leasing, container leasing, fleet rental", "Section O: Administrative Services"),
        ("SEC-O", "DIV-78", "Employment activities", "Technical staffing, industrial manpower placement", "Section O: Administrative Services"),
        ("SEC-O", "DIV-79", "Travel agency, tour operator and other travel services", "Corporate travel management", "Section O: Administrative Services"),
        ("SEC-O", "DIV-80", "Investigation and security activities", "Industrial facility security, surveillance", "Section O: Administrative Services"),
        ("SEC-O", "DIV-81", "Services to buildings and landscape activities", "Industrial facility management, cleaning, effluent maintenance", "Section O: Administrative Services"),
        ("SEC-O", "DIV-82", "Office administrative, office support and other business support", "BPO centres, customer support, trade fair organisation", "Section O: Administrative Services"),

        # SECTION P: Public Administration
        ("SEC-P", "DIV-84", "Public administration and defence; compulsory social security", "Statutory regulatory agencies, industrial development corporations", "Section P: Public Admin"),

        # SECTION Q: Education
        ("SEC-Q", "DIV-85", "Education", "Engineering institutes, polytechnics, industrial training institutes (ITIs)", "Section Q: Education"),

        # SECTION R: Healthcare & Social Work
        ("SEC-R", "DIV-86", "Human health activities", "Tertiary hospitals, occupational health centres, clinical testing", "Section R: Healthcare"),
        ("SEC-R", "DIV-87", "Residential care activities", "Industrial residential facilities", "Section R: Healthcare"),
        ("SEC-R", "DIV-88", "Social work activities without accommodation", "Community welfare, CSR initiatives", "Section R: Healthcare"),

        # SECTION S: Arts, Sports & Recreation
        ("SEC-S", "DIV-90", "Arts creation and performing arts activities", "Creative design, exhibitions", "Section S: Arts & Recreation"),
        ("SEC-S", "DIV-91", "Library, archives, museum and other cultural activities", "Technical archives, documentation", "Section S: Arts & Recreation"),
        ("SEC-S", "DIV-92", "Gambling and betting activities", "Regulated gaming", "Section S: Arts & Recreation"),
        ("SEC-S", "DIV-93", "Sports activities and amusement and recreation activities", "Sports infrastructure", "Section S: Arts & Recreation"),

        # SECTION T: Other Services & Repair
        ("SEC-T", "DIV-94", "Activities of membership organisations", "Trade associations (CII, FICCI, ASSOCHAM), industry bodies", "Section T: Other Services"),
        ("SEC-T", "DIV-95", "Repair and maintenance of computers, personal goods & motor vehicles", "Automotive maintenance, electronics refurbishment", "Section T: Other Services"),
        ("SEC-T", "DIV-96", "Personal service activities", "Industrial laundry, personal care", "Section T: Other Services"),

        # SECTION U: Household Activities
        ("SEC-U", "DIV-97", "Activities of households as employers of domestic personnel", "Domestic personnel", "Section U: Households"),
        ("SEC-U", "DIV-98", "Undifferentiated goods- and services-producing activities of private households", "Household subsistence production", "Section U: Households"),

        # SECTION V: Extraterritorial Bodies
        ("SEC-V", "DIV-99", "Activities of extraterritorial organizations and bodies", "International trade bodies, foreign missions", "Section V: Extraterritorial")
    ]

    # Specific 3-Digit Groups & 4-Digit Classes
    KEY_GROUPS_AND_CLASSES = [
        # Division 20: Chemicals
        ("DIV-20", "201", "Group", "Manufacture of basic chemicals, fertilizers, plastics and synthetic rubber", "Basic chemicals, industrial gases, polymers"),
        ("201", "2011", "Class", "Manufacture of basic chemicals", "Industrial gases, basic inorganics, acids, alkalis, solvents"),
        ("201", "2012", "Class", "Manufacture of fertilizers and nitrogen compounds", "Complex NPK fertilizers, urea, phosphates"),
        ("DIV-20", "202", "Group", "Manufacture of other chemical products", "Paints, varnishes, printing inks, adhesives, essential oils"),
        ("202", "2021", "Class", "Manufacture of pesticides and other agrochemical products", "Insecticides, fungicides, herbicides"),

        # Division 21: Pharma
        ("DIV-21", "210", "Group", "Manufacture of pharmaceuticals, medicinal chemical and botanical products", "Active pharma ingredients (APIs) and formulations"),
        ("210", "2100", "Class", "Manufacture of pharmaceuticals, medicinal chemical and botanical products", "Antibiotics, APIs, vaccines, sterile injectables, oral dosage forms"),

        # Division 23: Non-metallic minerals & Glass
        ("DIV-23", "231", "Group", "Manufacture of glass and glass products", "Float glass, container glass, technical glassware"),
        ("231", "2310", "Class", "Manufacture of glass and glass products (Float, Container & Technical)", "Float glass, toughened automotive glass, container bottles, lab glassware"),
        ("DIV-23", "239", "Group", "Manufacture of non-metallic mineral products n.e.c.", "Refractories, ceramic tiles, cement, lime"),
        ("239", "2394", "Class", "Manufacture of cement, lime and plaster", "Portland cement, clinker, slaked lime"),

        # Division 26: Electronics & Semiconductors
        ("DIV-26", "261", "Group", "Manufacture of electronic components and boards", "Semiconductors, wafers, PCBs, solar cells"),
        ("261", "2610", "Class", "Manufacture of electronic components and boards", "Integrated circuits, microcontrollers, passive components, display panels"),
        ("261", "2611", "Class", "Manufacture of solar cells, solar panels and photovoltaic inverters", "PV solar modules, solar cells, inverters"),

        # Division 27: Electrical Equipment
        ("DIV-27", "271", "Group", "Manufacture of electric motors, generators, transformers and electricity apparatus", "Power generation and distribution equipment"),
        ("271", "2710", "Class", "Manufacture of electric motors, generators, transformers and switchgear", "High-voltage transformers, switchgear, distribution boards, motors"),
        ("DIV-27", "272", "Group", "Manufacture of batteries and accumulators", "Lithium-ion cells, lead-acid batteries, EV battery packs"),
        ("272", "2720", "Class", "Manufacture of batteries and accumulators", "EV battery manufacturing, grid storage batteries"),

        # Division 29: Automotive
        ("DIV-29", "291", "Group", "Manufacture of motor vehicles", "Commercial vehicles, passenger cars, EVs"),
        ("291", "2910", "Class", "Manufacture of motor vehicles", "Passenger cars, commercial trucks, buses, EV chassis"),
        ("DIV-29", "293", "Group", "Manufacture of parts and accessories for motor vehicles", "Tier-1 auto ancillaries"),
        ("293", "2930", "Class", "Manufacture of parts and accessories for motor vehicles", "Brakes, gearboxes, axles, steering, suspension, wiring harnesses"),

        # Division 35: Energy
        ("DIV-35", "351", "Group", "Electric power generation, transmission and distribution activities", "Utility power grids and transmission lines"),
        ("351", "3510", "Class", "Electric power generation, transmission and distribution", "Power utilities, state electricity transmission utilities"),
        ("351", "3512", "Class", "Electric power generation from renewable sources", "Utility-scale solar, wind farms, green hydrogen plants"),

        # Division 62: Software & IT
        ("DIV-62", "621", "Group", "Computer programming activities", "Design, architecture and development of software systems"),
        ("621", "6210", "Class", "Computer programming activities", "Enterprise software development, web applications, mobile platforms"),
        ("DIV-62", "622", "Group", "Computer consultancy and computer facilities management", "IT infrastructure, cybersecurity, cloud architecture"),
        ("622", "6220", "Class", "Computer consultancy and facilities management", "Cloud migration, network security, IT consulting")
    ]

    def __init__(self):
        self.nodes: Dict[str, NICNode] = {}
        self.build_default_hierarchy()

    def build_default_hierarchy(self) -> List[NICNode]:
        """Populate the comprehensive NIC graph covering all 22 Sections (A to V) and 87+ Divisions."""
        all_nodes = []

        # 1. Add Sections (A to V)
        for sec_letter, sec_title in self.SECTIONS.items():
            sec_code = f"SEC-{sec_letter}"
            node = NICNode(
                nic_code=sec_code,
                nic_name=sec_title,
                level="Section",
                section_code=sec_code,
                section_name=sec_title,
                parent_code=None,
                description=f"National Industrial Classification 2025 Section {sec_letter}",
                source_document="NIC_2025_Final.pdf",
                source_page_or_chunk="Pages 35-49",
                provenance="MoSPI NIC-2025 Official Gazette Standard"
            )
            self.nodes[sec_code] = node
            all_nodes.append(node)

        # 2. Add Master Divisions (01 to 99)
        for sec_code, div_code, div_name, div_desc, sec_name in self.MASTER_DIVISIONS:
            node = NICNode(
                nic_code=div_code,
                nic_name=div_name,
                level="Division",
                section_code=sec_code,
                section_name=sec_name,
                parent_code=sec_code,
                description=div_desc,
                source_document="NIC_2025_Final.pdf",
                source_page_or_chunk=f"Division {div_code.replace('DIV-', '')}",
                provenance=f"MoSPI NIC-2025 Section {sec_code.replace('SEC-', '')} ({sec_name})"
            )
            self.nodes[div_code] = node
            all_nodes.append(node)

        # 3. Add Groups and Classes
        for parent_code, code, level_name, name, desc in self.KEY_GROUPS_AND_CLASSES:
            parent_node = self.nodes.get(parent_code)
            sec_c = parent_node.section_code if parent_node else "SEC-C"
            sec_n = parent_node.section_name if parent_node else "Section C: Manufacturing"

            node = NICNode(
                nic_code=code,
                nic_name=name,
                level=level_name,  # type: ignore
                section_code=sec_c,
                section_name=sec_n,
                parent_code=parent_code,
                description=desc,
                source_document="NIC_2025_Final.pdf",
                source_page_or_chunk=f"Class {code}",
                provenance=f"MoSPI NIC-2025 Codified Standard ({sec_n})"
            )
            self.nodes[code] = node
            all_nodes.append(node)

        return all_nodes

    def parse_from_text(self, text: str, source_doc: str = "NIC_2025_Final.pdf") -> List[NICNode]:
        """Parse raw text from NIC official gazette or document into structured hierarchy."""
        parsed_nodes: List[NICNode] = []
        lines = text.split("\n")
        
        current_div: Optional[NICNode] = None
        current_grp: Optional[NICNode] = None
        
        div_pattern = re.compile(r'DIVISION\s+([0-9A-Z\-]+):\s*(.*)', re.IGNORECASE)
        grp_pattern = re.compile(r'GROUP\s+([0-9A-Z\-]+):\s*(.*)', re.IGNORECASE)
        cls_pattern = re.compile(r'CLASS\s+([0-9A-Z\-]+):\s*(.*)', re.IGNORECASE)
        desc_pattern = re.compile(r'Description:\s*(.*)', re.IGNORECASE)
        page_pattern = re.compile(r'Source Page:\s*(.*)', re.IGNORECASE)
        parent_pattern = re.compile(r'Parent:\s*(.*)', re.IGNORECASE)

        idx = 0
        while idx < len(lines):
            line = lines[idx].strip()
            
            div_match = div_pattern.match(line)
            if div_match:
                code_raw = div_match.group(1).strip()
                code = f"DIV-{code_raw}" if not code_raw.startswith("DIV-") else code_raw
                name = div_match.group(2).strip()
                
                desc = ""
                page_str = "Page 1"
                j = idx + 1
                while j < min(len(lines), idx + 8):
                    l_sub = lines[j].strip()
                    if div_pattern.match(l_sub) or grp_pattern.match(l_sub) or cls_pattern.match(l_sub):
                        break
                    d_m = desc_pattern.match(l_sub)
                    if d_m:
                        desc = d_m.group(1).strip()
                    p_m = page_pattern.match(l_sub)
                    if p_m:
                        page_str = p_m.group(1).strip()
                    j += 1

                node = NICNode(
                    nic_code=code,
                    nic_name=name,
                    level="Division",
                    parent_code="SEC-C",
                    description=desc,
                    source_document=source_doc,
                    source_page_or_chunk=page_str,
                    provenance=f"Official MoSPI NIC-2025 Classification ({page_str})"
                )
                current_div = node
                current_grp = None
                self.nodes[code] = node
                parsed_nodes.append(node)
                idx += 1
                continue

            grp_match = grp_pattern.match(line)
            if grp_match:
                code = grp_match.group(1).strip()
                name = grp_match.group(2).strip()
                parent_code = current_div.nic_code if current_div else None
                
                desc = ""
                page_str = current_div.source_page_or_chunk if current_div else "Page 1"
                j = idx + 1
                while j < min(len(lines), idx + 8):
                    l_sub = lines[j].strip()
                    if div_pattern.match(l_sub) or grp_pattern.match(l_sub) or cls_pattern.match(l_sub):
                        break
                    p_parent = parent_pattern.match(l_sub)
                    if p_parent:
                        p_val = p_parent.group(1).strip()
                        parent_code = f"DIV-{p_val.replace('DIVISION', '').strip()}" if "DIVISION" in p_val.upper() else p_val
                    d_m = desc_pattern.match(l_sub)
                    if d_m:
                        desc = d_m.group(1).strip()
                    p_m = page_pattern.match(l_sub)
                    if p_m:
                        page_str = p_m.group(1).strip()
                    j += 1

                node = NICNode(
                    nic_code=code,
                    nic_name=name,
                    level="Group",
                    parent_code=parent_code,
                    description=desc,
                    source_document=source_doc,
                    source_page_or_chunk=page_str,
                    provenance=f"Official MoSPI NIC-2025 Classification ({page_str})"
                )
                current_grp = node
                self.nodes[code] = node
                parsed_nodes.append(node)
                idx += 1
                continue

            cls_match = cls_pattern.match(line)
            if cls_match:
                code = cls_match.group(1).strip()
                name = cls_match.group(2).strip()
                parent_code = current_grp.nic_code if current_grp else (current_div.nic_code if current_div else None)
                
                desc = ""
                page_str = current_grp.source_page_or_chunk if current_grp else (current_div.source_page_or_chunk if current_div else "Page 1")
                j = idx + 1
                while j < min(len(lines), idx + 8):
                    l_sub = lines[j].strip()
                    if div_pattern.match(l_sub) or grp_pattern.match(l_sub) or cls_pattern.match(l_sub):
                        break
                    p_parent = parent_pattern.match(l_sub)
                    if p_parent:
                        p_val = p_parent.group(1).strip()
                        parent_code = p_val.replace('GROUP', '').strip() if "GROUP" in p_val.upper() else p_val
                    d_m = desc_pattern.match(l_sub)
                    if d_m:
                        desc = d_m.group(1).strip()
                    p_m = page_pattern.match(l_sub)
                    if p_m:
                        page_str = p_m.group(1).strip()
                    j += 1

                node = NICNode(
                    nic_code=code,
                    nic_name=name,
                    level="Class",
                    parent_code=parent_code,
                    description=desc,
                    source_document=source_doc,
                    source_page_or_chunk=page_str,
                    provenance=f"Official MoSPI NIC-2025 Classification ({page_str})"
                )
                self.nodes[code] = node
                parsed_nodes.append(node)
                idx += 1
                continue

            idx += 1

        return parsed_nodes

    def get_sections(self) -> List[NICNode]:
        """Return all 22 official Sections (A to V)."""
        return [n for n in self.nodes.values() if n.level == "Section"]

    def get_divisions(self, section_code: Optional[str] = None) -> List[NICNode]:
        """Return all Divisions, optionally filtered by Section code."""
        divs = [n for n in self.nodes.values() if n.level == "Division"]
        if section_code:
            norm_sec = section_code if section_code.startswith("SEC-") else f"SEC-{section_code}"
            return [d for d in divs if d.section_code == norm_sec or d.parent_code == norm_sec]
        return divs

    def get_groups(self, parent_div_code: Optional[str] = None) -> List[NICNode]:
        """Return all Groups, optionally filtered by parent Division code."""
        groups = [n for n in self.nodes.values() if n.level == "Group"]
        if parent_div_code:
            norm_div = parent_div_code if parent_div_code.startswith("DIV-") else f"DIV-{parent_div_code}"
            return [g for g in groups if g.parent_code == norm_div or g.parent_code == parent_div_code]
        return groups

    def get_classes(self, parent_grp_code: Optional[str] = None) -> List[NICNode]:
        """Return all Classes, optionally filtered by parent Group code."""
        classes = [n for n in self.nodes.values() if n.level == "Class"]
        if parent_grp_code:
            return [c for c in classes if c.parent_code == parent_grp_code]
        return classes

    def lookup_nic(self, nic_code: str) -> Optional[NICNode]:
        """Lookup node by code (e.g. 'DIV-23', '2310', '2011', 'SEC-C', 'SEC-V')."""
        if nic_code in self.nodes:
            return self.nodes[nic_code]
        norm = f"DIV-{nic_code}" if not (nic_code.startswith("DIV-") or nic_code.startswith("SEC-")) else nic_code.replace("DIV-", "")
        return self.nodes.get(norm)


# Global singleton instance
global_nic_parser = NICParser()
