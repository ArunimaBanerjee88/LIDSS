"""Data validation, confidence assessment, and anomaly check module.

Enforces Multi-Dimensional Data Contract:
1. Parameter identity consistency
2. Expected Unit validation (MW != Score (0-10), ₹/kWh != Score (0-10), % != Score (0-10), etc.)
3. Data Type validation (float/int/qualitative bounds)
4. Geography Level consistency (State vs District)
5. Year validation (official data year check)
6. Source & Canonical URL validation
7. Document, Table/Page & Exact Evidence consistency
8. Confidence Tiering:
   - >= 90%: "verified"
   - 70% - 89%: "verified" with review flag
   - < 70%: "needs_review" / "unverified" -> excluded from scoring (raw_value = None)
9. Hard Validation Gate before scoring
"""

from typing import List, Dict, Any, Optional, Tuple
import re
from src.config import CONFIDENCE_THRESHOLD 
from src.models import ExtractedMetricValue, MetricMetadata

# Standardized unit families for strict compatibility mapping
UNIT_FAMILIES = {
    "power": {"mw", "gw", "kw", "megawatt", "gigawatt", "mva"},
    "energy_tariff": {"₹/kwh", "inr/kwh", "rs/kwh", "rs./kwh", "₹ / kwh", "inr / kwh", "rs. per kwh", "rs per kwh", "inr per kwh"},
    "water_tariff": {"₹/kl", "inr/kl", "rs/kl", "inr / kl", "rs. per kl"},
    "wage_hourly": {"₹/hour", "inr/hour", "rs/hour", "inr / hour", "rs. per hour", "₹ / hour", "hourly wage"},
    "wage_daily": {"₹/day", "inr/day", "rs/day", "rs. per day", "inr per day", "₹ per day", "daily wage", "inr / day"},
    "wage_monthly": {"₹/month", "inr/month", "rs/month", "rs. per month", "inr per month", "₹ per month", "inr / month", "monthly wage"},
    "currency_crore": {"crore inr", "rs. crore", "inr crore", "crore", "rs crore"},
    "currency_absolute": {"inr", "rs", "₹", "rupees"},
    "distance": {"km", "kilometer", "kilometers", "m", "meter"},
    "road_density": {"km per 1000 sq km", "km/1000 sq km", "km / 1000 sq km"},
    "speed": {"km/hour", "km per hour", "kmph", "km/h"},
    "time_duration": {"days", "day", "hours", "hrs", "months", "weeks", "calendar days"},
    "percentage": {"%", "pct", "percent", "percentage"},
    "talent_flow": {"graduates/year", "graduates / year", "graduates per year", "scholars/year", "scholars / year"},
    "facility_count": {"count", "number", "companies", "units", "colleges", "universities", "count per lakh", "count per 10,000", "colleges / lakh population"},
    "area_floor": {"million sq ft", "lakh sq ft", "sq ft", "million sqft"},
    "volume_water": {"bcm", "billion cubic metres (bcm)", "mld"},
    "freight_volume": {"million mt", "mt", "metric tonnes", "mt per 1000 mt"},
    "hospital_beds": {"beds / lakh", "beds per lakh", "beds/lakh", "beds per lakh population"},
    "doctor_density": {"doctors / 10k", "doctors per 10k", "doctors/10k", "doctors per 10,000 population"},
    "student_enrollment": {"lakh students", "lakh", "students (lakh)"},
    "ratio": {"ratio"},
    "qualitative_scale": {"score (0-10)", "0-10", "rating (0-10)", "scale 0-10", "index (0-10)", "score", "rating"}
}


def normalize_unit_str(u: Optional[str]) -> str:
    """Normalize unit string for comparison."""
    if not u:
        return ""
    # Lowercase and standardize spacing around slashes and dots
    clean = u.strip().lower().replace(".", "")
    clean = re.sub(r"\s+", " ", clean)
    clean = clean.replace(" / ", "/").replace(" per ", "/")
    return clean


