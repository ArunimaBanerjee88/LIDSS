"""Master test runner for LIDSS unit tests: Scoring, Weighting, Ranking, NIC Extraction, Schema Migration, and Backend Engine."""

import sys
import unittest
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from src.models import MetricMetadata, ExtractedMetricValue
from src.extraction.validation import ExtractionValidator
from src.scoring.scoring_engine import ScoringEngine
from src.scoring.weighting import WeightManager
from src.scoring.ranking import LocationRanker
from tests.test_extraction import TestNICExtractionPipeline
from tests.test_migration import TestSchemaMigration
from tests.test_backend_engine import TestBackendEngine
from tests.test_official_data_engine import TestOfficialDataEngine
from tests.test_multisector_audit import TestMultiSectorAudit
from tests.test_scoring_hardening import TestScoringHardeningSuite
from tests.test_global_pipeline_integrity import TestGlobalPipelineIntegrity


class TestScoringEngine(unittest.TestCase):

    def test_higher_is_better_diminishing_returns(self):
        # Target met = 7.50
        self.assertEqual(ScoringEngine.calculate_normalized_score(100.0, 100.0, "H", method="diminishing_returns"), 7.5)
        # Below target proportional: 50/100 -> 3.75
        self.assertEqual(ScoringEngine.calculate_normalized_score(50.0, 100.0, "H", method="diminishing_returns"), 3.75)
        # Above target asymptotic to 10: 150/100 -> 7.50 + 2.50*(50/150) = 8.333...
        self.assertAlmostEqual(ScoringEngine.calculate_normalized_score(150.0, 100.0, "H", method="diminishing_returns"), 8.333, places=3)
        # 300/100 -> 7.50 + 2.50*(200/300) = 9.166...
        self.assertAlmostEqual(ScoringEngine.calculate_normalized_score(300.0, 100.0, "H", method="diminishing_returns"), 9.167, places=3)
        self.assertEqual(ScoringEngine.calculate_normalized_score(0.0, 100.0, "H", method="diminishing_returns"), 0.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(None, 100.0, "H", method="diminishing_returns"), 0.0)

    def test_higher_is_better_linear_capped(self):
        self.assertEqual(ScoringEngine.calculate_normalized_score(100.0, 100.0, "H", method="linear_capped"), 10.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(50.0, 100.0, "H", method="linear_capped"), 5.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(150.0, 100.0, "H", method="linear_capped"), 10.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(0.0, 100.0, "H", method="linear_capped"), 0.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(None, 100.0, "H", method="linear_capped"), 0.0)

    def test_lower_is_better_diminishing_returns(self):
        # Target met = 7.50
        self.assertEqual(ScoringEngine.calculate_normalized_score(25.0, 25.0, "L", method="diminishing_returns"), 7.5)
        # Above target (worse): 50 vs 25 -> 7.50 * (25/50) = 3.75
        self.assertEqual(ScoringEngine.calculate_normalized_score(50.0, 25.0, "L", method="diminishing_returns"), 3.75)
        # Below target (better): 12.5 vs 25 -> 7.50 + 2.50 * ((25-12.5)/25) = 8.75
        self.assertEqual(ScoringEngine.calculate_normalized_score(12.5, 25.0, "L", method="diminishing_returns"), 8.75)
        self.assertEqual(ScoringEngine.calculate_normalized_score(None, 25.0, "L", method="diminishing_returns"), 0.0)

    def test_lower_is_better_linear_capped(self):
        self.assertEqual(ScoringEngine.calculate_normalized_score(25.0, 25.0, "L", method="linear_capped"), 10.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(50.0, 25.0, "L", method="linear_capped"), 5.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(12.5, 25.0, "L", method="linear_capped"), 10.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(None, 25.0, "L", method="linear_capped"), 0.0)

    def test_qualitative(self):
        self.assertEqual(ScoringEngine.calculate_normalized_score(8.5, 10.0, "QUAL"), 8.5)
        self.assertEqual(ScoringEngine.calculate_normalized_score(12.0, 10.0, "QUAL"), 10.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(-2.0, 10.0, "QUAL"), 0.0)


class TestWeighting(unittest.TestCase):

    def test_weight_validation(self):
        weights = {"A": 0.5, "B": 0.5}
        is_valid, total, _ = WeightManager.validate_weights_sum(weights)
        self.assertTrue(is_valid)
        self.assertEqual(total, 1.0)

    def test_weight_normalization(self):
        weights = {"A": 2.0, "B": 6.0}
        norm = WeightManager.normalize_weights(weights)
        self.assertEqual(norm["A"], 0.25)
        self.assertEqual(norm["B"], 0.75)


