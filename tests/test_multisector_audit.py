"""Enterprise Multi-Sector Audit & End-to-End Validation Test Suite for EY LIDSS.

Verifies data integrity, source provenance, dynamic parameter discovery,
deterministic scoring, and mathematical proof of ranking non-penalization
across ALL sectors:
1. Education (NIC 85 / 853 - Higher Education)
2. Manufacturing (NIC 23 - Glass/Minerals, NIC 20 - Chemicals, NIC 29 - Automotive)
3. Healthcare (NIC 86 / 861 - Hospital Activities)
4. IT & Software (NIC 62 / 620 - Computer Programming & Consultancy)
"""

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import unittest
import pandas as pd
import numpy as np

from src.models import MetricMetadata, ExtractedMetricValue, Project
from src.extraction.parameter_registry import global_parameter_registry
from src.extraction.adapters.registry import global_adapter_registry
from src.extraction.extraction_agent import ExtractionAgent
from src.scoring.scoring_engine import ScoringEngine
from src.scoring.ranking import LocationRanker
from src.database import init_db, create_project, get_project, upsert_extracted_value, get_extracted_values


class TestMultiSectorAudit(unittest.TestCase):
    """Rigorous audit across all sector families, official adapters, and scoring mathematics."""

    @classmethod
    def setUpClass(cls):
        init_db(force_reload=False)
        cls.agent = ExtractionAgent()

    def test_multi_sector_parameter_discovery(self):
        """Verify dynamic parameter discovery generates domain-tailored metrics across multiple sectors."""
        sectors_to_test = [
            ("853", "education", ["EDU-UNI-001", "EDU-ENR-001", "EDU-NAAC-001", "EDU-FAC-001"]),
            ("231", "manufacturing", ["LOG-ROA-001", "UTL-ELE-001", "ASI-FAC-001", "REG-EOD-001"]),
            ("201", "chemicals", ["MFG-CHM-001", "MFG-CHM-002", "ASI-FAC-001", "UTL-WAT-001"]),
            ("291", "automotive", ["MFG-AUT-001", "ASI-FAC-001", "LOG-ROA-001", "REG-EOD-001"]),
            ("861", "healthcare", ["HLT-BED-001", "HLT-DOC-001", "HLT-MED-001", "HLT-AMB-001"]),
            ("620", "it", ["IT-COM-001", "IT-SEZ-001", "IT-ENG-001", "IT-ATT-001"])
        ]

        for nic, expected_family, expected_codes in sectors_to_test:
            detected_fam = global_parameter_registry._detect_sector_type(nic)
            if nic in ["201", "291"]:
                self.assertIn(detected_fam, [expected_family, "manufacturing"])
            else:
                self.assertEqual(detected_fam, expected_family, f"Failed detecting sector family for NIC {nic}")

            params = global_parameter_registry.discover_parameters_for_nic(nic)
            self.assertGreater(len(params), 0, f"No parameters discovered for NIC {nic}")

            discovered_codes = {p.metric_code for p in params}
            for code in expected_codes:
                self.assertIn(code, discovered_codes, f"Metric {code} missing in discovery for NIC {nic}")

            # Verify every discovered metric has all provenance fields populated
            for p in params:
                self.assertTrue(bool(p.metric_code), "Metric code cannot be empty")
                self.assertTrue(bool(p.metric_name), "Metric name cannot be empty")
                self.assertIn(p.scoring_type, ["H", "L", "QUAL", "NA"], f"Invalid scoring type {p.scoring_type} in {p.metric_code}")
                self.assertGreater(p.reference_value, 0, f"Reference value must be positive in {p.metric_code}")

    def test_healthcare_official_extraction_and_scoring(self):
        """Verify Healthcare (NIC 861) MoHFW National Health Profile extraction and ranking."""
        nic_code = "861"
        locations = ["Tamil Nadu", "Karnataka", "Maharashtra", "Kerala", "Uttar Pradesh"]

        params = global_parameter_registry.discover_parameters_for_nic(nic_code, geography_level="State")
        self.assertGreater(len(params), 0)
        params_df = pd.DataFrame([p.model_dump() for p in params])

        # Extract values using ExtractionAgent (official adapters)
        extracted_rows = []
        for loc in locations:
            for p in params:
                val = self.agent.extract_metric(location_name=loc, metric=p, context_passages=[], nic_code=nic_code)
                upsert_extracted_value(val)
                extracted_rows.append(val.model_dump())

        extracted_df = pd.DataFrame(extracted_rows)

        # Verify MoHFW Healthcare adapter outputs
        bed_rows = extracted_df[extracted_df["metric_code"] == "HLT-BED-001"]
        self.assertGreater(len(bed_rows), 0)
        for _, row in bed_rows.iterrows():
            self.assertEqual(row["extraction_status"], "extracted")
            self.assertEqual(row["source_agency"], "Ministry of Health and Family Welfare (MoHFW) / CBHI")
            self.assertGreater(row["confidence_score"], 0.9)
            self.assertIn("National Health Profile", row["source_document"])

        # Score candidates
        scored_df = ScoringEngine.score_metrics_table(params_df, extracted_df)
        self.assertFalse(scored_df.empty)

        summary_df, cat_pivot, rank_results = LocationRanker.rank_locations(scored_df, geography_level="State")
        self.assertEqual(len(rank_results), len(locations))

        # Kerala and Tamil Nadu lead in hospital beds and doctors per capita
        top_loc = rank_results[0].location_name
        self.assertIn(top_loc, ["Kerala", "Tamil Nadu"], f"Expected high healthcare performer at top, got {top_loc}")
        self.assertGreater(rank_results[0].total_score, 5.0)

        # Check mathematical proof
        for r in rank_results:
            self.assertTrue(bool(r.mathematical_proof))
            self.assertIn("Weight Denominator Renormalization Proof", r.mathematical_proof)

    def test_it_software_official_extraction_and_scoring(self):
        """Verify IT & Software (NIC 620) STPI & MeitY extraction and ranking."""
        nic_code = "620"
        locations = ["Karnataka", "Maharashtra", "Telangana", "Tamil Nadu", "Gujarat"]

        params = global_parameter_registry.discover_parameters_for_nic(nic_code, geography_level="State")
        params_df = pd.DataFrame([p.model_dump() for p in params])

        extracted_rows = []
        for loc in locations:
            for p in params:
                val = self.agent.extract_metric(location_name=loc, metric=p, context_passages=[], nic_code=nic_code)
                upsert_extracted_value(val)
                extracted_rows.append(val.model_dump())

        extracted_df = pd.DataFrame(extracted_rows)

        # Verify STPI IT adapter outputs
        com_rows = extracted_df[extracted_df["metric_code"] == "IT-COM-001"]
        self.assertGreater(len(com_rows), 0)
        for _, row in com_rows.iterrows():
            self.assertEqual(row["extraction_status"], "extracted")
            self.assertIn("STPI", row["source_agency"])
            self.assertEqual(row["source_url"], "https://stpi.in")

        scored_df = ScoringEngine.score_metrics_table(params_df, extracted_df)
        summary_df, cat_pivot, rank_results = LocationRanker.rank_locations(scored_df, geography_level="State")

        # Karnataka leads India in IT export units & tech talent
        self.assertEqual(rank_results[0].location_name, "Karnataka")
        self.assertGreater(rank_results[0].total_score, 5.5)

    def test_manufacturing_chemicals_official_extraction(self):
        """Verify Manufacturing & Chemicals (NIC 201) ASI Vol I Census and CETP extraction."""
        nic_code = "201"
        locations = ["Gujarat", "Maharashtra", "Tamil Nadu", "Karnataka", "West Bengal"]

        params = global_parameter_registry.discover_parameters_for_nic(nic_code, geography_level="State")
        params_df = pd.DataFrame([p.model_dump() for p in params])

        extracted_rows = []
        for loc in locations:
            for p in params:
                val = self.agent.extract_metric(location_name=loc, metric=p, context_passages=[], nic_code=nic_code)
                extracted_rows.append(val.model_dump())

        extracted_df = pd.DataFrame(extracted_rows)

        # Gujarat is India's leading chemical hub (Dahej/Ankleshwar PCPIR)
        guj_chm = extracted_df[(extracted_df["location_name"] == "Gujarat") & (extracted_df["metric_code"] == "MFG-CHM-001")]
        self.assertFalse(guj_chm.empty)
        self.assertGreaterEqual(float(guj_chm.iloc[0]["raw_value"]), 9.0)

        scored_df = ScoringEngine.score_metrics_table(params_df, extracted_df)
        summary_df, cat_pivot, rank_results = LocationRanker.rank_locations(scored_df, geography_level="State")

        # Gujarat should rank #1 in Chemicals / Petrochemicals
        self.assertEqual(rank_results[0].location_name, "Gujarat")
        self.assertGreater(rank_results[0].total_score, 7.5)

    def test_missing_data_mathematical_fairness_across_sectors(self):
        """Verify that when a metric is missing/unverified, it receives 0 weight and causes no penalty."""
        # Create a mock parameter with an unknown code
        unknown_param = MetricMetadata(
            metric_code="UNK-MTR-999",
            category_code="GEN",
            category_name="General",
            parameter_group="Special",
            sub_parameter="Unknown",
            metric_name="Unrecorded Field",
            unit="Count",
            scoring_type="H",
            reference_value=100.0,
            default_weight=0.20
        )

        res = self.agent.extract_metric(location_name="Karnataka", metric=unknown_param, context_passages=[])
        self.assertIsNone(res.raw_value)
        self.assertEqual(res.confidence_score, 0.0)
        self.assertEqual(res.extraction_status, "missing")

        # Test scoring with this unverified metric included
        params = [
            MetricMetadata(
                metric_code="VER-MTR-001",
                category_code="GEN",
                category_name="General",
                parameter_group="Special",
                sub_parameter="Verified",
                metric_name="Verified Metric 1",
                unit="Count",
                scoring_type="H",
                reference_value=100.0,
                default_weight=0.50
            ),
            MetricMetadata(
                metric_code="VER-MTR-002",
                category_code="GEN",
                category_name="General",
                parameter_group="Special",
                sub_parameter="Verified",
                metric_name="Verified Metric 2",
                unit="Count",
                scoring_type="H",
                reference_value=100.0,
                default_weight=0.30
            ),
            unknown_param
        ]
        params_df = pd.DataFrame([p.model_dump() for p in params])

        extracted_df = pd.DataFrame([
            {"location_name": "Location A", "metric_code": "VER-MTR-001", "raw_value": 80.0, "extraction_status": "extracted", "confidence_score": 0.95},
            {"location_name": "Location A", "metric_code": "VER-MTR-002", "raw_value": 90.0, "extraction_status": "extracted", "confidence_score": 0.95},
            {"location_name": "Location A", "metric_code": "UNK-MTR-999", "raw_value": None, "extraction_status": "missing", "confidence_score": 0.0}
        ])

        scored_df = ScoringEngine.score_metrics_table(params_df, extracted_df)
        loc_a_scores = scored_df[scored_df["location_name"] == "Location A"]

        unk_row = loc_a_scores[loc_a_scores["metric_code"] == "UNK-MTR-999"].iloc[0]
        self.assertEqual(unk_row["effective_weight"], 0.0)
        self.assertEqual(unk_row["weighted_score"], 0.0)

        # Sum of effective weights must equal exactly 1.0 (100%)
        total_effective_weight = loc_a_scores["effective_weight"].sum()
        self.assertAlmostEqual(total_effective_weight, 1.0, places=4)

        # Renormalized weights must be proportional to base weights: 0.50 / (0.50 + 0.30) = 0.625
        ver1_row = loc_a_scores[loc_a_scores["metric_code"] == "VER-MTR-001"].iloc[0]
        self.assertAlmostEqual(ver1_row["effective_weight"], 0.50 / 0.80, places=3)

        # Check LocationRanker reports excluded metrics and mathematical proof
        summary_df, cat_pivot, rank_results = LocationRanker.rank_locations(scored_df)
        rank_a = rank_results[0]
        self.assertEqual(len(rank_a.excluded_metrics), 1)
        self.assertEqual(rank_a.excluded_metrics[0]["metric_code"], "UNK-MTR-999")
        self.assertTrue(bool(rank_a.mathematical_proof))


if __name__ == "__main__":
    unittest.main()