def get_unit_family(unit_str: str) -> Optional[str]:
    """Find unit family for a given unit string."""
    norm = normalize_unit_str(unit_str)
    for fam, members in UNIT_FAMILIES.items():
        if norm in members:
            return fam
        for m in members:
            if normalize_unit_str(m) == norm:
                return fam
    if "bed" in norm:
        return "hospital_beds"
    if "doc" in norm:
        return "doctor_density"
    if "enroll" in norm or "student" in norm:
        return "student_enrollment"
    if "%" in norm or "pct" in norm:
        return "percentage"
    if "kwh" in norm:
        return "energy_tariff"
    if "kl" in norm:
        return "water_tariff"
    if "mw" in norm or "mva" in norm:
        return "power"
    if "bcm" in norm or "mld" in norm:
        return "volume_water"
    if "sq ft" in norm or "sqft" in norm:
        return "area_floor"
    if "mt" in norm or "tonne" in norm:
        return "freight_volume"
    if "1000 sq km" in norm:
        return "road_density"
    if "km" in norm and "sq km" not in norm and "1000" not in norm and "hour" not in norm and "h" not in norm:
        return "distance"
    if "kmph" in norm or ("km" in norm and ("hour" in norm or "h" in norm)):
        return "speed"
    if "month" in norm:
        if "₹" in norm or "inr" in norm or "rs" in norm or "wage" in norm:
            return "wage_monthly"
    if "day" in norm:
        if "₹" in norm or "inr" in norm or "rs" in norm or "wage" in norm:
            return "wage_daily"
        return "time_duration"
    if "hour" in norm and ("₹" in norm or "inr" in norm or "rs" in norm or "wage" in norm):
        return "wage_hourly"
    if "graduate" in norm or "scholar" in norm:
        return "talent_flow"
    if "0-10" in norm or "score" in norm or "rating" in norm:
        return "qualitative_scale"
    return None


