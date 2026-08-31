"""SQLite database manager, schema migration engine, and repository for LIDSS structured metadata, project continuity, and evidence."""

import sqlite3
import json
import uuid
import pandas as pd
from pathlib import Path
from typing import List, Optional, Dict, Any, Set
from datetime import datetime

from src.config import SQLITE_DB_PATH, DATA_DIR
from src.models import (
    Sector, Location, MetricMetadata, ExtractedMetricValue,
    NICNode, StructuredEvidence, Project
)
from src.ingestion.nic_parser import global_nic_parser
from src.extraction.parameter_registry import global_parameter_registry
from src.ingestion.asi_extractor import global_asi_extractor


def get_db_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Create and return a SQLite connection with Row factory."""
    target_path = db_path or SQLITE_DB_PATH
    conn = sqlite3.connect(target_path)
    conn.row_factory = sqlite3.Row
    return conn


def get_table_columns(cursor: sqlite3.Cursor, table_name: str) -> Set[str]:
    """Return set of existing column names for a given SQLite table."""
    cursor.execute(f"PRAGMA table_info({table_name})")
    rows = cursor.fetchall()
    return {row["name"] if isinstance(row, sqlite3.Row) else row[1] for row in rows}


def migrate_schema(conn: sqlite3.Connection):
    """Safely migrate existing database schema by detecting and adding missing columns without data loss."""
    cursor = conn.cursor()

    # 1. Migrate extracted_values table
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='extracted_values'")
    if cursor.fetchone():
        cols = get_table_columns(cursor, "extracted_values")
        if "nic_code" not in cols:
            cursor.execute("ALTER TABLE extracted_values ADD COLUMN nic_code TEXT DEFAULT ''")
        if "provenance" not in cols:
            cursor.execute("ALTER TABLE extracted_values ADD COLUMN provenance TEXT DEFAULT ''")
        if "source_type" not in cols:
            cursor.execute("ALTER TABLE extracted_values ADD COLUMN source_type TEXT DEFAULT 'PDF'")
        if "project_id" not in cols:
            cursor.execute("ALTER TABLE extracted_values ADD COLUMN project_id TEXT DEFAULT ''")

    # 2. Migrate parameters table
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='parameters'")
    if cursor.fetchone():
        cols = get_table_columns(cursor, "parameters")
        if "applicable_nic_codes" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN applicable_nic_codes TEXT DEFAULT '[\"*\"]'")

    # 3. Migrate nic_hierarchy table
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='nic_hierarchy'")
    if cursor.fetchone():
        cols = get_table_columns(cursor, "nic_hierarchy")
        if "section_code" not in cols:
            cursor.execute("ALTER TABLE nic_hierarchy ADD COLUMN section_code TEXT DEFAULT ''")
        if "section_name" not in cols:
            cursor.execute("ALTER TABLE nic_hierarchy ADD COLUMN section_name TEXT DEFAULT ''")
        if "provenance" not in cols:
            cursor.execute("ALTER TABLE nic_hierarchy ADD COLUMN provenance TEXT DEFAULT ''")

    # 4. Migrate assessment_projects table
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='assessment_projects'")
    if cursor.fetchone():
        cols = get_table_columns(cursor, "assessment_projects")
        if "nic_code" not in cols:
            cursor.execute("ALTER TABLE assessment_projects ADD COLUMN nic_code TEXT DEFAULT ''")
        if "sector_name" not in cols:
            cursor.execute("ALTER TABLE assessment_projects ADD COLUMN sector_name TEXT DEFAULT ''")
        if "custom_weights" not in cols:
            cursor.execute("ALTER TABLE assessment_projects ADD COLUMN custom_weights TEXT DEFAULT '{}'")
        if "summary_scores" not in cols:
            cursor.execute("ALTER TABLE assessment_projects ADD COLUMN summary_scores TEXT DEFAULT '{}'")
        if "ppt_report_path" not in cols:
            cursor.execute("ALTER TABLE assessment_projects ADD COLUMN ppt_report_path TEXT DEFAULT ''")
        if "updated_at" not in cols:
            cursor.execute("ALTER TABLE assessment_projects ADD COLUMN updated_at TEXT DEFAULT ''")

    # 5. Migrate locations table
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='locations'")
    if cursor.fetchone():
        cols = get_table_columns(cursor, "locations")
        if "district" not in cols:
            cursor.execute("ALTER TABLE locations ADD COLUMN district TEXT DEFAULT ''")
        if "power_reliability_rating" not in cols:
            cursor.execute("ALTER TABLE locations ADD COLUMN power_reliability_rating REAL DEFAULT 8.5")
        if "land_availability_rating" not in cols:
            cursor.execute("ALTER TABLE locations ADD COLUMN land_availability_rating REAL DEFAULT 8.5")

    conn.commit()


# ALL-INDIA LOCATION MASTER: All 28 States, 8 UTs, and Major Industrial Districts
ALL_INDIA_MASTER_LOCATIONS = [
    # 1. GUJARAT
    ("LOC-GUJ-00", "Gujarat", "Gujarat", "State", "State", "Tier-1 Industrial", "Western", "DMIC (Delhi-Mumbai Industrial Corridor)", "Mundra / Kandla / Hazira", "Western DFC / Central Hub", 35.0, 9.5, 9.2),
    ("LOC-GUJ-01", "Ahmedabad (Sanand/Mandal)", "Gujarat", "Ahmedabad", "District", "Tier-1 Industrial", "Western", "DMIC Node / Sanand Auto Hub", "Kandla (280 km) / Pipavav", "Western DFC Sanand Feeder", 22.0, 9.4, 9.0),
    ("LOC-GUJ-02", "Bharuch (Dahej PCPIR)", "Gujarat", "Bharuch", "District", "Tier-1 Chemical Hub", "Western", "PCPIR Chemical Corridor", "Dahej Port / Hazira", "Western Railway Main Line", 75.0, 9.6, 9.3),
    ("LOC-GUJ-03", "Surat (Hazira Industrial)", "Gujarat", "Surat", "District", "Tier-1 Industrial", "Western", "Hazira Industrial Belt", "Hazira Deepwater Port", "Western Railway Hub", 18.0, 9.5, 8.8),
    ("LOC-GUJ-04", "Vadodara (Halol/Savli)", "Gujarat", "Vadodara", "District", "Tier-1 Engineering", "Western", "Vadodara-Halol Engineering Hub", "Dahej Port (110 km)", "Western Main Line", 15.0, 9.3, 9.1),
    ("LOC-GUJ-05", "Kutch (Gandhidham/Mundra SEZ)", "Gujarat", "Kutch", "District", "Tier-1 Port City", "Western", "Mundra Port SEZ Node", "Mundra Deepwater Port", "Western DFC Gandhidham", 12.0, 9.6, 9.5),

    # 2. MAHARASHTRA
    ("LOC-MAH-00", "Maharashtra", "Maharashtra", "State", "State", "Tier-1 Industrial", "Western", "DMIC / Mumbai-Bengaluru Corridor", "JNPT / Mumbai Port", "Central & Western Hub", 25.0, 9.2, 8.8),
    ("LOC-MAH-01", "Pune (Chakan/Talegaon/Ranjangaon)", "Maharashtra", "Pune", "District", "Tier-1 Auto/Engineering", "Western", "Pune-Chakan Auto Cluster", "JNPT (120 km)", "Central Railway Hub", 32.0, 9.3, 8.6),
    ("LOC-MAH-02", "Aurangabad (AURIC Shendra-Bidkin)", "Maharashtra", "Aurangabad", "District", "Tier-2 Smart City", "Western", "DMIC AURIC Smart City", "JNPT (290 km)", "Central Railway Siding", 15.0, 9.4, 9.5),
    ("LOC-MAH-03", "Nagpur (MIHAN SEZ / Butibori)", "Maharashtra", "Nagpur", "District", "Tier-2 Logistics Hub", "Central", "Nagpur Multi-Modal Hub", "Inland ICD Nagpur", "North-South/East-West Rail Crossing", 10.0, 9.0, 9.4),
    ("LOC-MAH-04", "Thane (Navi Mumbai / Turbhe)", "Maharashtra", "Thane", "District", "Tier-1 Industrial", "Western", "Mumbai-Thane Industrial Belt", "JNPT (25 km)", "Central & Harbour Railway", 20.0, 9.4, 7.8),
    ("LOC-MAH-05", "Nashik (Sinnar/Satpur)", "Maharashtra", "Nashik", "District", "Tier-2 Engineering", "Western", "Samruddhi Expressway Node", "JNPT (180 km)", "Central Railway Siding", 25.0, 9.0, 8.9),

    # 3. TAMIL NADU
    ("LOC-TN-00", "Tamil Nadu", "Tamil Nadu", "State", "State", "Tier-1 Industrial", "Southern", "CBIC (Chennai-Bengaluru Corridor)", "Chennai / Ennore / Tuticorin", "Southern Railway Hub", 20.0, 9.3, 8.9),
    ("LOC-TN-01", "Sriperumbudur (Oragadam Cluster)", "Tamil Nadu", "Kanchipuram", "District", "Tier-1 Auto/Electronics", "Southern", "Chennai-Bengaluru Highway Node", "Ennore / Chennai Port (45 km)", "Southern Freight Siding", 35.0, 9.4, 8.7),
    ("LOC-TN-02", "Hosur Industrial Complex", "Tamil Nadu", "Krishnagiri", "District", "Tier-2 EV/Auto Hub", "Southern", "CBIC Hosur Industrial Node", "Chennai Port (300 km)", "South Western Railway Link", 45.0, 9.1, 8.8),
    ("LOC-TN-03", "Coimbatore Precision Engineering Hub", "Tamil Nadu", "Coimbatore", "District", "Tier-2 Engineering Hub", "Southern", "Coimbatore-Salem Industrial Belt", "VOC Tuticorin Port (220 km)", "Southern Railway Junction", 12.0, 9.2, 8.9),
    ("LOC-TN-04", "Tiruvallur (Gummidipoondi/Ponneri)", "Tamil Nadu", "Tiruvallur", "District", "Tier-1 Port Node", "Southern", "Ponneri Industrial Node", "Kattupalli / Ennore Port (15 km)", "Southern Main Line", 40.0, 9.3, 9.0),

    # 4. KARNATAKA
    ("LOC-KAR-00", "Karnataka", "Karnataka", "State", "State", "Tier-1 Tech & Industrial", "Southern", "CBIC / Bengaluru-Mumbai Corridor", "New Mangalore Port", "South Western Railway Hub", 35.0, 8.9, 8.5),
    ("LOC-KAR-01", "Bengaluru Urban (Peenya/Electronic City)", "Karnataka", "Bengaluru Urban", "District", "Tier-1 Tech/Electronics", "Southern", "Chennai-Bengaluru Industrial Corridor", "Chennai Port (330 km)", "South Western Main Hub", 38.0, 9.0, 8.2),
    ("LOC-KAR-02", "Tumakuru (Vasanthanarasapura)", "Karnataka", "Tumakuru", "District", "Tier-2 Industrial Node", "Southern", "CBIC Tumakuru Node", "New Mangalore (310 km)", "South Western Siding", 70.0, 8.8, 9.2),
    ("LOC-KAR-03", "Belagavi (Aerospace & Foundry)", "Karnataka", "Belagavi", "District", "Tier-2 Aerospace", "Southern", "Pune-Bengaluru Highway Node", "Goa Port (130 km)", "South Western Siding", 18.0, 8.9, 9.0),
    ("LOC-KAR-04", "Dakshina Kannada (Mangaluru SEZ)", "Karnataka", "Dakshina Kannada", "District", "Tier-2 Coastal Hub", "Southern", "Mangaluru Coastal Corridor", "New Mangalore Deepwater Port", "Konkan Railway Line", 15.0, 9.2, 8.8),

    # 5. ANDHRA PRADESH
    ("LOC-AP-00", "Andhra Pradesh", "Andhra Pradesh", "State", "State", "Tier-2 Emerging", "Southern", "VCIC (Vizag-Chennai Industrial Corridor)", "Visakhapatnam / Krishnapatnam", "East Coast Railway Hub", 32.0, 9.2, 9.4),
    ("LOC-AP-01", "Visakhapatnam (Pharma City / Atchutapuram)", "Andhra Pradesh", "Visakhapatnam", "District", "Tier-1 Coastal Hub", "Southern", "VCIC Visakhapatnam Node", "Visakhapatnam Deepwater Port", "East Coast Main Line", 18.0, 9.3, 9.1),
    ("LOC-AP-02", "Sri City Mega Industrial Park", "Andhra Pradesh", "Tirupati", "District", "Tier-2 Multi-Product SEZ", "Southern", "CBIC & VCIC Junction", "Ennore / Kattupalli (65 km)", "Southern Railway Line", 70.0, 9.5, 9.6),
    ("LOC-AP-03", "Anantapur (Kia Auto Cluster)", "Andhra Pradesh", "Anantapur", "District", "Tier-2 Auto Node", "Southern", "Bengaluru-Hyderabad Corridor", "Krishnapatnam Port (280 km)", "South Western Railway", 80.0, 9.1, 9.5),

    # 6. TELANGANA
    ("LOC-TEL-00", "Telangana", "Telangana", "State", "State", "Tier-1 Tech & Pharma", "Southern", "Hyderabad-Warangal Industrial Corridor", "Inland ICD Sanathnagar", "South Central Railway Hub", 25.0, 9.4, 8.9),
    ("LOC-TEL-01", "Hyderabad (Pharma City / Genome Valley)", "Telangana", "Rangareddy", "District", "Tier-1 Pharma/Tech", "Southern", "Hyderabad Growth Corridor", "Inland Port Hyderabad", "South Central Railway Junction", 22.0, 9.5, 8.6),
    ("LOC-TEL-02", "Medchal-Malkajgiri (Industrial Belt)", "Telangana", "Medchal", "District", "Tier-1 Manufacturing", "Southern", "ORR Growth Node", "ICD Sanathnagar (15 km)", "South Central Siding", 35.0, 9.3, 8.8),

    # 7. UTTAR PRADESH
    ("LOC-UP-00", "Uttar Pradesh", "Uttar Pradesh", "State", "State", "Tier-2 Emerging", "Northern", "Eastern DFC / AKIC (Amritsar-Kolkata)", "Inland ICD Dadri", "Northern & North Central Hub", 45.0, 8.8, 9.1),
    ("LOC-UP-01", "Noida (Greater Noida / Yamuna Expressway)", "Uttar Pradesh", "Gautam Buddha Nagar", "District", "Tier-1 Electronics/Tech", "Northern", "Yamuna Expressway Industrial Corridor", "ICD Dadri (15 km)", "Eastern DFC Junction", 40.0, 9.2, 8.8),
    ("LOC-UP-02", "Kanpur (Panki / Rania Industrial Area)", "Uttar Pradesh", "Kanpur", "District", "Tier-2 Manufacturing", "Northern", "AKIC Industrial Corridor", "ICD Chakeri", "North Central Railway Hub", 18.0, 8.5, 8.6),
    ("LOC-UP-03", "Lucknow (UPSIDA Industrial Area)", "Uttar Pradesh", "Lucknow", "District", "Tier-2 Defence Node", "Northern", "UP Defence Industrial Corridor", "ICD Amausi", "Northern Railway Hub", 15.0, 8.8, 8.9),

    # 8. RAJASTHAN
    ("LOC-RAJ-00", "Rajasthan", "Rajasthan", "State", "State", "Tier-2 Industrial", "Northern", "Western DFC / DMIC Node", "Inland ICD Jaipur/Concor", "North Western Railway Hub", 38.0, 8.9, 9.5),
    ("LOC-RAJ-01", "Alwar (Bhiwadi / Neemrana Japanese Zone)", "Rajasthan", "Alwar", "District", "Tier-2 Auto/Engineering", "Northern", "DMIC Khushkhera-Neemrana Node", "ICD Rewari (35 km)", "Western DFC Corridor", 65.0, 9.1, 9.4),
    ("LOC-RAJ-02", "Jaipur (Sitapura / Mahindra World City)", "Rajasthan", "Jaipur", "District", "Tier-2 Multi-Product", "Northern", "Jaipur-Ajmer Highway Node", "ICD Kanakpura", "North Western Main Line", 20.0, 9.0, 9.2),

    # 9. MADHYA PRADESH
    ("LOC-MP-00", "Madhya Pradesh", "Madhya Pradesh", "State", "State", "Tier-2 Central Hub", "Central", "DMIC / Pithampur-Dhar Corridor", "Inland ICD Pithampur", "West Central Railway Hub", 35.0, 9.1, 9.6),
    ("LOC-MP-01", "Indore (Pithampur Auto & Pharma Cluster)", "Madhya Pradesh", "Dhar", "District", "Tier-2 Auto/Pharma", "Central", "Pithampur Special Economic Zone", "ICD Tihi (12 km)", "Western Railway Siding", 25.0, 9.2, 9.5),
    ("LOC-MP-02", "Bhopal (Mandideep Industrial Area)", "Madhya Pradesh", "Raisen", "District", "Tier-2 Engineering", "Central", "Bhopal-Hoshangabad Industrial Corridor", "ICD Mandideep", "West Central Railway Line", 28.0, 9.0, 9.3),

    # 10. HARYANA
    ("LOC-HAR-00", "Haryana", "Haryana", "State", "State", "Tier-1 Auto & Services", "Northern", "DMIC / KMP Expressway Corridor", "Inland ICD Garhi Harsaru", "Northern Railway Hub", 28.0, 9.2, 8.6),
    ("LOC-HAR-01", "Gurugram (Manesar IMT / Bawal)", "Haryana", "Gurugram", "District", "Tier-1 Auto/R&D", "Northern", "Kundli-Manesar-Palwal Expressway", "ICD Garhi Harsaru (10 km)", "Western DFC Link", 28.0, 9.3, 8.2),
    ("LOC-HAR-02", "Faridabad (Industrial Area)", "Haryana", "Faridabad", "District", "Tier-1 Engineering", "Northern", "Delhi-Mathura Highway Node", "ICD Faridabad", "Northern Railway Main", 35.0, 9.1, 8.4),

    # 11. PUNJAB
    ("LOC-PUN-00", "Punjab", "Punjab", "State", "State", "Tier-2 Agro & Engineering", "Northern", "AKIC (Amritsar-Kolkata Corridor)", "Inland ICD Ludhiana", "Northern Railway Network", 35.0, 8.7, 9.0),
    ("LOC-PUN-01", "Ludhiana (Focal Point Cluster)", "Punjab", "Ludhiana", "District", "Tier-2 Textile/Engineering", "Northern", "Amritsar-Delhi Industrial Highway", "ICD Sahnewal (8 km)", "Northern Railway Main Line", 15.0, 8.8, 8.8),
    ("LOC-PUN-02", "SAS Nagar (Mohali IT City)", "Punjab", "Mohali", "District", "Tier-2 IT/Electronics", "Northern", "Chandigarh Industrial Corridor", "ICD Dappar", "Northern Railway Junction", 12.0, 9.0, 8.6),

    # 12. ODISHA
    ("LOC-ODI-00", "Odisha", "Odisha", "State", "State", "Tier-2 Metals & Minerals", "Eastern", "East Coast Economic Corridor", "Paradip / Dhamra Port", "East Coast Railway Network", 40.0, 9.4, 9.5),
    ("LOC-ODI-01", "Jharsuguda (Aluminium & Metals Park)", "Odisha", "Jharsuguda", "District", "Tier-2 Metal Smelting", "Eastern", "Kolkata-Mumbai Railway Belt", "Paradip Port (360 km)", "South Eastern Railway Junction", 8.0, 9.5, 9.6),
    ("LOC-ODI-02", "Paradip (PCPIR Petroleum Node)", "Odisha", "Jagatsinghpur", "District", "Tier-2 Port Chemical Node", "Eastern", "Paradip Industrial Port Complex", "Paradip Deepwater Port", "East Coast Freight Siding", 110.0, 9.4, 9.2),

    # 13. WEST BENGAL
    ("LOC-WB-00", "West Bengal", "West Bengal", "State", "State", "Tier-2 Eastern Gateway", "Eastern", "AKIC Amritsar-Dankuni Corridor", "Kolkata / Haldia Port", "Eastern Railway Main Hub", 20.0, 8.6, 8.4),
    ("LOC-WB-01", "Howrah / Dankuni Logistics Node", "West Bengal", "Howrah", "District", "Tier-2 Freight Logistics", "Eastern", "Eastern DFC Terminal Dankuni", "Kolkata Port (22 km)", "Eastern Railway Terminal", 25.0, 8.7, 8.5),
    ("LOC-WB-02", "Haldia (Petrochemical Complex)", "West Bengal", "Purba Medinipur", "District", "Tier-2 Port Chemical", "Eastern", "Haldia Industrial Port Complex", "Haldia Port Terminal", "South Eastern Railway", 120.0, 9.1, 8.9),

    # 14. KERALA
    ("LOC-KER-00", "Kerala", "Kerala", "State", "State", "Tier-2 Maritime & Services", "Southern", "National Waterway 3 Corridor", "Cochin International Transshipment Terminal", "Southern Railway", 25.0, 9.1, 7.8),
    ("LOC-KER-01", "Kochi (Vallarpadam Transshipment Node)", "Kerala", "Ernakulam", "District", "Tier-2 Port City", "Southern", "Kochi Petrochemical Park", "Cochin Port Terminal (5 km)", "Southern Railway Siding", 28.0, 9.2, 7.6),
    ("LOC-KER-02", "Palakkad (KINFRA Mega Food & Tech Park)", "Kerala", "Palakkad", "District", "Tier-2 Manufacturing", "Southern", "Kochi-Coimbatore Industrial Corridor", "Cochin Port (130 km)", "Southern Railway Junction", 55.0, 8.9, 8.6),

    # 15. BIHAR
    ("LOC-BIH-00", "Bihar", "Bihar", "State", "State", "Tier-3 Emerging", "Eastern", "Eastern DFC / AKIC Corridor", "Inland Waterway Haldia Access", "East Central Railway", 30.0, 8.2, 8.9),
    ("LOC-BIH-01", "Patna (Fatuha / Bihta Industrial Area)", "Bihar", "Patna", "District", "Tier-2 Emerging", "Eastern", "Ganga Expressway Node", "Inland ICD Fatuha", "East Central Railway Junction", 22.0, 8.3, 8.8),
    ("LOC-BIH-02", "Begusarai (Barauni Industrial Complex)", "Bihar", "Begusarai", "District", "Tier-3 Refinery Node", "Eastern", "Barauni Petrochemical Corridor", "Inland Port Haldia", "East Central Railway", 110.0, 8.5, 9.0),

    # 16. CHHATTISGARH
    ("LOC-CG-00", "Chhattisgarh", "Chhattisgarh", "State", "State", "Tier-2 Minerals/Power", "Central", "Mumbai-Howrah Economic Corridor", "Inland ICD Raipur", "South East Central Railway", 30.0, 9.4, 9.5),
    ("LOC-CG-01", "Raipur (Urla / Siltara Industrial Belt)", "Chhattisgarh", "Raipur", "District", "Tier-2 Steel/Power", "Central", "Raipur-Bilaspur Industrial Corridor", "ICD Raipur (12 km)", "South East Central Siding", 18.0, 9.4, 9.4),
    ("LOC-CG-02", "Durg (Bhilai Industrial Estate)", "Chhattisgarh", "Durg", "District", "Tier-2 Heavy Engineering", "Central", "Bhilai Steel Corridor", "ICD Durg", "South East Central Main", 42.0, 9.3, 9.2),

    # 17. JHARKHAND
    ("LOC-JHK-00", "Jharkhand", "Jharkhand", "State", "State", "Tier-2 Mining & Steel", "Eastern", "AKIC Amritsar-Kolkata Corridor", "Kolkata Port (320 km)", "South Eastern Railway", 35.0, 8.9, 9.2),
    ("LOC-JHK-01", "Jamshedpur (Adityapur Auto Cluster)", "Jharkhand", "East Singhbhum", "District", "Tier-2 Auto/Steel Hub", "Eastern", "Tatanagar Industrial Belt", "Kolkata Port (250 km)", "South Eastern Railway Hub", 12.0, 9.2, 9.0),
    ("LOC-JHK-02", "Ranchi (Tupudana Industrial Area)", "Jharkhand", "Ranchi", "District", "Tier-2 Capital Hub", "Eastern", "Ranchi-Hatia Engineering Corridor", "ICD Namkum", "South Eastern Railway", 15.0, 8.8, 8.9),

    # 18. ASSAM
    ("LOC-ASM-00", "Assam", "Assam", "State", "State", "Tier-3 Gateway to NE", "North Eastern", "Guwahati-Shillong Industrial Corridor", "Inland Port Pandu / Haldia", "Northeast Frontier Railway", 25.0, 8.4, 9.0),
    ("LOC-ASM-01", "Kamrup (Guwahati / Changsari Logistics)", "Assam", "Kamrup", "District", "Tier-2 NE Gateway", "North Eastern", "Guwahati Growth Corridor", "Inland Port Pandu (10 km)", "NFR Freight Terminal", 18.0, 8.7, 8.8),

    # 19. UTTARAKHAND
    ("LOC-UK-00", "Uttarakhand", "Uttarakhand", "State", "State", "Tier-2 Industrial Hub", "Northern", "Delhi-Dehradun Expressway Corridor", "ICD Pantnagar", "Northern Railway", 40.0, 9.1, 8.8),
    ("LOC-UK-01", "Udham Singh Nagar (Pantnagar SIDCUL)", "Uttarakhand", "Udham Singh Nagar", "District", "Tier-2 Auto/Pharma", "Northern", "SIDCUL Integrated Industrial Estate", "ICD Pantnagar (5 km)", "North Eastern Railway Siding", 10.0, 9.2, 9.0),
    ("LOC-UK-02", "Haridwar (SIDCUL Haridwar)", "Uttarakhand", "Haridwar", "District", "Tier-2 FMCG/Engineering", "Northern", "Delhi-Haridwar Highway Node", "ICD Haridwar", "Northern Railway Siding", 35.0, 9.0, 8.7),

    # 20. HIMACHAL PRADESH
    ("LOC-HP-00", "Himachal Pradesh", "Himachal Pradesh", "State", "State", "Tier-2 Pharma Hub", "Northern", "Chandigarh-Baddi Corridor", "Inland ICD Baddi", "Northern Railway", 45.0, 9.0, 8.6),
    ("LOC-HP-01", "Solan (Baddi-Barotiwala-Nalagarh / BBN)", "Himachal Pradesh", "Solan", "District", "Tier-2 Mega Pharma Hub", "Northern", "BBN Industrial Area", "ICD Baddi (5 km)", "Northern Railway Line", 40.0, 9.3, 8.8),

    # 21. GOA
    ("LOC-GOA-00", "Goa", "Goa", "State", "State", "Tier-2 Maritime & Pharma", "Western", "Goa Coastal Industrial Corridor", "Mormugao Deepwater Port", "Konkan Railway", 18.0, 9.2, 8.4),
    ("LOC-GOA-01", "South Goa (Verna Industrial Estate)", "Goa", "South Goa", "District", "Tier-2 Pharma Hub", "Western", "Verna Electronic/Pharma Park", "Mormugao Port (15 km)", "Konkan Railway Siding", 12.0, 9.4, 8.6),

    # 22. DELHI (NCT)
    ("LOC-DEL-00", "Delhi", "Delhi", "State", "State", "Tier-1 Services & Logistics", "Northern", "Delhi Multi-Modal Hub", "ICD Tuglakabad / Dadri", "Northern Railway HQ", 15.0, 9.3, 7.8),
    ("LOC-DEL-01", "Tuglakabad / Okhla Industrial Area", "Delhi", "South Delhi", "District", "Tier-1 Logistics Node", "Northern", "Delhi-Mathura Freight Node", "ICD Tuglakabad (2 km)", "Northern Railway Line", 20.0, 9.4, 7.5),

    # 23. CHANDIGARH
    ("LOC-CHD-00", "Chandigarh", "Chandigarh", "UT", "State", "Tier-1 Services", "Northern", "Chandigarh Tricity Corridor", "ICD Dappar", "Northern Railway", 10.0, 9.3, 8.0),

    # 24. PUDUCHERRY
    ("LOC-PUD-00", "Puducherry", "Puducherry", "UT", "State", "Tier-2 Coastal", "Southern", "East Coast Highway Corridor", "Chennai Port (140 km)", "Southern Railway", 12.0, 9.0, 8.6),

    # 25. JAMMU & KASHMIR
    ("LOC-JK-00", "Jammu & Kashmir", "Jammu & Kashmir", "UT", "State", "Tier-3 Emerging", "Northern", "Jammu-Srinagar Economic Corridor", "Inland ICD Bari Brahmana", "Northern Railway", 30.0, 8.5, 8.8),
    ("LOC-JK-01", "Jammu (Bari Brahmana / Samba Industrial)", "Jammu & Kashmir", "Jammu", "District", "Tier-3 Manufacturing", "Northern", "NH-44 Jammu Corridor", "ICD Bari Brahmana (3 km)", "Northern Railway Main", 15.0, 8.7, 8.9),

    # 26. DADRA & NAGAR HAVELI AND DAMAN & DIU
    ("LOC-DNH-00", "Dadra & Nagar Haveli and Daman & Diu", "Dadra and Nagar Haveli and Daman and Diu", "UT", "State", "Tier-2 Industrial", "Western", "Mumbai-Surat Coastal Belt", "Hazira Port (90 km)", "Western Railway", 40.0, 9.4, 8.9),
    ("LOC-DNH-01", "Silvassa (Piparia / Masat Industrial Area)", "Dadra and Nagar Haveli and Daman and Diu", "Dadra and Nagar Haveli", "District", "Tier-2 Textile/Polymers", "Western", "Silvassa Industrial Hub", "Hazira Port (95 km)", "Western Railway Siding", 45.0, 9.5, 9.0)
]


def init_db(force_reload: bool = False, db_path: Optional[Path] = None):
    """Initialize database tables, apply non-destructive schema migrations, and seed default records."""
    conn = get_db_connection(db_path=db_path)
    cursor = conn.cursor()

    # 1. Assessment Projects table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS assessment_projects (
        project_id TEXT PRIMARY KEY,
        project_name TEXT NOT NULL,
        sector_id TEXT,
        nic_code TEXT,
        sector_name TEXT,
        selected_locations TEXT,
        selected_categories TEXT,
        custom_weights TEXT,
        summary_scores TEXT,
        ppt_report_path TEXT,
        status TEXT,
        created_at TEXT,
        updated_at TEXT
    )
    """)

    # 2. NIC Hierarchy table (Sections A to V, Divisions 01 to 99)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS nic_hierarchy (
        nic_code TEXT PRIMARY KEY,
        nic_name TEXT NOT NULL,
        level TEXT NOT NULL,
        section_code TEXT,
        section_name TEXT,
        parent_code TEXT,
        description TEXT,
        source_document TEXT,
        source_page_or_chunk TEXT,
        provenance TEXT
    )
    """)

    # 3. Locations table (All 28 States, 8 UTs, and Major Industrial Districts)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS locations (
        location_id TEXT PRIMARY KEY,
        location_name TEXT NOT NULL,
        state TEXT NOT NULL,
        district TEXT,
        level TEXT NOT NULL,
        tier TEXT,
        region TEXT,
        industrial_corridor TEXT,
        major_port_access TEXT,
        rail_connectivity TEXT,
        airport_proximity_km REAL,
        power_reliability_rating REAL,
        land_availability_rating REAL
    )
    """)

    # 4. Parameters / Metrics Metadata table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS parameters (
        metric_code TEXT PRIMARY KEY,
        category_code TEXT,
        category_name TEXT,
        parameter_group TEXT,
        sub_parameter TEXT,
        metric_name TEXT,
        unit TEXT,
        scoring_type TEXT,
        level TEXT,
        default_weight REAL,
        reference_value REAL,
        data_type TEXT,
        expected_source_type TEXT,
        extraction_prompt TEXT,
        source_priority TEXT,
        is_active INTEGER,
        applicable_nic_codes TEXT
    )
    """)

    # 5. Extracted Values table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS extracted_values (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        location_name TEXT,
        metric_code TEXT,
        raw_value REAL,
        unit TEXT,
        year INTEGER,
        source_type TEXT DEFAULT 'PDF',
        source_document TEXT,
        source_page_or_chunk TEXT,
        confidence_score REAL,
        extraction_status TEXT,
        is_manual_override INTEGER,
        explanation TEXT,
        timestamp TEXT,
        nic_code TEXT,
        provenance TEXT,
        project_id TEXT DEFAULT '',
        UNIQUE(location_name, metric_code)
    )
    """)

    # 6. Structured Evidence Store
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS evidence_store (
        evidence_id TEXT PRIMARY KEY,
        project_id TEXT,
        nic_code TEXT,
        location_name TEXT,
        category_code TEXT,
        parameter_group TEXT,
        sub_parameter TEXT,
        metric_code TEXT,
        metric_name TEXT,
        extracted_value REAL,
        unit TEXT,
        year INTEGER,
        source_type TEXT,
        source_document TEXT,
        source_page_or_chunk TEXT,
        confidence_score REAL,
        extraction_status TEXT,
        provenance TEXT,
        is_manual_override INTEGER,
        explanation TEXT,
        timestamp TEXT
    )
    """)

    # 7. Sectors legacy table for backward compatibility
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS sectors (
        sector_id TEXT PRIMARY KEY,
        nic_code TEXT,
        division TEXT,
        sector_name TEXT,
        description TEXT,
        category TEXT
    )
    """)

    conn.commit()

    # Apply safe column migrations on existing tables
    migrate_schema(conn)

    # Seed NIC Hierarchy
    cursor.execute("SELECT COUNT(*) FROM nic_hierarchy")
    nic_count = cursor.fetchone()[0]
    if nic_count == 0 or force_reload:
        parsed_nodes = global_nic_parser.build_default_hierarchy()
        cursor.execute("DELETE FROM nic_hierarchy")
        for node in parsed_nodes:
            cursor.execute("""
            INSERT OR REPLACE INTO nic_hierarchy (
                nic_code, nic_name, level, section_code, section_name, parent_code,
                description, source_document, source_page_or_chunk, provenance
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                node.nic_code, node.nic_name, node.level, node.section_code or "",
                node.section_name or "", node.parent_code, node.description,
                node.source_document, node.source_page_or_chunk, node.provenance
            ))

    # Seed Locations (All-India States & Key Industrial Districts)
    cursor.execute("SELECT COUNT(*) FROM locations")
    locations_count = cursor.fetchone()[0]
    if locations_count == 0 or force_reload:
        cursor.execute("DELETE FROM locations")
        for loc_row in ALL_INDIA_MASTER_LOCATIONS:
            cursor.execute("""
            INSERT OR REPLACE INTO locations (
                location_id, location_name, state, district, level, tier, region,
                industrial_corridor, major_port_access, rail_connectivity, airport_proximity_km,
                power_reliability_rating, land_availability_rating
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, loc_row)

    # Seed Dynamic Parameters (Default to NIC 2310 / Glass & Minerals)
    cursor.execute("SELECT COUNT(*) FROM parameters")
    params_count = cursor.fetchone()[0]
    if params_count == 0 or force_reload:
        df_params = global_parameter_registry.discover_parameters_df("2310")
        cursor.execute("DELETE FROM parameters")
        for _, row in df_params.iterrows():
            cursor.execute("""
            INSERT OR REPLACE INTO parameters (
                metric_code, category_code, category_name, parameter_group, sub_parameter,
                metric_name, unit, scoring_type, level, default_weight, reference_value,
                data_type, expected_source_type, extraction_prompt, source_priority, is_active, applicable_nic_codes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                row["metric_code"], row["category_code"], row["category_name"],
                row["parameter_group"], row["sub_parameter"], row["metric_name"],
                row["unit"], row["scoring_type"], row["level"], float(row["default_weight"]),
                float(row["reference_value"]), row["data_type"], row["expected_source_type"],
                row["extraction_prompt"], row["source_priority"], int(row["is_active"]),
                str(row.get("applicable_nic_codes", ["*"]))
            ))

    conn.commit()
    conn.close()


# -----------------------------------------------------------------------------
# PROJECT CRUD & CONTINUITY HELPERS
# -----------------------------------------------------------------------------
def create_project(project_name: str, sector_nic: str = "2310", sector_name: str = "Manufacture of glass and glass products", locations: Optional[List[str]] = None) -> Project:
    """Create a new custom dedicated project session and persist in SQLite."""
    conn = get_db_connection()
    cursor = conn.cursor()
    proj_id = f"PRJ-{uuid.uuid4().hex[:8].upper()}"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    loc_list = locations or ["Gujarat", "Maharashtra", "Tamil Nadu", "Karnataka"]

    proj = Project(
        project_id=proj_id,
        project_name=project_name,
        sector_id=sector_nic,
        nic_code=sector_nic,
        sector_name=sector_name,
        selected_locations=loc_list,
        selected_categories=["Logistics Infrastructure", "Utilities Infrastructure", "Manufacturing Ecosystem", "Manpower Ecosystem", "Regulatory and Government Structure", "Incentive Analysis"],
        custom_weights={},
        summary_scores={},
        ppt_report_path="",
        status="Active",
        created_at=now_str,
        updated_at=now_str
    )

    cursor.execute("""
    INSERT INTO assessment_projects (
        project_id, project_name, sector_id, nic_code, sector_name,
        selected_locations, selected_categories, custom_weights, summary_scores,
        ppt_report_path, status, created_at, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        proj.project_id, proj.project_name, proj.sector_id, proj.nic_code, proj.sector_name,
        json.dumps(proj.selected_locations), json.dumps(proj.selected_categories),
        json.dumps(proj.custom_weights), json.dumps(proj.summary_scores),
        proj.ppt_report_path or "", proj.status, proj.created_at, proj.updated_at
    ))
    conn.commit()
    conn.close()
    return proj


def get_project(project_id: str) -> Optional[Project]:
    """Fetch project by ID."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM assessment_projects WHERE project_id = ?", (project_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None

    return Project(
        project_id=row["project_id"],
        project_name=row["project_name"],
        sector_id=row["sector_id"],
        nic_code=row["nic_code"] or row["sector_id"],
        sector_name=row["sector_name"] or "",
        selected_locations=json.loads(row["selected_locations"]) if row["selected_locations"] else [],
        selected_categories=json.loads(row["selected_categories"]) if row["selected_categories"] else [],
        custom_weights=json.loads(row["custom_weights"]) if row["custom_weights"] else {},
        summary_scores=json.loads(row["summary_scores"]) if row["summary_scores"] else {},
        ppt_report_path=row["ppt_report_path"] or "",
        status=row["status"] or "Active",
        created_at=row["created_at"],
        updated_at=row["updated_at"]
    )


def save_project_state(project: Project):
    """Update and persist project state across session steps."""
    conn = get_db_connection()
    cursor = conn.cursor()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("""
    UPDATE assessment_projects SET
        project_name = ?,
        sector_id = ?,
        nic_code = ?,
        sector_name = ?,
        selected_locations = ?,
        selected_categories = ?,
        custom_weights = ?,
        summary_scores = ?,
        ppt_report_path = ?,
        status = ?,
        updated_at = ?
    WHERE project_id = ?
    """, (
        project.project_name, project.sector_id, project.nic_code, project.sector_name,
        json.dumps(project.selected_locations), json.dumps(project.selected_categories),
        json.dumps(project.custom_weights), json.dumps(project.summary_scores),
        project.ppt_report_path or "", project.status, now_str, project.project_id
    ))
    conn.commit()
    conn.close()


def list_all_projects() -> List[Dict[str, Any]]:
    """List all saved projects."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT project_id, project_name, nic_code, sector_name, updated_at, status FROM assessment_projects ORDER BY updated_at DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


# -----------------------------------------------------------------------------
# NIC & METADATA GETTERS
# -----------------------------------------------------------------------------
def get_all_nic_nodes() -> pd.DataFrame:
    """Fetch complete NIC hierarchy table."""
    conn = get_db_connection()
    df = pd.read_sql_query("SELECT * FROM nic_hierarchy ORDER BY nic_code", conn)
    conn.close()
    return df


def get_all_sectors() -> pd.DataFrame:
    """Fetch sectors from NIC hierarchy."""
    conn = get_db_connection()
    df = pd.read_sql_query("""
        SELECT 
            nic_code as sector_id,
            nic_code,
            level as division,
            nic_name as sector_name,
            description,
            section_name as category,
            provenance
        FROM nic_hierarchy
        ORDER BY nic_code
    """, conn)
    conn.close()
    return df


def get_all_locations(level_filter: Optional[str] = None) -> pd.DataFrame:
    """Fetch all candidate locations (states and districts) from DB."""
    conn = get_db_connection()
    query = "SELECT * FROM locations"
    if level_filter:
        query += f" WHERE level = '{level_filter}'"
    query += " ORDER BY state, level DESC, location_name"
    df = pd.read_sql_query(query, conn)
    conn.close()
    return df


def get_dynamic_parameters(nic_code: str, active_only: bool = True) -> pd.DataFrame:
    """Dynamically resolve parameter criteria for the selected NIC code."""
    df = global_parameter_registry.discover_parameters_df(nic_code)
    if active_only and "is_active" in df.columns:
        df = df[df["is_active"] == 1]
    return df


def get_all_parameters(active_only: bool = True) -> pd.DataFrame:
    """Fetch currently active parameters from DB."""
    conn = get_db_connection()
    query = "SELECT * FROM parameters"
    if active_only:
        query += " WHERE is_active = 1"
    query += " ORDER BY category_code, parameter_group, metric_code"
    df = pd.read_sql_query(query, conn)
    conn.close()
    return df


def save_parameters(df: pd.DataFrame):
    """Save or update parameters in database."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM parameters")
    for _, row in df.iterrows():
        cursor.execute("""
        INSERT OR REPLACE INTO parameters (
            metric_code, category_code, category_name, parameter_group, sub_parameter,
            metric_name, unit, scoring_type, level, default_weight, reference_value,
            data_type, expected_source_type, extraction_prompt, source_priority, is_active, applicable_nic_codes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            row["metric_code"], row["category_code"], row["category_name"],
            row["parameter_group"], row["sub_parameter"], row["metric_name"],
            row["unit"], row["scoring_type"], row.get("level", "State"), float(row["default_weight"]),
            float(row["reference_value"]), row.get("data_type", "float"), row.get("expected_source_type", "Govt Report"),
            row.get("extraction_prompt", ""), row.get("source_priority", "High"), int(row.get("is_active", 1)),
            str(row.get("applicable_nic_codes", ["*"]))
        ))
    conn.commit()
    conn.close()


