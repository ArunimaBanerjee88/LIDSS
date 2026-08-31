"""Master test runner for LIDSS unit tests: Scoring, Weighting, Ranking, NIC Extraction, Schema Migration, and Backend Engine."""

import sys
import unittest
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from src.scoring.scoring_engine import ScoringEngine
from src.scoring.weighting import WeightManager
from src.scoring.ranking import LocationRanker
from tests.test_extraction import TestNICExtractionPipeline
from tests.test_migration import TestSchemaMigration
from tests.test_backend_engine import TestBackendEngine


class TestScoringEngine(unittest.TestCase):

    def test_higher_is_better(self):
        self.assertEqual(ScoringEngine.calculate_normalized_score(100.0, 100.0, "H"), 10.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(50.0, 100.0, "H"), 5.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(150.0, 100.0, "H"), 10.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(0.0, 100.0, "H"), 0.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(None, 100.0, "H"), 0.0)

    def test_lower_is_better(self):
        self.assertEqual(ScoringEngine.calculate_normalized_score(25.0, 25.0, "L"), 10.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(50.0, 25.0, "L"), 5.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(12.5, 25.0, "L"), 10.0)
        self.assertEqual(ScoringEngine.calculate_normalized_score(None, 25.0, "L"), 0.0)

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


def suite():
    loader = unittest.TestLoader()
    s = unittest.TestSuite()
    s.addTests(loader.loadTestsFromTestCase(TestScoringEngine))
    s.addTests(loader.loadTestsFromTestCase(TestWeighting))
    s.addTests(loader.loadTestsFromTestCase(TestRanking))
    s.addTests(loader.loadTestsFromTestCase(TestNICExtractionPipeline))
    s.addTests(loader.loadTestsFromTestCase(TestSchemaMigration))
    s.addTests(loader.loadTestsFromTestCase(TestBackendEngine))
    return s


if __name__ == "__main__":
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite())
    sys.exit(0 if result.wasSuccessful() else 1)
