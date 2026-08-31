"""Deterministic scoring engine implementing LIDSS normalization and aggregation formulas."""

from typing import List, Dict, Any, Tuple, Optional
import pandas as pd
import numpy as np

from src.models import MetricMetadata, ExtractedMetricValue, MetricScoreResult


class ScoringEngine:
    """Computes normalized metric scores, weighted contributions, and multi-level rollups."""

    @staticmethod
    def calculate_normalized_score(
        raw_value: Optional[float],
        reference_value: float,
        scoring_type: str
    ) -> float:
        """Calculate normalized score on a 0 - 10 scale based on scoring logic.
        
        Formulas:
        - Higher is Better (H): min(10.0, 10.0 * (Actual / Reference))
        - Lower is Better (L): min(10.0, 10.0 * (Reference / Actual))
        - Qualitative (QUAL): Direct score bounded to [0.0, 10.0]
        - Not Applicable / Neutral (NA): 5.0
        """
        if raw_value is None or pd.isna(raw_value):
            return 0.0

        raw_val = float(raw_value)
        ref_val = float(reference_value) if reference_value and reference_value > 0 else 1.0
        stype = scoring_type.strip().upper()

        if stype == "H":
            if raw_val <= 0:
                return 0.0
            score = 10.0 * (raw_val / ref_val)
            return round(min(10.0, max(0.0, score)), 3)

        elif stype == "L":
            if raw_val <= 0:
                return 10.0
            score = 10.0 * (ref_val / raw_val)
            return round(min(10.0, max(0.0, score)), 3)

        elif stype == "QUAL":
            return round(min(10.0, max(0.0, raw_val)), 3)

        else:
            return 5.0

    @classmethod
    def score_metrics_table(
        cls,
        parameters_df: pd.DataFrame,
        extracted_df: pd.DataFrame,
        custom_weights: Optional[Dict[str, float]] = None
    ) -> pd.DataFrame:
        """Join parameter metadata with extracted values and compute all intermediate scoring columns."""
        if "is_active" in parameters_df.columns:
            active_params = parameters_df[parameters_df["is_active"] == 1].copy()
        else:
            active_params = parameters_df.copy()

        # Build weights mapping
        weights_dict = {}
        for _, row in active_params.iterrows():
            m_code = row["metric_code"]
            if custom_weights and m_code in custom_weights:
                weights_dict[m_code] = float(custom_weights[m_code])
            else:
                weights_dict[m_code] = float(row.get("default_weight", 0.05))

        # Normalize weights so they sum to 1.0 across active metrics
        total_w = sum(weights_dict.values())
        if total_w > 0:
            weights_dict = {k: v / total_w for k, v in weights_dict.items()}

        rows = []
        locations = extracted_df["location_name"].unique() if not extracted_df.empty else []

        for loc in locations:
            loc_extracted = extracted_df[extracted_df["location_name"] == loc]

            for _, param in active_params.iterrows():
                m_code = param["metric_code"]
                m_match = loc_extracted[loc_extracted["metric_code"] == m_code]

                if not m_match.empty:
                    ext_row = m_match.iloc[0]
                    raw_val = ext_row.get("raw_value")
                    raw_val = float(raw_val) if pd.notna(raw_val) else None
                    conf = float(ext_row.get("confidence_score", 0.85)) if pd.notna(ext_row.get("confidence_score")) else 0.85
                    status = str(ext_row.get("extraction_status", "extracted"))
                    src_doc = str(ext_row.get("source_document", "N/A"))
                    src_page = str(ext_row.get("source_page_or_chunk", "N/A"))
                    is_override = bool(ext_row.get("is_manual_override", 0))
                    expl = str(ext_row.get("explanation", ""))
                    val_unit = str(ext_row.get("unit", param["unit"]))
                    nic_c = str(ext_row.get("nic_code", ""))
                    prov = str(ext_row.get("provenance", ""))
                else:
                    raw_val = None
                    conf = 0.0
                    status = "missing"
                    src_doc = "Not Found"
                    src_page = "N/A"
                    is_override = False
                    expl = "Metric value not present in records"
                    val_unit = param["unit"]
                    nic_c = ""
                    prov = ""

                ref_val = float(param.get("reference_value", 100.0))
                stype = str(param.get("scoring_type", "H"))
                weight = weights_dict.get(m_code, 0.0)

                norm_score = cls.calculate_normalized_score(raw_val, ref_val, stype)
                weighted_score = round(norm_score * weight, 4)

                rows.append({
                    "location_name": loc,
                    "category_code": param.get("category_code", ""),
                    "category_name": param.get("category_name", ""),
                    "parameter_group": param.get("parameter_group", ""),
                    "sub_parameter": param.get("sub_parameter", ""),
                    "metric_code": m_code,
                    "metric_name": param.get("metric_name", ""),
                    "scoring_type": stype,
                    "unit": val_unit,
                    "raw_value": raw_val,
                    "reference_value": ref_val,
                    "normalized_score": norm_score,
                    "metric_weight": round(weight, 4),
                    "weighted_score": weighted_score,
                    "confidence_score": round(conf, 2),
                    "extraction_status": status,
                    "source_document": src_doc,
                    "source_page_or_chunk": src_page,
                    "is_manual_override": 1 if is_override else 0,
                    "explanation": expl,
                    "nic_code": nic_c,
                    "provenance": prov
                })

        return pd.DataFrame(rows)
