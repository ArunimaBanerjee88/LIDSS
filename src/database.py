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


def migrate_extraction_project_key(conn):
    """Rebuild the legacy unique key atomically, preserving rows and indexes."""
    import re
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='extracted_values'").fetchone()
    if not row or not re.search(r"UNIQUE\s*\(\s*location_name\s*,\s*metric_code\s*\)", row[0], re.I):
        return
    sql = re.sub(r"UNIQUE\s*\(\s*location_name\s*,\s*metric_code\s*\)",
                 "UNIQUE(project_id, location_name, metric_code)", row[0], flags=re.I)
    sql = sql.replace("CREATE TABLE extracted_values", "CREATE TABLE extracted_values_new", 1)
    sql = sql.replace('CREATE TABLE "extracted_values"', 'CREATE TABLE extracted_values_new', 1)
    indexes = conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name='extracted_values' AND type IN ('index','trigger') AND sql IS NOT NULL").fetchall()
    conn.execute("SAVEPOINT project_key")
    try:
        conn.execute(sql)
        conn.execute("INSERT INTO extracted_values_new SELECT * FROM extracted_values")
        conn.execute("UPDATE extracted_values_new SET project_id='' WHERE project_id IS NULL")
        conn.execute("DROP TABLE extracted_values")
        conn.execute("ALTER TABLE extracted_values_new RENAME TO extracted_values")
        for index in indexes:
            conn.execute(index[0])
        conn.execute("RELEASE project_key")
    except Exception:
        conn.execute("ROLLBACK TO project_key")
        conn.execute("RELEASE project_key")
        raise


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
        if "source_agency" not in cols:
            cursor.execute("ALTER TABLE extracted_values ADD COLUMN source_agency TEXT DEFAULT ''")
        if "source_url" not in cols:
            cursor.execute("ALTER TABLE extracted_values ADD COLUMN source_url TEXT DEFAULT ''")
        if "benchmark_value" not in cols:
            cursor.execute("ALTER TABLE extracted_values ADD COLUMN benchmark_value REAL")
        if "benchmark_source" not in cols:
            cursor.execute("ALTER TABLE extracted_values ADD COLUMN benchmark_source TEXT DEFAULT ''")
        if "recovered_by_agent" not in cols:
            cursor.execute("ALTER TABLE extracted_values ADD COLUMN recovered_by_agent INTEGER DEFAULT 0")
        if "recovery_agent" not in cols:
            cursor.execute("ALTER TABLE extracted_values ADD COLUMN recovery_agent TEXT DEFAULT ''")
        if "metric_name" not in cols:
            cursor.execute("ALTER TABLE extracted_values ADD COLUMN metric_name TEXT DEFAULT ''")

    # 1b. Migrate evidence_store table
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='evidence_store'")
    if cursor.fetchone():
        e_cols = get_table_columns(cursor, "evidence_store")
        if "source_agency" not in e_cols:
            cursor.execute("ALTER TABLE evidence_store ADD COLUMN source_agency TEXT DEFAULT ''")
        if "source_url" not in e_cols:
            cursor.execute("ALTER TABLE evidence_store ADD COLUMN source_url TEXT DEFAULT ''")
        if "benchmark_value" not in e_cols:
            cursor.execute("ALTER TABLE evidence_store ADD COLUMN benchmark_value REAL")
        if "benchmark_source" not in e_cols:
            cursor.execute("ALTER TABLE evidence_store ADD COLUMN benchmark_source TEXT DEFAULT ''")

    # 2. Migrate parameters table
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='parameters'")
    if cursor.fetchone():
        cols = get_table_columns(cursor, "parameters")
        if "applicable_nic_codes" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN applicable_nic_codes TEXT DEFAULT '[\"*\"]'")
        if "definition" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN definition TEXT DEFAULT ''")
        if "geography_level" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN geography_level TEXT DEFAULT 'State'")
        if "source_name" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN source_name TEXT DEFAULT ''")
        if "source_url" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN source_url TEXT DEFAULT ''")
        if "source_type" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN source_type TEXT DEFAULT 'Govt Report / Policy'")
        if "reason_for_inclusion" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN reason_for_inclusion TEXT DEFAULT ''")
        if "extraction_guideline" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN extraction_guideline TEXT DEFAULT ''")
        if "current_weight" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN current_weight REAL DEFAULT 0.0")
        if "source_agency" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN source_agency TEXT DEFAULT ''")
        if "canonical_source_url" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN canonical_source_url TEXT DEFAULT ''")
        if "expected_document" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN expected_document TEXT DEFAULT ''")
        if "expected_table" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN expected_table TEXT DEFAULT ''")
        if "extraction_method" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN extraction_method TEXT DEFAULT 'official_web_adapter'")
        if "data_year" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN data_year INTEGER")
        if "source_status" not in cols:
            cursor.execute("ALTER TABLE parameters ADD COLUMN source_status TEXT DEFAULT 'verified'")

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
        if "geography_level" not in cols:
            cursor.execute("ALTER TABLE assessment_projects ADD COLUMN geography_level TEXT DEFAULT 'State'")
        if "final_nic_level" not in cols:
            cursor.execute("ALTER TABLE assessment_projects ADD COLUMN final_nic_level TEXT DEFAULT 'Division'")
        if "selected_states" not in cols:
            cursor.execute("ALTER TABLE assessment_projects ADD COLUMN selected_states TEXT DEFAULT '[]'")
        if "selected_districts" not in cols:
            cursor.execute("ALTER TABLE assessment_projects ADD COLUMN selected_districts TEXT DEFAULT '[]'")
        if "applied_parameters" not in cols:
            cursor.execute("ALTER TABLE assessment_projects ADD COLUMN applied_parameters TEXT DEFAULT '[]'")
        if "applied_weights" not in cols:
            cursor.execute("ALTER TABLE assessment_projects ADD COLUMN applied_weights TEXT DEFAULT '{}'")
        if "is_configuration_applied" not in cols:
            cursor.execute("ALTER TABLE assessment_projects ADD COLUMN is_configuration_applied INTEGER DEFAULT 0")
        if "scoring_timestamp" not in cols:
            cursor.execute("ALTER TABLE assessment_projects ADD COLUMN scoring_timestamp TEXT DEFAULT ''")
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
        if "nearest_port_name" not in cols:
            cursor.execute("ALTER TABLE locations ADD COLUMN nearest_port_name TEXT DEFAULT ''")
        if "nearest_port_km" not in cols:
            cursor.execute("ALTER TABLE locations ADD COLUMN nearest_port_km REAL DEFAULT 0.0")
        if "alternative_port_name" not in cols:
            cursor.execute("ALTER TABLE locations ADD COLUMN alternative_port_name TEXT DEFAULT ''")
        if "alternative_port_km" not in cols:
            cursor.execute("ALTER TABLE locations ADD COLUMN alternative_port_km REAL DEFAULT 0.0")
        if "port_comparison_summary" not in cols:
            cursor.execute("ALTER TABLE locations ADD COLUMN port_comparison_summary TEXT DEFAULT ''")
        if "port_source_name" not in cols:
            cursor.execute("ALTER TABLE locations ADD COLUMN port_source_name TEXT DEFAULT 'Indian Ports Association (Sagarmala / IPA National Maritime Portal)'")
        if "port_source_url" not in cols:
            cursor.execute("ALTER TABLE locations ADD COLUMN port_source_url TEXT DEFAULT 'https://ipa.nic.in'")
        if "power_rating_source" not in cols:
            cursor.execute("ALTER TABLE locations ADD COLUMN power_rating_source TEXT DEFAULT 'Central Electricity Authority (CEA) / NITI Aayog SECI'")
        if "power_rating_description" not in cols:
            cursor.execute("ALTER TABLE locations ADD COLUMN power_rating_description TEXT DEFAULT 'Measures continuous industrial feeder uptime (>99.5%) and AT&C loss stability to eliminate costly diesel generator OPEX.'")
        if "feeder_uptime_pct" not in cols:
            cursor.execute("ALTER TABLE locations ADD COLUMN feeder_uptime_pct REAL DEFAULT 99.0")
        if "atc_loss_pct" not in cols:
            cursor.execute("ALTER TABLE locations ADD COLUMN atc_loss_pct REAL DEFAULT 12.0")
        if "outage_deficit_pct" not in cols:
            cursor.execute("ALTER TABLE locations ADD COLUMN outage_deficit_pct REAL DEFAULT 0.1")

    migrate_extraction_project_key(conn)
    conn.commit()


