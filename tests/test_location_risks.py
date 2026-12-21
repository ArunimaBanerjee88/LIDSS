import pandas as pd

from src.scoring.ranking import LocationRanker


def test_risks_exclude_names_missing_and_healthy_metrics():
    rows = [
        dict(metric_code="LOG-AIR-001", raw_value="Airport A", scoring_type="NA", normalized_score=0),
        dict(metric_code="LOG-CMP-001", raw_value=123, scoring_type="NA", normalized_score=0),
        dict(metric_code="cost", raw_value=90, scoring_type="L", normalized_score=2),
        dict(metric_code="capacity", raw_value=20, scoring_type="H", normalized_score=4),
        dict(metric_code="good", raw_value=90, scoring_type="H", normalized_score=9),
        dict(metric_code="missing", raw_value=None, scoring_type="H", normalized_score=0),
        dict(metric_code="unverified", raw_value=10, scoring_type="H", normalized_score=1,
             extraction_status="needs_review"),
    ]
    frame = pd.DataFrame([{"extraction_status": "verified", "unit": "%", **row} for row in rows])
    assert LocationRanker.risk_metrics(frame).metric_code.tolist() == ["cost", "capacity"]
    # Same metric is only a weakness where the location's measured score is low.
    frame.loc[frame.metric_code == "cost", "normalized_score"] = 8
    assert LocationRanker.risk_metrics(frame).metric_code.tolist() == ["capacity"]
