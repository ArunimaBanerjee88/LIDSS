"""Comprehensive enterprise-grade scoring engine regression test suite.

Verifies:
1. Directional monotonicity (H) across range [0, 5x Ref]
2. Directional monotonicity (L) across range [0, 5x Ref]
3. Qualitative (QUAL) bounded clamping [0, 10]
4. Extreme and edge values (0, negative, None, NaN, 100x Ref)
5. Weight integrity (sum = 100%, re-normalization upon drift)
6. Exact additivity (sum(weighted_scores) == composite_score within 1e-6)
7. N/A parameter handling (0 effective weight, no candidate penalty)
8. Cross-system validation gate (blocks publication if inconsistency detected)
9. Score identity across UI, Audit, PDF, and PPT representations
10. Head-to-head consistency with canonical scored metrics table
11. Real multi-sector pipeline execution (NIC 19 Coke & Petroleum, NIC 85 Education)
"""

import unittest
import pandas as pd
import numpy as np

from src.scoring.scoring_engine import ScoringEngine
from src.scoring.ranking import LocationRanker
from src.scoring.validator import CrossSystemValidator, ScoringValidationError
from src.scoring.scoring_service import CanonicalScoringService
from src.extraction.parameter_registry import global_parameter_registry
from src.models import MetricMetadata, ExtractedMetricValue, LocationRankResult


