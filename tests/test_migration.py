"""Unit tests for SQLite schema migration, column detection, idempotency, and constraint preservation."""

import sqlite3
import tempfile
import unittest
from pathlib import Path
import sys

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.database import init_db, migrate_schema, get_table_columns, upsert_extracted_value, get_db_connection
from src.models import ExtractedMetricValue


class TestSchemaMigration(unittest.TestCase):

    def setUp(self):
        """Create a temporary sqlite database file for isolated migration testing."""
        self.temp_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.temp_path = Path(self.temp_file.name)
        self.temp_file.close()

    def tearDown(self):
        """Clean up temporary database file."""
        if self.temp_path.exists():
            try:
                self.temp_path.unlink()
            except Exception:
                pass

    def test_legacy_database_migration_preserves_data_and_adds_nic_columns(self):
        """Test migrating an old pre-NIC schema to the enhanced schema without data loss."""
        # 1. Create legacy schema in the temp DB
        conn = sqlite3.connect(self.temp_path)
        cursor = conn.cursor()

        # Legacy extracted_values table (NO nic_code, NO provenance)
        cursor.execute("""
        CREATE TABLE extracted_values (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            location_name TEXT,
            metric_code TEXT,
            raw_value REAL,
            unit TEXT,
            year INTEGER,
            source_document TEXT,
            source_page_or_chunk TEXT,
            confidence_score REAL,
            extraction_status TEXT,
            is_manual_override INTEGER,
            explanation TEXT,
            timestamp TEXT,
            UNIQUE(location_name, metric_code)
        )
        """)

        # Legacy parameters table (NO applicable_nic_codes)
        cursor.execute("""
        CREATE TABLE parameters (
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
            is_active INTEGER
        )
        """)

        # Insert legacy test row into extracted_values
        cursor.execute("""
        INSERT INTO extracted_values (
            location_name, metric_code, raw_value, unit, year,
            source_document, source_page_or_chunk, confidence_score,
            extraction_status, is_manual_override, explanation, timestamp
        ) VALUES (
            'Gujarat', 'UTL-ELE-001', 44200.0, 'MW', 2023,
            'CEA Legacy Report', 'Page 10', 0.95,
            'extracted', 0, 'Legacy power reading', '2025-01-01 00:00:00'
        )
        """)

        conn.commit()

        # Verify old columns before migration
        old_cols = get_table_columns(cursor, "extracted_values")
        self.assertNotIn("nic_code", old_cols)
        self.assertNotIn("provenance", old_cols)

        param_old_cols = get_table_columns(cursor, "parameters")
        self.assertNotIn("applicable_nic_codes", param_old_cols)

        conn.close()

        # 2. Run init_db on the legacy database to trigger safe migration
        init_db(force_reload=False, db_path=self.temp_path)

        # 3. Verify columns after migration
        conn_after = sqlite3.connect(self.temp_path)
        cursor_after = conn_after.cursor()

        new_cols = get_table_columns(cursor_after, "extracted_values")
        self.assertIn("nic_code", new_cols)
        self.assertIn("provenance", new_cols)

        new_param_cols = get_table_columns(cursor_after, "parameters")
        self.assertIn("applicable_nic_codes", new_param_cols)

        # 4. Verify existing legacy data was preserved
        cursor_after.execute("SELECT location_name, metric_code, raw_value, nic_code, provenance FROM extracted_values WHERE metric_code = 'UTL-ELE-001'")
        row = cursor_after.fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], "Gujarat")
        self.assertEqual(row[1], "UTL-ELE-001")
        self.assertEqual(row[2], 44200.0)

        # 5. Verify UNIQUE constraint on (location_name, metric_code) is preserved
        # Inserting conflicting row should trigger UNIQUE constraint failure if using raw INSERT
        with self.assertRaises(sqlite3.IntegrityError):
            cursor_after.execute("""
            INSERT INTO extracted_values (location_name, metric_code, raw_value)
            VALUES ('Gujarat', 'UTL-ELE-001', 50000.0)
            """)

        conn_after.close()

    def test_fresh_database_initialization(self):
        """Test initializing a brand-new database creates all tables with full schema."""
        init_db(force_reload=True, db_path=self.temp_path)

        conn = sqlite3.connect(self.temp_path)
        cursor = conn.cursor()

        # Verify all tables exist
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = {r[0] for r in cursor.fetchall()}
        self.assertIn("nic_hierarchy", tables)
        self.assertIn("parameters", tables)
        self.assertIn("extracted_values", tables)
        self.assertIn("evidence_store", tables)
        self.assertIn("locations", tables)

        # Verify extracted_values columns
        cols = get_table_columns(cursor, "extracted_values")
        self.assertIn("nic_code", cols)
        self.assertIn("provenance", cols)
        self.assertIn("confidence_score", cols)

        conn.close()

    def test_idempotency_of_migration(self):
        """Test that running init_db / migrate_schema repeatedly produces zero errors."""
        init_db(force_reload=False, db_path=self.temp_path)
        # Run second time
        init_db(force_reload=False, db_path=self.temp_path)
        # Run third time
        init_db(force_reload=False, db_path=self.temp_path)

        conn = sqlite3.connect(self.temp_path)
        cursor = conn.cursor()
        cols = get_table_columns(cursor, "extracted_values")
        self.assertIn("nic_code", cols)
        conn.close()


if __name__ == "__main__":
    unittest.main()
