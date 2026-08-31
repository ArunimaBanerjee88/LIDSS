"""Data validation, confidence assessment, and anomaly check module."""

from typing import List, Dict, Any, Optional
from src.config import CONFIDENCE_THRESHOLD
from src.models import ExtractedMetricValue, MetricMetadata


class ExtractionValidator:
    """Validates extracted metric values against governance standards."""

    @staticmethod
    def validate_extracted_value(
        extracted: ExtractedMetricValue,
        metric: MetricMetadata
    ) -> ExtractedMetricValue:
        """Apply business rules, range checks, and confidence thresholds."""
        # 1. Missing check
        if extracted.raw_value is None:
            extracted.extraction_status = "missing"
            extracted.confidence_score = 0.0
            return extracted

        # 2. Confidence threshold check (<80% -> needs_review)
        if extracted.confidence_score < CONFIDENCE_THRESHOLD and extracted.extraction_status != "ambiguous":
            extracted.extraction_status = "needs_review"

        # 3. Qualitative bounds check (0 - 10)
        if metric.scoring_type == "QUAL":
            if extracted.raw_value < 0 or extracted.raw_value > 10:
                extracted.extraction_status = "needs_review"
                extracted.explanation += f" [Warning: Qualitative score {extracted.raw_value} out of expected 0-10 scale]"

        # 4. Percentage bounds check
        if metric.unit == "%" and (extracted.raw_value < 0 or extracted.raw_value > 100):
            extracted.extraction_status = "needs_review"
            extracted.explanation += f" [Warning: Percentage {extracted.raw_value}% exceeds 0-100% boundary]"

        # 5. Non-negative check
        if extracted.raw_value < 0:
            extracted.extraction_status = "needs_review"
            extracted.explanation += " [Warning: Negative value detected for non-negative metric]"

        return extracted

    @staticmethod
    def validate_batch(
        extractions: List[ExtractedMetricValue],
        metrics_dict: Dict[str, MetricMetadata]
    ) -> List[ExtractedMetricValue]:
        """Validate a list of extracted metrics."""
        validated = []
        for item in extractions:
            metric = metrics_dict.get(item.metric_code)
            if metric:
                validated.append(ExtractionValidator.validate_extracted_value(item, metric))
            else:
                validated.append(item)
        return validated
