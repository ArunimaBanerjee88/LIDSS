"""Live-data PowerPoint export for the location assessment.

The deck has no template-bound slide numbers, static locations, or placeholder
metrics. Every displayed score, metric, source and recommendation context comes
from the assessment passed to :meth:`generate_presentation`.
"""
from __future__ import annotations

import io
import json
from datetime import datetime
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

import numpy as np
import pandas as pd
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

from src.ai_intelligence.ollama_service import ask_local_llm
from src.models import LocationRankResult


NarrativeProvider = Callable[[str], Dict[str, Any]]


class PPTReportGenerator:
    """Create a business pitch deck from the current, already-scored assessment."""

    NAVY = RGBColor(14, 30, 54)
    BLUE = RGBColor(35, 96, 155)
    TEAL = RGBColor(28, 145, 151)
    GOLD = RGBColor(230, 170, 35)
    INK = RGBColor(28, 40, 55)
    MUTED = RGBColor(91, 108, 128)
    PALE = RGBColor(243, 247, 251)
    LINE = RGBColor(215, 224, 234)
    WHITE = RGBColor(255, 255, 255)
    LOCATION_COLORS = [
        RGBColor(35, 96, 155), RGBColor(28, 145, 151), RGBColor(230, 170, 35),
        RGBColor(121, 82, 179), RGBColor(196, 95, 91), RGBColor(72, 125, 91),
    ]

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
        project_id: Optional[str] = None,
        narrative_provider: Optional[NarrativeProvider] = None,
    ) -> io.BytesIO:
        """Return a data-grounded, editable PowerPoint.

        ``narrative_provider`` is injectable for tests. In production it calls
        the configured local Qwen model and never substitutes invented prose.
        """
        data = cls._prepare_data(summary_df, category_df, scored_df, rank_results)
        if not data["locations"] or data["scored"].empty:
            raise ValueError("A PowerPoint can be generated only after live extraction and scoring produce assessment data.")

        narrative = cls._get_qwen_narrative(data, project_name, sector_name, nic_code, narrative_provider)
        prs = Presentation()
        prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)

        cls._add_cover(prs, project_name, sector_name, nic_code, project_id, data)
        cls._add_executive_summary(prs, sector_name, data, narrative)
        cls._add_ranking_slide(prs, data)
        cls._add_category_slide(prs, data)
        cls._add_driver_slide(prs, data)
        for title, keywords in (
            ("Port, airport and road comparison", ("port", "airport", "air", "road", "highway", "freight", "container")),
            ("Utilities and operating infrastructure", ("power", "electric", "water", "warehouse", "utility", "gas")),
        ):
            subset = cls._keyword_rows(data["scored"], keywords)
            if not subset.empty:
                cls._add_metric_section(prs, title, subset, data["locations"])
        for category, category_rows in data["scored"].groupby("category_name", sort=True):
            cls._add_category_metric_slides(prs, str(category), category_rows, data["locations"])
        cls._add_evidence_slide(prs, data)
        cls._add_recommendation_slide(prs, data, narrative)
        for slide in prs.slides:
            cls._add_fade_transition(slide)

        output = io.BytesIO()
        prs.save(output)
        output.seek(0)
        return output

    @classmethod
    def _prepare_data(cls, summary_df, category_df, scored_df, rank_results) -> Dict[str, Any]:
        ranked = sorted(rank_results or [], key=lambda item: item.rank)
        locations = [str(item.location_name) for item in ranked if str(item.location_name).strip()]
        if not locations and "Location" in summary_df.columns:
            locations = [str(value) for value in summary_df["Location"].dropna().tolist()]
        if not locations and "location_name" in scored_df.columns:
            locations = [str(value) for value in scored_df["location_name"].dropna().unique().tolist()]

        scored = scored_df.copy()
        required = {"location_name", "metric_name", "category_name", "raw_value", "normalized_score"}
        missing = required.difference(scored.columns)
        if missing:
            raise ValueError(f"The scored assessment is missing required columns: {', '.join(sorted(missing))}")
        scored = scored[scored["location_name"].astype(str).isin(locations)].copy()
        scored = scored[scored["raw_value"].notna()].copy()
        if "extraction_status" in scored.columns:
            scored = scored[~scored["extraction_status"].astype(str).str.lower().isin(["missing", "not_applicable"])]
        scored["normalized_score"] = pd.to_numeric(scored["normalized_score"], errors="coerce")
        scored = scored.dropna(subset=["normalized_score"])
        scored = scored.drop_duplicates(subset=["location_name", "metric_name"], keep="last")

        category = category_df.copy()
        if category.empty:
            category = scored.pivot_table(index="location_name", columns="category_name", values="weighted_score", aggfunc="sum", fill_value=0.0)
        category = category.reindex(locations)
        category = category.apply(pd.to_numeric, errors="coerce")

        ranking = []
        for index, name in enumerate(locations):
            matching = next((item for item in ranked if item.location_name == name), None)
            score = cls._number(getattr(matching, "total_score", None)) if matching else None
            if score is None and not summary_df.empty and "Location" in summary_df.columns:
                row = summary_df[summary_df["Location"].astype(str) == name]
                if not row.empty:
                    score = cls._number(row.iloc[0].get("Composite Score (0-10)", row.iloc[0].get("total_score")))
            if score is not None:
                ranking.append({"location": name, "score": score, "rank": index + 1})
        ranking.sort(key=lambda item: item["score"], reverse=True)
        if ranking:
            locations = [item["location"] for item in ranking] + [name for name in locations if name not in {item["location"] for item in ranking}]
            category = category.reindex(locations)
        return {"locations": locations, "scored": scored, "category": category, "ranking": ranking}

    @staticmethod
    def _number(value: Any) -> Optional[float]:
        try:
            result = float(value)
            return result if np.isfinite(result) else None
        except (TypeError, ValueError):
            return None

    @classmethod
    def _get_qwen_narrative(cls, data, project_name, sector_name, nic_code, provider):
        winner = data["ranking"][0] if data["ranking"] else {"location": data["locations"][0], "score": None}
        context = {
            "project_name": project_name, "industry": sector_name, "nic_code": nic_code,
            "ranking": data["ranking"], "category_scores": data["category"].round(3).to_dict(orient="index"),
            "available_metric_names": sorted(data["scored"]["metric_name"].astype(str).unique().tolist()), "winner": winner["location"],
        }
        prompt = (
            "Write concise, evidence-led business pitch-deck copy from the assessment JSON below. "
            "Use only the supplied locations, scores, category names and metric names. "
            "Do not add facts, links, estimates, years, units or numerical values. "
            "Return JSON with headline (string, maximum 16 words), recommendation (string, maximum 55 words), "
            "reasons (array of 2 to 4 strings, maximum 20 words each), and diligence (array of 1 to 3 strings, maximum 20 words each). "
            "Avoid marketing language.\nASSESSMENT:\n" + json.dumps(context, default=str)
        )
        if provider is not None:
            result = provider(prompt)
        else:
            raw = ask_local_llm(prompt, response_schema={
                "type": "object", "properties": {
                    "headline": {"type": "string"}, "recommendation": {"type": "string"},
                    "reasons": {"type": "array", "items": {"type": "string"}},
                    "diligence": {"type": "array", "items": {"type": "string"}},
                }, "required": ["headline", "recommendation", "reasons", "diligence"], "additionalProperties": False,
            }, caller="PPT Generator")
            result = json.loads(raw)
        if not isinstance(result, dict):
            raise RuntimeError("Qwen returned an invalid PPT narrative.")
        return {
            "headline": cls._clean_text(result.get("headline"), 110),
            "recommendation": cls._clean_text(result.get("recommendation"), 380),
            "reasons": cls._clean_text_list(result.get("reasons"), 4, 150),
            "diligence": cls._clean_text_list(result.get("diligence"), 3, 150),
        }

    @staticmethod
    def _clean_text(value: Any, limit: int) -> str:
        text = " ".join(str(value or "").split())
        if not text:
            raise RuntimeError("Qwen returned incomplete PPT narrative content.")
        return text[:limit]

    @classmethod
    def _clean_text_list(cls, value: Any, maximum: int, limit: int) -> List[str]:
        if not isinstance(value, list):
            raise RuntimeError("Qwen returned incomplete PPT narrative content.")
        cleaned = [cls._clean_text(item, limit) for item in value[:maximum]]
        if not cleaned:
            raise RuntimeError("Qwen returned incomplete PPT narrative content.")
        return cleaned

    @classmethod
    def _add_cover(cls, prs, project_name, sector_name, nic_code, project_id, data):
        slide = cls._new_slide(prs, dark=True)
        cls._add_text(slide, 0.75, 0.62, 8.6, 0.28, "LOCATION ASSESSMENT", 12, cls.GOLD, bold=True)
        cls._add_text(slide, 0.75, 1.35, 7.6, 1.55, project_name, 34, cls.WHITE, bold=True)
        cls._add_text(slide, 0.75, 3.05, 7.7, 0.8, f"{sector_name}\nNIC {nic_code}", 18, RGBColor(208, 221, 236))
        metadata = [item for item in (project_id, datetime.now().strftime("%d %b %Y")) if item]
        cls._add_text(slide, 0.75, 5.85, 7.0, 0.4, " | ".join(metadata), 11, RGBColor(171, 190, 211))
        cls._add_text(slide, 0.75, 6.35, 8.5, 0.35, f"Live assessment across {len(data['locations'])} selected location(s)", 13, cls.WHITE)
        x = 9.0
        for idx, item in enumerate(data["ranking"][:6]):
            height = 0.72 + (max(item["score"], 0) / 10.0) * 2.8
            shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x + idx * 0.55), Inches(5.4 - height), Inches(0.35), Inches(height))
            shape.fill.solid(); shape.fill.fore_color.rgb = cls.LOCATION_COLORS[idx % len(cls.LOCATION_COLORS)]; shape.line.fill.background()
            cls._add_text(slide, x + idx * 0.55 - 0.12, 5.55, 0.65, 0.65, item["location"], 8, cls.WHITE, align=PP_ALIGN.CENTER, rotate=270)

    @classmethod
    def _add_executive_summary(cls, prs, sector_name, data, narrative):
        slide = cls._new_slide(prs)
        winner = data["ranking"][0] if data["ranking"] else None
        cls._header(slide, narrative["headline"], f"Qwen-written summary grounded in the current {sector_name} assessment")
        cls._add_text(slide, 0.7, 1.52, 7.25, 1.15, narrative["recommendation"], 18, cls.INK)
        cls._card(slide, 8.35, 1.3, 4.15, 1.7, title="Recommended location")
        cls._add_text(slide, 8.65, 1.98, 3.55, 0.35, winner["location"] if winner else "", 24, cls.NAVY, bold=True)
        if winner and winner["score"] is not None:
            cls._add_text(slide, 8.65, 2.42, 3.2, 0.28, f"Composite score: {winner['score']:.2f} / 10", 12, cls.TEAL, bold=True)
        cls._card(slide, 0.7, 3.25, 5.75, 2.95, title="Why the leading location ranks first")
        cls._bullet_text(slide, 1.0, 3.92, 5.15, 1.95, narrative["reasons"], 15, cls.INK)
        cls._card(slide, 6.75, 3.25, 5.75, 2.95, title="Diligence before final site selection")
        cls._bullet_text(slide, 7.05, 3.92, 5.15, 1.95, narrative["diligence"], 15, cls.INK)

    @classmethod
    def _add_ranking_slide(cls, prs, data):
        slide = cls._new_slide(prs)
        cls._header(slide, "Location ranking", "Composite score calculated from the current extracted and scored parameters")
        if not data["ranking"]: return
        cls._add_bar_chart(slide, 0.7, 1.45, 8.2, 4.9, [x["location"] for x in data["ranking"]], [x["score"] for x in data["ranking"]], "Composite score", maximum=10)
        lead = data["ranking"][0]
        cls._card(slide, 9.3, 1.65, 3.25, 1.45, title="Rank 1")
        cls._add_text(slide, 9.6, 2.25, 2.65, 0.35, lead["location"], 19, cls.NAVY, bold=True)
        if len(data["ranking"]) > 1:
            margin = lead["score"] - data["ranking"][1]["score"]
            cls._card(slide, 9.3, 3.4, 3.25, 1.45, title="Lead over rank 2")
            cls._add_text(slide, 9.6, 4.05, 2.65, 0.35, f"{margin:.2f} points", 23, cls.TEAL, bold=True)
        cls._add_text(slide, 9.35, 5.35, 3.0, 0.6, "Scores are comparative outputs, not a substitute for site due diligence.", 11, cls.MUTED)

    @classmethod
    def _add_category_slide(cls, prs, data):
        slide = cls._new_slide(prs)
        cls._header(slide, "Category comparison by location", "Each category total contributes to the live ranking")
        category = data["category"]
        if category.empty: return
        chart = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(0.7), Inches(1.38), Inches(11.95), Inches(5.35), cls._chart_data(category.columns.tolist(), {name: category.loc[name].tolist() for name in category.index})).chart
        cls._style_chart(chart, legend=True); chart.value_axis.minimum_scale = 0

    @classmethod
    def _add_driver_slide(cls, prs, data):
        if len(data["locations"]) < 2: return
        winner, comparison = data["locations"][:2]
        pivot = data["scored"].pivot_table(index="metric_name", columns="location_name", values="normalized_score", aggfunc="mean")
        if winner not in pivot.columns or comparison not in pivot.columns: return
        delta = (pivot[winner] - pivot[comparison]).dropna().sort_values(ascending=False).head(8)
        if delta.empty: return
        slide = cls._new_slide(prs)
        cls._header(slide, f"What separates {winner} from {comparison}", "Largest differences in normalized parameter score")
        cls._add_bar_chart(slide, 0.7, 1.45, 8.45, 4.95, delta.index.tolist(), delta.tolist(), f"Score difference: {winner} minus {comparison}", horizontal=True)
        cls._card(slide, 9.55, 1.7, 2.8, 3.5, title="How to read this")
        cls._add_text(slide, 9.85, 2.35, 2.2, 2.25, "Positive values favour the highest-ranked location. Each bar compares the same extracted parameter across the two locations.", 14, cls.INK)

    @classmethod
    def _add_metric_section(cls, prs, title, rows, locations):
        unique = rows["metric_name"].astype(str).drop_duplicates().tolist()[:6]
        if not unique: return
        slide = cls._new_slide(prs)
        cls._header(slide, title, "Selected live parameters with scores and source-backed extracted values")
        section = rows[rows["metric_name"].isin(unique)]
        cls._add_metric_score_chart(slide, section, locations, 0.7, 1.4, 7.35, 4.95)
        cls._card(slide, 8.35, 1.4, 4.15, 4.95, title="Extracted values")
        cls._metric_value_list(slide, section, locations, 8.65, 2.05, 3.55, 3.95, limit=6)

    @classmethod
    def _add_category_metric_slides(cls, prs, category, rows, locations):
        metric_names = rows["metric_name"].astype(str).drop_duplicates().tolist()
        for start in range(0, len(metric_names), 6):
            names = metric_names[start:start + 6]
            slide = cls._new_slide(prs)
            suffix = "" if len(metric_names) <= 6 else f" ({start // 6 + 1})"
            cls._header(slide, f"{category}: parameter comparison{suffix}", "Normalized scores and the actual values currently extracted for each location")
            section = rows[rows["metric_name"].isin(names)]
            cls._add_metric_score_chart(slide, section, locations, 0.7, 1.4, 7.35, 4.95)
            cls._card(slide, 8.35, 1.4, 4.15, 4.95, title="Actual extracted values")
            cls._metric_value_list(slide, section, locations, 8.65, 2.05, 3.55, 3.95, limit=6)

    @classmethod
    def _add_evidence_slide(cls, prs, data):
        slide = cls._new_slide(prs); scored = data["scored"]
        source_column = next((col for col in ("source_url", "source_link", "url", "source_document", "source_name", "provenance") if col in scored.columns), None)
        cls._header(slide, "Evidence coverage", "Only parameters with a current extracted value appear in this deck")
        counts = scored.groupby("location_name")["metric_name"].nunique().reindex(data["locations"]).fillna(0)
        cls._add_bar_chart(slide, 0.7, 1.45, 5.6, 4.8, counts.index.tolist(), counts.tolist(), "Extracted parameters", maximum=None)
        cls._card(slide, 6.7, 1.45, 5.85, 4.8, title="Source records used by the assessment")
        values = [] if source_column is None else [str(value).strip() for value in scored[source_column].dropna().tolist() if str(value).strip()]
        unique = list(dict.fromkeys(values))[:10]
        cls._bullet_text(slide, 7.0, 2.12, 5.15, 3.75, unique or ["No source label was provided with the extracted values."], 12, cls.INK)

    @classmethod
    def _add_recommendation_slide(cls, prs, data, narrative):
        slide = cls._new_slide(prs, dark=True)
        winner = data["ranking"][0]["location"] if data["ranking"] else data["locations"][0]
        cls._add_text(slide, 0.75, 0.7, 8.4, 0.35, "RECOMMENDATION", 12, cls.GOLD, bold=True)
        cls._add_text(slide, 0.75, 1.25, 10.8, 0.8, f"Proceed to site-level diligence in {winner}", 30, cls.WHITE, bold=True)
        cls._add_text(slide, 0.75, 2.25, 8.4, 0.85, narrative["recommendation"], 17, RGBColor(219, 230, 241))
        cls._add_text(slide, 0.75, 3.55, 4.0, 0.3, "Qwen evidence-led rationale", 13, cls.GOLD, bold=True)
        cls._bullet_text(slide, 0.75, 4.0, 5.85, 1.85, narrative["reasons"], 15, cls.WHITE)
        cls._add_text(slide, 7.0, 3.55, 4.6, 0.3, "Before commitment", 13, cls.GOLD, bold=True)
        cls._bullet_text(slide, 7.0, 4.0, 5.35, 1.85, narrative["diligence"], 15, cls.WHITE)
        cls._add_text(slide, 0.75, 6.82, 11.6, 0.25, "The deck reflects the data available at the time of export. Re-run extraction before a final investment decision.", 10, RGBColor(171, 190, 211))

    @classmethod
    def _keyword_rows(cls, frame, words: Sequence[str]):
        categories = frame.get("category_name", pd.Series("", index=frame.index))
        haystack = (frame["metric_name"].astype(str) + " " + categories.astype(str)).str.lower()
        return frame[haystack.str.contains("|".join(words), regex=True, na=False)].copy()

    @classmethod
    def _add_metric_score_chart(cls, slide, rows, locations, x, y, w, h):
        pivot = rows.pivot_table(index="metric_name", columns="location_name", values="normalized_score", aggfunc="mean").reindex(columns=locations)
        cls._add_clustered_chart(slide, x, y, w, h, pivot.index.tolist(), {name: pivot[name].tolist() for name in pivot.columns}, maximum=10)

    @classmethod
    def _metric_value_list(cls, slide, rows, locations, x, y, w, h, limit):
        tf = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
        tf.clear(); tf.word_wrap = True; tf.margin_left = tf.margin_right = 0
        for idx, metric in enumerate(rows["metric_name"].astype(str).drop_duplicates().tolist()[:limit]):
            values = []
            for location in locations:
                match = rows[(rows["metric_name"].astype(str) == metric) & (rows["location_name"].astype(str) == location)]
                if not match.empty:
                    row = match.iloc[-1]; unit = str(row.get("unit") or "").strip()
                    values.append(f"{location}: {cls._format_value(row.get('raw_value'))}{(' ' + unit) if unit else ''}")
            paragraph = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
            paragraph.text = f"{metric}\n" + "; ".join(values)
            paragraph.font.name = "Arial"; paragraph.font.size = Pt(10.5); paragraph.font.color.rgb = cls.INK; paragraph.space_after = Pt(7)

    @staticmethod
    def _format_value(value: Any) -> str:
        number = PPTReportGenerator._number(value)
        return str(value) if number is None else f"{number:,.2f}".rstrip("0").rstrip(".")

    @classmethod
    def _new_slide(cls, prs, dark=False):
        slide = prs.slides.add_slide(prs.slide_layouts[6]); background = slide.background.fill
        background.solid(); background.fore_color.rgb = cls.NAVY if dark else cls.WHITE
        if not dark:
            rule = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.08))
            rule.fill.solid(); rule.fill.fore_color.rgb = cls.GOLD; rule.line.fill.background()
        return slide

    @classmethod
    def _header(cls, slide, title, subtitle):
        cls._add_text(slide, 0.7, 0.42, 11.9, 0.47, title, 26, cls.NAVY, bold=True)
        cls._add_text(slide, 0.7, 0.95, 11.9, 0.28, subtitle, 11, cls.MUTED)

    @classmethod
    def _card(cls, slide, x, y, w, h, title=None):
        shadow = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x + 0.05), Inches(y + 0.07), Inches(w), Inches(h))
        shadow.fill.solid(); shadow.fill.fore_color.rgb = RGBColor(230, 235, 242); shadow.line.fill.background()
        shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        shape.fill.solid(); shape.fill.fore_color.rgb = cls.PALE; shape.line.color.rgb = cls.LINE
        if title: cls._add_text(slide, x + 0.3, y + 0.25, w - 0.6, 0.25, title, 11, cls.MUTED, bold=True)
        return shape

    @classmethod
    def _add_text(cls, slide, x, y, w, h, text, size, color, bold=False, align=None, rotate=None):
        box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        if rotate is not None: box.rotation = rotate
        tf = box.text_frame; tf.clear(); tf.word_wrap = True; tf.margin_left = tf.margin_right = 0; tf.vertical_anchor = MSO_ANCHOR.TOP
        paragraph = tf.paragraphs[0]; paragraph.text = str(text); paragraph.font.name = "Arial"; paragraph.font.size = Pt(size); paragraph.font.bold = bold; paragraph.font.color.rgb = color
        if align is not None: paragraph.alignment = align
        return box

    @classmethod
    def _bullet_text(cls, slide, x, y, w, h, values: Iterable[str], size, color):
        tf = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
        tf.clear(); tf.word_wrap = True; tf.margin_left = tf.margin_right = 0
        for idx, value in enumerate(values):
            paragraph = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
            paragraph.text = "• " + str(value); paragraph.font.name = "Arial"; paragraph.font.size = Pt(size); paragraph.font.color.rgb = color; paragraph.space_after = Pt(10)

    @staticmethod
    def _chart_data(categories, series):
        data = CategoryChartData(); data.categories = list(categories)
        for name, values in series.items(): data.add_series(str(name), [float(value) if pd.notna(value) else None for value in values])
        return data

    @classmethod
    def _add_bar_chart(cls, slide, x, y, w, h, categories, values, series_name, maximum=None, horizontal=False):
        chart_type = XL_CHART_TYPE.BAR_CLUSTERED if horizontal else XL_CHART_TYPE.COLUMN_CLUSTERED
        chart = slide.shapes.add_chart(chart_type, Inches(x), Inches(y), Inches(w), Inches(h), cls._chart_data(categories, {series_name: values})).chart
        cls._style_chart(chart, legend=False); chart.value_axis.minimum_scale = 0
        if maximum is not None: chart.value_axis.maximum_scale = maximum
        plot = chart.plots[0]
        plot.has_data_labels = True
        plot.data_labels.number_format = "0.00"
        plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
        chart.series[0].format.fill.solid(); chart.series[0].format.fill.fore_color.rgb = cls.TEAL
        return chart

    @classmethod
    def _add_clustered_chart(cls, slide, x, y, w, h, categories, series, maximum=None):
        chart = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(x), Inches(y), Inches(w), Inches(h), cls._chart_data(categories, series)).chart
        cls._style_chart(chart, legend=True); chart.value_axis.minimum_scale = 0
        if maximum is not None: chart.value_axis.maximum_scale = maximum
        for index, item in enumerate(chart.series):
            item.format.fill.solid(); item.format.fill.fore_color.rgb = cls.LOCATION_COLORS[index % len(cls.LOCATION_COLORS)]
        return chart

    @classmethod
    def _style_chart(cls, chart, legend):
        chart.has_title = False; chart.has_legend = legend
        if legend: chart.legend.position = XL_LEGEND_POSITION.BOTTOM; chart.legend.include_in_layout = False
        chart.category_axis.tick_labels.font.size = Pt(9); chart.category_axis.tick_labels.font.name = "Arial"
        chart.value_axis.tick_labels.font.size = Pt(9); chart.value_axis.tick_labels.font.name = "Arial"
        chart.value_axis.major_gridlines.format.line.color.rgb = cls.LINE

    @staticmethod
    def _add_fade_transition(slide):
        transition = OxmlElement("p:transition"); transition.set("spd", "med"); transition.append(OxmlElement("p:fade"))
        slide._element.insert(-1, transition)
