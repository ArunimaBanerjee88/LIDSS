"""Unit tests for location ranking, driver identification, and recommendation narrative."""

import pytest
import pandas as pd
from src.scoring.ranking import LocationRanker


def test_rank_locations():
    """Test ranking ordering and rollup generation."""
    scored_df = pd.DataFrame([
        # Location A
        {
            "location_name": "Location A",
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
            "location_name": "Location A",
            "category_name": "Utilities",
            "metric_name": "Power",
            "normalized_score": 8.0,
            "weighted_score": 4.0,
            "raw_value": 40000.0,
            "unit": "MW",
            "confidence_score": 0.90,
            "extraction_status": "extracted"
        },
        # Location B
        {
            "location_name": "Location B",
            "category_name": "Logistics",
            "metric_name": "Roads",
            "normalized_score": 6.0,
            "weighted_score": 3.0,
            "raw_value": 100.0,
            "unit": "km",
            "confidence_score": 0.85,
            "extraction_status": "extracted"
        },
        {
            "location_name": "Location B",
            "category_name": "Utilities",
            "metric_name": "Power",
            "normalized_score": 6.0,
            "weighted_score": 3.0,
            "raw_value": 30000.0,
            "unit": "MW",
            "confidence_score": 0.85,
            "extraction_status": "extracted"
        }
    ])

    summary_df, category_pivot, rank_results = LocationRanker.rank_locations(scored_df)

    assert len(summary_df) == 2
    assert summary_df.iloc[0]["Location"] == "Location A"
    assert summary_df.iloc[0]["Rank"] == 1
    assert summary_df.iloc[1]["Location"] == "Location B"
    assert summary_df.iloc[1]["Rank"] == 2

    assert rank_results[0].location_name == "Location A"
    assert rank_results[0].total_score == 8.5
    assert len(rank_results[0].top_strengths) > 0
    assert "evidence-based recommendation" in rank_results[0].recommendation_summary.lower()