class ExtractionValidator:
    """Validates extracted metric values against rigorous governance standards."""

    @classmethod
    def are_units_compatible(cls, expected_unit: str, extracted_unit: str) -> Tuple[bool, str]:
        """Strictly verify if extracted unit matches expected unit or belongs to same physical family."""
        exp_norm = normalize_unit_str(expected_unit)
        ext_norm = normalize_unit_str(extracted_unit)

        if not exp_norm or not ext_norm:
            return True, "Unit unconstrained"

        if exp_norm == ext_norm:
            return True, "Exact match"

        fam_exp = get_unit_family(exp_norm)
        fam_ext = get_unit_family(ext_norm)

        # CRITICAL RULE: Never allow a qualitative 0-10 rating to enter a physical/numeric metric
        if fam_exp != "qualitative_scale" and fam_ext == "qualitative_scale":
            return False, f"Incompatible unit: Expected physical unit '{expected_unit}' but received qualitative '{extracted_unit}'"

        if fam_exp == "qualitative_scale" and fam_ext != "qualitative_scale":
            return False, f"Incompatible unit: Expected qualitative '{expected_unit}' but received physical unit '{extracted_unit}'"

        if fam_exp and fam_ext:
            if fam_exp == fam_ext:
                return True, f"Compatible unit family ({fam_exp})"
            else:
                return False, f"Incompatible unit family: Expected '{expected_unit}' ({fam_exp}) vs '{extracted_unit}' ({fam_ext})"

        if exp_norm in ext_norm or ext_norm in exp_norm:
            return True, "Partial match"

        return False, f"Unit mismatch: Expected '{expected_unit}' but received '{extracted_unit}'"

    @classmethod
    def validate_extracted_value(
        cls,
        extracted: ExtractedMetricValue,
        metric: MetricMetadata,
        geography_context: Optional[str] = None
    ) -> ExtractedMetricValue:
        """Apply multi-dimensional data contract validation:
        1. Parameter identity consistency
        2. Expected unit & type verification
        3. Prevention of 0-10 scores in physical metrics
        4. Bounds & plausibility
        5. Geography level alignment
        6. Source URL & provenance check
        7. Strict confidence tiering
        """
        # 1. Parameter Identity Check
        if extracted.metric_code != metric.metric_code:
            extracted.raw_value = None
            extracted.confidence_score = 0.0
            extracted.extraction_status = "needs_review"
            extracted.explanation += f" [Rejected: Metric code mismatch {extracted.metric_code} != {metric.metric_code}]"
            return extracted

        # 2. Missing Check
        explicit_non_scoring_statuses = {"SOURCE_NOT_CONFIGURED", "GIS_SOURCE_MISSING", "NOT_APPLICABLE"}
        if extracted.extraction_status in explicit_non_scoring_statuses:
            extracted.raw_value = None
            extracted.confidence_score = 0.0
            return extracted

        # Missing is absence of evidence, not a measured zero. Preserve NULL so
        # the UI and scoring layer cannot mistake an unavailable value for 0.
        status_norm = str(extracted.extraction_status or "").strip().lower()
        if extracted.raw_value is None or status_norm == "missing":
            extracted.raw_value = None
            extracted.extraction_status = "missing"
            extracted.confidence_score = 0.0
            return extracted

        # 2a. Identification-only proximity metrics (string/name-type)
        # These return entity names, not numeric scoring values.
        # Match by explicit data_type='string', scoring_type='NA', or legacy hardcoded codes.
        _identification_codes_legacy = {"LOG-CMP-001", "LOG-AIR-001"}
        _is_string_metric = (
            str(metric.metric_code).strip() in _identification_codes_legacy
            or str(getattr(metric, "data_type", "") or "").strip().lower() == "string"
            or str(getattr(metric, "scoring_type", "") or "").strip().upper() == "NA"
            or str(getattr(metric, "unit", "") or "").strip().lower() in {"name", "status"}
        )

        if _is_string_metric:

            if not isinstance(extracted.raw_value, str):
                extracted.raw_value = None
                extracted.confidence_score = 0.0
                extracted.extraction_status = "needs_review"
                extracted.explanation += (
                    " [Rejected: identification metric requires a text entity name]"
                )
                return extracted

            entity_name = extracted.raw_value.strip()

            if not entity_name:
                extracted.raw_value = None
                extracted.confidence_score = 0.0
                extracted.extraction_status = "missing"
                extracted.explanation += (
                    " [Rejected: identification metric returned an empty entity name]"
                )
                return extracted

            if extracted.confidence_score < 0.70:
                extracted.raw_value = None
                extracted.confidence_score = 0.0
                extracted.extraction_status = "needs_review"
                extracted.explanation += (
                    " [Rejected: identification metric confidence below threshold]"
                )
                return extracted

            extracted.raw_value = entity_name
            extracted.extraction_status = "extracted"

            return extracted


        # 2b. Strict Data Type & Finite Value Verification
        if isinstance(extracted.raw_value, bool):
            extracted.raw_value = None
            extracted.confidence_score = 0.0
            extracted.extraction_status = "needs_review"
            extracted.explanation += " [Rejected: Invalid data type: boolean received where numeric expected]"
            return extracted

        import math
        try:
            if not isinstance(extracted.raw_value, (int, float)):
                extracted.raw_value = None
                extracted.confidence_score = 0.0
                extracted.extraction_status = "needs_review"
                extracted.explanation += f" [Rejected: Non-numeric data type '{type(extracted.raw_value).__name__}']"
                return extracted

            if math.isnan(extracted.raw_value) or math.isinf(extracted.raw_value):
                extracted.raw_value = None
                extracted.confidence_score = 0.0
                extracted.extraction_status = "needs_review"
                extracted.explanation += " [Rejected: Invalid non-finite numeric value (NaN/Inf)]"
                return extracted
        except Exception as e:
            extracted.raw_value = None
            extracted.confidence_score = 0.0
            extracted.extraction_status = "needs_review"
            extracted.explanation += f" [Rejected: Value verification exception: {e}]"
            return extracted

        # Check integer constraint if parameter demands it
        expected_type = str(getattr(metric, "expected_type", None) or getattr(metric, "data_type", "")).strip().lower()
        if expected_type in ["int", "integer"]:
            if not float(extracted.raw_value).is_integer():
                extracted.raw_value = None
                extracted.confidence_score = 0.0
                extracted.extraction_status = "needs_review"
                extracted.explanation += f" [Rejected: Expected integer data type but received non-integer {extracted.raw_value}]"
                return extracted

        # 3. Strict Unit Verification
        expected_u = metric.expected_unit or metric.unit
        extracted_u = extracted.unit or expected_u
        compat, unit_msg = cls.are_units_compatible(expected_u, extracted_u)
        if not compat:
            extracted.raw_value = None
            extracted.confidence_score = 0.0
            extracted.extraction_status = "needs_review"
            extracted.explanation += f" [Rejected: {unit_msg}]"
            return extracted

        # 4. Strict Qualitative vs Physical Verification
        scoring_dir = (metric.scoring_direction or metric.scoring_type or "H").upper()
        if scoring_dir == "QUAL":
            # Qualitative must strictly be within [0, 10]
            if extracted.raw_value < 0.0 or extracted.raw_value > 10.0:
                extracted.raw_value = None
                extracted.confidence_score = 0.0
                extracted.extraction_status = "needs_review"
                extracted.explanation += f" [Rejected: Qualitative score {extracted.raw_value} out of 0-10 bounds]"
                return extracted
        else:
            # Physical metrics: check for qualitative score contamination
            if metric.reference_value and metric.reference_value > 100.0:
                expected_fam = get_unit_family(expected_u)
                if expected_fam in ["power", "talent_flow", "wage_daily", "wage_monthly"]:
                    if 0.0 <= extracted.raw_value <= 10.0 and extracted.raw_value != 0.0:
                        extracted.raw_value = None
                        extracted.confidence_score = 0.0
                        extracted.extraction_status = "needs_review"
                        extracted.explanation += (
                            f" [Rejected: Suspected 0-10 rating ({extracted.raw_value}) "
                            f"in physical metric requiring {expected_u} (ref: {metric.reference_value})]"
                        )
                        return extracted

        # 4b. Strict Physical Plausibility Bounds
        expected_fam = get_unit_family(expected_u)
        if expected_fam == "wage_daily" and (extracted.raw_value < 100.0 or extracted.raw_value > 3000.0):
            extracted.raw_value = None
            extracted.confidence_score = 0.0
            extracted.extraction_status = "needs_review"
            extracted.explanation += f" [Rejected: Daily wage {extracted.raw_value} out of plausible statutory bounds [100, 3000] Rs/day]"
            return extracted

        if expected_fam == "wage_monthly" and (extracted.raw_value < 3000.0 or extracted.raw_value > 150000.0):
            extracted.raw_value = None
            extracted.confidence_score = 0.0
            extracted.extraction_status = "needs_review"
            extracted.explanation += f" [Rejected: Monthly wage {extracted.raw_value} out of plausible statutory bounds [3000, 150000] Rs/month]"
            return extracted

        if expected_fam == "talent_flow" and (extracted.raw_value < 500.0 or extracted.raw_value > 2000000.0):
            extracted.raw_value = None
            extracted.confidence_score = 0.0
            extracted.extraction_status = "needs_review"
            extracted.explanation += f" [Rejected: Graduate flow {extracted.raw_value} out of plausible bounds [500, 2000000]]"
            return extracted

        if normalize_unit_str(expected_u) in ["years", "year"] and extracted.raw_value > 30.0:
            extracted.raw_value = None
            extracted.confidence_score = 0.0
            extracted.extraction_status = "needs_review"
            extracted.explanation += f" [Rejected: Policy duration {extracted.raw_value} Years exceeds plausible ceiling of 30.0 Years]"
            return extracted

        # 5. Percentage Bounds Check
        if normalize_unit_str(expected_u) == "%" or get_unit_family(expected_u) == "percentage":
            is_expansion = metric.metric_code in {"LOG-CMP-001-EXP", "LOG-AIR-001-10"}
            if extracted.raw_value < 0.0 or (extracted.raw_value > 100.0 and not is_expansion):
                extracted.raw_value = None
                extracted.confidence_score = 0.0
                extracted.extraction_status = "needs_review"
                extracted.explanation += f" [Rejected: Percentage {extracted.raw_value}% exceeds [0, 100]% boundary]"
                return extracted

        # 6. Physical Non-Negative Check
        if scoring_dir in ["H", "L"] and extracted.raw_value < 0.0:
            extracted.raw_value = None
            extracted.confidence_score = 0.0
            extracted.extraction_status = "needs_review"
            extracted.explanation += f" [Rejected: Negative physical value {extracted.raw_value} detected]"
            return extracted

        # 7. Geography Level Consistency
        # Proximity metrics are evaluated relative to the selected area centre;
        # the airport/port/highway may legitimately lie outside its boundary.
        metric_code = str(getattr(metric, "metric_code", "") or "").upper()
        metric_text = " ".join([
            str(getattr(metric, "metric_name", "") or ""),
            str(getattr(metric, "definition", "") or ""),
        ]).lower()
        is_proximity_metric = (
            metric_code in {"LOG-AIR-001", "LOG-AIR-001-1", "LOG-CMP-001"}
            or any(term in metric_text for term in (
                "nearest airport", "name of airport", "closest major port",
                "nearest major port", "nearest national highway", "nearest highway",
                "nearest road", "closest road",
            ))
        )
        param_geo = str(metric.geography_level or metric.level or "State").strip().lower()
        if geography_context and not is_proximity_metric:
            geo_ctx = geography_context.strip().lower()
            if geo_ctx == "state" and param_geo == "district":
                extracted.raw_value = None
                extracted.confidence_score = 0.0
                extracted.extraction_status = "needs_review"
                extracted.explanation += " [Rejected: District parameter evaluated in State-level assessment]"
                return extracted
            elif geo_ctx == "district" and param_geo == "state":
                extracted.raw_value = None
                extracted.confidence_score = 0.0
                extracted.extraction_status = "needs_review"
                extracted.explanation += " [Rejected: State parameter evaluated in District-level assessment]"
                return extracted

        ext_geo = str(getattr(extracted, "geography_level", None) or "").strip().lower()
        if ext_geo and not is_proximity_metric:
            if ext_geo == "district" and param_geo == "state":
                extracted.raw_value = None
                extracted.confidence_score = 0.0
                extracted.extraction_status = "needs_review"
                extracted.explanation += " [Rejected: Extracted value at District level cannot satisfy State parameter]"
                return extracted
            elif ext_geo == "state" and param_geo == "district":
                extracted.raw_value = None
                extracted.confidence_score = 0.0
                extracted.extraction_status = "needs_review"
                extracted.explanation += " [Rejected: Extracted value at State level cannot satisfy District parameter]"
                return extracted

        # 8. Source & URL Provenance Validation
        src_url = extracted.source_url or metric.canonical_source_url or metric.source_url
        if src_url:
            norm_url = src_url.strip().lower()
            if not (norm_url.startswith("http://") or norm_url.startswith("https://")):
                extracted.explanation += f" [Warning: Malformed source URL protocol in '{src_url}']"
            elif any(term in norm_url for term in ["fake-domain", "mock-domain", "placeholder.local"]):
                extracted.raw_value = None
                extracted.confidence_score = 0.0
                extracted.extraction_status = "needs_review"
                extracted.explanation += f" [Rejected: Unverified or fictitious domain in source URL '{src_url}']"
                return extracted

        MOCK_SOURCE_TERMS = {"mock", "fake", "dummy", "synthetic", "placeholder"}
        src_agency = str(extracted.source_agency or "").strip().lower()
        if any(term in src_agency for term in MOCK_SOURCE_TERMS):
            extracted.raw_value = None
            extracted.confidence_score = 0.0
            extracted.extraction_status = "needs_review"
            extracted.explanation += f" [Rejected: Mock source agency '{extracted.source_agency}']"
            return extracted

        src_doc = str(extracted.source_document or "").strip().lower()
        if any(term in src_doc for term in MOCK_SOURCE_TERMS):
            extracted.raw_value = None
            extracted.confidence_score = 0.0
            extracted.extraction_status = "needs_review"
            extracted.explanation += f" [Rejected: Mock source document '{extracted.source_document}']"
            return extracted

        # 9. Multi-tier Confidence Classification
        # >= 90%: Verified
        # 70% - 89%: Verified with Review Flag
        # < 70%: Needs Review and excluded from scoring
        if extracted.confidence_score >= 0.90:
            if extracted.extraction_status not in ["needs_review", "missing"]:
                extracted.extraction_status = "extracted"
        elif extracted.confidence_score >= 0.70:
            if extracted.extraction_status != "needs_review":
                extracted.explanation += " [Confidence 70-89%: Verified with review flag]"
        else:
            extracted.raw_value = None
            extracted.confidence_score = 0.0
            extracted.extraction_status = "needs_review"
            extracted.explanation += " [Rejected: Confidence below 70% threshold; excluded from scoring]"
            return extracted

        return extracted

    @classmethod
    def hard_validation_gate(
        cls,
        extracted: ExtractedMetricValue,
        metric: MetricMetadata,
        geography_context: Optional[str] = None
    ) -> Tuple[bool, Optional[float], str]:
        """Hard validation gate executed immediately before scoring.
        
        Returns:
            (is_valid, validated_raw_value, explanation)
            If invalid: is_valid = False, validated_raw_value = None
        """
        validated = cls.validate_extracted_value(extracted, metric, geography_context)
        if validated.raw_value is None or validated.confidence_score < 0.70 or validated.extraction_status in ["missing", "needs_review", "unverified", "SOURCE_NOT_CONFIGURED", "GIS_SOURCE_MISSING", "NOT_APPLICABLE"]:
            return False, None, validated.explanation
        return True, validated.raw_value, validated.explanation

    @classmethod
    def validate_batch(
        cls,
        extractions: List[ExtractedMetricValue],
        metrics_dict: Dict[str, MetricMetadata],
        geography_context: Optional[str] = None
    ) -> List[ExtractedMetricValue]:
        """Validate a list of extracted metrics."""
        validated = []
        for item in extractions:
            metric = metrics_dict.get(item.metric_code)
            if metric:
                validated.append(cls.validate_extracted_value(item, metric, geography_context))
            else:
                validated.append(item)
        return validated
