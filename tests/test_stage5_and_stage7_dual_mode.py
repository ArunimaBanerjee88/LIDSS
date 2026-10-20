import unittest
import pandas as pd
from starlette.testclient import TestClient

from src.extraction.parameter_registry import global_parameter_registry
from src.database import create_project, save_project_state, upsert_extracted_value
from src.models import ExtractedMetricValue
from src.server import app


class TestStage5AndStage7DualMode(unittest.TestCase):

    def setUp(self):
        self.client = TestClient(app)
        self.project_id = "PRJ-TEST-DUAL-57"
        proj = create_project("Dual Mode Assessment Test", sector_nic="23", sector_name="Non-metallic mineral products")
        proj.project_id = self.project_id
        save_project_state(proj)

        # Seed sample extraction values for 2 States and 2 Districts
        self.states = ["Gujarat", "Maharashtra"]
        self.districts = ["Ahmedabad (GJ)", "Pune (MH)"]
        self.all_locs = self.states + self.districts

        params = global_parameter_registry.discover_parameters("23", geography_level="Both")
        for loc in self.all_locs:
            for p in params:
                val = 150.0 if "Gujarat" in loc or "Ahmedabad" in loc else 120.0
                upsert_extracted_value(ExtractedMetricValue(
                    location_name=loc,
                    metric_code=p.metric_code,
                    metric_name=p.metric_name,
                    raw_value=val,
                    unit=p.unit or "",
                    year=2024,
                    source_agency="Test Agency",
                    source_document="Test Doc",
                    source_url="https://test.gov.in",
                    confidence_score=0.95,
                    extraction_status="extracted",
                    project_id=self.project_id
                ))

    def test_single_state_mode_returns_only_states(self):
        """In State mode, only states are evaluated and displayed."""
        resp = self.client.post("/api/pipeline/score", json={
            "project_id": self.project_id,
            "nic_code": "23",
            "locations": self.states,
            "geography_level": "State"
        })
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data.get("is_hierarchical", False))
        self.assertEqual(len(data["rank_results"]), 2)
        rank_names = [r["location_name"] for r in data["rank_results"]]
        self.assertEqual(set(rank_names), set(self.states))

    def test_single_district_mode_returns_only_districts(self):
        """In District mode, only districts are evaluated and displayed."""
        resp = self.client.post("/api/pipeline/score", json={
            "project_id": self.project_id,
            "nic_code": "23",
            "locations": self.districts,
            "geography_level": "District"
        })
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data.get("is_hierarchical", False))
        self.assertEqual(len(data["rank_results"]), 2)
        rank_names = [r["location_name"] for r in data["rank_results"]]
        self.assertEqual(set(rank_names), set(self.districts))

    def test_dual_mode_returns_both_assessments_strictly_isolated(self):
        """In Dual mode, both State vs State and District vs District are computed and isolated."""
        resp = self.client.post("/api/pipeline/score", json={
            "project_id": self.project_id,
            "nic_code": "23",
            "locations": self.all_locs,
            "geography_level": "Both"
        })
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data.get("is_hierarchical"))

        # State assessment isolation
        st_res = data["state_assessment"]
        st_names = [r["location_name"] for r in st_res["rank_results"]]
        self.assertEqual(set(st_names), set(self.states))
        for d in self.districts:
            self.assertNotIn(d, st_names)

        # District assessment isolation
        dst_res = data["district_assessment"]
        dst_names = [r["location_name"] for r in dst_res["rank_results"]]
        self.assertEqual(set(dst_names), set(self.districts))
        for s in self.states:
            self.assertNotIn(s, dst_names)

        # Verify scored_table data exists for parameter impact comparison
        self.assertGreater(len(st_res["scored_table"]), 0)
        self.assertGreater(len(dst_res["scored_table"]), 0)


if __name__ == "__main__":
    unittest.main()