# ALL-INDIA LOCATION MASTER: All 28 States, 8 UTs, and Comprehensive Official Districts
from src.database_locations import ALL_INDIA_MASTER_LOCATIONS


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
        geography_level TEXT DEFAULT 'State',
        final_nic_level TEXT DEFAULT 'Division',
        selected_states TEXT DEFAULT '[]',
        selected_districts TEXT DEFAULT '[]',
        selected_locations TEXT,
        selected_categories TEXT,
        custom_weights TEXT,
        applied_parameters TEXT DEFAULT '[]',
        applied_weights TEXT DEFAULT '{}',
        is_configuration_applied INTEGER DEFAULT 0,
        scoring_timestamp TEXT DEFAULT '',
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

    # 3. Locations table (All 28 States, 8 UTs, and Comprehensive Official Districts)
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
        land_availability_rating REAL,
        nearest_port_name TEXT DEFAULT '',
        nearest_port_km REAL DEFAULT 0.0,
        alternative_port_name TEXT DEFAULT '',
        alternative_port_km REAL DEFAULT 0.0,
        port_comparison_summary TEXT DEFAULT '',
        port_source_name TEXT DEFAULT 'Indian Ports Association (Sagarmala / IPA National Maritime Portal)',
        port_source_url TEXT DEFAULT 'https://ipa.nic.in',
        power_rating_source TEXT DEFAULT 'Central Electricity Authority (CEA) / NITI Aayog SECI',
        power_rating_description TEXT DEFAULT 'Measures continuous industrial feeder uptime (>99.5%) and AT&C loss stability to eliminate costly diesel generator OPEX.',
        feeder_uptime_pct REAL DEFAULT 99.0,
        atc_loss_pct REAL DEFAULT 12.0,
        outage_deficit_pct REAL DEFAULT 0.1
    )
    """)

    # 3b. User Uploaded Sources Memory
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS user_uploaded_sources (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        location_name TEXT,
        metric_code TEXT,
        metric_name TEXT DEFAULT '',
        source_type TEXT,
        source_name TEXT,
        file_path_or_url TEXT,
        extracted_value REAL,
        unit TEXT,
        timestamp TEXT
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
        definition TEXT DEFAULT '',
        unit TEXT,
        scoring_type TEXT,
        level TEXT,
        geography_level TEXT DEFAULT 'State',
        default_weight REAL DEFAULT 0.0,
        current_weight REAL DEFAULT 0.0,
        reference_value REAL,
        data_type TEXT,
        expected_source_type TEXT,
        source_name TEXT DEFAULT '',
        source_url TEXT DEFAULT '',
        source_type TEXT DEFAULT 'Govt Report / Policy',
        reason_for_inclusion TEXT DEFAULT '',
        extraction_guideline TEXT DEFAULT '',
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
        metric_name TEXT DEFAULT '',
        raw_value TEXT,
        unit TEXT,
        year INTEGER,
        source_type TEXT DEFAULT 'PDF',
        source_agency TEXT DEFAULT '',
        source_url TEXT DEFAULT '',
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
        benchmark_value REAL,
        benchmark_source TEXT DEFAULT '',
        recovered_by_agent INTEGER DEFAULT 0,
        recovery_agent TEXT DEFAULT '',
        UNIQUE(project_id, location_name, metric_code)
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
        benchmark_value REAL,
        benchmark_source TEXT DEFAULT '',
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

    # 8. Persistent Agent 1 recovery audit history
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS agent1_recovery_attempts (
        attempt_id TEXT PRIMARY KEY,
        project_id TEXT DEFAULT '',
        location_name TEXT NOT NULL,
        state_name TEXT DEFAULT '',
        district_name TEXT DEFAULT '',
        geography_level TEXT DEFAULT '',
        metric_code TEXT NOT NULL,
        metric_name TEXT DEFAULT '',
        status TEXT NOT NULL,
        recovered_value TEXT,
        unit TEXT DEFAULT '',
        year INTEGER,
        confidence_score REAL,
        source_url TEXT DEFAULT '',
        source_title TEXT DEFAULT '',
        source_type TEXT DEFAULT '',
        evidence_quote TEXT DEFAULT '',
        candidate_value TEXT,
        candidate_unit TEXT DEFAULT '',
        candidate_year INTEGER,
        candidate_confidence_score REAL,
        candidate_source_url TEXT DEFAULT '',
        candidate_source_title TEXT DEFAULT '',
        candidate_evidence_quote TEXT DEFAULT '',
        candidate_geography_level TEXT DEFAULT '',
        verification_status TEXT DEFAULT '',
        search_queries_json TEXT DEFAULT '[]',
        discovered_sources_json TEXT DEFAULT '[]',
        fetched_sources_json TEXT DEFAULT '[]',
        providers_json TEXT DEFAULT '[]',
        diagnostic TEXT DEFAULT '',
        started_at TEXT NOT NULL,
        completed_at TEXT,
        created_at TEXT NOT NULL
    )
    """)
    cursor.execute("""
    CREATE INDEX IF NOT EXISTS idx_agent1_project_created
    ON agent1_recovery_attempts(project_id, created_at DESC)
    """)
    cursor.execute("""
    CREATE INDEX IF NOT EXISTS idx_agent1_location_metric
    ON agent1_recovery_attempts(location_name, metric_code, created_at DESC)
    """)

    # 9. Persistent Agent 2 industrial site due-diligence history
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS agent2_site_searches (
        attempt_id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        winner_location TEXT NOT NULL,
        geography_level TEXT NOT NULL,
        sector_name TEXT NOT NULL,
        nic_code TEXT DEFAULT '',
        status TEXT NOT NULL,
        result_json TEXT DEFAULT '{}',
        search_queries_json TEXT DEFAULT '[]',
        discovered_sources_json TEXT DEFAULT '[]',
        diagnostic TEXT DEFAULT '',
        started_at TEXT NOT NULL,
        completed_at TEXT,
        created_at TEXT NOT NULL
    )
    """)
    cursor.execute("""
    CREATE INDEX IF NOT EXISTS idx_agent2_project_created
    ON agent2_site_searches(project_id, created_at DESC)
    """)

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

    cursor.execute("SELECT COUNT(*) FROM locations")
    locations_count = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM pragma_table_info('locations') WHERE name='feeder_uptime_pct'")
    has_feeder_col = cursor.fetchone()[0] > 0
    if locations_count < 200 or not has_feeder_col or force_reload:
        cursor.execute("DELETE FROM locations")
        for loc_row in ALL_INDIA_MASTER_LOCATIONS:
            cursor.execute("""
            INSERT OR REPLACE INTO locations (
                location_id, location_name, state, district, level, tier, region,
                industrial_corridor, major_port_access, rail_connectivity, airport_proximity_km,
                power_reliability_rating, land_availability_rating,
                nearest_port_name, nearest_port_km, alternative_port_name, alternative_port_km,
                port_comparison_summary, port_source_name, port_source_url,
                power_rating_source, power_rating_description,
                feeder_uptime_pct, atc_loss_pct, outage_deficit_pct
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, loc_row)

    # Bhopal is an approved selector district absent from the legacy master.
    # Leave enrichment fields empty so extraction must obtain actual evidence.
    cursor.execute("""
        INSERT OR IGNORE INTO locations (
            location_id, location_name, state, district, level,
            tier, region, industrial_corridor, major_port_access, rail_connectivity,
            airport_proximity_km, power_reliability_rating, land_availability_rating,
            nearest_port_name, nearest_port_km, alternative_port_name, alternative_port_km,
            port_comparison_summary, port_source_name, port_source_url,
            power_rating_source, power_rating_description,
            feeder_uptime_pct, atc_loss_pct, outage_deficit_pct
        ) VALUES (
            'LOC-MP-BHOPAL', 'Bhopal District', 'Madhya Pradesh', 'Bhopal', 'District',
            NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL,
            NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL,
            NULL, NULL, NULL
        )
    """)

    # Seed Dynamic Parameters from the Manufacturing section without substituting a specific NIC class.
    cursor.execute("SELECT COUNT(*) FROM parameters")
    params_count = cursor.fetchone()[0]
    if params_count == 0 or force_reload:
        df_params = global_parameter_registry.discover_parameters_df("C")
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
def create_project(project_name: str, sector_nic: str = "", sector_name: str = "Pending Classification", locations: Optional[List[str]] = None) -> Project:
    """Create a new custom dedicated project session and persist in SQLite."""
    conn = get_db_connection()
    cursor = conn.cursor()
    proj_id = f"PRJ-{uuid.uuid4().hex[:8].upper()}"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    loc_list = locations if locations is not None else []

    proj = Project(
        project_id=proj_id,
        project_name=project_name,
        sector_id=sector_nic,
        nic_code=sector_nic,
        sector_name=sector_name,
        geography_level="State",
        final_nic_level="Division",
        selected_states=loc_list,
        selected_districts=[],
        selected_locations=loc_list,
        selected_categories=["Logistics Infrastructure", "Utilities Infrastructure", "Manufacturing Ecosystem", "Manpower Ecosystem", "Regulatory and Government Structure", "Incentive Analysis"],
        custom_weights={},
        applied_parameters=[],
        applied_weights={},
        is_configuration_applied=False,
        scoring_timestamp="",
        summary_scores={},
        ppt_report_path="",
        status="Active",
        created_at=now_str,
        updated_at=now_str
    )

    cursor.execute("""
    INSERT INTO assessment_projects (
        project_id, project_name, sector_id, nic_code, sector_name,
        geography_level, final_nic_level, selected_states, selected_districts,
        selected_locations, selected_categories, custom_weights,
        applied_parameters, applied_weights, is_configuration_applied, scoring_timestamp,
        summary_scores, ppt_report_path, status, created_at, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        proj.project_id, proj.project_name, proj.sector_id, proj.nic_code, proj.sector_name,
        proj.geography_level or "State", proj.final_nic_level or "Division",
        json.dumps(proj.selected_states), json.dumps(proj.selected_districts),
        json.dumps(proj.selected_locations), json.dumps(proj.selected_categories),
        json.dumps(proj.custom_weights), json.dumps(proj.applied_parameters),
        json.dumps(proj.applied_weights), 1 if proj.is_configuration_applied else 0,
        proj.scoring_timestamp or "",
        json.dumps(proj.summary_scores),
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

    def _get_val(k: str, default: Any = "") -> Any:
        try:
            return row[k] if row[k] is not None else default
        except (IndexError, KeyError):
            return default

    def _get_json(k: str, default: Any = None) -> Any:
        try:
            val = row[k]
            return json.loads(val) if val else (default if default is not None else [])
        except (IndexError, KeyError, Exception):
            return default if default is not None else []

    return Project(
        project_id=row["project_id"],
        project_name=row["project_name"],
        sector_id=_get_val("sector_id", ""),
        nic_code=_get_val("nic_code", _get_val("sector_id", "")),
        sector_name=_get_val("sector_name", ""),
        geography_level=_get_val("geography_level", "State"),
        final_nic_level=_get_val("final_nic_level", "Division"),
        selected_states=_get_json("selected_states", []),
        selected_districts=_get_json("selected_districts", []),
        selected_locations=_get_json("selected_locations", []),
        selected_categories=_get_json("selected_categories", []),
        custom_weights=_get_json("custom_weights", {}),
        applied_parameters=_get_json("applied_parameters", []),
        applied_weights=_get_json("applied_weights", {}),
        is_configuration_applied=bool(_get_val("is_configuration_applied", 0)),
        scoring_timestamp=_get_val("scoring_timestamp", ""),
        summary_scores=_get_json("summary_scores", {}),
        ppt_report_path=_get_val("ppt_report_path", ""),
        status=_get_val("status", "Active"),
        created_at=_get_val("created_at", ""),
        updated_at=_get_val("updated_at", "")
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
        geography_level = ?,
        final_nic_level = ?,
        selected_states = ?,
        selected_districts = ?,
        selected_locations = ?,
        selected_categories = ?,
        custom_weights = ?,
        applied_parameters = ?,
        applied_weights = ?,
        is_configuration_applied = ?,
        scoring_timestamp = ?,
        summary_scores = ?,
        ppt_report_path = ?,
        status = ?,
        updated_at = ?
    WHERE project_id = ?
    """, (
        project.project_name, project.sector_id, project.nic_code, project.sector_name,
        project.geography_level or "State", project.final_nic_level or "Division",
        json.dumps(project.selected_states), json.dumps(project.selected_districts),
        json.dumps(project.selected_locations), json.dumps(project.selected_categories),
        json.dumps(project.custom_weights), json.dumps(project.applied_parameters),
        json.dumps(project.applied_weights), 1 if project.is_configuration_applied else 0,
        project.scoring_timestamp or "",
        json.dumps(project.summary_scores),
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


def delete_project(project_id: str) -> bool:
    """Permanently delete project and its associated records from SQLite database."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM assessment_projects WHERE project_id = ?", (project_id,))
    cursor.execute("DELETE FROM extracted_values WHERE project_id = ?", (project_id,))
    cursor.execute("DELETE FROM evidence_store WHERE project_id = ?", (project_id,))
    cursor.execute("DELETE FROM agent1_recovery_attempts WHERE project_id = ?", (project_id,))
    cursor.execute("DELETE FROM agent2_site_searches WHERE project_id = ?", (project_id,))
    conn.commit()
    conn.close()
    return True


def save_uploaded_source_memory(
    location_name: str,
    metric_code: str,
    source_type: str,
    source_name: str,
    file_path_or_url: str,
    extracted_value: Optional[float] = None,
    unit: str = ""
) -> None:
    """Save an uploaded user source document or URL into persistent system memory."""
    conn = get_db_connection()
    cursor = conn.cursor()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("""
    INSERT INTO user_uploaded_sources (
        location_name, metric_code, source_type, source_name,
        file_path_or_url, extracted_value, unit, timestamp
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        location_name, metric_code, source_type, source_name,
        file_path_or_url, extracted_value, unit, now_str
    ))
    conn.commit()
    conn.close()


def get_uploaded_source_memory(location_name: str, metric_code: str) -> Optional[Dict[str, Any]]:
    """Retrieve remembered user-uploaded source for a metric and location if available."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
    SELECT * FROM user_uploaded_sources
    WHERE location_name = ? AND metric_code = ?
    ORDER BY id DESC LIMIT 1
    """, (location_name, metric_code))
    row = cursor.fetchone()
    conn.close()
    if row:
        return dict(row)
    return None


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