class TestRanking(unittest.TestCase):

    def test_ranking_logic(self):
        scored_df = pd.DataFrame([
            {
                "location_name": "Gujarat",
                "category_name": "Logistics",
                "metric_name": "Roads",
                "normalized_score": 9.0,
                "weighted_score": 4.5,
                "raw_value": 150.0,
                "unit": "km",
                "confidence_score": 0.95,
                "extraction_status": "extracted"
            },
            {
                "location_name": "Maharashtra",
                "category_name": "Logistics",
                "metric_name": "Roads",
                "normalized_score": 7.0,
                "weighted_score": 3.5,
                "raw_value": 120.0,
                "unit": "km",
                "confidence_score": 0.90,
                "extraction_status": "extracted"
            }
        ])
        summary_df, _, results = LocationRanker.rank_locations(scored_df)
        self.assertEqual(summary_df.iloc[0]["Location"], "Gujarat")
        self.assertEqual(summary_df.iloc[0]["Rank"], 1)
        self.assertIn("evidence-based recommendation", results[0].recommendation_summary.lower())

    def test_victory_margin_calculation(self):
        scored_df = pd.DataFrame([
            {
                "location_name": "Site A",
                "category_name": "Infrastructure",
                "metric_name": "Metric 1",
                "normalized_score": 8.5,
                "weighted_score": 8.5,
                "raw_value": 85.0,
                "unit": "pts",
                "confidence_score": 0.9,
                "extraction_status": "extracted"
            },
            {
                "location_name": "Site B",
                "category_name": "Infrastructure",
                "metric_name": "Metric 1",
                "normalized_score": 7.2,
                "weighted_score": 7.2,
                "raw_value": 72.0,
                "unit": "pts",
                "confidence_score": 0.9,
                "extraction_status": "extracted"
            }
        ])
        _, _, results = LocationRanker.rank_locations(scored_df)
        self.assertEqual(results[0].rank, 1)
        self.assertEqual(results[0].victory_margin, 1.3)
        self.assertEqual(results[1].rank, 2)
        self.assertEqual(results[0].valid_parameters_count, 1)
        self.assertEqual(results[0].data_coverage_pct, 100.0)

    def test_missing_data_weight_renormalization(self):
        params_df = pd.DataFrame([
            {"metric_code": "M1", "metric_name": "Param 1", "scoring_type": "H", "reference_value": 100.0, "unit": "km", "default_weight": 0.5, "current_weight": 0.5, "is_active": 1},
            {"metric_code": "M2", "metric_name": "Param 2", "scoring_type": "H", "reference_value": 100.0, "unit": "MW", "default_weight": 0.5, "current_weight": 0.5, "is_active": 1}
        ])
        # Gujarat has both M1 and M2; Maharashtra has only M1 (M2 missing)
        extracted_df = pd.DataFrame([
            {"location_name": "Gujarat", "metric_code": "M1", "raw_value": 80.0, "extraction_status": "extracted", "confidence_score": 0.9},
            {"location_name": "Gujarat", "metric_code": "M2", "raw_value": 80.0, "extraction_status": "extracted", "confidence_score": 0.9},
            {"location_name": "Maharashtra", "metric_code": "M1", "raw_value": 80.0, "extraction_status": "extracted", "confidence_score": 0.9},
            # M2 is missing for Maharashtra
        ])
        scored = ScoringEngine.score_metrics_table(params_df, extracted_df)
        # For Maharashtra, M1 should be renormalized to 100% effective weight: 6.0 * 1.0 = 6.0 (diminishing returns 7.5*(80/100))
        mah_m1 = scored[(scored["location_name"] == "Maharashtra") & (scored["metric_code"] == "M1")].iloc[0]
        self.assertEqual(mah_m1["effective_weight"], 1.0)
        self.assertEqual(mah_m1["weighted_score"], 6.0)
        # M2 for Maharashtra has 0 effective weight
        mah_m2 = scored[(scored["location_name"] == "Maharashtra") & (scored["metric_code"] == "M2")].iloc[0]
        self.assertEqual(mah_m2["effective_weight"], 0.0)
        self.assertEqual(mah_m2["weighted_score"], 0.0)

    def test_geography_parameter_filtering(self):
        from src.extraction.parameter_registry import global_parameter_registry
        state_params = global_parameter_registry.discover_parameters_df("23", geography_level="State")
        dist_params = global_parameter_registry.discover_parameters_df("23", geography_level="District")
        # Ensure State params do NOT include District-only parameters
        for _, p in state_params.iterrows():
            geo = str(p.get("geography_level", "State")).lower()
            self.assertIn(geo, ["state", "both"])
        # Ensure District params do NOT include State-only parameters
        for _, p in dist_params.iterrows():
            geo = str(p.get("geography_level", "District")).lower()
            self.assertIn(geo, ["district", "both", "location"])


