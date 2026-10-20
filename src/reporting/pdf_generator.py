"""EY LIDSS Executive PDF Report Generator.

Generates comprehensive, multi-page executive assessment PDF reports with EY branding,
summary scorecards, category benchmarks, provenance audit trails, and recommendations.
"""

import io
from pathlib import Path
from typing import List, Dict, Any, Optional
import pandas as pd
from datetime import datetime

from reportlab.lib.pagesizes import letter, A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether, HRFlowable
)

from src.models import LocationRankResult


class PDFReportGenerator:
    """Generates professional, EY-branded multi-page executive assessment PDF documents."""

    EY_YELLOW = colors.HexColor("#FFE600")
    EY_DEEP_BLUE = colors.HexColor("#1E2A38")
    EY_DARK_SLATE = colors.HexColor("#0F172A")
    EY_LIGHT_GRAY = colors.HexColor("#F8FAFC")
    EY_BORDER = colors.HexColor("#E2E8F0")
    EY_MUTED = colors.HexColor("#64748B")

    @classmethod
    def generate_pdf(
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
        """Generate comprehensive executive PDF assessment report."""
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            leftMargin=36,
            rightMargin=36,
            topMargin=36,
            bottomMargin=36
        )

        styles = getSampleStyleSheet()
        
        # Custom EY Styles
        title_style = ParagraphStyle(
            'EYTitle',
            parent=styles['Heading1'],
            fontName='Helvetica-Bold',
            fontSize=22,
            leading=26,
            textColor=cls.EY_DEEP_BLUE,
            spaceAfter=6
        )
        subtitle_style = ParagraphStyle(
            'EYSubtitle',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=11,
            leading=14,
            textColor=cls.EY_MUTED,
            spaceAfter=14
        )
        h2_style = ParagraphStyle(
            'EYH2',
            parent=styles['Heading2'],
            fontName='Helvetica-Bold',
            fontSize=14,
            leading=18,
            textColor=cls.EY_DEEP_BLUE,
            spaceBefore=12,
            spaceAfter=8
        )
        body_style = ParagraphStyle(
            'EYBody',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#334155")
        )
        body_bold = ParagraphStyle(
            'EYBodyBold',
            parent=body_style,
            fontName='Helvetica-Bold'
        )
        callout_style = ParagraphStyle(
            'EYCallout',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#0F172A")
        )

        story = []

        # ── HEADER BANNER ───────────────────────────────────────────────
        header_data = [
            [
                Paragraph("<b>EY</b>", ParagraphStyle('EYLogo', fontName='Helvetica-Bold', fontSize=18, textColor=colors.black)),
                Paragraph("<b>Location Intelligence Decision Support System (LIDSS)</b><br/><font size=8 color='#64748B'>CONFIDENTIAL | STRATEGIC LOCATION BENCHMARK REPORT</font>", ParagraphStyle('EYHeaderT', fontName='Helvetica', fontSize=10, leading=13))
            ]
        ]
        header_table = Table(header_data, colWidths=[45, 475])
        header_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (0, 0), cls.EY_YELLOW),
            ('ALIGN', (0, 0), (0, 0), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('PADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ]))
        story.append(header_table)
        story.append(HRFlowable(width="100%", thickness=3, color=cls.EY_YELLOW, spaceAfter=14, spaceBefore=4))

        # ── TITLE & SCOPE ────────────────────────────────────────────────
        story.append(Paragraph(project_name or "Industrial Location Assessment", title_style))
        story.append(Paragraph(
            f"<b>Project ID:</b> {project_id or 'PRJ-EXEC'} | <b>NIC Activity:</b> NIC {nic_code} - {sector_name} | <b>Date:</b> {datetime.now().strftime('%d %B %Y')}",
            subtitle_style
        ))

        # ── 1. EXECUTIVE SUMMARY & TOP RECOMMENDATION ────────────────────
        story.append(Paragraph("1. Executive Summary & Recommendation", h2_style))
        if rank_results:
            top = rank_results[0]
            exec_summary_text = (
                f"Based on deterministic multi-criteria evaluation of official government datasets (MoSPI ASI Vol I 2023-24, "
                f"State Industrial Fact Sheets, and Infrastructure Master Plans), <b>{top.location_name}</b> ranks <b>#1 overall</b> "
                f"with a composite score of <b>{top.total_score:.2f} / 10.00</b> (average data confidence: {top.average_confidence * 100:.1f}%). "
                f"The assessment evaluated multimodal connectivity, utility stability, labor economics, statutory clearances, and policy incentives."
            )
        else:
            exec_summary_text = "Assessment evaluation across shortlisted candidate states and districts."
        
        callout_data = [[Paragraph(exec_summary_text, callout_style)]]
        callout_table = Table(callout_data, colWidths=[520])
        callout_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#FEF9C3")),
            ('LINELEFT', (0, 0), (-1, -1), 4, cls.EY_YELLOW),
            ('PADDING', (0, 0), (-1, -1), 10),
        ]))
        story.append(callout_table)
        story.append(Spacer(1, 12))

        # ── 2. BENCHMARK LEADERBOARD TABLE ──────────────────────────────
        story.append(Paragraph("2. Candidate Benchmark Leaderboard", h2_style))
        if not summary_df.empty:
            lb_rows = [["Rank", "Candidate Location", "Composite (0-10)", "Top Category", "Avg Conf", "Data Issues"]]
            for _, r in summary_df.iterrows():
                medal = "#1 (Gold)" if r.get("Rank") == 1 else (f"#{r.get('Rank')}")
                lb_rows.append([
                    medal,
                    str(r.get("Location", "")),
                    f"{float(r.get('Composite Score (0-10)', 0)):.2f}",
                    str(r.get("Top Category", "")),
                    str(r.get("Avg Confidence", "")),
                    str(r.get("Data Issues", ""))
                ])

            lb_table = Table(lb_rows, colWidths=[65, 135, 85, 105, 60, 70])
            lb_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), cls.EY_DEEP_BLUE),
                ('TEXTCOLOR', (0, 0), (-1, 0), cls.EY_YELLOW),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, 0), 8.5),
                ('FONTSIZE', (0, 1), (-1, -1), 8),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('GRID', (0, 0), (-1, -1), 0.5, cls.EY_BORDER),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, cls.EY_LIGHT_GRAY]),
                ('ALIGN', (0, 0), (0, -1), 'CENTER'),
                ('ALIGN', (2, 0), (2, -1), 'CENTER'),
                ('PADDING', (0, 0), (-1, -1), 5),
            ]))
            story.append(lb_table)
        story.append(Spacer(1, 14))

        # ── 3. CATEGORY BENCHMARK MATRIX ────────────────────────────────
        story.append(Paragraph("3. Category Dimension Benchmarks (Normalized 0-10)", h2_style))
        if not category_df.empty:
            cats = list(category_df.columns)
            cat_header = ["Location"] + [c[:16] for c in cats]
            cat_rows = [cat_header]
            for loc, row in category_df.iterrows():
                cat_rows.append([str(loc)] + [f"{float(row[c]):.2f}" for c in cats])

            col_w = max(40, int(420 / max(len(cats), 1)))
            c_table = Table(cat_rows, colWidths=[100] + [col_w] * len(cats))
            c_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), cls.EY_DARK_SLATE),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 8),
                ('GRID', (0, 0), (-1, -1), 0.5, cls.EY_BORDER),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, cls.EY_LIGHT_GRAY]),
                ('ALIGN', (1, 0), (-1, -1), 'CENTER'),
                ('PADDING', (0, 0), (-1, -1), 5),
            ]))
            story.append(c_table)
        story.append(Spacer(1, 14))

        # ── 4. DETAILED RECOMMENDATIONS & COMPARATIVE ANALYSIS ───────────
        story.append(Paragraph("4. Location Recommendation Insights & Watchpoints", h2_style))
        for res in rank_results[:3]:
            import re
            rec_p = Paragraph(f"<b>Rank #{res.rank}: {res.location_name} (Composite: {res.total_score:.2f}/10)</b>", body_bold)
            clean_rec = res.recommendation_summary
            clean_rec = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', clean_rec)
            clean_rec = re.sub(r'\*(.*?)\*', r'<i>\1</i>', clean_rec)
            clean_rec = clean_rec.replace("\n\n", "<br/><br/>").replace("\n", "<br/>")
            # escape any unclosed brackets or entities
            rec_body = Paragraph(clean_rec, body_style)
            res_data = [[rec_p], [rec_body]]
            res_table = Table(res_data, colWidths=[520])
            res_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), cls.EY_LIGHT_GRAY),
                ('LINELEFT', (0, 0), (-1, -1), 3, cls.EY_DEEP_BLUE),
                ('PADDING', (0, 0), (-1, -1), 6),
            ]))
            story.append(res_table)
            story.append(Spacer(1, 8))

        story.append(Spacer(1, 10))

        # ── 5. DATA GOVERNANCE & SOURCE PROVENANCE ────────────────────────
        story.append(Paragraph("5. Data Governance & Provenance Statement", h2_style))
        gov_text = (
            "<b>Methodology Disclosure:</b> All scoring adheres to standardized deterministic formulas (Higher is Better, "
            "Lower is Better, and Qualitative Scale 0-10) with user-defined and sector-adaptive weight allocations summing to 100.0%. "
            "Primary reference documents include MoSPI Annual Survey of Industries (ASI Vol I 2023-24), National Industrial Classification (NIC-2025 Gazette), "
            "Central Electricity Authority (CEA) reports, and State Industrial Policy notifications. Values marked with confidence scores below 80% "
            "have been flagged for consultant field verification."
        )
        story.append(Paragraph(gov_text, body_style))
        story.append(Spacer(1, 14))

        # Footer
        footer_text = Paragraph(
            f"<font size=7 color='#94A3B8'>EY LIDSS Location Intelligence Decision Support System | Generated on {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Confidential</font>",
            ParagraphStyle('EYFooter', fontName='Helvetica', fontSize=7, alignment=1)
        )
        story.append(footer_text)

        doc.build(story)
        buffer.seek(0)
        return buffer
