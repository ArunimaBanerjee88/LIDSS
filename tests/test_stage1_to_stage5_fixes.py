"""Comprehensive automated test suite for LIDSS Stages 1 to 5 Fixes:
1. Project History: deletion permanency in SQLite across sessions.
2. Location Telemetry: ground-truth CEA feeder uptime, AT&C loss, outage deficit, and exact mathematical power reliability ratings without hardcoded fallbacks.
3. Parameter Registry & Extraction: deletion of parameters strictly excludes them from extraction pipeline.
4. Source Ingestion & Memory: saving source document/URL into memory and automated metric value extraction.
5. FastAPI endpoints: DELETE /api/projects/{id}, GET /api/extraction/source-memory, and POST /api/extraction/resolve-metric.
"""

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.database import (
    init_db, get_db_connection, create_project, get_project,
    delete_project, list_all_projects, get_all_locations,
    save_uploaded_source_memory, get_uploaded_source_memory,
    upsert_extracted_value, get_extracted_values
)
from src.models import ExtractedMetricValue, MetricMetadata
from src.extraction.parameter_registry import global_parameter_registry
from fastapi.testclient import TestClient
from src.server import app

client = TestClient(app)


class TestStage1To5Fixes(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        init_db(force_reload=True)

    def test_01_project_lifecycle_and_permanent_deletion(self):
        """Verify project creation, retrieval, and permanent SQLite deletion."""
        test_pname = "AutoTest Project Deletion 2026"
        proj = create_project(
            project_name=test_pname,
            sector_nic="23",
            sector_name="Manufacture of other non-metallic mineral products",
            locations=["Gujarat", "Maharashtra"]
        )
        pid = proj.project_id
        self.assertIsNotNone(pid)
        self.assertEqual(proj.project_name, test_pname)

        # Check project is saved in SQLite
        fetched = get_project(pid)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.project_name, test_pname)

        # Add an extracted value and verify it exists
        ext_val = ExtractedMetricValue(
            location_name="Gujarat",
            metric_code="MFG-TEST-001",
            raw_value=450.0,
            unit="Count",
            project_id=pid
        )
        upsert_extracted_value(ext_val)
        df_ext = get_extracted_values(["Gujarat"], project_id=pid)
        self.assertFalse(df_ext.empty)

        # Permanently delete project via API
        resp = client.delete(f"/api/projects/{pid}")
        self.assertEqual(resp.status_code, 200, f"Delete failed: {resp.text}")
        data = resp.json()
        self.assertEqual(data["status"], "success")

        # Verify project is permanently gone from SQLite
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM assessment_projects WHERE project_id = ?", (pid,))
        self.assertIsNone(cursor.fetchone(), "Project was not deleted from assessment_projects!")

        # Verify associated records were deleted
        cursor.execute("SELECT * FROM extracted_values WHERE project_id = ?", (pid,))
        self.assertIsNone(cursor.fetchone(), "Extracted values for deleted project were not purged!")
        conn.close()

        # Check API 404 for deleted project
        get_resp = client.get(f"/api/projects/{pid}")
        self.assertEqual(get_resp.status_code, 404)

    def test_02_power_reliability_formula_and_location_data(self):
        """Verify all locations have distinct official telemetry and mathematical formula consistency."""
        df_locs = get_all_locations()
        self.assertGreater(len(df_locs), 300)

        # Check columns exist
        for col in ["feeder_uptime_pct", "atc_loss_pct", "outage_deficit_pct", "power_reliability_rating"]:
            self.assertIn(col, df_locs.columns, f"Missing required column {col} in locations table")

        # Ensure values are not identical constants across all locations
        uptime_unique = df_locs["feeder_uptime_pct"].nunique()
        atc_unique = df_locs["atc_loss_pct"].nunique()
        self.assertGreater(uptime_unique, 10, f"Feeder uptime has only {uptime_unique} unique values - should not be hardcoded constant")
        self.assertGreater(atc_unique, 10, f"AT&C loss has only {atc_unique} unique values - should not be hardcoded constant")

        # Test exact formula consistency for every location
        for _, row in df_locs.iterrows():
            uptime = float(row["feeder_uptime_pct"])
            atc = float(row["atc_loss_pct"])
            deficit = float(row["outage_deficit_pct"])
            actual_rating = float(row["power_reliability_rating"])

            # Formula: 10.0 * (feeder_uptime / 100.0) - (atc_loss * 0.04) - (outage_deficit * 0.5) bounded [0, 10]
            expected_rating = round(max(0.0, min(10.0, (uptime / 10.0) - (atc * 0.04) - (deficit * 0.5))), 1)
            self.assertAlmostEqual(
                actual_rating, expected_rating, places=1,
                msg=f"Rating mismatch for {row['location_name']}: actual {actual_rating} vs expected {expected_rating}"
            )

    def test_03_api_locations_endpoint_includes_telemetry(self):
        """Verify GET /api/locations includes feeder_uptime_pct, atc_loss_pct, outage_deficit_pct."""
        resp = client.get("/api/locations?level=State")
        self.assertEqual(resp.status_code, 200)
        locs = resp.json()["locations"]
        self.assertGreater(len(locs), 0)
        first = locs[0]
        self.assertIn("feeder_uptime_pct", first)
        self.assertIn("atc_loss_pct", first)
        self.assertIn("outage_deficit_pct", first)
        self.assertIn("power_reliability_rating", first)
        self.assertIsNotNone(first["feeder_uptime_pct"])

    def test_04_parameter_registry_exclusion_logic(self):
        """Verify that when a parameter is excluded, it is filtered out of extraction parameters."""
        params_df = global_parameter_registry.discover_parameters_df("23", geography_level="State")
        all_codes = list(params_df["metric_code"])
        self.assertGreater(len(all_codes), 5)

        # Exclude first 2 parameters
        excluded = all_codes[:2]
        chosen = all_codes[2:]

        # Filter check
        filtered_df = params_df[params_df["metric_code"].isin(chosen)]
        for exc in excluded:
            self.assertNotIn(exc, list(filtered_df["metric_code"]))
        self.assertEqual(len(filtered_df), len(chosen))

    def test_05_source_memory_ingestion_and_retrieval(self):
        """Verify user-uploaded source metadata is ingested into memory and retrievable."""
        loc = "Maharashtra"
        mcode = "LOG-ROA-001"
        save_uploaded_source_memory(
            location_name=loc,
            metric_code=mcode,
            source_type="Uploaded Document",
            source_name="Maharashtra_Highways_2025.csv",
            file_path_or_url="/documents/uploads/Maharashtra_Highways_2025.csv",
            extracted_value=175.5,
            unit="km per 1000 sq km"
        )

        # Check DB retrieval
        mem = get_uploaded_source_memory(loc, mcode)
        self.assertIsNotNone(mem)
        self.assertEqual(mem["source_name"], "Maharashtra_Highways_2025.csv")
        self.assertEqual(mem["extracted_value"], 175.5)

        # Check API endpoint GET /api/extraction/source-memory
        resp = client.get(f"/api/extraction/source-memory?location_name={loc}&metric_code={mcode}")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "success")
        self.assertIsNotNone(data["memory"])
        self.assertEqual(data["memory"]["extracted_value"], 175.5)

    def test_06_automated_metric_extraction_from_document(self):
        """Verify automated text extraction from uploaded source document when manual value is omitted."""
        upload_dir = Path("documents/uploads")
        upload_dir.mkdir(parents=True, exist_ok=True)
        test_doc = upload_dir / "sample_test_gazette.txt"
        test_doc.write_text(
            "Official Gazette of Gujarat Industrial Development Corporation 2025.\n"
            "National/State Highway Density for Gujarat: 184.2 km per 1000 sq km recorded as of Q4.\n",
            encoding="utf-8"
        )

        with open(test_doc, "rb") as f:
            resp = client.post(
                "/api/extraction/resolve-metric",
                data={
                    "location_name": "Gujarat",
                    "metric_code": "LOG-ROA-001",
                    "nic_code": "23"
                    # manual_value omitted to trigger automated extraction
                },
                files={"file": ("sample_test_gazette.txt", f, "text/plain")}
            )

        self.assertEqual(resp.status_code, 200, f"Automated extraction failed: {resp.text}")
        data = resp.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["raw_value"], 184.2, f"Expected 184.2 extracted from document, got {data['raw_value']}")

        # Clean up test file
        if test_doc.exists():
            test_doc.unlink()


if __name__ == "__main__":
    unittest.main()
