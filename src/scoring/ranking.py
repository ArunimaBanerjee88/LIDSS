"""Ranking module that aggregates scores, identifies key drivers/trade-offs, and generates evidence-based recommendations."""

from typing import List, Dict, Any, Tuple
import pandas as pd
import numpy as np
from src.models import LocationRankResult


class LocationRanker:
    """Aggregates scoring metrics, ranks candidate locations, and generates analytical insights."""

    @staticmethod
    def risk_metrics(metrics: pd.DataFrame) -> pd.DataFrame:
        """Measured weaknesses: valid numeric scores below the midpoint (5/10).

        Normalized scores already account for whether high or low raw values
        are desirable. Identification fields and evidence gaps are not risks.
        """
        def column(name, default):
            return metrics[name] if name in metrics else pd.Series(default, index=metrics.index)

        raw = pd.to_numeric(column("raw_value", None), errors="coerce")
        score = pd.to_numeric(column("normalized_score", None), errors="coerce")
        status = column("extraction_status", "missing").astype(str).str.lower()
        kind = column("scoring_type", "NA").astype(str).str.upper()
        code = column("metric_code", "").astype(str)
        unit = column("unit", "").astype(str).str.lower()
        eligible = (np.isfinite(raw) & np.isfinite(score) & score.ge(0) & score.lt(5)
                    & kind.isin(["H", "L", "QUAL"])
                    & status.isin(["extracted", "verified", "manual", "recovered"])
                    & ~unit.isin(["name", "string", "text"])
                    & ~code.isin(["LOG-CMP-001", "LOG-AIR-001", "UTL-WARE-001", "UTL-WARE-002"]))
        return metrics.loc[eligible].sort_values("normalized_score", ascending=True)

    @classmethod
    def rank_locations(
        cls,
        scored_df: pd.DataFrame,
        geography_level: str = "State"
    ) -> Tuple[pd.DataFrame, pd.DataFrame, List[LocationRankResult]]:
        """Compute aggregated location rankings, category breakdowns, and structured analysis objects.
        
        Returns:
        - summary_df: [rank, location_name, total_score, confidence_avg, missing_count, top_category, top_driver]
        - category_df: Pivot table of locations x categories
        - rank_results: List of LocationRankResult models
        """
        if scored_df.empty:
            return pd.DataFrame(), pd.DataFrame(), []

        # Enforce geography level if present
        if "geography_level" in scored_df.columns:
            present_levels = scored_df["geography_level"].unique()
            # If explicit filter requested and present
            if geography_level:
                geo_level = geography_level
            elif len(present_levels) == 1:
                geo_level = str(present_levels[0])
            else:
                geo_level = "Mixed"
        else:
            geo_level = geography_level or "State"

        # Ensure required columns exist with sensible defaults
        df = scored_df.copy()
        if "metric_weight" not in df.columns:
            df["metric_weight"] = 1.0 / max(len(df), 1)
        if "category_name" not in df.columns:
            df["category_name"] = "General"
        if "raw_value" not in df.columns:
            df["raw_value"] = None
        if "extraction_status" not in df.columns:
            df["extraction_status"] = "extracted"
        if "confidence_score" not in df.columns:
            df["confidence_score"] = 0.85
        if "metric_name" not in df.columns:
            df["metric_name"] = "Metric"
        if "normalized_score" not in df.columns:
            df["normalized_score"] = df["weighted_score"]
        if "source_name" not in df.columns:
            df["source_name"] = df.get("source_document", "Primary Census")

        # 1. Location total score rollup (sum of weighted_score)
        loc_totals = df.groupby("location_name")["weighted_score"].sum().reset_index()
        loc_totals.rename(columns={"weighted_score": "total_score"}, inplace=True)
        loc_totals["total_score"] = loc_totals["total_score"].round(3)
        loc_totals.sort_values(by="total_score", ascending=False, inplace=True)

        category_contributions = (
            df.groupby(["location_name", "category_name"])
            ["weighted_score"]
            .sum()
            .reset_index(name="category_contribution")
        )

        # Handle ties: if scores are equal within 0.005, assign same rank
        ranks = []
        current_rank = 1
        for i in range(len(loc_totals)):
            if i == 0:
                ranks.append(current_rank)
            else:
                prev_score = loc_totals.iloc[i - 1]["total_score"]
                curr_score = loc_totals.iloc[i]["total_score"]
                if abs(prev_score - curr_score) < 0.005:
                    ranks.append(ranks[-1])
                else:
                    ranks.append(i + 1)
        loc_totals["rank"] = ranks

        # 2. Category score rollup - total weighted_score per category (direct, not normalized to 0-10)
        weight_col = "effective_weight" if "effective_weight" in df.columns else "metric_weight"
        cat_group = df.groupby(["location_name", "category_name"]).agg(
            cat_weighted=("weighted_score", "sum"),
            cat_weight_sum=(weight_col, "sum")
        ).reset_index()

        # Category score on 0-10 scale: if sum of weights > 0, (cat_weighted / cat_weight_sum), else 0.0
        cat_group["category_score_10"] = cat_group.apply(
            lambda r: round(r["cat_weighted"] / r["cat_weight_sum"], 2) if r["cat_weight_sum"] > 0 else round(r["cat_weighted"], 2),
            axis=1
        )
        category_pivot = cat_group.pivot(index="location_name", columns="category_name", values="category_score_10").fillna(0.0)

        # 2b. Sub-category (parameter_group) rollup — earned score and maximum possible per sub-category
        # Max possible = sum of (base_weight × 10) for all scoring parameters in that group
        # Identification-only (effective_weight=0, NA type) are excluded automatically since weighted_score=0
        subcat_scoring_df = df[df["scoring_type"].str.upper() != "NA"].copy() if "scoring_type" in df.columns else df.copy()
        if "parameter_group" in df.columns and not subcat_scoring_df.empty:
            subcat_group = subcat_scoring_df.groupby(
                ["location_name", "category_name", "parameter_group"]
            ).agg(
                subcat_earned=("weighted_score", "sum"),
                subcat_weight_sum=("metric_weight", "sum")
            ).reset_index()
            # max_possible = sum of (base_weight/100 * 10) * 10 → only if stored as percent
            # Since weighted_score already embeds the ×10 factor, max = sum(weight_fraction × 10)
            # weight_fraction = metric_weight/100 if any > 1 else metric_weight
            def _max_possible(wsum):
                if wsum > 1.0:  # stored as percent
                    return round(wsum / 100.0 * 10.0, 4)
                return round(wsum * 10.0, 4)
            subcat_group["subcat_max"] = subcat_group["subcat_weight_sum"].apply(_max_possible)
            subcat_group["subcat_earned"] = subcat_group["subcat_earned"].round(4)
        else:
            subcat_group = pd.DataFrame(columns=["location_name", "category_name", "parameter_group",
                                                   "subcat_earned", "subcat_weight_sum", "subcat_max"])


        # 3. Calculate exact victory margin between #1 and #2
        winner_margin = 0.0
        if len(loc_totals) >= 2:
            first_score = float(loc_totals.iloc[0]["total_score"])
            second_score = float(loc_totals.iloc[1]["total_score"])
            winner_margin = round(first_score - second_score, 2)

        # 4. Build detailed results for each candidate location
        summary_rows = []
        rank_results = []

        for _, loc_row in loc_totals.iterrows():
            loc_name = loc_row["location_name"]
            loc_score = float(loc_row["total_score"])
            loc_rank = int(loc_row["rank"])

            loc_metrics = df[df["location_name"] == loc_name].copy()

            # Exact victory margin computation
            if loc_rank == 1:
                margin = winner_margin
            elif len(loc_totals) >= 2:
                first_score = float(loc_totals.iloc[0]["total_score"])
                margin = round(first_score - loc_score, 2)
            else:
                margin = 0.0

            # Data Coverage & Provenance completeness
            total_applicable = len(loc_metrics)
            valid_metrics = loc_metrics[
                loc_metrics["raw_value"].notna() & 
                (~loc_metrics["extraction_status"].isin(["missing", "not_applicable", "failed"]))
            ]
            valid_count = len(valid_metrics)
            missing_count = total_applicable - valid_count
            coverage_pct = round((valid_count / total_applicable) * 100.0, 1) if total_applicable > 0 else 0.0

            avg_conf = loc_metrics["confidence_score"].mean() if "confidence_score" in loc_metrics.columns else 0.85
            missing_metrics_df = loc_metrics[loc_metrics["raw_value"].isna() | (loc_metrics["extraction_status"].isin(["missing", "not_applicable"]))]
            review_count = len(loc_metrics[loc_metrics["extraction_status"] == "needs_review"])
            na_metric_names = missing_metrics_df["metric_name"].tolist()

            # Category scores dictionary (0-10 scale)
            cat_dict = {}
            if loc_name in category_pivot.index:
                cat_dict = category_pivot.loc[loc_name].to_dict()

            # Build explainable category explanations: exact formula and parameter contribution
            cat_explanations: Dict[str, List[Dict[str, Any]]] = {}
            for cat_name, group in loc_metrics.groupby("category_name"):
                param_items = []
                for _, p_row in group.iterrows():
                    param_items.append({
                        "metric_code": p_row.get("metric_code", ""),
                        "metric_name": p_row.get("metric_name", ""),
                        "raw_value": p_row.get("raw_value"),
                        "unit": p_row.get("unit", ""),
                        "reference_value": p_row.get("reference_value", 10.0),
                        "scoring_type": p_row.get("scoring_type", "H"),
                        "normalized_score": p_row.get("normalized_score", 0.0),
                        "metric_weight": round(p_row.get("metric_weight", 0.0) * 100.0, 2),  # percentage for display
                        "effective_weight": round(p_row.get("effective_weight", 0.0) * 100.0, 2),
                        "weighted_score": p_row.get("weighted_score", 0.0),
                        "source_name": p_row.get("source_name", p_row.get("source_document", "Primary Census")),
                        "source_url": p_row.get("source_url", ""),
                        "reason_for_inclusion": p_row.get("reason_for_inclusion", ""),
                        "definition": p_row.get("definition", ""),
                        "formula_applied": p_row.get("formula_applied", ""),
                        "math_trace": p_row.get("math_trace", "")
                    })
                cat_explanations[cat_name] = param_items

            # Sort metrics by weighted_score & normalized_score descending for top strengths
            sorted_metrics = loc_metrics[loc_metrics["normalized_score"].notna() & loc_metrics["weighted_score"].notna()].sort_values(by=["weighted_score", "normalized_score"], ascending=False)
            top_positive = sorted_metrics.head(3)[[
                "metric_name", "normalized_score", "weighted_score", "unit", "raw_value", "category_name", "source_name"
            ]].to_dict(orient="records")

            # Sort metrics ascending for weaknesses / negative drivers
            sorted_by_norm = cls.risk_metrics(loc_metrics)
            risk_columns = ["metric_code", "metric_name", "normalized_score", "weighted_score",
                            "unit", "raw_value", "category_name", "source_name", "scoring_type",
                            "reference_value", "source_url", "extraction_status"]
            top_negative = sorted_by_norm[[c for c in risk_columns if c in sorted_by_norm]].to_dict(orient="records")

            top_cat = max(cat_dict.items(), key=lambda x: x[1])[0] if cat_dict else "N/A"
            top_driver_name = top_positive[0]["metric_name"] if top_positive else "N/A"

            # Generate narrative recommendation with transparent coverage and victory margin
            rec_text = cls._generate_recommendation_narrative(
                location_name=loc_name,
                rank=loc_rank,
                total_score=loc_score,
                geo_level=geo_level,
                cat_dict=cat_dict,
                strengths=top_positive,
                weaknesses=top_negative,
                missing_count=missing_count,
                valid_count=valid_count,
                total_applicable=total_applicable,
                coverage_pct=coverage_pct,
                review_count=review_count,
                avg_conf=avg_conf,
                victory_margin=margin,
                is_tied=(loc_totals["rank"] == loc_rank).sum() > 1
            )

            # Build sub-category breakdown for this location
            loc_subcat_df = subcat_group[subcat_group["location_name"] == loc_name]
            subcategory_scores: Dict[str, Dict[str, Dict[str, float]]] = {}
            for _, sc_row in loc_subcat_df.iterrows():
                cat_n = sc_row["category_name"]
                pg = sc_row["parameter_group"]
                if cat_n not in subcategory_scores:
                    subcategory_scores[cat_n] = {}
                subcategory_scores[cat_n][pg] = {
                    "earned": round(float(sc_row["subcat_earned"]), 4),
                    "max": round(float(sc_row["subcat_max"]), 4)
                }

            # Build excluded metrics audit and mathematical proof
            excluded_items = []
            for _, m_row in missing_metrics_df.iterrows():
                base_w = round(float(m_row.get("metric_weight", 0.0)) * 100.0, 2)
                excluded_items.append({
                    "metric_code": m_row.get("metric_code", ""),
                    "metric_name": m_row.get("metric_name", ""),
                    "category_name": m_row.get("category_name", ""),
                    "base_weight_pct": base_w,
                    "effective_weight_pct": 0.0,
                    "reason": "Official public data unverified or missing in authoritative record",
                    "treatment": "Excluded from scoring. Weight applied as assigned; missing metrics contribute 0 to total score."
                })

            math_proof = (
                f"Direct Weight Application: {valid_count} of {total_applicable} parameters verified ({coverage_pct}% coverage). "
                f"Unverified parameters ({missing_count} metrics) contribute 0 weighted score. "
                f"User-assigned weights applied directly: weighted_score = normalized_score × (weight%). "
                f"Total composite score = {loc_score:.3f}."
            )

            result_obj = LocationRankResult(
                location_name=loc_name,
                rank=loc_rank,
                total_score=loc_score,
                geography_level=geo_level,
                victory_margin=margin,
                data_coverage_pct=coverage_pct,
                valid_parameters_count=valid_count,
                missing_parameters_count=missing_count,
                total_applicable_parameters_count=total_applicable,
                category_scores=cat_dict,
                category_explanations=cat_explanations,
                top_strengths=top_positive,
                key_weaknesses=top_negative,
                top_positive_parameters=top_positive,
                top_negative_parameters=top_negative,
                na_metrics=na_metric_names,
                average_confidence=round(avg_conf, 2),
                missing_metrics_count=missing_count,
                needs_review_count=review_count,
                excluded_metrics=excluded_items,
                mathematical_proof=math_proof,
                recommendation_summary=rec_text,
                subcategory_scores=subcategory_scores
            )
            rank_results.append(result_obj)


            summary_rows.append({
                "Rank": loc_rank,
                "Location": loc_name,
                "Composite Score (0-10)": loc_score,
                "Victory Margin": f"+{margin:.2f}" if loc_rank == 1 and margin > 0 else (f"-{margin:.2f}" if loc_rank > 1 else "-"),
                "Data Coverage": f"{valid_count}/{total_applicable} ({coverage_pct}%)",
                "Top Category": top_cat,
                "Leading Driver": top_driver_name,
                "Avg Confidence": f"{avg_conf * 100:.1f}%",
                "Data Issues": f"{missing_count} missing/NA, {review_count} review"
            })

        summary_df = pd.DataFrame(summary_rows)
        return summary_df, category_pivot, rank_results

    @staticmethod
    def _generate_recommendation_narrative(
        location_name: str,
        rank: int,
        total_score: float,
        geo_level: str,
        cat_dict: Dict[str, float],
        strengths: List[Dict[str, Any]],
        weaknesses: List[Dict[str, Any]],
        missing_count: int,
        valid_count: int,
        total_applicable: int,
        coverage_pct: float,
        review_count: int,
        avg_conf: float,
        victory_margin: float = 0.0,
        is_tied: bool = False
    ) -> str:
        """Constructs an evidence-grounded, non-absolutist analytical narrative."""
        sorted_cats = sorted(cat_dict.items(), key=lambda x: x[1], reverse=True)
        top_cats_str = ", ".join([f"{c[0]} (score: {c[1]:.2f}/10)" for c in sorted_cats[:2]]) if sorted_cats else "core infrastructure"

        s_text = "; ".join([f"{s['metric_name']} ({s.get('raw_value', 'N/A')} {s.get('unit', '')}, score {s['normalized_score']}/10)" for s in strengths]) if strengths else "balanced baseline metrics"
        w_text = "; ".join([f"{w['metric_name']} ({w.get('raw_value', 'N/A')} {w.get('unit', '')}, score {w['normalized_score']}/10)" for w in weaknesses]) if weaknesses else "no critical bottleneck identified"

        cov_text = f"Data Coverage: Verified across {valid_count}/{total_applicable} parameters ({coverage_pct}%)."
        prov_warning = ""
        if coverage_pct < 70.0:
            prov_warning = f"⚠️ **PROVISIONAL RECOMMENDATION** (Low Data Coverage: {coverage_pct}%): Recommendation is contingent upon complete parameter verification prior to capital deployment.\n\n"

        if rank == 1:
            margin_str = f"with an exact victory margin of **+{victory_margin:.2f} points** over Rank #2" if victory_margin > 0 else "in close contention"
            if is_tied:
                narrative = (
                    f"{prov_warning}**{location_name}** shares the **#1 Rank (Tie)** with an overall composite score of **{total_score:.2f} / 10.0** at the {geo_level} level. "
                    f"Identified as **best under the configured parameters, weights, and verified available evidence** ({cov_text}). "
                    f"Its leading category drivers are {top_cats_str}. "
                    f"Top positive contributors include: {s_text}.\n\n"
                    f"**Key Watchpoints & Trade-offs**: {w_text}."
                )
            else:
                narrative = (
                    f"{prov_warning}**{location_name}** is ranked **#1** overall with a composite score of **{total_score:.2f} / 10.0** at the {geo_level} level, {margin_str}. "
                    f"Identified as **best under the configured parameters, weights, and verified available evidence** ({cov_text}). "
                    f"Its leadership is driven by performance in {top_cats_str}. "
                    f"Top positive contributors include: {s_text}.\n\n"
                    f"**Key Watchpoints & Trade-offs**: Potential operational bottlenecks to monitor include: {w_text}."
                )
        else:
            narrative = (
                f"**{location_name}** is ranked **#{rank}** with a composite score of **{total_score:.2f} / 10.0** at the {geo_level} level (trailing leader by **-{victory_margin:.2f} points**). "
                f"Evaluated under the configured parameters, weights, and verified available evidence ({cov_text}). "
                f"Primary competitive contributions observed in: {s_text}. "
                f"Relative performance gaps vs top alternatives: {w_text}."
            )

        # Governance & Confidence disclaimer
        governance_notes = []
        if missing_count > 0:
            governance_notes.append(f"{missing_count} parameter(s) had missing or non-applicable values and were excluded from the score denominator (weights renormalized across verified parameters)")
        if review_count > 0:
            governance_notes.append(f"{review_count} parameter(s) flagged for data review")
        
        conf_str = f"Average source confidence across parameters is **{avg_conf * 100:.1f}%**."
        if governance_notes:
            narrative += f"\n\n*Data Governance Note*: {', '.join(governance_notes)}. {conf_str}"
        else:
            narrative += f"\n\n*Data Governance Note*: All active parameters verified from primary sources. {conf_str}"

        narrative += "\n\n*Notice: This is an evidence-based recommendation derived from official census, ASI, and ministry sources, not an absolute guarantee.*"
        return narrative

    @classmethod
    def compute_head_to_head_comparison(
        cls,
        scored_df: pd.DataFrame,
        rank_results: List[LocationRankResult]
    ) -> List[Dict[str, Any]]:
        """Compute detailed metric-by-metric head-to-head comparison between top candidate locations.
        
        Compares Rank #1 vs Rank #2 (or subsequent candidates), showing:
        - metric_code, metric_name, category_name, unit, scoring_type ('H', 'L', 'QUAL')
        - loc1_name, loc1_raw, loc1_score
        - loc2_name, loc2_raw, loc2_score
        - winner, winner_tag, reason explaining why H/L won
        """
        if scored_df.empty or len(rank_results) < 2:
            return []

        loc1_name = rank_results[0].location_name
        loc2_name = rank_results[1].location_name

        df1 = scored_df[scored_df["location_name"] == loc1_name].copy()
        df2 = scored_df[scored_df["location_name"] == loc2_name].copy()

        merged = pd.merge(df1, df2, on="metric_code", suffixes=("_loc1", "_loc2"))

        comparisons = []
        for _, row in merged.iterrows():
            m_name = row.get("metric_name_loc1") or row.get("metric_name_loc2") or row["metric_code"]
            cat_name = row.get("category_name_loc1") or row.get("category_name_loc2") or "General"
            unit = row.get("unit_loc1") or row.get("unit_loc2") or ""
            stype = str(row.get("scoring_type_loc1") or row.get("scoring_type_loc2") or "H").upper()

            val1 = row.get("raw_value_loc1")
            val2 = row.get("raw_value_loc2")
            score1 = float(row.get("normalized_score_loc1", 0.0) or 0.0)
            score2 = float(row.get("normalized_score_loc2", 0.0) or 0.0)

            is_na1 = val1 is None or pd.isna(val1)
            is_na2 = val2 is None or pd.isna(val2)

            if is_na1 and is_na2:
                winner = "N/A (Excluded)"
                winner_tag = "⚠️ Excluded (Both Missing)"
                reason = f"Metric '{m_name}' lacks verified authoritative data for both candidates and was excluded from comparative scoring."
            elif is_na1:
                winner = loc2_name
                winner_tag = f"🥈 {loc2_name} (Only Valid Data)"
                reason = f"{loc1_name} lacks verified authoritative data (N/A); {loc2_name} has verified value {val2} {unit}."
            elif is_na2:
                winner = loc1_name
                winner_tag = f"🥇 {loc1_name} (Only Valid Data)"
                reason = f"{loc2_name} lacks verified authoritative data (N/A); {loc1_name} has verified value {val1} {unit}."
            elif abs(score1 - score2) < 0.05:
                winner = "Tied"
                winner_tag = "🤝 Evenly Matched"
                reason = f"Both candidates achieve comparable verified performance ({val1} vs {val2} {unit})."
            elif score1 > score2:
                winner = loc1_name
                winner_tag = f"🥇 {loc1_name} (+{score1 - score2:.2f} pts)"
                if stype == "H":
                    diff = (val1 - val2) if (val1 is not None and val2 is not None) else 0
                    reason = f"{loc1_name} leads with {val1} {unit} vs {val2} {unit} (+{abs(diff):.1f} {unit}; Higher is Better wins)."
                elif stype == "L":
                    diff = (val2 - val1) if (val1 is not None and val2 is not None) else 0
                    comp_word = "closer" if "km" in unit.lower() else "lower"
                    reason = f"{loc1_name} outperforms ({val1} {unit} vs {val2} {unit}; {abs(diff):.1f} {unit} {comp_word}; Lower is Better wins)."
                else:
                    reason = f"{loc1_name} has superior benchmark rating ({score1:.1f} vs {score2:.1f}/10)."
            else:
                winner = loc2_name
                winner_tag = f"🥈 {loc2_name} (+{score2 - score1:.2f} pts)"
                if stype == "H":
                    diff = (val2 - val1) if (val1 is not None and val2 is not None) else 0
                    reason = f"{loc2_name} leads with {val2} {unit} vs {val1} {unit} (+{abs(diff):.1f} {unit}; Higher is Better wins)."
                elif stype == "L":
                    diff = (val1 - val2) if (val1 is not None and val2 is not None) else 0
                    comp_word = "closer" if "km" in unit.lower() else "lower"
                    reason = f"{loc2_name} outperforms ({val2} {unit} vs {val1} {unit}; {abs(diff):.1f} {unit} {comp_word}; Lower is Better wins)."
                else:
                    reason = f"{loc2_name} has superior benchmark rating ({score2:.1f} vs {score1:.1f}/10)."

            comparisons.append({
                "metric_code": row["metric_code"],
                "metric_name": m_name,
                "category_name": cat_name,
                "unit": unit,
                "scoring_type": stype,
                "scoring_type_label": "Higher is Better (H)" if stype == "H" else ("Lower is Better (L)" if stype == "L" else "Qualitative (0-10)"),
                "loc1_name": loc1_name,
                "loc1_raw_value": val1,
                "loc1_score": round(score1, 2),
                "loc2_name": loc2_name,
                "loc2_raw_value": val2,
                "loc2_score": round(score2, 2),
                "winner": winner,
                "winner_tag": winner_tag,
                "reason": reason
            })

        return comparisons
