"""Comprehensive Global Pipeline Data-Integrity Test Suite.

Verifies programmatically across all NIC-2025 Divisions and Groups:
1. Wrong units rejected (Score into MW, km into %, INR into km, etc.)
2. Wrong data types rejected (bool, string, NaN, Inf, non-integer)
3. Wrong geography rejected (State in District, District in State, level mismatch)
4. Duplicate parameters deduplicated & duplicate evidence prevented
5. Missing evidence receives 0 effective weight and 0 penalty (never fabricated)
6. Mismatched or mock sources rejected
7. Strict validation gate surfaces failed parameters clearly and blocks invalid scoring
8. Execution across sample divisions representing all 22 NIC Sections (A through V)
"""

import math
import unittest
import pandas as pd
import numpy as np

from src.models import MetricMetadata, ExtractedMetricValue
from src.extraction.validation import ExtractionValidator
from src.extraction.parameter_registry import global_parameter_registry
from src.scoring.scoring_engine import ScoringEngine
from src.scoring.scoring_service import CanonicalScoringService
from src.scoring.validator import ScoringValidationError


class TestGlobalPipelineIntegrity(unittest.TestCase):
    """Rigorous test suite for global pipeline data-integrity contracts."""

    # -------------------------------------------------------------------------
    # 1. WRONG UNITS REJECTION
    # -------------------------------------------------------------------------
    def test_wrong_unit_score_into_power(self):
        """Qualitative score (0-10) must be rejected for MW physical metric."""
        param = MetricMetadata(
            metric_code="UTL-ELE-001",
            category_code="UTL",
            category_name="Utilities",
            parameter_group="Power",
            sub_parameter="Capacity",
            metric_name="Installed Capacity",
            unit="MW",
            scoring_type="H",
            reference_value=45000.0
        )
        bad_ext = ExtractedMetricValue(
            location_name="Gujarat",
            metric_code="UTL-ELE-001",
            raw_value=9.4,
            unit="Score (0-10)",
            confidence_score=0.95
        )
        val = ExtractionValidator.validate_extracted_value(bad_ext, param)
        self.assertIsNone(val.raw_value)
        self.assertEqual(val.confidence_score, 0.0)
        self.assertEqual(val.extraction_status, "needs_review")
        self.assertIn("Incompatible unit", val.explanation)

    def test_wrong_unit_km_into_percentage(self):
        """Distance in km must be rejected for percentage metric."""
        param = MetricMetadata(
            metric_code="INC-CAP-001",
            category_code="INC",
            category_name="Incentives",
            parameter_group="Subsidies",
            sub_parameter="Capital",
            metric_name="Capital Subsidy",
            unit="%",
            scoring_type="H",
            reference_value=25.0
        )
        bad_ext = ExtractedMetricValue(
            location_name="Maharashtra",
            metric_code="INC-CAP-001",
            raw_value=50.0,
            unit="km",
            confidence_score=0.95
        )
        val = ExtractionValidator.validate_extracted_value(bad_ext, param)
        self.assertIsNone(val.raw_value)
        self.assertEqual(val.confidence_score, 0.0)
        self.assertIn("Incompatible unit family", val.explanation)

    def test_wrong_unit_days_into_tariff(self):
        """Days must be rejected for energy tariff (INR/kWh) metric."""
        param = MetricMetadata(
            metric_code="UTL-TAR-001",
            category_code="UTL",
            category_name="Utilities",
            parameter_group="Power",
            sub_parameter="Tariff",
            metric_name="Power Tariff",
            unit="INR / kWh",
            scoring_type="L",
            reference_value=7.50
        )
        bad_ext = ExtractedMetricValue(
            location_name="Tamil Nadu",
            metric_code="UTL-TAR-001",
            raw_value=15.0,
            unit="Days",
            confidence_score=0.90
        )
        val = ExtractionValidator.validate_extracted_value(bad_ext, param)
        self.assertIsNone(val.raw_value)
        self.assertIn("Incompatible unit family", val.explanation)

    def test_wrong_unit_physical_into_qualitative(self):
        """Physical unit (MW) must be rejected for qualitative (0-10) metric."""
        param = MetricMetadata(
            metric_code="MFG-REL-001",
            category_code="MFG",
            category_name="Ecosystem",
            parameter_group="Reliability",
            sub_parameter="Grid Stability",
            metric_name="Power Reliability Rating",
            unit="Score (0-10)",
            scoring_type="QUAL",
            reference_value=10.0
        )
        bad_ext = ExtractedMetricValue(
            location_name="Karnataka",
            metric_code="MFG-REL-001",
            raw_value=5000.0,
            unit="MW",
            confidence_score=0.95
        )
        val = ExtractionValidator.validate_extracted_value(bad_ext, param)
        self.assertIsNone(val.raw_value)
        self.assertIn("Incompatible unit", val.explanation)

    # -------------------------------------------------------------------------
    # 2. WRONG DATA TYPES REJECTION
    # -------------------------------------------------------------------------
    def test_boolean_value_rejected(self):
        """Boolean True/False must never enter numeric metric (prevent Python bool/int subclass leak)."""
        param = MetricMetadata(
            metric_code="MFG-ASI-001",
            category_code="MFG",
            category_name="Ecosystem",
            parameter_group="ASI",
            sub_parameter="Factories",
            metric_name="Factory Count",
            unit="Count",
            scoring_type="H",
            reference_value=5000.0
        )
        for bool_val in [True, False]:
            bad_ext = ExtractedMetricValue(
                location_name="Gujarat",
                metric_code="MFG-ASI-001",
                raw_value=bool_val,
                unit="Count",
                confidence_score=0.95
            )
            val = ExtractionValidator.validate_extracted_value(bad_ext, param)
            self.assertIsNone(val.raw_value)
            self.assertEqual(val.confidence_score, 0.0)
            self.assertIn("boolean", val.explanation.lower())

    def test_non_finite_nan_and_inf_rejected(self):
        """NaN, +Inf, -Inf must be rejected."""
        param = MetricMetadata(
            metric_code="LOG-ROA-001",
            category_code="LOG",
            category_name="Logistics",
            parameter_group="Road",
            sub_parameter="Density",
            metric_name="Highway Density",
            unit="km per 1000 sq km",
            scoring_type="H",
            reference_value=160.0
        )
        for bad_num in [float("nan"), float("inf"), float("-inf")]:
            bad_ext = ExtractedMetricValue(
                location_name="Rajasthan",
                metric_code="LOG-ROA-001",
                raw_value=bad_num,
                unit="km per 1000 sq km",
                confidence_score=0.95
            )
            val = ExtractionValidator.validate_extracted_value(bad_ext, param)
            self.assertIsNone(val.raw_value)
            self.assertIn("non-finite", val.explanation.lower())

    def test_non_integer_rejected_when_integer_demanded(self):
        """Fractional value rejected when parameter strictly specifies int data_type."""
        param = MetricMetadata(
            metric_code="MFG-ASI-001",
            category_code="MFG",
            category_name="Ecosystem",
            parameter_group="ASI",
            sub_parameter="Factories",
            metric_name="Factory Count",
            unit="Count",
            scoring_type="H",
            reference_value=5000.0,
            data_type="int"
        )
        bad_ext = ExtractedMetricValue(
            location_name="Gujarat",
            metric_code="MFG-ASI-001",
            raw_value=1245.75,
            unit="Count",
            confidence_score=0.95
        )
        val = ExtractionValidator.validate_extracted_value(bad_ext, param)
        self.assertIsNone(val.raw_value)
        self.assertIn("integer", val.explanation.lower())

    # -------------------------------------------------------------------------
    # 3. WRONG GEOGRAPHY REJECTION
    # -------------------------------------------------------------------------
    def test_wrong_geography_district_param_in_state_context(self):
        """District-level parameter must not pass in State-level evaluation."""
        param = MetricMetadata(
            metric_code="LOC-DIS-001",
            category_code="LOC",
            category_name="Location",
            parameter_group="Site",
            sub_parameter="Plot",
            metric_name="District Industrial Area Acreage",
            unit="Count",
            scoring_type="H",
            geography_level="District",
            level="District",
            reference_value=500.0
        )
        bad_ext = ExtractedMetricValue(
            location_name="Gujarat",
            metric_code="LOC-DIS-001",
            raw_value=450.0,
            unit="Count",
            confidence_score=0.95
        )
        val = ExtractionValidator.validate_extracted_value(bad_ext, param, geography_context="State")
        self.assertIsNone(val.raw_value)
        self.assertIn("District parameter evaluated in State-level", val.explanation)

    def test_wrong_geography_state_param_in_district_context(self):
        """State-level parameter must not pass in District-level evaluation."""
        param = MetricMetadata(
            metric_code="STA-POL-001",
            category_code="REG",
            category_name="Policy",
            parameter_group="Statewide",
            sub_parameter="Incentive",
            metric_name="State Industrial Policy Subsidy",
            unit="%",
            scoring_type="H",
            geography_level="State",
            level="State",
            reference_value=25.0
        )
        bad_ext = ExtractedMetricValue(
            location_name="Bharuch",
            metric_code="STA-POL-001",
            raw_value=25.0,
            unit="%",
            confidence_score=0.95
        )
        val = ExtractionValidator.validate_extracted_value(bad_ext, param, geography_context="District")
        self.assertIsNone(val.raw_value)
        self.assertIn("State parameter evaluated in District-level", val.explanation)

    # -------------------------------------------------------------------------
    # 4. DUPLICATE PARAMETERS & EVIDENCE DEDUPLICATION
    # -------------------------------------------------------------------------
    def test_duplicate_parameter_deduplication_in_scoring_engine(self):
        """Passing duplicate parameter definitions must deduplicate and not inflate weights."""
        params_df = pd.DataFrame([
            {"metric_code": "M1", "metric_name": "Roads", "unit": "km", "scoring_type": "H", "reference_value": 100.0, "default_weight": 0.5, "is_active": 1},
            {"metric_code": "M1", "metric_name": "Roads Duplicate", "unit": "km", "scoring_type": "H", "reference_value": 100.0, "default_weight": 0.5, "is_active": 1},
            {"metric_code": "M2", "metric_name": "Power", "unit": "MW", "scoring_type": "H", "reference_value": 1000.0, "default_weight": 0.5, "is_active": 1}
        ])
        extracted_df = pd.DataFrame([
            {"location_name": "Loc1", "metric_code": "M1", "raw_value": 100.0, "unit": "km", "confidence_score": 0.95, "extraction_status": "extracted"},
            {"location_name": "Loc1", "metric_code": "M2", "raw_value": 1000.0, "unit": "MW", "confidence_score": 0.95, "extraction_status": "extracted"}
        ])
        scored = ScoringEngine.score_metrics_table(params_df, extracted_df)
        self.assertEqual(len(scored), 2)
        self.assertEqual(list(scored["metric_code"]), ["M1", "M2"])
        self.assertAlmostEqual(scored["effective_weight"].sum(), 1.0, places=4)

    def test_duplicate_evidence_deduplication_in_scoring_engine(self):
        """Multiple extraction records for the same metric/location must not be counted twice."""
        params_df = pd.DataFrame([
            {"metric_code": "M1", "metric_name": "Roads", "unit": "km", "scoring_type": "H", "reference_value": 100.0, "default_weight": 1.0, "is_active": 1}
        ])
        extracted_df = pd.DataFrame([
            {"location_name": "Loc1", "metric_code": "M1", "raw_value": 50.0, "unit": "km", "confidence_score": 0.90, "extraction_status": "extracted"},
            {"location_name": "Loc1", "metric_code": "M1", "raw_value": 100.0, "unit": "km", "confidence_score": 0.95, "extraction_status": "extracted"}
        ])
        scored = ScoringEngine.score_metrics_table(params_df, extracted_df)
        self.assertEqual(len(scored), 1)
        self.assertEqual(scored.iloc[0]["raw_value"], 100.0)
        self.assertEqual(scored.iloc[0]["effective_weight"], 1.0)
        self.assertEqual(scored.iloc[0]["normalized_score"], 7.50)

    # -------------------------------------------------------------------------
    # 5. MISSING EVIDENCE / MATHEMATICAL ZERO CONTRIBUTION
    # -------------------------------------------------------------------------
    def test_missing_evidence_excluded_from_scoring(self):
        """Unverified/missing metrics must have effective_weight = 0.0 and weighted_score = 0.0."""
        params_df = pd.DataFrame([
            {"metric_code": "M1", "metric_name": "Param1", "unit": "km", "scoring_type": "H", "reference_value": 100.0, "default_weight": 0.5, "is_active": 1},
            {"metric_code": "M2", "metric_name": "Param2", "unit": "MW", "scoring_type": "H", "reference_value": 100.0, "default_weight": 0.5, "is_active": 1}
        ])
        extracted_df = pd.DataFrame([
            {"location_name": "Loc1", "metric_code": "M1", "raw_value": 100.0, "unit": "km", "confidence_score": 0.95, "extraction_status": "extracted"}
        ])
        scored = ScoringEngine.score_metrics_table(params_df, extracted_df)
        m2_row = scored[scored["metric_code"] == "M2"].iloc[0]
        self.assertTrue(pd.isna(m2_row["raw_value"]))
        self.assertEqual(m2_row["effective_weight"], 0.0)
        self.assertEqual(m2_row["weighted_score"], 0.0)
        self.assertEqual(m2_row["formula_applied"], "N/A (Excluded)")

        m1_row = scored[scored["metric_code"] == "M1"].iloc[0]
        self.assertEqual(m1_row["effective_weight"], 1.0)

    # -------------------------------------------------------------------------
    # 6. MISMATCHED OR MOCK SOURCES REJECTED
    # -------------------------------------------------------------------------
    def test_mock_source_agency_rejected(self):
        """Extract tagged with 'Mock' agency must be rejected."""
        param = MetricMetadata(
            metric_code="M1",
            metric_name="Metric 1",
            unit="Count",
            scoring_type="H",
            reference_value=100.0
        )
        bad_ext = ExtractedMetricValue(
            location_name="Gujarat",
            metric_code="M1",
            metric_name="Metric 1",
            raw_value=100.0,
            unit="Count",
            source_agency="Mock Source Agency",
            confidence_score=0.95
        )
        val = ExtractionValidator.validate_extracted_value(bad_ext, param)
        self.assertIsNone(val.raw_value)
        self.assertEqual(val.confidence_score, 0.0)
        self.assertIn("Mock source agency", val.explanation)

    def test_mock_source_document_rejected(self):
        """Extract tagged with 'Synthetic' or 'Placeholder' document must be rejected."""
        param = MetricMetadata(
            metric_code="M1",
            metric_name="Metric 1",
            unit="Count",
            scoring_type="H",
            reference_value=100.0
        )
        bad_ext = ExtractedMetricValue(
            location_name="Gujarat",
            metric_code="M1",
            metric_name="Metric 1",
            raw_value=100.0,
            unit="Count",
            source_agency="Ministry of Power",
            source_document="Placeholder Document",
            confidence_score=0.95
        )
        val = ExtractionValidator.validate_extracted_value(bad_ext, param)
        self.assertIsNone(val.raw_value)
        self.assertIn("Mock source document", val.explanation)

    # -------------------------------------------------------------------------
    # 7. STRICT VALIDATION GATE & FAILED PARAMETER EXPOSURE
    # -------------------------------------------------------------------------
    def test_failed_parameters_tracked_in_scoring_engine(self):
        """Failed extractions must be recorded in df.attrs['failed_parameters']."""
        params_df = pd.DataFrame([
            {"metric_code": "UTL-ELE-001", "metric_name": "Power", "unit": "MW", "scoring_type": "H", "reference_value": 45000.0, "default_weight": 1.0, "is_active": 1}
        ])
        bad_extracted = pd.DataFrame([
            {"location_name": "Gujarat", "metric_code": "UTL-ELE-001", "raw_value": 9.5, "unit": "Score (0-10)", "confidence_score": 0.95, "extraction_status": "extracted"}
        ])
        scored = ScoringEngine.score_metrics_table(params_df, bad_extracted)
        self.assertIn("failed_parameters", scored.attrs)
        failed = scored.attrs["failed_parameters"]
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0]["metric_code"], "UTL-ELE-001")
        self.assertEqual(failed[0]["location_name"], "Gujarat")
        self.assertIn("Incompatible unit", failed[0]["explanation"])

    def test_strict_mode_raises_on_validation_failure(self):
        """When fail_on_validation_error=True, ScoringEngine must raise ScoringValidationError."""
        params_df = pd.DataFrame([
            {"metric_code": "UTL-ELE-001", "metric_name": "Power", "unit": "MW", "scoring_type": "H", "reference_value": 45000.0, "default_weight": 1.0, "is_active": 1}
        ])
        bad_extracted = pd.DataFrame([
            {"location_name": "Gujarat", "metric_code": "UTL-ELE-001", "raw_value": 9.5, "unit": "Score (0-10)", "confidence_score": 0.95, "extraction_status": "extracted"}
        ])
        with self.assertRaises(ScoringValidationError):
            ScoringEngine.score_metrics_table(params_df, bad_extracted, fail_on_validation_error=True)

    def test_canonical_scoring_service_exposes_failed_parameters(self):
        """CanonicalScoringService.compute_assessment must expose failed_parameters list."""
        params_df = pd.DataFrame([
            {"metric_code": "UTL-ELE-001", "metric_name": "Power", "unit": "MW", "scoring_type": "H", "reference_value": 45000.0, "default_weight": 1.0, "is_active": 1, "expected_document": "CEA Report"}
        ])
        bad_extracted = pd.DataFrame([
            {"location_name": "Gujarat", "metric_code": "UTL-ELE-001", "raw_value": 9.5, "unit": "Score (0-10)", "confidence_score": 0.95, "extraction_status": "extracted", "source_document": "CEA Report", "source_page_or_chunk": "P1", "source_url": "https://cea.nic.in"}
        ])
        assessment = CanonicalScoringService.compute_assessment(
            locations=["Gujarat"],
            nic_code="23",
            params_df=params_df,
            extracted_df=bad_extracted,
            run_validation=False
        )
        self.assertIn("failed_parameters", assessment)
        self.assertEqual(len(assessment["failed_parameters"]), 1)
        self.assertEqual(assessment["failed_parameters"][0]["metric_code"], "UTL-ELE-001")

    # -------------------------------------------------------------------------
    # 8. EXECUTION ACROSS ALL 22 SECTIONS (A THROUGH V)
    # -------------------------------------------------------------------------
    def test_pipeline_execution_across_all_22_sections(self):
        """Test parameter discovery, integrity, and scoring for representative divisions across all 22 Sections."""
        representative_divisions = {
            "A": "01",  # Agriculture
            "B": "05",  # Mining of coal and lignite
            "C": "10",  # Food products manufacturing
            "D": "35",  # Electricity, gas, steam and air conditioning
            "E": "36",  # Water collection, treatment and supply
            "F": "41",  # Construction of buildings
            "G": "46",  # Wholesale trade
            "H": "49",  # Land transport
            "I": "55",  # Accommodation
            "J": "58",  # Publishing
            "K": "64",  # Financial services
            "L": "68",  # Real estate
            "M": "69",  # Legal and accounting
            "N": "77",  # Rental and leasing
            "O": "84",  # Public administration
            "P": "85",  # Education
            "Q": "86",  # Human health
            "R": "90",  # Creative, arts and entertainment
            "S": "94",  # Activities of membership organizations
            "T": "97",  # Activities of households as employers
            "U": "99",  # Extraterritorial organizations
            "V": "99",  # Other services
        }

        test_locations = ["StateAlpha", "StateBeta"]

        for sec_code, div_code in representative_divisions.items():
            params = global_parameter_registry.discover_parameters_for_nic(div_code, geography_level="State")
            self.assertGreater(len(params), 0, f"Section {sec_code} (Div {div_code}) returned 0 parameters!")

            metric_codes = [p.metric_code for p in params]
            self.assertEqual(len(metric_codes), len(set(metric_codes)), f"Section {sec_code} (Div {div_code}) has duplicate metric codes!")

            for p in params:
                self.assertTrue(p.metric_code, f"Parameter missing metric_code in Div {div_code}")
                self.assertTrue(p.unit, f"Parameter {p.metric_code} missing unit")
                self.assertIn(p.scoring_type, ["H", "L", "QUAL"], f"Parameter {p.metric_code} has invalid scoring_type")
                self.assertGreater(p.reference_value, 0.0, f"Parameter {p.metric_code} reference_value <= 0")
                self.assertTrue(p.source_agency, f"Parameter {p.metric_code} missing source_agency")
                self.assertTrue(p.canonical_source_url or p.source_url, f"Parameter {p.metric_code} missing URL")

            params_df = pd.DataFrame([p.model_dump() for p in params])
            # Pass explicit unextracted DataFrame to verify missing data behavior without database interference
            unextracted_rows = []
            for loc in test_locations:
                for p in params:
                    unextracted_rows.append({
                        "location_name": loc,
                        "metric_code": p.metric_code,
                        "raw_value": None,
                        "extraction_status": "missing",
                        "confidence_score": 0.0
                    })
            unextracted_df = pd.DataFrame(unextracted_rows)

            assessment = CanonicalScoringService.compute_assessment(
                locations=test_locations,
                nic_code=div_code,
                params_df=params_df,
                extracted_df=unextracted_df,
                run_validation=False
            )
            self.assertEqual(assessment["status"], "success")
            scored_df = assessment["scored_df"]
            self.assertFalse(scored_df.empty)
            for _, r in scored_df.iterrows():
                self.assertTrue(pd.isna(r["raw_value"]))
                self.assertEqual(r["effective_weight"], 0.0)
                self.assertEqual(r["weighted_score"], 0.0)


if __name__ == "__main__":
    unittest.main()
