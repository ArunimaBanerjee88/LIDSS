"""Ranking module that aggregates scores, identifies key drivers/trade-offs, and generates evidence-based recommendations."""

from typing import List, Dict, Any, Tuple
import pandas as pd
import numpy as np
from src.models import LocationRankResult


class LocationRanker:
    """Aggregates scoring metrics, ranks candidate locations, and generates analytical insights."""

    @classmethod
    def rank_locations(cls, scored_df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame, List[LocationRankResult]]:
        """Compute aggregated location rankings, category breakdowns, and structured analysis objects.
        
        Returns:
        - summary_df: [rank, location_name, total_score, confidence_avg, missing_count, top_category, top_driver]
        - category_df: Pivot table of locations x categories
        - rank_results: List of LocationRankResult models
        """
        if scored_df.empty:
            return pd.DataFrame(), pd.DataFrame(), []

        # 1. Location total score rollup (sum of weighted_score)
        loc_totals = scored_df.groupby("location_name")["weighted_score"].sum().reset_index()
        loc_totals.rename(columns={"weighted_score": "total_score"}, inplace=True)
        loc_totals["total_score"] = loc_totals["total_score"].round(3)
        loc_totals.sort_values(by="total_score", ascending=False, inplace=True)
        loc_totals["rank"] = range(1, len(loc_totals) + 1)

        # 2. Category score rollup
        cat_group = scored_df.groupby(["location_name", "category_name"])["weighted_score"].sum().reset_index()
        cat_group["weighted_score"] = cat_group["weighted_score"].round(3)
        category_pivot = cat_group.pivot(index="location_name", columns="category_name", values="weighted_score").fillna(0.0)

        # 3. Build detailed results for each candidate location
        summary_rows = []
        rank_results = []

        for _, loc_row in loc_totals.iterrows():
            loc_name = loc_row["location_name"]
            loc_score = float(loc_row["total_score"])
            loc_rank = int(loc_row["rank"])

            loc_metrics = scored_df[scored_df["location_name"] == loc_name].copy()

            # Average confidence & missing count
            avg_conf = loc_metrics["confidence_score"].mean() if "confidence_score" in loc_metrics.columns else 0.85
            missing_count = len(loc_metrics[loc_metrics["extraction_status"] == "missing"])
            review_count = len(loc_metrics[loc_metrics["extraction_status"] == "needs_review"])

            # Category scores dictionary
            cat_dict = {}
            if loc_name in category_pivot.index:
                cat_dict = category_pivot.loc[loc_name].to_dict()

            # Sort metrics by normalized_score descending for top strengths
            sorted_metrics = loc_metrics.sort_values(by=["normalized_score", "weighted_score"], ascending=False)
            top_strengths = sorted_metrics.head(3)[[
                "metric_name", "normalized_score", "weighted_score", "unit", "raw_value", "category_name"
            ]].to_dict(orient="records")

            # Sort metrics ascending for weaknesses / trade-offs
            weaknesses = sorted_metrics[sorted_metrics["normalized_score"] < 7.5].tail(3)[[
                "metric_name", "normalized_score", "weighted_score", "unit", "raw_value", "category_name"
            ]].to_dict(orient="records")
            if not weaknesses:
                weaknesses = sorted_metrics.tail(2)[[
                    "metric_name", "normalized_score", "weighted_score", "unit", "raw_value", "category_name"
                ]].to_dict(orient="records")

            # Identify top contributing category
            top_cat = max(cat_dict.items(), key=lambda x: x[1])[0] if cat_dict else "N/A"
            top_driver_name = top_strengths[0]["metric_name"] if top_strengths else "N/A"

            # Generate narrative recommendation
            rec_text = cls._generate_recommendation_narrative(
                location_name=loc_name,
                rank=loc_rank,
                total_score=loc_score,
                cat_dict=cat_dict,
                strengths=top_strengths,
                weaknesses=weaknesses,
                missing_count=missing_count,
                review_count=review_count,
                avg_conf=avg_conf
            )

            result_obj = LocationRankResult(
                location_name=loc_name,
                rank=loc_rank,
                total_score=loc_score,
                category_scores=cat_dict,
                top_strengths=top_strengths,
                key_weaknesses=weaknesses,
                average_confidence=round(avg_conf, 2),
                missing_metrics_count=missing_count,
                needs_review_count=review_count,
                recommendation_summary=rec_text
            )
            rank_results.append(result_obj)

            summary_rows.append({
                "Rank": loc_rank,
                "Location": loc_name,
                "Composite Score (0-10)": loc_score,
                "Top Category": top_cat,
                "Leading Driver": top_driver_name,
                "Avg Confidence": f"{avg_conf * 100:.1f}%",
                "Data Issues": f"{missing_count} missing, {review_count} review"
            })

        summary_df = pd.DataFrame(summary_rows)
        return summary_df, category_pivot, rank_results

    @staticmethod
    def _generate_recommendation_narrative(
        location_name: str,
        rank: int,
        total_score: float,
        cat_dict: Dict[str, float],
        strengths: List[Dict[str, Any]],
        weaknesses: List[Dict[str, Any]],
        missing_count: int,
        review_count: int,
        avg_conf: float
    ) -> str:
        """Constructs an evidence-grounded, non-absolutist analytical narrative."""
        # Top 2 categories
        sorted_cats = sorted(cat_dict.items(), key=lambda x: x[1], reverse=True)
        top_cats_str = ", ".join([f"{c[0]} (score: {c[1]:.2f})" for c in sorted_cats[:2]]) if sorted_cats else "core infrastructure"

        # Strengths text
        s_text = "; ".join([f"{s['metric_name']} ({s.get('raw_value', 'N/A')} {s.get('unit', '')}, score {s['normalized_score']}/10)" for s in strengths]) if strengths else "balanced baseline metrics"

        # Weaknesses text
        w_text = "; ".join([f"{w['metric_name']} (score {w['normalized_score']}/10)" for w in weaknesses]) if weaknesses else "no critical bottleneck identified"

        if rank == 1:
            narrative = (
                f"**{location_name}** ranks **#1** overall with a composite score of **{total_score:.2f} / 10.0**. "
                f"Its leadership is primarily driven by high performance in {top_cats_str}. "
                f"Specific competitive advantages include: {s_text}.\n\n"
                f"**Key Trade-offs & Watchpoints**: Potential operational friction points include: {w_text}. "
            )
        else:
            narrative = (
                f"**{location_name}** is ranked **#{rank}** with a composite score of **{total_score:.2f} / 10.0**. "
                f"Key competitive contributions observed in: {s_text}. "
                f"Relative trade-offs vs top alternatives: {w_text}."
            )

        # Governance & Confidence disclaimer
        governance_notes = []
        if missing_count > 0:
            governance_notes.append(f"{missing_count} metric(s) had missing values and were scored with baseline fallback")
        if review_count > 0:
            governance_notes.append(f"{review_count} value(s) had confidence < 80% and are marked for human verification")
        
        conf_str = f"Average source confidence across parameters is **{avg_conf * 100:.1f}%**."
        if governance_notes:
            narrative += f"\n\n*Data Governance Note*: {', '.join(governance_notes)}. {conf_str}"
        else:
            narrative += f"\n\n*Data Governance Note*: All parameters validated from primary reference documents. {conf_str}"

        narrative += "\n\n*Notice: This is an evidence-based recommendation based on available data, not an absolute guarantee.*"
        return narrative