class TestRegressionObservedFailures(unittest.TestCase):
    """Regression tests specifically verifying that previously observed data bugs fail safely.
    
    Checks:
    1. Power 8.7/10 being treated as MW (Rejected -> N/A)
    2. Tariff 8.9/10 being treated as ₹/kWh (Rejected -> N/A)
    3. AT&C 8.7/10 being treated as % (Rejected -> N/A)
    4. ITI graduates 8.5 being treated as graduates/year (Rejected -> N/A)
    5. Wage 11500 being treated as km (Rejected -> N/A)
    6. Clearance percentage being treated as days (Rejected -> N/A)
    7. Wrong source URLs / protocols (Flagged / Rejected)
    """

    def test_regression_power_score_into_mw(self):
        """Power 8.7/10 must NOT enter a physical metric expecting MW."""
        param = MetricMetadata(
            metric_code="UTL-ELE-001",
            category_code="UTL",
            category_name="Utilities",
            parameter_group="Power",
            sub_parameter="Capacity",
            metric_name="Total Installed Power Generation Capacity",
            unit="MW",
            scoring_type="H",
            reference_value=45000.0
        )
        bad_extracted = ExtractedMetricValue(
            location_name="Gujarat",
            metric_code="UTL-ELE-001",
            raw_value=8.7,
            unit="Score (0-10)",
            confidence_score=0.95
        )
        val = ExtractionValidator.validate_extracted_value(bad_extracted, param)
        self.assertIsNone(val.raw_value)
        self.assertEqual(val.confidence_score, 0.0)
        self.assertEqual(val.extraction_status, "needs_review")
        self.assertIn("Incompatible unit", val.explanation)

    def test_regression_tariff_score_into_inr_per_kwh(self):
        """Tariff rating 8.9/10 must NOT enter a physical tariff metric in ₹/kWh."""
        param = MetricMetadata(
            metric_code="UTL-TAR-001",
            category_code="UTL",
            category_name="Utilities",
            parameter_group="Power",
            sub_parameter="Tariff",
            metric_name="Industrial Power Tariff Rate",
            unit="₹/kWh",
            scoring_type="L",
            reference_value=7.50
        )
        bad_extracted = ExtractedMetricValue(
            location_name="Maharashtra",
            metric_code="UTL-TAR-001",
            raw_value=8.9,
            unit="Score (0-10)",
            confidence_score=0.95
        )
        val = ExtractionValidator.validate_extracted_value(bad_extracted, param)
        self.assertIsNone(val.raw_value)
        self.assertEqual(val.confidence_score, 0.0)
        self.assertEqual(val.extraction_status, "needs_review")
        self.assertIn("Incompatible unit", val.explanation)

    def test_regression_atc_score_into_percentage(self):
        """AT&C loss rating 8.7/10 must NOT enter a percentage metric."""
        param = MetricMetadata(
            metric_code="UTL-ATC-001",
            category_code="UTL",
            category_name="Utilities",
            parameter_group="Power",
            sub_parameter="Loss",
            metric_name="Aggregate Technical & Commercial (AT&C) Loss",
            unit="%",
            scoring_type="L",
            reference_value=15.0
        )
        bad_extracted = ExtractedMetricValue(
            location_name="Karnataka",
            metric_code="UTL-ATC-001",
            raw_value=8.7,
            unit="Score (0-10)",
            confidence_score=0.95
        )
        val = ExtractionValidator.validate_extracted_value(bad_extracted, param)
        self.assertIsNone(val.raw_value)
        self.assertEqual(val.confidence_score, 0.0)
        self.assertEqual(val.extraction_status, "needs_review")
        self.assertIn("Incompatible unit", val.explanation)

    def test_regression_iti_graduates_into_graduates_per_year(self):
        """ITI graduate rating 8.5/10 must NOT enter graduates/year metric (ref 25000)."""
        param = MetricMetadata(
            metric_code="MAN-ITI-001",
            category_code="MAN",
            category_name="Manpower",
            parameter_group="Technical",
            sub_parameter="ITI",
            metric_name="Annual Certified ITI Technicians",
            unit="Graduates/Year",
            scoring_type="H",
            reference_value=25000.0
        )
        bad_extracted = ExtractedMetricValue(
            location_name="Tamil Nadu",
            metric_code="MAN-ITI-001",
            raw_value=8.5,
            unit="Score (0-10)",
            confidence_score=0.90
        )
        val = ExtractionValidator.validate_extracted_value(bad_extracted, param)
        self.assertIsNone(val.raw_value)
        self.assertEqual(val.confidence_score, 0.0)
        self.assertEqual(val.extraction_status, "needs_review")

    def test_regression_wage_into_km(self):
        """Wage 11500 (in INR) must NOT enter a distance metric expecting km."""
        param = MetricMetadata(
            metric_code="LOG-AIR-001",
            category_code="LOG",
            category_name="Logistics",
            parameter_group="Air",
            sub_parameter="Distance",
            metric_name="Airport Proximity",
            unit="km",
            scoring_type="L",
            reference_value=40.0
        )
        bad_extracted = ExtractedMetricValue(
            location_name="West Bengal",
            metric_code="LOG-AIR-001",
            raw_value=11500.0,
            unit="₹/Month",
            confidence_score=0.90
        )
        val = ExtractionValidator.validate_extracted_value(bad_extracted, param)
        self.assertIsNone(val.raw_value)
        self.assertEqual(val.confidence_score, 0.0)
        self.assertEqual(val.extraction_status, "needs_review")
        self.assertIn("Incompatible unit family", val.explanation)

    def test_regression_clearance_pct_into_days(self):
        """Clearance compliance percentage must NOT enter turnaround duration in days."""
        param = MetricMetadata(
            metric_code="REG-SWS-001",
            category_code="REG",
            category_name="Regulatory",
            parameter_group="Approvals",
            sub_parameter="Turnaround",
            metric_name="Single Window Approval Turnaround",
            unit="Days",
            scoring_type="L",
            reference_value=25.0
        )
        bad_extracted = ExtractedMetricValue(
            location_name="Uttar Pradesh",
            metric_code="REG-SWS-001",
            raw_value=95.0,
            unit="%",
            confidence_score=0.95
        )
        val = ExtractionValidator.validate_extracted_value(bad_extracted, param)
        self.assertIsNone(val.raw_value)
        self.assertEqual(val.confidence_score, 0.0)
        self.assertEqual(val.extraction_status, "needs_review")
        self.assertIn("Incompatible unit family", val.explanation)

    def test_regression_wrong_source_url(self):
        """Malformed or non-HTTP source URL is flagged in explanation."""
        param = MetricMetadata(
            metric_code="REG-EOD-001",
            category_code="REG",
            category_name="Regulatory",
            parameter_group="Approvals",
            sub_parameter="BRAP",
            metric_name="BRAP Score",
            unit="%",
            scoring_type="H",
            reference_value=100.0
        )
        extracted = ExtractedMetricValue(
            location_name="Gujarat",
            metric_code="REG-EOD-001",
            raw_value=98.5,
            unit="%",
            source_url="ftp://invalid-domain.local/fake-report.pdf",
            confidence_score=0.95
        )
        val = ExtractionValidator.validate_extracted_value(extracted, param)
        self.assertIn("Malformed source URL", val.explanation)


def suite():
    loader = unittest.TestLoader()
    s = unittest.TestSuite()
    s.addTests(loader.loadTestsFromTestCase(TestScoringEngine))
    s.addTests(loader.loadTestsFromTestCase(TestWeighting))
    s.addTests(loader.loadTestsFromTestCase(TestRanking))
    s.addTests(loader.loadTestsFromTestCase(TestNICExtractionPipeline))
    s.addTests(loader.loadTestsFromTestCase(TestSchemaMigration))
    s.addTests(loader.loadTestsFromTestCase(TestBackendEngine))
    s.addTests(loader.loadTestsFromTestCase(TestOfficialDataEngine))
    s.addTests(loader.loadTestsFromTestCase(TestMultiSectorAudit))
    s.addTests(loader.loadTestsFromTestCase(TestRegressionObservedFailures))
    s.addTests(loader.loadTestsFromTestCase(TestScoringHardeningSuite))
    s.addTests(loader.loadTestsFromTestCase(TestGlobalPipelineIntegrity))
    return s


if __name__ == "__main__":
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite())
    sys.exit(0 if result.wasSuccessful() else 1)
