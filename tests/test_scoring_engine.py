"""Unit tests for scoring engine normalization formulas and table calculations."""

import pytest
import pandas as pd
from src.scoring.scoring_engine import ScoringEngine


def test_higher_is_better_scoring():
    """Test min(10, 10 * actual / ref) logic."""
    # Exact match with reference -> 10.0
    assert ScoringEngine.calculate_normalized_score(100.0, 100.0, "H") == 10.0
    
    # Below reference -> 5.0
    assert ScoringEngine.calculate_normalized_score(50.0, 100.0, "H") == 5.0
    
    # Exceeds reference -> capped at 10.0
    assert ScoringEngine.calculate_normalized_score(150.0, 100.0, "H") == 10.0
    
    # Zero actual value -> 0.0
    assert ScoringEngine.calculate_normalized_score(0.0, 100.0, "H") == 0.0
    
    # Missing / None actual value -> 0.0
    assert ScoringEngine.calculate_normalized_score(None, 100.0, "H") == 0.0


def test_lower_is_better_scoring():
    """Test min(10, 10 * ref / actual) logic."""
    # Exact match with reference -> 10.0
    assert ScoringEngine.calculate_normalized_score(25.0, 25.0, "L") == 10.0
    
    # Double the reference (worse) -> 5.0
    assert ScoringEngine.calculate_normalized_score(50.0, 25.0, "L") == 5.0
    
    # Half the reference (better) -> capped at 10.0
    assert ScoringEngine.calculate_normalized_score(12.5, 25.0, "L") == 10.0
    
    # Missing / None -> 0.0
    assert ScoringEngine.calculate_normalized_score(None, 25.0, "L") == 0.0


def test_qualitative_scoring():
    """Test qualitative score bounds [0.0, 10.0]."""
    assert ScoringEngine.calculate_normalized_score(8.5, 10.0, "QUAL") == 8.5
    assert ScoringEngine.calculate_normalized_score(12.0, 10.0, "QUAL") == 10.0
    assert ScoringEngine.calculate_normalized_score(-2.0, 10.0, "QUAL") == 0.0
    assert ScoringEngine.calculate_normalized_score(None, 10.0, "QUAL") == 0.0


def test_score_metrics_table():
    """Test scoring DataFrame generation and weighted score calculation."""
    params_df = pd.DataFrame([
        {
            "metric_code": "UTL-ELE-001",
            "category_code": "UTL",
            "category_name": "Utilities Infrastructure",
            "parameter_group": "Electricity",
            "sub_parameter": "Power",
            "metric_name": "Installed Power Capacity",
            "scoring_type": "H",
            "unit": "MW",
            "reference_value": 40000.0,
            "default_weight": 0.5,
            "is_active": 1
        },
        {
            "metric_code": "REG-SWS-001",
            "category_code": "REG",
            "category_name": "Regulatory",
            "parameter_group": "Single Window",
            "sub_parameter": "Clearances",
            "metric_name": "Approval Days",
            "scoring_type": "L",
            "unit": "Days",
            "reference_value": 20.0,
            "default_weight": 0.5,
            "is_active": 1
        }
    ])

    extracted_df = pd.DataFrame([
        {
            "location_name": "Gujarat",
            "metric_code": "UTL-ELE-001",
            "raw_value": 40000.0,
            "unit": "MW",
            "confidence_score": 0.95,
            "extraction_status": "extracted",
            "source_document": "CEA Report",
            "source_page_or_chunk": "Page 1",
            "is_manual_override": 0,
            "explanation": "Verified"
        },
        {
            "location_name": "Gujarat",
            "metric_code": "REG-SWS-001",
            "raw_value": 20.0,
            "unit": "Days",
            "confidence_score": 0.90,
            "extraction_status": "extracted",
            "source_document": "Portal Audit",
            "source_page_or_chunk": "Page 2",
            "is_manual_override": 0,
            "explanation": "Verified"
        }
    ])

    scored_df = ScoringEngine.score_metrics_table(params_df, extracted_df)
    
    assert len(scored_df) == 2
    assert "weighted_score" in scored_df.columns
    assert scored_df["normalized_score"].iloc[0] == 10.0
    assert scored_df["normalized_score"].iloc[1] == 10.0
    assert scored_df["weighted_score"].sum() == 10.0


def test_text_value_in_numeric_metric_is_excluded_without_crashing():
    """A malformed source value must not reach H/L arithmetic or math traces."""
    params = pd.DataFrame([{
        "metric_code": "NUM-001", "metric_name": "Numeric metric", "unit": "Number",
        "scoring_type": "H", "reference_value": 100.0, "default_weight": 1.0,
        "is_active": 1,
    }])
    extracted = pd.DataFrame([{
        "location_name": "Test Location", "metric_code": "NUM-001",
        "raw_value": "not a number", "unit": "Number", "confidence_score": 0.95,
        "extraction_status": "extracted", "source_document": "Official table",
    }])

    scored = ScoringEngine.score_metrics_table(params, extracted)
    row = scored.iloc[0]
    assert row["raw_value"] is None
    assert row["normalized_score"] == 0.0
    assert row["extraction_status"] == "needs_review"