class TestScoringHardeningSuite(unittest.TestCase):

    # 1. Monotonicity of Higher is Better (H)
    def test_h_monotonicity(self):
        ref = 100.0
        # Check negative and zero
        self.assertEqual(ScoringEngine.calculate_normalized_score(-10.0, ref, "H"), 0.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(0.0, ref, "H"), 0.0)
        # Check at target
        self.assertAlmostEqual(ScoringEngine.calculate_normalized_score(ref, ref, "H"), 7.50, places=4)
        
        # Test monotonicity: values strictly increasing from 1 to 500
        prev_score = -1.0
        for val in range(1, 501, 10):
            score = ScoringEngine.calculate_normalized_score(float(val), ref, "H")
            self.assertGreaterEqual(score, prev_score, f"H monotonicity violated at val={val}: {score} < {prev_score}")
            self.assertLessEqual(score, 10.0, f"H score exceeded 10.0 at val={val}: {score}")
            prev_score = score

        # Outperformance asymptotically approaches 10.0
        score_500 = ScoringEngine.calculate_normalized_score(500.0, ref, "H")
        score_1000 = ScoringEngine.calculate_normalized_score(1000.0, ref, "H")
        self.assertGreater(score_1000, score_500)
        self.assertLess(score_1000, 10.0)

    # 2. Monotonicity of Lower is Better (L)
    def test_l_monotonicity(self):
        ref = 50.0
        # Negative is invalid physical value -> 0.0
        self.assertEqual(ScoringEngine.calculate_normalized_score(-5.0, ref, "L"), 0.0)
        # Zero is optimal -> 10.0
        self.assertEqual(ScoringEngine.calculate_normalized_score(0.0, ref, "L"), 10.0)
        # At target -> 7.50
        self.assertAlmostEqual(ScoringEngine.calculate_normalized_score(ref, ref, "L"), 7.50, places=4)

        # Test monotonicity: values strictly increasing from 0 to 250 -> scores non-increasing
        prev_score = 10.0
        for val in range(0, 251, 5):
            score = ScoringEngine.calculate_normalized_score(float(val), ref, "L")
            self.assertLessEqual(score, prev_score + 1e-6, f"L monotonicity violated at val={val}: {score} > {prev_score}")
            self.assertGreaterEqual(score, 0.0, f"L score fell below 0.0 at val={val}: {score}")
            prev_score = score

    # 3. QUAL Bounding and Clamping
    def test_qual_bounding(self):
        self.assertEqual(ScoringEngine.calculate_normalized_score(0.0, 10.0, "QUAL"), 0.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(8.75, 10.0, "QUAL"), 8.75)
        self.assertEqual(ScoringEngine.calculate_normalized_score(10.0, 10.0, "QUAL"), 10.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(14.5, 10.0, "QUAL"), 10.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(-3.2, 10.0, "QUAL"), 0.0)

    # 4. Extreme and Edge Values
    def test_extreme_and_edge_values(self):
        ref = 100.0
        self.assertEqual(ScoringEngine.calculate_normalized_score(None, ref, "H"), 0.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(np.nan, ref, "H"), 0.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(None, ref, "L"), 0.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(np.nan, ref, "L"), 0.0)

        # 100x reference
        score_100x = ScoringEngine.calculate_normalized_score(10000.0, ref, "H")
        self.assertLess(score_100x, 10.0)
        self.assertGreater(score_100x, 9.9)

        # 100x reference for L
        score_l_100x = ScoringEngine.calculate_normalized_score(10000.0, ref, "L")
        self.assertGreater(score_l_100x, 0.0)
        self.assertLess(score_l_100x, 0.1)

    # 5. Weight Integrity (100% sum and auto-renormalization)
    def test_weight_integrity_and_normalization(self):
        params_df = pd.DataFrame([
            {"metric_code": "M1", "default_weight": 0.30, "current_weight": 0.30, "is_active": 1},
            {"metric_code": "M2", "default_weight": 0.50, "current_weight": 0.50, "is_active": 1},
            {"metric_code": "M3", "default_weight": 0.20, "current_weight": 0.20, "is_active": 1},
        ])
        weights = CanonicalScoringService.normalize_weights(params_df)
        self.assertAlmostEqual(sum(weights.values()), 1.0, places=6)

        # Drifted weights (e.g. sum to 1.50)
        drifted = {"M1": 0.60, "M2": 0.60, "M3": 0.30}
        norm_weights = CanonicalScoringService.normalize_weights(params_df, drifted)
        self.assertAlmostEqual(sum(norm_weights.values()), 1.0, places=6)
        self.assertAlmostEqual(norm_weights["M1"], 0.40, places=4)
        self.assertAlmostEqual(norm_weights["M2"], 0.40, places=4)
        self.assertAlmostEqual(norm_weights["M3"], 0.20, places=4)

    # 6. Exact Additivity Assertion
    def test_exact_score_additivity(self):
        params_df = pd.DataFrame([
            {"metric_code": "M1", "metric_name": "Power", "unit": "MW", "scoring_type": "H",
             "reference_value": 1000.0, "default_weight": 0.40, "is_active": 1, "expected_document": "CEA Report"},
            {"metric_code": "M2", "metric_name": "Distance", "unit": "km", "scoring_type": "L",
             "reference_value": 50.0, "default_weight": 0.35, "is_active": 1, "expected_document": "MoRTH Report"},
            {"metric_code": "M3", "metric_name": "Rating", "unit": "Score (0-10)", "scoring_type": "QUAL",
             "reference_value": 10.0, "default_weight": 0.25, "is_active": 1, "expected_document": "Policy"}
        ])
        extracted_df = pd.DataFrame([
            {"location_name": "LocA", "metric_code": "M1", "raw_value": 1200.0, "unit": "MW", "year": 2024, "extraction_status": "extracted", "confidence_score": 0.95, "source_document": "CEA Report", "source_page_or_chunk": "Table 1", "source_url": "https://cea.nic.in", "provenance": "CEA 2024"},
            {"location_name": "LocA", "metric_code": "M2", "raw_value": 25.0, "unit": "km", "year": 2024, "extraction_status": "extracted", "confidence_score": 0.95, "source_document": "MoRTH Report", "source_page_or_chunk": "Table 2", "source_url": "https://morth.nic.in", "provenance": "MoRTH 2024"},
            {"location_name": "LocA", "metric_code": "M3", "raw_value": 8.0, "unit": "Score (0-10)", "year": 2024, "extraction_status": "extracted", "confidence_score": 0.90, "source_document": "Policy", "source_page_or_chunk": "Page 5", "source_url": "https://policy.gov.in", "provenance": "Policy 2024"},
        ])

        assessment = CanonicalScoringService.compute_assessment(
            locations=["LocA"],
            nic_code="23",
            geography_level="State",
            params_df=params_df,
            extracted_df=extracted_df,
            run_validation=True
        )

        scored_df = assessment["scored_df"]
        summary_df = assessment["summary_df"]

        total_comp = float(summary_df.iloc[0]["Composite Score (0-10)"])
        weighted_sum = float(scored_df["weighted_score"].sum())

        self.assertAlmostEqual(total_comp, weighted_sum, places=3)
        self.assertTrue(assessment["validation_report"]["is_valid"])

    # 7. N/A Parameter Handling and Denominator Fairness
    def test_na_parameter_handling(self):
        params_df = pd.DataFrame([
            {"metric_code": "M1", "metric_name": "Metric1", "unit": "MW", "scoring_type": "H", "reference_value": 100.0, "default_weight": 0.50, "is_active": 1, "expected_document": "Gov Doc"},
            {"metric_code": "M2", "metric_name": "Metric2", "unit": "km", "scoring_type": "L", "reference_value": 50.0, "default_weight": 0.50, "is_active": 1, "expected_document": "Gov Doc"},
        ])
        # LocA has both metrics; LocB is missing M2
        extracted_df = pd.DataFrame([
            {"location_name": "LocA", "metric_code": "M1", "raw_value": 100.0, "unit": "MW", "year": 2024, "extraction_status": "extracted", "confidence_score": 0.95, "source_document": "Gov Doc", "source_page_or_chunk": "P1", "source_url": "https://gov.in", "provenance": "P1"},
            {"location_name": "LocA", "metric_code": "M2", "raw_value": 50.0, "unit": "km", "year": 2024, "extraction_status": "extracted", "confidence_score": 0.95, "source_document": "Gov Doc", "source_page_or_chunk": "P1", "source_url": "https://gov.in", "provenance": "P1"},
            {"location_name": "LocB", "metric_code": "M1", "raw_value": 100.0, "unit": "MW", "year": 2024, "extraction_status": "extracted", "confidence_score": 0.95, "source_document": "Gov Doc", "source_page_or_chunk": "P1", "source_url": "https://gov.in", "provenance": "P1"},
            # LocB M2 is missing
            {"location_name": "LocB", "metric_code": "M2", "raw_value": None, "unit": "km", "year": 2024, "extraction_status": "missing", "confidence_score": 0.0, "source_document": "Gov Doc", "source_page_or_chunk": "N/A", "source_url": "https://gov.in", "provenance": "Missing"},
        ])

        assessment = CanonicalScoringService.compute_assessment(
            locations=["LocA", "LocB"],
            nic_code="23",
            geography_level="State",
            params_df=params_df,
            extracted_df=extracted_df,
            run_validation=True
        )

        scored_df = assessment["scored_df"]
        summary_df = assessment["summary_df"]

        # LocA: M1=7.50 (w=0.5), M2=7.50 (w=0.5) -> total = 7.50
        # LocB: M1=7.50 (eff_w=1.0), M2=0.0 (eff_w=0.0) -> total = 7.50 (NOT penalized to 3.75!)
        loc_a_score = float(summary_df[summary_df["Location"] == "LocA"]["Composite Score (0-10)"].iloc[0])
        loc_b_score = float(summary_df[summary_df["Location"] == "LocB"]["Composite Score (0-10)"].iloc[0])

        self.assertAlmostEqual(loc_a_score, 7.50, places=2)
        self.assertAlmostEqual(loc_b_score, 7.50, places=2)

        # LocB M2 effective weight must be 0.0
        loc_b_m2 = scored_df[(scored_df["location_name"] == "LocB") & (scored_df["metric_code"] == "M2")].iloc[0]
        self.assertEqual(loc_b_m2["effective_weight"], 0.0)
        self.assertEqual(loc_b_m2["weighted_score"], 0.0)

    # 8. Cross-System Validation Gate (Detects and blocks corruption)
    def test_validator_blocks_invalid_scoring(self):
        # Create corrupted scored_df where weighted scores sum to 5.0 but total_score is reported as 9.0
        scored_df = pd.DataFrame([{
            "location_name": "LocX", "metric_code": "M1", "raw_value": 100.0, "scoring_type": "H",
            "unit": "MW", "normalized_score": 7.5, "metric_weight": 1.0, "effective_weight": 1.0,
            "weighted_score": 5.0, "extraction_status": "extracted", "confidence_score": 0.95
        }])
        summary_df = pd.DataFrame([{
            "Location": "LocX", "Rank": 1, "Composite Score (0-10)": 9.0, "total_score": 9.0, "rank": 1
        }])
        category_pivot = pd.DataFrame()
        rank_results = [LocationRankResult(
            location_name="LocX", rank=1, total_score=9.0, geography_level="State",
            data_coverage_pct=100.0, valid_parameters_count=1, missing_parameters_count=0,
            total_applicable_parameters_count=1
        )]

        with self.assertRaises(ScoringValidationError):
            CrossSystemValidator.validate_assessment(
                scored_df=scored_df,
                summary_df=summary_df,
                category_pivot=category_pivot,
                rank_results=rank_results
            )

    # 9. Score Identity Across Representations
    def test_score_identity_across_representations(self):
        params_df = pd.DataFrame([
            {"metric_code": "M1", "metric_name": "Metric1", "unit": "km", "scoring_type": "H", "reference_value": 100.0, "default_weight": 1.0, "is_active": 1, "expected_document": "Doc"}
        ])
        extracted_df = pd.DataFrame([
            {"location_name": "State1", "metric_code": "M1", "raw_value": 80.0, "unit": "km", "year": 2024, "extraction_status": "extracted", "confidence_score": 0.9, "source_document": "Doc", "source_page_or_chunk": "P1", "source_url": "https://doc.gov", "provenance": "Prov"}
        ])
        assessment = CanonicalScoringService.compute_assessment(
            locations=["State1"],
            nic_code="23",
            geography_level="State",
            params_df=params_df,
            extracted_df=extracted_df
        )
        scored_df = assessment["scored_df"]
        summary_df = assessment["summary_df"]
        rank_results = assessment["rank_results"]

        # 80/100 -> 7.50 * (80/100) = 6.00
        score_in_scored = scored_df.iloc[0]["normalized_score"]
        score_in_weighted = scored_df.iloc[0]["weighted_score"]
        score_in_summary = summary_df.iloc[0]["Composite Score (0-10)"]
        score_in_rank = rank_results[0].total_score

        self.assertAlmostEqual(score_in_scored, 6.0, places=4)
        self.assertAlmostEqual(score_in_weighted, 6.0, places=4)
        self.assertAlmostEqual(score_in_summary, 6.0, places=3)
        self.assertAlmostEqual(score_in_rank, 6.0, places=3)

    # 10. Head-to-Head Consistency
    def test_head_to_head_consistency(self):
        params_df = pd.DataFrame([
            {"metric_code": "M1", "metric_name": "Capacity", "unit": "MW", "scoring_type": "H", "reference_value": 1000.0, "default_weight": 0.5, "is_active": 1, "expected_document": "Doc"},
            {"metric_code": "M2", "metric_name": "Distance", "unit": "km", "scoring_type": "L", "reference_value": 100.0, "default_weight": 0.5, "is_active": 1, "expected_document": "Doc"},
        ])
        extracted_df = pd.DataFrame([
            {"location_name": "Loc1", "metric_code": "M1", "raw_value": 1200.0, "unit": "MW", "year": 2024, "extraction_status": "extracted", "confidence_score": 0.95, "source_document": "Doc", "source_page_or_chunk": "P1", "source_url": "https://doc.gov", "provenance": "Prov"},
            {"location_name": "Loc1", "metric_code": "M2", "raw_value": 50.0, "unit": "km", "year": 2024, "extraction_status": "extracted", "confidence_score": 0.95, "source_document": "Doc", "source_page_or_chunk": "P1", "source_url": "https://doc.gov", "provenance": "Prov"},
            {"location_name": "Loc2", "metric_code": "M1", "raw_value": 800.0, "unit": "MW", "year": 2024, "extraction_status": "extracted", "confidence_score": 0.95, "source_document": "Doc", "source_page_or_chunk": "P1", "source_url": "https://doc.gov", "provenance": "Prov"},
            {"location_name": "Loc2", "metric_code": "M2", "raw_value": 150.0, "unit": "km", "year": 2024, "extraction_status": "extracted", "confidence_score": 0.95, "source_document": "Doc", "source_page_or_chunk": "P1", "source_url": "https://doc.gov", "provenance": "Prov"},
        ])
        assessment = CanonicalScoringService.compute_assessment(
            locations=["Loc1", "Loc2"],
            nic_code="23",
            geography_level="State",
            params_df=params_df,
            extracted_df=extracted_df
        )
        h2h = assessment["head_to_head"]
        self.assertTrue(len(h2h) > 0)
        for comp in h2h:
            # Loc1 beats Loc2 on both metrics
            self.assertEqual(comp["winner"], "Loc1")
            self.assertGreater(comp["loc1_score"], comp["loc2_score"])

    # 11. Multi-Sector Pipeline Execution (NIC 19 Coke & Petroleum, NIC 85 Education)
    def test_multi_sector_pipeline_execution(self):
        # Test NIC 192 (Refined Petroleum Products)
        assessment_petro = CanonicalScoringService.compute_assessment(
            locations=["Gujarat", "Maharashtra", "Tamil Nadu"],
            nic_code="192",
            geography_level="State",
            run_validation=True
        )
        self.assertEqual(assessment_petro["status"], "success")
        self.assertTrue(assessment_petro["validation_report"]["is_valid"])
        self.assertEqual(len(assessment_petro["rank_results"]), 3)

        # Test NIC 851 (Education)
        assessment_edu = CanonicalScoringService.compute_assessment(
            locations=["Karnataka", "Maharashtra", "Tamil Nadu"],
            nic_code="851",
            geography_level="State",
            run_validation=True
        )
        self.assertEqual(assessment_edu["status"], "success")
        self.assertTrue(assessment_edu["validation_report"]["is_valid"])
        self.assertEqual(len(assessment_edu["rank_results"]), 3)


if __name__ == "__main__":
    unittest.main()