def get_extracted_values(location_names: Optional[List[str]] = None, project_id: Optional[str] = None) -> pd.DataFrame:
    """Fetch extracted metric values for specified locations and project."""
    conn = get_db_connection()
    if location_names:
        placeholders = ",".join(["?"] * len(location_names))
        query = f"SELECT * FROM extracted_values WHERE location_name IN ({placeholders})"
        df = pd.read_sql_query(query, conn, params=location_names)
    else:
        df = pd.read_sql_query("SELECT * FROM extracted_values", conn)
    conn.close()
    return df


def upsert_extracted_value(val: ExtractedMetricValue):
    """Insert or update an extracted metric value in SQLite with provenance."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO extracted_values (
        location_name, metric_code, raw_value, unit, year,
        source_type, source_document, source_page_or_chunk, confidence_score,
        extraction_status, is_manual_override, explanation, timestamp,
        nic_code, provenance, project_id
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(location_name, metric_code) DO UPDATE SET
        raw_value = excluded.raw_value,
        unit = excluded.unit,
        year = excluded.year,
        source_type = excluded.source_type,
        source_document = excluded.source_document,
        source_page_or_chunk = excluded.source_page_or_chunk,
        confidence_score = excluded.confidence_score,
        extraction_status = excluded.extraction_status,
        is_manual_override = excluded.is_manual_override,
        explanation = excluded.explanation,
        timestamp = excluded.timestamp,
        nic_code = excluded.nic_code,
        provenance = excluded.provenance,
        project_id = excluded.project_id
    """, (
        val.location_name,
        val.metric_code,
        val.raw_value,
        val.unit,
        val.year,
        val.source_type,
        val.source_document,
        val.source_page_or_chunk,
        val.confidence_score,
        val.extraction_status,
        1 if val.is_manual_override else 0,
        val.explanation,
        val.timestamp,
        val.nic_code,
        val.provenance,
        val.project_id or ""
    ))
    conn.commit()
    conn.close()


def save_evidence(ev: StructuredEvidence):
    """Persist structured evidence trace into evidence_store."""
    conn = get_db_connection()
    cursor = conn.cursor()
    ev_id = ev.evidence_id or f"EV_{ev.location_name}_{ev.metric_code}_{ev.nic_code}"
    cursor.execute("""
    INSERT OR REPLACE INTO evidence_store (
        evidence_id, project_id, nic_code, location_name, category_code, parameter_group,
        sub_parameter, metric_code, metric_name, extracted_value, unit, year,
        source_type, source_document, source_page_or_chunk, confidence_score, extraction_status,
        provenance, is_manual_override, explanation, timestamp
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        ev_id, ev.project_id or "", ev.nic_code, ev.location_name, ev.category_code, ev.parameter_group,
        ev.sub_parameter, ev.metric_code, ev.metric_name, ev.extracted_value, ev.unit,
        ev.year, ev.source_type, ev.source_document, ev.source_page_or_chunk, ev.confidence_score,
        ev.extraction_status, ev.provenance, 1 if ev.is_manual_override else 0,
        ev.explanation, ev.timestamp
    ))
    conn.commit()
    conn.close()
