"""Report generation module producing Markdown, HTML, and CSV export packages."""

from typing import List, Dict, Any, Optional
import pandas as pd
from datetime import datetime
from src.models import LocationRankResult


class ReportGenerator:
    """Generates structured decision reports and executive summaries."""

    @classmethod
    def generate_markdown_report(
        cls,
        project_name: str,
        sector_name: str,
        nic_code: str,
        summary_df: pd.DataFrame,
        category_df: pd.DataFrame,
        scored_df: pd.DataFrame,
        rank_results: List[LocationRankResult]
    ) -> str:
        """Generate a complete, audit-ready Markdown assessment report."""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        top_loc = rank_results[0] if rank_results else None

        md = []
        md.append(f"# Location Intelligence Decision Support System (LIDSS)")
        md.append(f"## Strategic Location Assessment Report: **{project_name}**")
        md.append(f"- **Target Sector**: {nic_code} - {sector_name}")
        md.append(f"- **Assessment Date**: {now}")
        md.append(f"- **Methodology**: Multi-Criteria Decision Analysis (MCDA) with RAG Document Grounding\n")
        md.append("---\n")

        # Executive Summary
        md.append("## 1. Executive Summary & Recommendation")
        if top_loc:
            md.append(f"Based on rigorous multi-parameter scoring across logistics, utilities, manpower, regulatory speed, and incentives, **{top_loc.location_name}** is the **recommended primary location** with a score of **{top_loc.total_score:.2f} / 10.0**.\n")
            md.append(f"### Key Findings for #{top_loc.rank} {top_loc.location_name}:")
            md.append(top_loc.recommendation_summary + "\n")
        else:
            md.append("No candidate locations scored yet.\n")

        # Final Ranking Table
        md.append("## 2. Candidate Location Rankings")
        if not summary_df.empty:
            md.append(summary_df.to_markdown(index=False) + "\n")
        else:
            md.append("No summary data available.\n")

        # Category Performance Matrix
        md.append("## 3. Category-Wise Performance Breakdown")
        if not category_df.empty:
            md.append(category_df.to_markdown() + "\n")
        else:
            md.append("No category data available.\n")

        # Detailed Location Analysis
        md.append("## 4. Location-Wise Deep Dive Analysis")
        for res in rank_results:
            md.append(f"### Location: {res.location_name} (Rank #{res.rank} | Score: {res.total_score:.2f}/10)")
            md.append(f"- **Average Data Confidence**: {res.average_confidence * 100:.1f}%")
            md.append(f"- **Data Gaps**: {res.missing_metrics_count} missing, {res.needs_review_count} flagged for human review\n")

            md.append("**Top Competitive Drivers:**")
            for s in res.top_strengths:
                md.append(f"  - **{s['metric_name']}** ({s['category_name']}): Raw Value = {s.get('raw_value', 'N/A')} {s.get('unit', '')} | Normalized Score = {s['normalized_score']}/10 (Weight: {s['weighted_score']:.4f})")

            md.append("\n**Key Bottlenecks & Trade-offs:**")
            for w in res.key_weaknesses:
                md.append(f"  - **{w['metric_name']}** ({w['category_name']}): Raw Value = {w.get('raw_value', 'N/A')} {w.get('unit', '')} | Normalized Score = {w['normalized_score']}/10")

            md.append("\n")

        # Source Traceability & Audit Trail
        md.append("## 5. Source Traceability & Verification Audit")
        md.append("All extracted metric values and their respective source citations are recorded below:\n")
        if not scored_df.empty:
            audit_cols = [
                "location_name", "metric_name", "raw_value", "unit",
                "normalized_score", "confidence_score", "source_document",
                "source_page_or_chunk", "is_manual_override"
            ]
            valid_cols = [c for c in audit_cols if c in scored_df.columns]
            md.append(scored_df[valid_cols].to_markdown(index=False) + "\n")

        # Governance & Disclaimer
        md.append("## 6. Governance & Compliance Disclaimer")
        md.append(
            "> **Disclaimer**: This recommendation is generated as an evidence-based decision support tool "
            "synthesized from public government notifications, sectoral reports, and user-provided documents. "
            "Final site selection should incorporate site-specific environmental due diligence, geotechnical surveys, "
            "and direct bilateral state negotiations."
        )

        return "\n".join(md)

    @classmethod
    def generate_html_report(cls, markdown_content: str) -> str:
        """Wrap markdown report in clean, styled HTML for printable viewing/PDF export."""
        # Simple styled HTML container
        html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>LIDSS Location Assessment Report</title>
<style>
body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    line-height: 1.6;
    color: #1e293b;
    max-width: 900px;
    margin: 40px auto;
    padding: 0 20px;
}}
h1 {{ color: #0f172a; border-bottom: 2px solid #e2e8f0; padding-bottom: 8px; }}
h2 {{ color: #1e3a8a; margin-top: 28px; border-bottom: 1px solid #cbd5e1; padding-bottom: 6px; }}
h3 {{ color: #334155; margin-top: 20px; }}
table {{
    border-collapse: collapse;
    width: 100%;
    margin: 16px 0;
    font-size: 14px;
}}
th, td {{
    border: 1px solid #cbd5e1;
    padding: 8px 12px;
    text-align: left;
}}
th {{
    background-color: #f1f5f9;
    font-weight: 600;
}}
tr:nth-child(even) {{
    background-color: #f8fafc;
}}
blockquote {{
    border-left: 4px solid #3b82f6;
    margin: 16px 0;
    padding: 8px 16px;
    background-color: #eff6ff;
    color: #1e40af;
}}
</style>
</head>
<body>
<pre style="white-space: pre-wrap; font-family: inherit;">{markdown_content}</pre>
</body>
</html>
"""
        return html
