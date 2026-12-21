from datetime import date

import pandas as pd

from src.ai_intelligence.recent_data_discovery import period_label, reporting_years
from src.extraction.parameter_registry import ParameterRegistry
from src.extraction.pdf_etl_fixed import DeterministicSourceExtractor
from src.scoring.scoring_service import CanonicalScoringService


def test_recent_search_targets_only_current_and_immediate_next_year():
    assert reporting_years(date(2026, 12, 1)) == (2026, 2027)
    assert period_label(2026) == "2025-26 / 2026"
    assert period_label(2027) == "2026-27 / 2027"


def test_workforce_long_format_uses_exact_yaml_parameter_row():
    metrics = ParameterRegistry.discover_parameters_for_nic("20")
    expected = {
        "MAN-SUP-001": 29.0,
        "MAN-SUP-002": 12180.0,
        "MAN-SUP-005": 21.0,
        "MAN-SUP-007": 13650.0,
    }
    for code, value in expected.items():
        metric = next(item for item in metrics if item.metric_code == code)
        result = DeterministicSourceExtractor.extract("Bengaluru Urban", metric, "20")
        assert result.raw_value == value
        assert result.extraction_status == "extracted"


def test_recent_period_rows_preserve_parent_family_weight():
    parameters = pd.DataFrame([
        {
            "metric_code": "MAN-SUP-001", "metric_name": "Training institutes",
            "category_code": "MAN", "category_name": "Manpower", "parameter_group": "Supply",
            "sub_parameter": "Institutes", "unit": "Number", "scoring_type": "H",
            "current_weight": 60.0, "default_weight": 60.0, "reference_value": 0.0,
        },
        {
            "metric_code": "OTHER-001", "metric_name": "Other",
            "category_code": "OTH", "category_name": "Other", "parameter_group": "Other",
            "sub_parameter": "Other", "unit": "Number", "scoring_type": "H",
            "current_weight": 40.0, "default_weight": 40.0, "reference_value": 0.0,
        },
    ])
    extracted = pd.DataFrame([{
        "location_name": "Bengaluru Urban",
        "metric_code": "MAN-SUP-001-RECENT-2026",
        "metric_name": "Training institutes — reporting period 2025-26 / 2026",
        "raw_value": 31.0, "year": 2026, "extraction_status": "extracted",
        "source_url": "https://www.aicte-india.org/report", "source_document": "AICTE report",
        "source_agency": "AICTE",
    }])
    augmented, weights = CanonicalScoringService._add_recent_period_parameters(
        parameters, extracted, {"MAN-SUP-001": 60.0, "OTHER-001": 40.0},
    )
    normalized = CanonicalScoringService.normalize_weights(augmented, weights)
    assert set(augmented["metric_code"]) == {
        "MAN-SUP-001", "MAN-SUP-001-RECENT-2026", "OTHER-001",
    }
    assert normalized["MAN-SUP-001"] == 0.3
    assert normalized["MAN-SUP-001-RECENT-2026"] == 0.3
    assert normalized["OTHER-001"] == 0.4