def get_extracted_values(
    location_names: Optional[List[str]] = None,
    project_id: Optional[str] = None
) -> pd.DataFrame:

    conn = get_db_connection()

    conditions = []
    params = []

    if project_id:
        conditions.append("project_id = ?")
        params.append(project_id)

    if location_names:
        placeholders = ",".join(["?"] * len(location_names))
        conditions.append(f"location_name IN ({placeholders})")
        params.extend(location_names)

    query = "SELECT * FROM extracted_values"

    if conditions:
        query += " WHERE " + " AND ".join(conditions)

    df = pd.read_sql_query(query, conn, params=params)
    conn.close()

    return df


def upsert_extracted_value(val: ExtractedMetricValue):
    """Insert or update an extracted metric value in SQLite with provenance."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO extracted_values (
        location_name, metric_code, metric_name, raw_value, unit, year,
        source_agency, source_url, source_type, source_document, source_page_or_chunk, confidence_score,
        extraction_status, is_manual_override, explanation, timestamp,
        nic_code, provenance, project_id, benchmark_value, benchmark_source,
        recovered_by_agent, recovery_agent
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(project_id, location_name, metric_code) DO UPDATE SET
        raw_value = excluded.raw_value,
        metric_name = excluded.metric_name,
        unit = excluded.unit,
        year = excluded.year,
        source_agency = excluded.source_agency,
        source_url = excluded.source_url,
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
        project_id = excluded.project_id,
        benchmark_value = excluded.benchmark_value,
        benchmark_source = excluded.benchmark_source,
        recovered_by_agent = excluded.recovered_by_agent,
        recovery_agent = excluded.recovery_agent
    WHERE NOT (COALESCE(extracted_values.is_manual_override, 0) = 1
               AND COALESCE(excluded.is_manual_override, 0) = 0
               AND COALESCE(extracted_values.project_id, '') = COALESCE(excluded.project_id, ''))
    """, (
        val.location_name,
        val.metric_code,
        val.metric_name,
        val.raw_value,
        val.unit,
        val.year,
        val.source_agency or "",
        val.source_url or "",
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
        val.project_id or "",
        val.benchmark_value,
        val.benchmark_source,
        1 if getattr(val, "recovered_by_agent", False) else 0,
        getattr(val, "recovery_agent", "") or ""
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
        source_agency, source_url, source_type, source_document, source_page_or_chunk, confidence_score, extraction_status,
        provenance, is_manual_override, explanation, benchmark_value, benchmark_source, timestamp
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        ev_id, ev.project_id or "", ev.nic_code, ev.location_name, ev.category_code, ev.parameter_group,
        ev.sub_parameter, ev.metric_code, ev.metric_name, ev.extracted_value, ev.unit,
        ev.year, ev.source_agency or "", ev.source_url or "", ev.source_type, ev.source_document, ev.source_page_or_chunk, ev.confidence_score,
        ev.extraction_status, ev.provenance, 1 if ev.is_manual_override else 0,
        ev.explanation, getattr(ev, "benchmark_value", None), getattr(ev, "benchmark_source", ""), ev.timestamp
    ))
    conn.commit()
    conn.close()


