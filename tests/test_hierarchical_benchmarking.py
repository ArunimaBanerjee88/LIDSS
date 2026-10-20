"""Automated Test Suite for Hierarchical Benchmarking, Multi-Level Parameter Discovery,
Strict Numeric Missing Value Handling, Dynamic Year Extraction, and Excluded Metric Resolution.
"""

import unittest
import pandas as pd
from starlette.testclient import TestClient

from src.extraction.parameter_registry import global_parameter_registry
from src.extraction.source_fetcher import OfficialSourceFetcher
from src.scoring.scoring_service import CanonicalScoringService
from src.scoring.scoring_engine import ScoringEngine
from src.database import get_all_locations, get_extracted_values
from src.server import app


class TestHierarchicalBenchmarkingSuite(unittest.TestCase):

    def setUp(self):
        self.client = TestClient(app)

    def test_parameter_discovery_district_and_both_modes(self):
        """Verify that District and Both geography levels return comprehensive parameters across all 6 core categories."""
        for div_code in ["23", "19", "85"]:
            dist_params = global_parameter_registry.discover_parameters(div_code, geography_level="District")
            state_params = global_parameter_registry.discover_parameters(div_code, geography_level="State")
            self.assertGreaterEqual(len(dist_params), 10)
            self.assertEqual(len(dist_params), len(state_params), f"District parameters must not be truncated compared to State in {div_code}")

            # Check that core categories match between State and District
            dist_cat_codes = {p.category_code for p in dist_params}
            state_cat_codes = {p.category_code for p in state_params}
            self.assertEqual(dist_cat_codes, state_cat_codes, f"District categories must match State categories in {div_code}")

            # Check Both mode
            both_params = global_parameter_registry.discover_parameters(div_code, geography_level="Both")
            self.assertEqual(len(both_params), len(state_params))
            both_cat_codes = {p.category_code for p in both_params}
            self.assertEqual(both_cat_codes, state_cat_codes)

    def test_hierarchical_scoring_separation_option_3(self):
        """Verify Option 3: 3 States and 7 Districts are scored independently, never co-mingled in rankings."""
        states = ["Gujarat", "Maharashtra", "Tamil Nadu"]
        districts = [
            "Ahmedabad (GJ)", "Bharuch (GJ)",
            "Pune (MH)", "Thane (MH)", "Nagpur (MH)",
            "Chennai (TN)", "Coimbatore (TN)"
        ]

        params = global_parameter_registry.discover_parameters("23", geography_level="Both")
        all_test_locs = states + districts
        extracted_rows = []
        for loc in all_test_locs:
            for p in params:
                extracted_rows.append({
                    "location_name": loc,
                    "metric_code": p.metric_code,
                    "metric_name": p.metric_name,
                    "raw_value": float(p.reference_value) * 0.95,
                    "unit": p.unit,
                    "year": 2024,
                    "source_agency": "MoSPI / Official Record",
                    "source_document": "Official Benchmark Master",
                    "source_url": "https://data.gov.in",
                    "source_page_or_chunk": "Table 1",
                    "confidence_score": 0.95,
                    "extraction_status": "extracted",
                    "is_manual_override": False,
                    "explanation": "Valid test extraction",
                    "timestamp": "2026-09-10 12:00:00",
                    "nic_code": "23",
                    "provenance": "Official Master",
                    "geography_level": p.geography_level
                })
        extracted_df = pd.DataFrame(extracted_rows)

        result = CanonicalScoringService.compute_hierarchical_assessment(
            state_locations=states,
            district_locations=districts,
            nic_code="23",
            extracted_df=extracted_df,
            scoring_method="diminishing_returns"
        )

        self.assertEqual(result["status"], "success")
        self.assertTrue(result["is_hierarchical"])

        # Verify state assessment
        state_ranks = result["state_assessment"]["rank_results"]
        self.assertEqual(len(state_ranks), 3)
        state_names = [r.location_name for r in state_ranks]
        self.assertEqual(set(state_names), set(states))
        # Ensure no district is in state assessment
        for d in districts:
            self.assertNotIn(d, state_names)

        # Verify district assessment
        dist_ranks = result["district_assessment"]["rank_results"]
        self.assertEqual(len(dist_ranks), 7)
        dist_names = [r.location_name for r in dist_ranks]
        self.assertEqual(set(dist_names), set(districts))
        # Ensure no state is in district assessment
        for s in states:
            self.assertNotIn(s, dist_names)

        # Verify mathematical integrity: effective weights sum to 1.0 for each state and district
        st_scored = result["state_assessment"]["scored_df"]
        for s in states:
            s_df = st_scored[st_scored["location_name"] == s]
            self.assertAlmostEqual(s_df["effective_weight"].sum(), 1.0, places=3)

        dist_scored = result["district_assessment"]["scored_df"]
        for d in districts:
            d_df = dist_scored[dist_scored["location_name"] == d]
            self.assertAlmostEqual(d_df["effective_weight"].sum(), 1.0, places=3)

    def test_missing_extracted_values_counted_as_zero(self):
        """Verify that missing/unverified extracted metrics count strictly as numeric 0.0 in normalization & scoring."""
        # Calculate normalized score handles None / string / missing strictly as 0.0
        self.assertEqual(ScoringEngine.calculate_normalized_score(None, 100.0, "H"), 0.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(0.0, 100.0, "H"), 0.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score("N/A", 100.0, "H"), 0.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score("missing", 100.0, "H"), 0.0)

        # In ScoringEngine.score_metrics_table
        params_df = global_parameter_registry.discover_parameters_df("23", geography_level="State")
        empty_extracted_df = pd.DataFrame([
            {
                "location_name": "Gujarat",
                "metric_code": params_df.iloc[0]["metric_code"],
                "raw_value": None,
                "extraction_status": "missing",
                "confidence_score": 0.0
            }
        ])
        scored_df = ScoringEngine.score_metrics_table(params_df, empty_extracted_df)
        missing_rows = scored_df[scored_df["extraction_status"] == "missing"]
        self.assertFalse(missing_rows.empty)
        for _, row in missing_rows.iterrows():
            self.assertEqual(row["effective_weight"], 0.0)
            self.assertEqual(row["normalized_score"], 0.0)
            self.assertEqual(row["weighted_score"], 0.0)

    def test_dynamic_year_extraction_no_hardcoding(self):
        """Verify dynamic year extraction correctly parses document and URL timestamps without hardcoding."""
        self.assertEqual(OfficialSourceFetcher.extract_dynamic_year(document_name="ASI Vol I 2023-24 (1).pdf"), 2024)
        self.assertEqual(OfficialSourceFetcher.extract_dynamic_year(url="https://morth.nic.in/reports/annual-report-2022-23.pdf"), 2023)
        self.assertEqual(OfficialSourceFetcher.extract_dynamic_year(document_name="CEA State Power Report 2025.xlsx"), 2025)
        # Fallback to current year
        self.assertGreaterEqual(OfficialSourceFetcher.extract_dynamic_year(), 2024)

    def test_resolve_metric_endpoint_and_rescore(self):
        """Verify POST /api/extraction/resolve-metric validates numeric values, updates database, and supports re-scoring."""
        # Test valid manual numeric resolution
        response = self.client.post(
            "/api/extraction/resolve-metric",
            data={
                "project_id": "PRJ-TEST-RESOLVER",
                "location_name": "Gujarat",
                "metric_code": "LOG-ROA-001",
                "nic_code": "23",
                "manual_numeric_value": "185.5",
                "source_url": "https://morth.nic.in/state-profiles"
            }
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["raw_value"], 185.5)
        self.assertEqual(data["extraction_status"], "extracted")

        # Verify that database was updated
        db_vals = get_extracted_values(["Gujarat"], project_id="PRJ-TEST-RESOLVER")
        matching = db_vals[db_vals["metric_code"] == "LOG-ROA-001"]
        self.assertFalse(matching.empty)
        self.assertEqual(float(matching.iloc[0]["raw_value"]), 185.5)


if __name__ == "__main__":
    unittest.main()
