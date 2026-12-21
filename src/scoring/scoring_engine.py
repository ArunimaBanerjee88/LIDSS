"""Deterministic scoring engine implementing LIDSS normalization and aggregation formulas."""

from typing import List, Dict, Any, Tuple, Optional
import pandas as pd
import numpy as np

from src.models import MetricMetadata, ExtractedMetricValue, MetricScoreResult
from src.extraction.validation import ExtractionValidator


class ScoringEngine:
    """Computes normalized metric scores, weighted contributions, and multi-level rollups."""

    @staticmethod
    def _numeric_score_value(value: Any) -> Optional[float]:
        """Return a finite numeric value or ``None`` for non-scoring evidence.

        Extraction evidence can legitimately contain entity names and other text.
        Numeric H/L/QUAL formulas must never receive that text, even if a source
        record was misconfigured with a numeric scoring type.
        """
        if isinstance(value, bool) or value is None:
            return None
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return None
        return numeric if np.isfinite(numeric) else None

    @staticmethod
    def derive_reference_values(parameters_df: pd.DataFrame, extracted_df: pd.DataFrame) -> Dict[str, float]:
        """Derive current-run benchmarks from extracted values for each leaf metric."""
        if parameters_df.empty or extracted_df.empty:
            return {}
        derived: Dict[str, float] = {}
        valid_statuses = {"extracted"}
        for _, param in parameters_df.iterrows():
            code = param.get("metric_code")
            stype = str(param.get("scoring_type", "H")).strip().upper()
            # Identification-only values (names/labels) are displayed, never benchmarked.
            data_type = str(param.get("data_type", "") or "").strip().lower()
            unit = str(param.get("unit", "") or "").strip().lower()
            if (stype not in {"H", "L", "QUAL"}
                    or data_type == "string" or unit == "name"
                    or str(code).strip() in {"LOG-CMP-001", "LOG-AIR-001"}):
                continue
            rows = extracted_df[
                (extracted_df["metric_code"] == code)
                & (extracted_df["raw_value"].notna())
                & (extracted_df["extraction_status"].isin(valid_statuses))
            ].copy()
            if rows.empty:
                continue
            values = pd.to_numeric(rows["raw_value"], errors="coerce").dropna()
            if values.empty:
                continue
            if stype == "L":
                derived[code] = float(values.min())
            else:
                derived[code] = float(values.max())
        return derived

    @staticmethod
    def calculate_normalized_score(
        raw_value,
        reference_value,
        scoring_type,
        method="linear_capped"
    ):
        try:
            actual = float(raw_value)
            benchmark = float(reference_value)
            scoring_type = str(scoring_type).strip().upper()

            if not np.isfinite(actual) or not np.isfinite(benchmark):
                return 0.0

            if scoring_type == "H":
                if actual < 0 or benchmark <= 0:
                    return 0.0
                score = 10.0 * actual / benchmark

            elif scoring_type == "L":
                if actual < 0 or benchmark <= 0:
                    return 0.0
                if actual == 0:
                    return 10.0
                score = 10.0 * benchmark / actual

            elif scoring_type == "QUAL":
                score = actual

            else:
                return 0.0

            return round(min(10.0, max(0.0, score)), 3)

        except (TypeError, ValueError, ZeroDivisionError):
            return 0.0

    @classmethod
    def generate_math_trace(
        cls,
        raw_val: Optional[float],
        ref_val: float,
        stype: str,
        unit: str,
        norm_score: float,
        effective_weight: float,
        weighted_score: float,
        method: str = "diminishing_returns"
    ) -> Tuple[str, str]:
        """Generate human-readable formula and exact arithmetic trace."""
        numeric_raw = cls._numeric_score_value(raw_val)
        numeric_ref = cls._numeric_score_value(ref_val)
        if numeric_raw is None:
            return "Missing value scored as zero", f"Missing/Unverified evidence -> normalized score 0.000; effective weight 0%; excluded from denominator; weighted contribution 0.0000"

        # Reference values are configured numeric metadata. If one is invalid,
        # do not attempt to render an arithmetic formula from malformed data.
        if numeric_ref is None:
            return "Invalid reference value", "Scoring reference is not numeric; no arithmetic formula was applied."

        raw_val = numeric_raw
        ref_val = numeric_ref

        if stype == "H":
            formula_str = "min(10, max(0, 10 * Actual / Ref))" if raw_val >= 0 and ref_val > 0 else "Invalid Actual or Ref: score 0"
            math_str = f"Actual={raw_val}, Ref={ref_val} -> {norm_score:.3f} | Weighted: {norm_score:.3f} * {effective_weight * 100:.2f}% = {weighted_score:.4f}"

        elif stype == "L":
            if raw_val < 0 or ref_val <= 0:
                formula_str = "Invalid Actual or Ref: score 0"
            elif raw_val == 0:
                formula_str = "Actual = 0: score 10"
            else:
                formula_str = "min(10, max(0, 10 * Ref / Actual))"
            math_str = f"Actual={raw_val}, Ref={ref_val} -> {norm_score:.3f} | Weighted: {norm_score:.3f} * {effective_weight * 100:.2f}% = {weighted_score:.4f}"

        elif stype == "QUAL":
            formula_str = "min(10.0, max(0.0, Actual))"
            math_str = f"Bounded [{raw_val} / 10.0] = {norm_score:.3f} | Weighted: {norm_score:.3f} * {effective_weight * 100:.2f}% = {weighted_score:.4f}"
        else:
            formula_str = "Neutral 5.0"
            math_str = f"Fixed = 5.0 | Weighted: 5.0 * {effective_weight * 100:.2f}% = {weighted_score:.4f}"

        return formula_str, math_str

    @classmethod
    def score_metrics_table(
        cls,
        parameters_df: pd.DataFrame,
        extracted_df: pd.DataFrame,
        custom_weights: Optional[Dict[str, float]] = None,
        scoring_method: str = "diminishing_returns",
        fail_on_validation_error: bool = False,
        locations: Optional[List[str]] = None
    ) -> pd.DataFrame:
        """Join parameter metadata with extracted values and compute all intermediate scoring columns.
        
        Applies a HARD VALIDATION GATE:
        If any extracted value has an incompatible unit/type/geography/evidence relationship,
        the hard gate sets raw_val = None, confidence = 0.0, status = 'needs_review'.
        Missing/invalid metrics receive 0 effective weight and are excluded from the denominator.
        """
        if "is_active" in parameters_df.columns:
            active_params = parameters_df[parameters_df["is_active"] == 1].copy()
        else:
            active_params = parameters_df.copy()

        # Strict parameter deduplication: never allow duplicate parameter rows within scoring table
        active_params = active_params.drop_duplicates(subset=["metric_code"], keep="first")
        derived_refs = cls.derive_reference_values(active_params, extracted_df)
        if derived_refs:
            active_params["benchmark_source"] = active_params.apply(
                lambda r: "Derived from selected extracted locations"
                if r["metric_code"] in derived_refs
                else r.get("benchmark_source", ""),
                axis=1,
            )

        # Build weights mapping
        weights_dict = {}
        for _, row in active_params.iterrows():
            m_code = row["metric_code"]
            if custom_weights and m_code in custom_weights:
                w_val = float(custom_weights[m_code])
                if w_val > 1.0 or sum(float(v) for v in custom_weights.values()) > 1.05:
                    w_val = w_val / 100.0
                weights_dict[m_code] = w_val
            else:
                curr_w = float(row.get("current_weight", 0.0) or 0.0)
                def_w = float(row.get("default_weight", 0.0) or 0.0)
                w_val = curr_w if curr_w > 0 else def_w
                if w_val > 1.0:
                    w_val = w_val / 100.0
                weights_dict[m_code] = w_val

        rows = []
        if locations is None:
            locations = extracted_df["location_name"].unique().tolist() if not extracted_df.empty else []
        failed_parameters = []

        for loc in locations:
            loc_extracted = extracted_df[extracted_df["location_name"] == loc]
            # Strict evidence deduplication: prevent duplicate extractions for the same metric from being counted twice
            loc_extracted = loc_extracted.drop_duplicates(subset=["metric_code"], keep="last")
            loc_param_data = []
            valid_weight_sum = 0.0

            for _, param in active_params.iterrows():
                m_code = param["metric_code"]
                m_match = loc_extracted[loc_extracted["metric_code"] == m_code]

                # Convert param row into MetricMetadata for strict validation
                param_dict = param.to_dict()
                param_obj = MetricMetadata(**param_dict)

                if not m_match.empty:
                    ext_row = m_match.iloc[0]
                    ext_dict = ext_row.to_dict()
                    raw_v_in = ext_dict.get("raw_value")

                    # Preserve raw types (boolean, string, NaN, Inf) for strict contract verification
                    if isinstance(raw_v_in, bool) or not isinstance(raw_v_in, (int, float)):
                        parsed_raw = raw_v_in
                    elif pd.isna(raw_v_in) or raw_v_in is None:
                        parsed_raw = None
                    else:
                        parsed_raw = float(raw_v_in)

                    ext_obj = ExtractedMetricValue(
                        location_name=loc,
                        metric_code=m_code,
                        metric_name=ext_dict.get("metric_name", param_obj.metric_name),
                        raw_value=parsed_raw,
                        unit=str(ext_dict.get("unit", param_obj.unit)),
                        year=int(ext_dict["year"]) if pd.notna(ext_dict.get("year")) and ext_dict["year"] is not None else param_obj.data_year,
                        source_agency=str(ext_dict.get("source_agency", param_obj.source_agency)),
                        source_type=str(ext_dict.get("source_type", param_obj.source_type)),
                        source_document=str(ext_dict.get("source_document", param_obj.expected_document or "Unknown")),
                        source_url=str(ext_dict.get("source_url", param_obj.canonical_source_url or "")),
                        source_page_or_chunk=str(ext_dict.get("source_page_or_chunk", "N/A")),
                        confidence_score=float(ext_dict.get("confidence_score", 0.85)) if pd.notna(ext_dict.get("confidence_score")) else 0.85,
                        extraction_status=str(ext_dict.get("extraction_status", "extracted")),
                        is_manual_override=bool(ext_dict.get("is_manual_override", 0)),
                        explanation=str(ext_dict.get("explanation", "")),
                        nic_code=str(ext_dict.get("nic_code", "")),
                        provenance=str(ext_dict.get("provenance", "")),
                        geography_level=str(ext_dict.get("geography_level", param_obj.geography_level or "State"))
                    )

                    # Identification-only values must remain strings for display. They are not
                    # numeric evidence and must bypass numeric scoring validation entirely.
                    
                    is_identification = (
                        str(param_obj.scoring_type or "").strip().upper() == "NA"
                        or str(getattr(param_obj, "data_type", "") or "").strip().lower() == "string"
                        or str(getattr(param_obj, "unit", "") or "").strip().lower() == "name"
                        or str(param_obj.metric_code).strip() in {
                            "LOG-CMP-001",
                            "LOG-AIR-001"
                        }
                    )

                    if is_identification:
                        # Preserve the original text value.
                        is_valid_gate = True
                        validated_val = ext_obj.raw_value
                        gate_expl = "Identification only — excluded from numeric scoring."
                    else:
                        is_valid_gate, validated_val, gate_expl = (
                            ExtractionValidator.hard_validation_gate(
                                ext_obj,
                                param_obj,
                                geography_context=param_obj.geography_level
                            )
                        )


                    if (not is_identification and not is_valid_gate
                            and ext_dict.get("raw_value") is not None
                            and ext_dict.get("extraction_status") != "missing"):
                        failed_parameters.append({
                            "location_name": loc,
                            "metric_code": m_code,
                            "metric_name": param_obj.metric_name,
                            "raw_value": ext_dict.get("raw_value"),
                            "unit": ext_dict.get("unit"),
                            "expected_unit": param_obj.unit,
                            "geography": param_obj.geography_level,
                            "status": ext_obj.extraction_status,
                            "explanation": gate_expl
                        })

                    raw_val = validated_val
                    conf = ext_obj.confidence_score
                    status = ext_obj.extraction_status
                    src_doc = ext_obj.source_document
                    src_page = ext_obj.source_page_or_chunk
                    is_override = ext_obj.is_manual_override
                    expl = gate_expl or ext_obj.explanation
                    val_unit = ext_obj.unit
                    nic_c = ext_obj.nic_code
                    prov = ext_obj.provenance
                    src_agency = ext_obj.source_agency
                    src_url = ext_obj.source_url
                    data_year = ext_obj.year
                    is_valid = is_valid_gate

                else:
                    raw_val = None
                    conf = 0.0
                    status = "missing"
                    src_doc = param.get("expected_document", param.get("source_name", "Not Found"))
                    src_page = param.get("expected_table", "N/A")
                    is_override = False
                    expl = "Metric value not present in records"
                    val_unit = param["unit"]
                    nic_c = ""
                    prov = ""
                    src_agency = str(param.get("source_agency", ""))
                    src_url = str(param.get("canonical_source_url", param.get("source_url", "")))
                    data_year = param.get("data_year", 2024)
                    is_valid = False

                ref_val = float(param.get("reference_value", 100.0))
                stype = str(param.get("scoring_type", "H"))
                weight = weights_dict.get(m_code, 0.0)

                _is_identification_param = (
                    str(stype).strip().upper() == "NA"
                    or str(param.get("data_type", "") or "").strip().lower() == "string"
                    or str(param.get("unit", "") or "").strip().lower() == "name"
                    or str(m_code).strip() in {"LOG-CMP-001", "LOG-AIR-001"}
                )
                if is_valid and not _is_identification_param:
                    valid_weight_sum += weight

                loc_param_data.append({
                    "param": param,
                    "m_code": m_code,
                    "raw_val": raw_val,
                    "ref_val": ref_val,
                    "stype": stype,
                    "weight": weight,
                    "conf": conf,
                    "status": status,
                    "src_agency": src_agency,
                    "src_url": src_url,
                    "src_doc": src_doc,
                    "src_page": src_page,
                    "data_year": data_year,
                    "is_override": is_override,
                    "expl": expl,
                    "val_unit": val_unit,
                    "nic_c": nic_c,
                    "prov": prov,
                    "is_valid": is_valid
                })

            valid_count = sum(1 for it in loc_param_data if it["is_valid"])

            for item in loc_param_data:
                param = item["param"]
                raw_val = item["raw_val"]
                ref_val = item["ref_val"]
                stype = item["stype"]
                base_weight = item["weight"]
                is_valid = item["is_valid"]

                # Direct weight application: use base_weight exactly as assigned by user.
                # weighted_score = norm_score × (weight_fraction)
                # where weight_fraction = base_weight if it's already 0-1, or base_weight/100 if stored as percent.
                # Identification-only / string / Name params always get 0 weight and 0 score, never participating in scoring.
                is_identification = (
                    stype.strip().upper() == "NA"
                    or str(param.get("data_type", "") or "").strip().lower() == "string"
                    or str(param.get("unit", "") or "").strip().lower() == "name"
                    or str(item.get("val_unit", "") or "").strip().lower() == "name"
                )
                numeric_raw = cls._numeric_score_value(raw_val)
                if is_identification:
                    effective_weight = 0.0
                    norm_score = 0.0
                    weighted_score = 0.0
                elif numeric_raw is None:
                    # Keep the original extraction record in the audit store,
                    # but exclude text/boolean/non-finite values from numeric
                    # scoring. This is a final defensive gate after extraction
                    # validation and prevents TypeError in formula rendering.
                    is_valid = False
                    item["is_valid"] = False
                    raw_val = None
                    item["raw_val"] = None
                    item["status"] = "needs_review"
                    item["expl"] = (
                        f"{item['expl']} [Excluded from numeric scoring: extracted value is not a finite number.]"
                    ).strip()
                    weight_fraction = base_weight / 100.0 if base_weight > 1.0 else base_weight
                    effective_weight = 0.0
                    norm_score = 0.0
                    weighted_score = 0.0
                elif is_valid:
                    # Detect whether weights are stored as percent (e.g. 7.5) or fraction (e.g. 0.075)
                    # If any weight in the params > 1.0, all are stored as percent
                    weight_fraction = base_weight / 100.0 if base_weight > 1.0 else base_weight
                    effective_weight = weight_fraction
                    raw_val = numeric_raw
                    norm_score = cls.calculate_normalized_score(raw_val, ref_val, stype, method=scoring_method)
                    weighted_score = norm_score * weight_fraction
                else:
                    # Missing remains NULL/status=missing for audit and UI, but its
                    # excluded weight contributes neither numerator nor denominator.
                    weight_fraction = base_weight / 100.0 if base_weight > 1.0 else base_weight
                    effective_weight = 0.0
                    norm_score = 0.0
                    weighted_score = 0.0


                formula_applied, math_trace = cls.generate_math_trace(
                    raw_val=raw_val,
                    ref_val=ref_val,
                    stype=stype,
                    unit=item["val_unit"],
                    norm_score=norm_score,
                    effective_weight=effective_weight,
                    weighted_score=weighted_score,
                    method=scoring_method
                )

                if is_identification:
                    norm_score = None
                    weighted_score = None
                    stype = "NA"
                    base_weight = 0.0
                    ref_val = None
                    formula_applied = "NA"
                    math_trace = "Identification only; excluded from all scoring calculations."

                rows.append({
                    "location_name": loc,
                    "category_code": param.get("category_code", ""),
                    "category_name": param.get("category_name", ""),
                    "parameter_group": param.get("parameter_group", ""),
                    "sub_parameter": param.get("sub_parameter", ""),
                    "metric_code": item["m_code"],
                    "metric_name": param.get("metric_name", ""),
                    "definition": param.get("definition", ""),
                    "geography_level": param.get("geography_level", "State"),
                    "scoring_type": stype,
                    "unit": item["val_unit"],
                    "raw_value": raw_val,
                    "reference_value": ref_val,
                    "benchmark_source": param.get("benchmark_source", "Dynamic Benchmark"),
                    "normalized_score": norm_score,
                    "metric_weight": base_weight,
                    "effective_weight": effective_weight,
                    "weighted_score": weighted_score,
                    "confidence_score": round(item["conf"], 2),
                    "extraction_status": item["status"],
                    "source_status": item.get("source_status", item["status"]),
                    "source_agency": item["src_agency"],
                    "source_name": param.get("source_name", item["src_doc"]),
                    "source_url": item["src_url"],
                    "source_type": param.get("source_type", "Govt Report / Policy"),
                    "source_document": item["src_doc"],
                    "source_page_or_chunk": item["src_page"],
                    "data_year": item["data_year"],
                    "reason_for_inclusion": param.get("reason_for_inclusion", ""),
                    "is_manual_override": 1 if item["is_override"] else 0,
                    "explanation": item["expl"],
                    "nic_code": item["nic_c"],
                    "provenance": item["prov"],
                    "formula_applied": formula_applied,
                    "math_trace": math_trace
                })

        df_result = pd.DataFrame(rows)
        df_result.attrs["failed_parameters"] = failed_parameters

        if fail_on_validation_error and failed_parameters:
            from src.scoring.validator import ScoringValidationError
            err_details = "\n".join(f" - {p['location_name']} [{p['metric_code']}]: {p['explanation']}" for p in failed_parameters)
            raise ScoringValidationError(f"Strict extraction validation failed for {len(failed_parameters)} metrics:\n{err_details}")

        if not df_result.empty:
            for loc in locations:
                loc_df = df_result[df_result["location_name"] == loc]
                loc_eff_sum = loc_df["effective_weight"].sum()
                valid_metrics = loc_df[loc_df["raw_value"].notna() & (loc_df["extraction_status"] != "missing")]
                if not valid_metrics.empty and loc_eff_sum > 0:
                    # Under direct weight application, total need not equal 1.0.
                    # Log a warning only when sum deviates significantly from expected 1.0 (i.e. 100%).
                    import logging as _logging
                    if abs(loc_eff_sum - 1.0) > 0.1:
                        _logging.getLogger(__name__).warning(
                            "Effective weight sum for %s = %.4f (expected ~1.0). "
                            "User-assigned weights may not sum to 100%%.", loc, loc_eff_sum
                        )
        return df_result