# -----------------------------------------------------------------------------
# AGENT 1 — PERSISTENT RECOVERY AUDIT REPOSITORY
# -----------------------------------------------------------------------------
def _json_text(value: Any) -> str:
    return json.dumps(value if value is not None else [], ensure_ascii=False, default=str)


def create_agent1_attempt(payload: Dict[str, Any]) -> None:
    """Persist a recovery attempt before discovery starts so failures are never lost."""
    conn = get_db_connection()
    try:
        conn.execute("""
            INSERT INTO agent1_recovery_attempts (
                attempt_id, project_id, location_name, state_name, district_name,
                geography_level, metric_code, metric_name, status, unit,
                search_queries_json, discovered_sources_json, fetched_sources_json,
                providers_json, diagnostic, started_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            payload["attempt_id"], payload.get("project_id") or "",
            payload["location_name"], payload.get("state_name") or "",
            payload.get("district_name") or "", payload.get("geography_level") or "",
            payload["metric_code"], payload.get("metric_name") or "",
            payload.get("status", "RECOVERING"), payload.get("unit") or "",
            _json_text(payload.get("search_queries")),
            _json_text(payload.get("discovered_sources")),
            _json_text(payload.get("fetched_sources")),
            _json_text(payload.get("providers")),
            payload.get("diagnostic") or "",
            payload["started_at"], payload["started_at"],
        ))
        conn.commit()
    finally:
        conn.close()


def update_agent1_attempt(attempt_id: str, payload: Dict[str, Any]) -> None:
    """Update the durable audit row with final evidence and recovery outcome."""
    conn = get_db_connection()
    try:
        conn.execute("""
            UPDATE agent1_recovery_attempts
            SET state_name = ?, district_name = ?, geography_level = ?, status = ?,
                recovered_value = ?, unit = ?, year = ?, confidence_score = ?,
                source_url = ?, source_title = ?, source_type = ?, evidence_quote = ?,
                candidate_value = ?, candidate_unit = ?, candidate_year = ?,
                candidate_confidence_score = ?, candidate_source_url = ?, candidate_source_title = ?,
                candidate_evidence_quote = ?, candidate_geography_level = ?, verification_status = ?,
                search_queries_json = ?, discovered_sources_json = ?,
                fetched_sources_json = ?, providers_json = ?, diagnostic = ?,
                completed_at = ?
            WHERE attempt_id = ?
        """, (
            payload.get("state_name") or "", payload.get("district_name") or "",
            payload.get("geography_level") or "", payload.get("status", "FAILED"),
            None if payload.get("recovered_value") is None else str(payload.get("recovered_value")),
            payload.get("unit") or "", payload.get("year"),
            payload.get("confidence_score"), payload.get("source_url") or "",
            payload.get("source_title") or "", payload.get("source_type") or "",
            payload.get("evidence_quote") or "",
            None if payload.get("candidate_value") is None else str(payload.get("candidate_value")),
            payload.get("candidate_unit") or "", payload.get("candidate_year"),
            payload.get("candidate_confidence_score"), payload.get("candidate_source_url") or "",
            payload.get("candidate_source_title") or "", payload.get("candidate_evidence_quote") or "",
            payload.get("candidate_geography_level") or "",
            "ACCEPTED" if payload.get("status") == "RECOVERED" else ("REJECTED" if payload.get("candidate_value") is not None else "NOT_RETURNED"),
            _json_text(payload.get("search_queries")),
            _json_text(payload.get("discovered_sources")),
            _json_text(payload.get("fetched_sources")),
            _json_text(payload.get("providers")),
            payload.get("diagnostic") or "", payload.get("completed_at"),
            attempt_id,
        ))
        conn.commit()
    finally:
        conn.close()


def get_agent1_attempts(
    project_id: Optional[str] = None,
    location_name: Optional[str] = None,
    metric_code: Optional[str] = None,
    limit: int = 100,
) -> List[Dict[str, Any]]:
    """Return newest persistent Agent 1 attempts with decoded source/query metadata."""
    conn = get_db_connection()
    try:
        clauses, params = [], []
        if project_id:
            clauses.append("project_id = ?")
            params.append(project_id)
        if location_name:
            clauses.append("location_name = ?")
            params.append(location_name)
        if metric_code:
            clauses.append("metric_code = ?")
            params.append(metric_code)
        query = "SELECT * FROM agent1_recovery_attempts"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(max(1, min(int(limit), 500)))
        rows = conn.execute(query, params).fetchall()
        output = []
        for row in rows:
            item = dict(row)
            for column, target in (
                ("search_queries_json", "search_queries"),
                ("discovered_sources_json", "discovered_sources"),
                ("fetched_sources_json", "fetched_sources"),
                ("providers_json", "providers"),
            ):
                try:
                    item[target] = json.loads(item.pop(column) or "[]")
                except (TypeError, json.JSONDecodeError):
                    item[target] = []
                    item.pop(column, None)
            value = item.get("recovered_value")
            if value is not None:
                try:
                    item["recovered_value"] = float(value)
                except (TypeError, ValueError):
                    pass
            output.append(item)
        return output
    finally:
        conn.close()


# -----------------------------------------------------------------------------
# AGENT 2 — INDUSTRIAL SITE DUE-DILIGENCE AUDIT REPOSITORY
# -----------------------------------------------------------------------------
def create_agent2_search(payload: Dict[str, Any]) -> None:
    """Persist Agent 2 before web discovery begins."""
    conn = get_db_connection()
    try:
        conn.execute("""
            INSERT INTO agent2_site_searches (
                attempt_id, project_id, winner_location, geography_level,
                sector_name, nic_code, status, result_json, search_queries_json,
                discovered_sources_json, diagnostic, started_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            payload["attempt_id"], payload["project_id"], payload["winner_location"],
            payload["geography_level"], payload["sector_name"], payload.get("nic_code") or "",
            payload.get("status", "SEARCHING"),
            _json_text(payload.get("result", {})),
            _json_text(payload.get("search_queries")),
            _json_text(payload.get("discovered_sources")),
            payload.get("diagnostic") or "", payload["started_at"], payload["started_at"],
        ))
        conn.commit()
    finally:
        conn.close()


