"""Reusable UI components and charts for the LIDSS application with EY Brand Theme (Yellow #FFE600, Deep Blue #1E2A38)."""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from typing import Dict, List, Any, Optional

# EY Corporate Palette
EY_YELLOW = "#FFE600"
EY_DEEP_BLUE = "#1E2A38"
EY_NAVY = "#0F172A"
EY_DARK_GRAY = "#181818"
EY_ACCENT_BLUE = "#0284C7"
EY_GREEN = "#16A34A"
EY_RED = "#DC2626"


def render_header(title: str, subtitle: Optional[str] = None, step_num: Optional[int] = None):
    """Render standardized page header with EY Yellow step indicator and clean line."""
    step_str = f"Step {step_num} of 10: " if step_num else ""
    st.markdown(f"""
    <div style="padding-bottom: 8px;">
        <h2 style="color: #1E2A38; font-weight: 700; margin: 0;">{step_str}{title}</h2>
        <p style="color: #64748B; font-size: 14px; margin: 4px 0 0 0;">{subtitle or ''}</p>
    </div>
    <div style="height: 4px; width: 100%; background: linear-gradient(90deg, #FFE600 0%, #1E2A38 100%); border-radius: 2px; margin-bottom: 16px;"></div>
    """, unsafe_allow_html=True)


def render_status_badge(status: str, confidence: float = 1.0) -> str:
    """Return colored HTML status badge string."""
    status_lower = status.lower()
    if status_lower == "extracted" and confidence >= 0.80:
        return f'<span style="background-color: #dcfce7; color: #15803d; padding: 3px 8px; border-radius: 6px; font-weight: 600; font-size: 12px;">✅ Extracted ({int(confidence*100)}%)</span>'
    elif status_lower == "needs_review" or confidence < 0.80 and status_lower != "missing":
        return f'<span style="background-color: #fef9c3; color: #a16207; padding: 3px 8px; border-radius: 6px; font-weight: 600; font-size: 12px;">⚠️ Needs Review ({int(confidence*100)}%)</span>'
    elif status_lower == "ambiguous":
        return f'<span style="background-color: #ffedd5; color: #c2410c; padding: 3px 8px; border-radius: 6px; font-weight: 600; font-size: 12px;">❓ Ambiguous</span>'
    else:
        return f'<span style="background-color: #fee2e2; color: #b91c1c; padding: 3px 8px; border-radius: 6px; font-weight: 600; font-size: 12px;">❌ Missing</span>'


def render_kpi_card(label: str, value: str, subtext: str = "", delta_color: str = "normal"):
    """Render an EY-styled analytical KPI metric block."""
    st.markdown(f"""
    <div style="background-color: #1E2A38; border-top: 4px solid #FFE600; border-radius: 8px; padding: 16px 20px; margin-bottom: 14px; box-shadow: 0 2px 6px rgba(0,0,0,0.08);">
        <div style="font-size: 13px; color: #FFE600; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px;">{label}</div>
        <div style="font-size: 26px; font-weight: 800; color: #FFFFFF; margin-top: 4px;">{value}</div>
        <div style="font-size: 12px; color: #CBD5E1; margin-top: 4px;">{subtext}</div>
    </div>
    """, unsafe_allow_html=True)


def plot_category_comparison_bar(category_df: pd.DataFrame):
    """Plot grouped bar chart comparing candidate locations across categories with EY colors."""
    if category_df.empty:
        st.info("No category scoring data available to visualize.")
        return

    melted_df = category_df.reset_index().melt(
        id_vars=["location_name"],
        var_name="Category",
        value_name="Score"
    )

    ey_colors = ["#FFE600", "#1E2A38", "#0284C7", "#16A34A", "#9333EA", "#E11D48", "#F59E0B"]

    fig = px.bar(
        melted_df,
        x="location_name",
        y="Score",
        color="Category",
        barmode="group",
        title="Category Performance Benchmark Across Candidate Locations",
        labels={"location_name": "Candidate Location", "Score": "Weighted Category Score"},
        color_discrete_sequence=ey_colors
    )
    fig.update_layout(
        xaxis_title="",
        yaxis_title="Weighted Score Contribution",
        legend_title="Evaluation Dimension",
        margin=dict(l=20, r=20, t=40, b=20),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
    )
    st.plotly_chart(fig, use_container_width=True)


def plot_radar_comparison(category_df: pd.DataFrame):
    """Plot radar/spider chart for multi-dimensional location profiles with EY palette."""
    if category_df.empty or len(category_df) < 2:
        return

    categories = list(category_df.columns)
    fig = go.Figure()

    colors = ["#FFE600", "#1E2A38", "#0284C7", "#16A34A"]

    for idx, loc in enumerate(category_df.index):
        values = list(category_df.loc[loc].values)
        values.append(values[0])
        fig.add_trace(go.Scatterpolar(
            r=values,
            theta=categories + [categories[0]],
            fill='toself',
            name=loc,
            line=dict(color=colors[idx % len(colors)], width=2.5)
        ))

    fig.update_layout(
        polar=dict(
            radialaxis=dict(
                visible=True,
                range=[0, max(category_df.max().max() * 1.2, 2.0)]
            )
        ),
        showlegend=True,
        title="Multi-Dimensional Radar Profile Benchmark",
        margin=dict(l=40, r=40, t=40, b=40)
    )
    st.plotly_chart(fig, use_container_width=True)
