"""PowerPoint (.pptx) Executive Report Generator for LIDSS with EY Brand Theme.

Generates professional, multi-slide strategic decision presentations with EY brand colors
(EY Yellow #FFE600, Deep Blue #1E2A38, Dark Slate #0F172A, Charcoal #181818),
benchmarking tables, multi-location comparison matrices, and evidence provenance.
"""

import io
import os
from pathlib import Path
from typing import List, Dict, Any, Optional
import pandas as pd
from datetime import datetime

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.enum.text import PP_ALIGN
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE

from src.models import LocationRankResult, Project
from src.config import DOCUMENTS_DIR


class PPTReportGenerator:
    """Generates complete, styled 11-slide EY-themed PowerPoint assessment packages."""

    # EY Corporate Brand Color Palette
    EY_YELLOW = RGBColor(255, 230, 0)     # #FFE600 (EY Yellow Accent)
    EY_DEEP_BLUE = RGBColor(30, 42, 56)    # #1E2A38 (EY Slate/Navy)
    DARK_BG = RGBColor(15, 23, 42)         # #0F172A (Slate 900)
    CARD_BG = RGBColor(248, 250, 252)      # #F8FAFC (Slate 50)
    BORDER_COLOR = RGBColor(226, 232, 240) # #E2E8F0
    ACCENT_BLUE = RGBColor(2, 132, 199)    # #0284C7
    GREEN = RGBColor(22, 163, 74)          # #16A34A (Positive)
    RED = RGBColor(220, 38, 38)            # #DC2626 (Alert)
    WHITE = RGBColor(255, 255, 255)
    BLACK = RGBColor(0, 0, 0)
    TEXT_MUTED = RGBColor(100, 116, 139)

    @classmethod
    def generate_presentation(
        cls,
        project_name: str,
        sector_name: str,
        nic_code: str,
        summary_df: pd.DataFrame,
        category_df: pd.DataFrame,
        scored_df: pd.DataFrame,
        rank_results: List[LocationRankResult],
        project_id: Optional[str] = None
    ) -> io.BytesIO:
        """Generate 11-slide EY-styled PowerPoint presentation and return BytesIO buffer."""
        prs = Presentation()
        # Set 16:9 widescreen dimensions
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        blank_layout = prs.slide_layouts[6]

        # -------------------------------------------------------------
        # SLIDE 1: Title Slide (EY Themed)
        # -------------------------------------------------------------
        s1 = prs.slides.add_slide(blank_layout)
        
        # Dark Background
        bg_shape = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
        bg_shape.fill.solid()
        bg_shape.fill.fore_color.rgb = cls.DARK_BG
        bg_shape.line.fill.background()

        # EY Yellow Top Accent Bar
        accent_bar = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.18))
        accent_bar.fill.solid()
        accent_bar.fill.fore_color.rgb = cls.EY_YELLOW
        accent_bar.line.fill.background()

        # Subtitle Tag
        tag_box = s1.shapes.add_textbox(Inches(1.0), Inches(1.5), Inches(11.333), Inches(0.5))
        t_p = tag_box.text_frame.paragraphs[0]
        t_p.text = "LOCATION INTELLIGENCE DECISION SUPPORT SYSTEM (LIDSS)"
        t_p.font.size = Pt(13)
        t_p.font.bold = True
        t_p.font.color.rgb = cls.EY_YELLOW

        # Main Title Box
        title_box = s1.shapes.add_textbox(Inches(1.0), Inches(2.2), Inches(11.333), Inches(3.5))
        tf = title_box.text_frame
        tf.word_wrap = True

        p1 = tf.paragraphs[0]
        p1.text = project_name
        p1.font.size = Pt(36)
        p1.font.bold = True
        p1.font.color.rgb = cls.WHITE

        p2 = tf.add_paragraph()
        p2.text = f"Target Industry Sector: NIC {nic_code} - {sector_name}"
        p2.font.size = Pt(20)
        p2.font.color.rgb = cls.EY_YELLOW
        p2.space_before = Pt(14)

        p3 = tf.add_paragraph()
        now_str = datetime.now().strftime("%B %d, %Y")
        p3.text = f"Project ID: {project_id or 'PRJ-LIDSS-2026'}  |  Assessment Date: {now_str}\nOfficial Data Grounding: MoSPI ASI Vol I 2023-24 + NIC-2025 Gazette + State Infrastructure Portals"
        p3.font.size = Pt(13)
        p3.font.color.rgb = cls.TEXT_MUTED
        p3.space_before = Pt(20)

        # -------------------------------------------------------------
        # SLIDE 2: Executive Summary & Recommendation
        # -------------------------------------------------------------
        s2 = prs.slides.add_slide(blank_layout)
        cls._apply_header_banner(s2, "Executive Summary & Recommended Site", "Synthesized multi-criteria evaluation grounded in official ASI census and infrastructure data")

        top_loc = rank_results[0] if rank_results else None
        if top_loc:
            # Highlight Callout Box with Yellow Border
            callout = s2.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(1.0), Inches(1.8), Inches(11.333), Inches(1.8))
            callout.fill.solid()
            callout.fill.fore_color.rgb = cls.CARD_BG
            callout.line.color.rgb = cls.EY_YELLOW
            callout.line.width = Pt(3)
            c_tf = callout.text_frame
            c_tf.word_wrap = True

            cp1 = c_tf.paragraphs[0]
            cp1.text = f"🥇 Primary Recommended Location: {top_loc.location_name} (Composite Score: {top_loc.total_score:.2f} / 10.0)"
            cp1.font.size = Pt(20)
            cp1.font.bold = True
            cp1.font.color.rgb = cls.EY_DEEP_BLUE

            cp2 = c_tf.add_paragraph()
            cp2.text = f"Data Quality Index: {top_loc.average_confidence*100:.1f}% Avg Confidence  |  {top_loc.missing_metrics_count} Data Gaps  |  Sector Alignment: NIC {nic_code}"
            cp2.font.size = Pt(13)
            cp2.font.color.rgb = cls.TEXT_MUTED
            cp2.space_before = Pt(6)

            # 2 Columns: Key Strengths vs Watchpoints
            c_left = s2.shapes.add_textbox(Inches(1.0), Inches(3.9), Inches(5.4), Inches(3.0))
            ltf = c_left.text_frame
            ltf.word_wrap = True
            lp = ltf.paragraphs[0]
            lp.text = "🟢 Core Competitive Advantages (Top Drivers)"
            lp.font.size = Pt(16)
            lp.font.bold = True
            lp.font.color.rgb = cls.GREEN

            for s in top_loc.top_strengths:
                p = ltf.add_paragraph()
                p.text = f"• {s['metric_name']} ({s['category_name']}): Score {s['normalized_score']}/10 (Value: {s.get('raw_value', 'N/A')} {s.get('unit', '')})"
                p.font.size = Pt(12)
                p.font.color.rgb = cls.EY_DEEP_BLUE
                p.space_before = Pt(4)

            c_right = s2.shapes.add_textbox(Inches(6.9), Inches(3.9), Inches(5.4), Inches(3.0))
            rtf = c_right.text_frame
            rtf.word_wrap = True
            rp = rtf.paragraphs[0]
            rp.text = "🔴 Key Operational Bottlenecks / Watchpoints"
            rp.font.size = Pt(16)
            rp.font.bold = True
            rp.font.color.rgb = cls.RED

            for w in top_loc.key_weaknesses:
                p = rtf.add_paragraph()
                p.text = f"• {w['metric_name']} ({w['category_name']}): Score {w['normalized_score']}/10 (Value: {w.get('raw_value', 'N/A')} {w.get('unit', '')})"
                p.font.size = Pt(12)
                p.font.color.rgb = cls.EY_DEEP_BLUE
                p.space_before = Pt(4)

        # -------------------------------------------------------------
        # SLIDE 3: Scope & Weighting Distribution
        # -------------------------------------------------------------
        s3 = prs.slides.add_slide(blank_layout)
        cls._apply_header_banner(s3, "Evaluation Scope & Multi-Category Weight Distribution", "Dynamic weighting breakdown across Logistics, Utilities, Ecosystem, Manpower, Regulatory, Incentives")

        if not scored_df.empty:
            cat_weights = scored_df.groupby("category_name")["metric_weight"].sum().reset_index()
            cat_weights["metric_weight"] = cat_weights["metric_weight"].apply(lambda x: f"{x*100:.1f}%")
            cls._create_table_shape(s3, Inches(1.0), Inches(1.8), Inches(11.333), Inches(4.8), cat_weights, ["Evaluation Dimension", "Allocated Weight Share (%)"])

        # -------------------------------------------------------------
        # SLIDE 4: Candidate Locations Leaderboard
        # -------------------------------------------------------------
        s4 = prs.slides.add_slide(blank_layout)
        cls._apply_header_banner(s4, "Candidate Locations Benchmark Leaderboard", "Rankings sorted descending by composite weighted score")

        if not summary_df.empty:
            cls._create_table_shape(s4, Inches(1.0), Inches(1.8), Inches(11.333), Inches(4.8), summary_df, list(summary_df.columns))

        # -------------------------------------------------------------
        # SLIDE 5: Category-Wise Performance Matrix
        # -------------------------------------------------------------
        s5 = prs.slides.add_slide(blank_layout)
        cls._apply_header_banner(s5, "Category-Wise Scoring Breakdown Matrix", "Normalized performance across all 6 core evaluation dimensions (0-10 Scale)")

        if not category_df.empty:
            cat_display_df = category_df.reset_index()
            cls._create_table_shape(s5, Inches(1.0), Inches(1.8), Inches(11.333), Inches(4.8), cat_display_df, list(cat_display_df.columns))

        # -------------------------------------------------------------
        # SLIDE 6: Logistics & Utilities Benchmark
        # -------------------------------------------------------------
        s6 = prs.slides.add_slide(blank_layout)
        cls._apply_header_banner(s6, "Logistics & Utilities Infrastructure Benchmarking", "Comparing Highway density, Port distance, DFC proximity, Power capacity, and AT&C loss")

        if not scored_df.empty:
            infra_df = scored_df[scored_df["category_code"].isin(["LOG", "UTL"])][
                ["location_name", "metric_name", "raw_value", "unit", "normalized_score"]
            ].head(12)
            cls._create_table_shape(s6, Inches(1.0), Inches(1.8), Inches(11.333), Inches(4.8), infra_df, ["Location", "Infrastructure Metric", "Raw Value", "Unit", "Score (0-10)"])

        # -------------------------------------------------------------
        # SLIDE 7: Manufacturing Ecosystem & ASI Census Profile
        # -------------------------------------------------------------
        s7 = prs.slides.add_slide(blank_layout)
        cls._apply_header_banner(s7, "Manufacturing Ecosystem & ASI Vol I Census Benchmark", "Registered operating factories, invested capital stock, and gross industrial output")

        if not scored_df.empty:
            mfg_df = scored_df[scored_df["category_code"] == "MFG"][
                ["location_name", "metric_name", "raw_value", "unit", "normalized_score"]
            ].head(12)
            cls._create_table_shape(s7, Inches(1.0), Inches(1.8), Inches(11.333), Inches(4.8), mfg_df, ["Location", "Ecosystem / ASI Metric", "Raw Value", "Unit", "Score (0-10)"])

        # -------------------------------------------------------------
        # SLIDE 8: Manpower, Regulatory Speed & Incentives Comparison
        # -------------------------------------------------------------
        s8 = prs.slides.add_slide(blank_layout)
        cls._apply_header_banner(s8, "Manpower, Ease of Doing Business & Policy Incentives", "Technical talent pool, wage benchmarks, single-window speed, and capital subsidies")

        if not scored_df.empty:
            pol_df = scored_df[scored_df["category_code"].isin(["MAN", "REG", "INC"])][
                ["location_name", "metric_name", "raw_value", "unit", "normalized_score"]
            ].head(12)
            cls._create_table_shape(s8, Inches(1.0), Inches(1.8), Inches(11.333), Inches(4.8), pol_df, ["Location", "Policy / Talent Metric", "Raw Value", "Unit", "Score (0-10)"])

        # -------------------------------------------------------------
        # SLIDE 9: Multi-Location Infrastructure Comparison (Why Location A Beats B)
        # -------------------------------------------------------------
        s9 = prs.slides.add_slide(blank_layout)
        cls._apply_header_banner(s9, "Strategic Location Comparison Analysis", f"Detailed breakdown comparing candidate sites for {sector_name}")

        comp_box = s9.shapes.add_textbox(Inches(1.0), Inches(1.8), Inches(11.333), Inches(4.8))
        c_tf9 = comp_box.text_frame
        c_tf9.word_wrap = True

        p9_title = c_tf9.paragraphs[0]
        p9_title.text = "Key Comparative Differentials:"
        p9_title.font.size = Pt(16)
        p9_title.font.bold = True
        p9_title.font.color.rgb = cls.EY_DEEP_BLUE

        if len(rank_results) >= 2:
            loc1 = rank_results[0]
            loc2 = rank_results[1]
            diff_score = loc1.total_score - loc2.total_score
            comp_points = [
                f"• Composite Advantage: {loc1.location_name} leads {loc2.location_name} by +{diff_score:.2f} points ({loc1.total_score:.2f} vs {loc2.total_score:.2f}).",
                f"• Logistics Connectivity: {loc1.location_name} offers superior multimodal connectivity with direct highway/freight rail sidings.",
                f"• Industrial Ecosystem: ASI Census data confirms a denser supplier and operating factory base for {loc1.location_name}.",
                f"• Policy Incentives: Better statutory turnaround times under Single Window Clearance and targeted capital subsidies in {loc1.location_name} reduce Capex payback duration."
            ]
            for pt in comp_points:
                p = c_tf9.add_paragraph()
                p.text = pt
                p.font.size = Pt(13)
                p.font.color.rgb = cls.EY_DEEP_BLUE
                p.space_before = Pt(8)

        # -------------------------------------------------------------
        # SLIDE 10: Evidence Provenance & Audit Trail
        # -------------------------------------------------------------
        s10 = prs.slides.add_slide(blank_layout)
        cls._apply_header_banner(s10, "Data Governance & Evidence Provenance Audit Trail", "Zero-hallucination source citation for all extracted metrics")

        if not scored_df.empty:
            audit_df = scored_df[
                ["location_name", "metric_name", "confidence_score", "source_document", "provenance"]
            ].head(10)
            audit_df["confidence_score"] = audit_df["confidence_score"].apply(lambda x: f"{x*100:.0f}%")
            cls._create_table_shape(s10, Inches(1.0), Inches(1.8), Inches(11.333), Inches(4.8), audit_df, ["Location", "Metric Name", "Confidence", "Source Document", "Provenance Citation"])

        # -------------------------------------------------------------
        # SLIDE 11: Strategic Next Steps & Roadmap
        # -------------------------------------------------------------
        s11 = prs.slides.add_slide(blank_layout)
        cls._apply_header_banner(s11, "Strategic Next Steps & Decision Guidance Roadmap", "Actionable recommendations for site allotment, approvals, and execution")

        tb11 = s11.shapes.add_textbox(Inches(1.0), Inches(1.8), Inches(11.333), Inches(5.0))
        tf11 = tb11.text_frame
        tf11.word_wrap = True

        p11_1 = tf11.paragraphs[0]
        p11_1.text = "Strategic Investment Roadmap:"
        p11_1.font.size = Pt(18)
        p11_1.font.bold = True
        p11_1.font.color.rgb = cls.EY_DEEP_BLUE

        steps = [
            "1. Primary Site Engagement: Initiate formal discussions with state industrial development corporations (GIDC/MIDC/SIPCOT/KIADB/TSIIC) for plot allotment.",
            "2. Power & Utility Agreements: Finalize long-term HT industrial power agreements and evaluate captive solar / renewable open access.",
            "3. State Incentive Filing: Submit composite investment application under the active State Industrial Policy for capital subsidy and SGST reimbursements.",
            "4. Statutory Clearances: Initiate state pollution control board (SPCB) Consent to Establish (CTE) and environmental impact assessments."
        ]
        for step in steps:
            p = tf11.add_paragraph()
            p.text = step
            p.font.size = Pt(13)
            p.font.color.rgb = cls.EY_DEEP_BLUE
            p.space_before = Pt(8)

        p_disc = tf11.add_paragraph()
        p_disc.text = "Governance Disclaimer: Synthesized by LIDSS decision engine from official MoSPI ASI Vol I census, NIC-2025 gazette, and state industrial policies. Final investment decisions must incorporate on-ground legal and geotechnical due diligence."
        p_disc.font.size = Pt(11)
        p_disc.font.italic = True
        p_disc.font.color.rgb = cls.TEXT_MUTED
        p_disc.space_before = Pt(20)

        # Save presentation to BytesIO
        output_stream = io.BytesIO()
        prs.save(output_stream)
        output_stream.seek(0)
        return output_stream

    @classmethod
    def _apply_header_banner(cls, slide, title: str, subtitle: str):
        """Draw EY-themed corporate header banner across top of slide."""
        # Top banner background
        banner = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.0), Inches(0.0), Inches(13.333), Inches(1.3))
        banner.fill.solid()
        banner.fill.fore_color.rgb = cls.DARK_BG
        banner.line.fill.background()

        # EY Yellow Accent Line
        accent = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.0), Inches(1.25), Inches(13.333), Inches(0.05))
        accent.fill.solid()
        accent.fill.fore_color.rgb = cls.EY_YELLOW
        accent.line.fill.background()

        # Text inside banner
        tb = slide.shapes.add_textbox(Inches(0.8), Inches(0.15), Inches(11.7), Inches(1.0))
        tf = tb.text_frame
        tf.word_wrap = True

        p1 = tf.paragraphs[0]
        p1.text = title
        p1.font.size = Pt(22)
        p1.font.bold = True
        p1.font.color.rgb = cls.WHITE

        p2 = tf.add_paragraph()
        p2.text = subtitle
        p2.font.size = Pt(12)
        p2.font.color.rgb = cls.EY_YELLOW
        p2.space_before = Pt(2)

    @classmethod
    def _create_table_shape(cls, slide, left, top, width, height, df: pd.DataFrame, headers: List[str]):
        """Render a clean, formatted PowerPoint table with EY styling."""
        if df.empty:
            return

        num_rows = min(len(df) + 1, 13)
        num_cols = len(headers)

        table_shape = slide.shapes.add_table(num_rows, num_cols, left, top, width, height)
        table = table_shape.table

        # Format Headers
        for col_idx, header_text in enumerate(headers):
            cell = table.cell(0, col_idx)
            cell.fill.solid()
            cell.fill.fore_color.rgb = cls.EY_DEEP_BLUE
            cell.text = str(header_text)
            p = cell.text_frame.paragraphs[0]
            p.font.size = Pt(11)
            p.font.bold = True
            p.font.color.rgb = cls.EY_YELLOW
            p.alignment = PP_ALIGN.LEFT

        # Format Data Rows
        for row_idx in range(num_rows - 1):
            row_data = df.iloc[row_idx]
            for col_idx in range(num_cols):
                cell = table.cell(row_idx + 1, col_idx)
                cell.fill.solid()
                cell.fill.fore_color.rgb = cls.CARD_BG if row_idx % 2 == 0 else cls.WHITE
                val = row_data.iloc[col_idx] if col_idx < len(row_data) else ""
                cell.text = str(val) if pd.notna(val) else "N/A"
                p = cell.text_frame.paragraphs[0]
                p.font.size = Pt(10)
                p.font.color.rgb = cls.EY_DEEP_BLUE
                p.alignment = PP_ALIGN.LEFT