def update_agent2_search(attempt_id: str, payload: Dict[str, Any]) -> None:
    """Finalize Agent 2 with the verified result or an explicit no-result state."""
    conn = get_db_connection()
    try:
        conn.execute("""
            UPDATE agent2_site_searches
            SET status = ?, result_json = ?, search_queries_json = ?,
                discovered_sources_json = ?, diagnostic = ?, completed_at = ?
            WHERE attempt_id = ?
        """, (
            payload.get("status", "FAILED"), _json_text(payload.get("result", {})),
            _json_text(payload.get("search_queries")),
            _json_text(payload.get("discovered_sources")),
            payload.get("diagnostic") or "", payload.get("completed_at"), attempt_id,
        ))
        conn.commit()
    finally:
        conn.close()


def get_latest_agent2_search(
    project_id: str,
    geography_level: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Return the newest Agent 2 result for a project and optional hierarchy level."""
    conn = get_db_connection()
    try:
        params: List[Any] = [project_id]
        query = "SELECT * FROM agent2_site_searches WHERE project_id = ?"
        if geography_level:
            query += " AND lower(geography_level) = lower(?)"
            params.append(geography_level)
        query += " ORDER BY created_at DESC LIMIT 1"
        row = conn.execute(query, params).fetchone()
        if not row:
            return None
        item = dict(row)
        for column, target, empty in (
            ("result_json", "result", {}),
            ("search_queries_json", "search_queries", []),
            ("discovered_sources_json", "discovered_sources", []),
        ):
            try:
                item[target] = json.loads(item.pop(column) or json.dumps(empty))
            except (TypeError, json.JSONDecodeError):
                item[target] = empty
                item.pop(column, None)
        return item
    finally:
        conn.close()
