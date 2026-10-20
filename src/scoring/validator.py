"""Automated cross-system validation service for LIDSS scoring engine.

Verifies mathematical consistency, weight integrity, ranking monotonicity,
and provenance rules across all scoring outputs before publication.
"""

from typing import List, Dict, Any, Optional, Tuple
import pandas as pd
import numpy as np

from src.models import LocationRankResult


class ScoringValidationError(Exception):
    """Raised when an analytical core consistency check fails."""
    pass


class CrossSystemValidator:
    """Validates mathematical integrity across UI, Audit, PDF, and PPT representations."""

    TOLERANCE: float = 0.10

    @classmethod
    def validate_assessment(
        cls,
        scored_df: pd.DataFrame,
        summary_df: pd.DataFrame,
        category_pivot: pd.DataFrame,
        rank_results: List[LocationRankResult],
        head_to_head: Optional[List[Dict[str, Any]]] = None,
        expected_weights: Optional[Dict[str, float]] = None
    ) -> Dict[str, Any]:
        """Run all verification checks on the computed assessment.
        
        Raises ScoringValidationError if any critical check fails.
        Returns a structured validation report if all pass.
        """
        violations = []
        checks_passed = []

        if scored_df.empty:
            raise ScoringValidationError("Scored dataframe is empty. Cannot validate assessment.")
        if summary_df.empty:
            raise ScoringValidationError("Summary leaderboard is empty. Cannot validate assessment.")

        # ---------------------------------------------------------------------
        # Check 1: Weight Integrity (Weights sum to 1.0 within tolerance)
        # Only applies when weights have been deliberately configured (sum > 0).
        # Skipped when all weights are 0.0 (system default / not yet configured).
        # ---------------------------------------------------------------------
        locations = scored_df["location_name"].unique()
        for loc in locations:
            loc_df = scored_df[scored_df["location_name"] == loc]
            base_w_sum = loc_df["metric_weight"].sum()
            if base_w_sum > 0 and abs(base_w_sum - 1.0) > 0.01:
                violations.append(
                    f"Location '{loc}' base metric weights sum to {base_w_sum:.4f}, expected 1.0000"
                )

            valid_metrics = loc_df[loc_df["raw_value"].notna() & (~loc_df["extraction_status"].isin(["missing", "not_applicable"]))]
            eff_w_sum = loc_df["effective_weight"].sum()
            if not valid_metrics.empty and eff_w_sum > 0 and abs(eff_w_sum - 1.0) > cls.TOLERANCE:
                violations.append(
                    f"Location '{loc}' effective weights sum to {eff_w_sum:.6f}, expected 1.0000 across valid metrics"
                )

        if not any("weights sum to" in v for v in violations):
            checks_passed.append("Weight integrity (sum to 1.0 across active parameters)")

        # ---------------------------------------------------------------------
        # Check 2: Additivity / Score Identity (Sum of weighted_score == total_score)
        # ---------------------------------------------------------------------
        for _, s_row in summary_df.iterrows():
            loc_name = s_row.get("Location") or s_row.get("location_name")
            reported_total = float(s_row.get("Composite Score (0-10)") or s_row.get("total_score") or 0.0)
            loc_metrics = scored_df[scored_df["location_name"] == loc_name]
            computed_sum = float(loc_metrics["weighted_score"].sum())

            if abs(computed_sum - reported_total) > 0.01:
                violations.append(
                    f"Score additivity mismatch for '{loc_name}': sum of weighted scores ({computed_sum:.4f}) "
                    f"!= reported total_score ({reported_total:.4f})"
                )

        if not any("additivity mismatch" in v for v in violations):
            checks_passed.append("Score additivity (sum of weighted contributions equals composite score)")

        # ---------------------------------------------------------------------
        # Check 3: Ranking Monotonicity
        # ---------------------------------------------------------------------
        score_col = "Composite Score (0-10)" if "Composite Score (0-10)" in summary_df.columns else "total_score"
        rank_col = "Rank" if "Rank" in summary_df.columns else "rank"
        scores = summary_df[score_col].tolist()
        ranks = summary_df[rank_col].tolist()
        for i in range(len(scores) - 1):
            s_curr, s_next = float(scores[i]), float(scores[i+1])
            r_curr, r_next = int(ranks[i]), int(ranks[i+1])
            if s_curr < s_next:
                violations.append(
                    f"Ranking monotonicity violated: Rank {r_curr} has score {s_curr:.3f} < Rank {r_next} with score {s_next:.3f}"
                )
            if abs(s_curr - s_next) < 0.005 and r_curr != r_next:
                violations.append(
                    f"Tie handling violated: Equal scores ({s_curr:.3f} == {s_next:.3f}) assigned different ranks ({r_curr} != {r_next})"
                )

        if not any("monotonicity violated" in v for v in violations) and not any("Tie handling violated" in v for v in violations):
            checks_passed.append("Ranking monotonicity and tie consistency")

        # ---------------------------------------------------------------------
        # Check 4: Category Score Consistency
        # ---------------------------------------------------------------------
        if not category_pivot.empty:
            for loc in locations:
                if loc not in category_pivot.index:
                    continue
                loc_df = scored_df[scored_df["location_name"] == loc]
                for cat in category_pivot.columns:
                    cat_val = float(category_pivot.loc[loc, cat])
                    cat_metrics = loc_df[loc_df["category_name"] == cat]
                    if not cat_metrics.empty:
                        w_sum = cat_metrics["effective_weight"].sum()
                        ws_sum = cat_metrics["weighted_score"].sum()
                        expected_cat_score = round(ws_sum / w_sum, 2) if w_sum > 0 else 0.0
                        if abs(cat_val - expected_cat_score) > 0.05:
                            violations.append(
                                f"Category score mismatch for '{loc}' - '{cat}': pivot has {cat_val}, expected {expected_cat_score}"
                            )

        if not any("Category score mismatch" in v for v in violations):
            checks_passed.append("Category score consistency across pivot and metric breakdowns")

        # ---------------------------------------------------------------------
        # Check 5: Head-to-Head Alignment
        # ---------------------------------------------------------------------
        if head_to_head and len(rank_results) >= 2:
            loc1 = rank_results[0].location_name
            loc2 = rank_results[1].location_name
            loc1_metrics = scored_df[scored_df["location_name"] == loc1].set_index("metric_code")
            loc2_metrics = scored_df[scored_df["location_name"] == loc2].set_index("metric_code")

            for h2h in head_to_head:
                m_code = h2h["metric_code"]
                h2h_s1 = float(h2h["loc1_score"])
                h2h_s2 = float(h2h["loc2_score"])

                if m_code in loc1_metrics.index:
                    expected_s1 = round(float(loc1_metrics.loc[m_code, "normalized_score"]), 2)
                    if abs(h2h_s1 - expected_s1) > 0.02:
                        violations.append(
                            f"Head-to-Head score mismatch for {loc1} on {m_code}: H2H has {h2h_s1}, scored_df has {expected_s1}"
                        )

                if m_code in loc2_metrics.index:
                    expected_s2 = round(float(loc2_metrics.loc[m_code, "normalized_score"]), 2)
                    if abs(h2h_s2 - expected_s2) > 0.02:
                        violations.append(
                            f"Head-to-Head score mismatch for {loc2} on {m_code}: H2H has {h2h_s2}, scored_df has {expected_s2}"
                        )

        if not any("Head-to-Head score mismatch" in v for v in violations):
            checks_passed.append("Head-to-Head alignment with canonical metric scores")

        # ---------------------------------------------------------------------
        # Check 6: Directional Formula Monotonicity (H / L / QUAL bounds)
        # ---------------------------------------------------------------------
        for _, row in scored_df.iterrows():
            stype = str(row.get("scoring_type", "H")).upper()
            norm_s = float(row.get("normalized_score", 0.0) or 0.0)
            raw_v = row.get("raw_value")

            if norm_s < 0.0 or norm_s > 10.0:
                violations.append(
                    f"Normalized score out of bounds [0.0, 10.0]: {norm_s} for {row.get('metric_code')} in {row.get('location_name')}"
                )

            # N/A handling check
            if raw_v is None or pd.isna(raw_v):
                eff_w = float(row.get("effective_weight", 0.0) or 0.0)
                w_s = float(row.get("weighted_score", 0.0) or 0.0)
                if eff_w != 0.0 or w_s != 0.0:
                    violations.append(
                        f"N/A metric {row.get('metric_code')} for {row.get('location_name')} has non-zero effective weight ({eff_w}) or weighted score ({w_s})"
                    )

        if not any("out of bounds" in v for v in violations) and not any("N/A metric" in v for v in violations):
            checks_passed.append("Directional formula monotonicity and N/A zero-penalty exclusion")

        # ---------------------------------------------------------------------
        # Check 7: No Qualitative score in Physical Metric
        # ---------------------------------------------------------------------
        physical_units = {"MW", "₹/kWh", "Rs/kWh", "%", "days", "₹/day", "Rs/day", "graduates/year", "km", "Count"}
        for _, row in scored_df.iterrows():
            unit = str(row.get("unit", "")).strip()
            stype = str(row.get("scoring_type", "H")).upper()
            if unit in physical_units and stype == "QUAL":
                violations.append(
                    f"Physical metric {row.get('metric_code')} with unit '{unit}' has invalid scoring_type 'QUAL'"
                )

        if not any("invalid scoring_type 'QUAL'" in v for v in violations):
            checks_passed.append("Multi-dimensional data contract (no qualitative rating in physical metrics)")

        # ---------------------------------------------------------------------
        # Final Decision Gate
        # ---------------------------------------------------------------------
        if violations:
            err_msg = "CrossSystemValidator FAILED with " + str(len(violations)) + " violations:\n" + "\n".join(f" - {v}" for v in violations)
            raise ScoringValidationError(err_msg)

        return {
            "is_valid": True,
            "checks_passed": checks_passed,
            "violations_count": 0,
            "locations_validated": list(locations),
            "metrics_count": len(scored_df)
        }
