"""LIDSS (Location Intelligence Decision Support System) - EY Branded Enterprise Streamlit App."""

import streamlit as st
from pathlib import Path
import sys

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.database import init_db, list_all_projects, get_project, create_project
from src.ingestion.source_loader import global_source_loader
from src.ui.pages import (
    page_home,
    page_sector_selection,
    page_location_selection,
    page_parameters_and_weights,
    page_document_upload,
    page_metric_extraction,
    page_score_calculation,
    page_ranking_dashboard,
    page_recommendation_report,
    page_admin_metadata
)

# Set page layout & configuration with EY styling
st.set_page_config(
    page_title="EY LIDSS | Location Intelligence Decision Support",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS for EY Yellow (#FFE600), Deep Blue (#1E2A38), and Dark Slate theme
st.markdown("""
<style>
    /* Primary brand colors */
    :root {
        --ey-yellow: #FFE600;
        --ey-deep-blue: #1E2A38;
        --ey-dark-slate: #0F172A;
    }
    
    /* Buttons with EY Yellow accents */
    .stButton > button {
        background-color: #FFE600 !important;
        color: #181818 !important;
        font-weight: 700 !important;
        border: none !important;
        border-radius: 6px !important;
        transition: all 0.2s ease-in-out;
    }
    .stButton > button:hover {
        background-color: #E6CF00 !important;
        box-shadow: 0 4px 12px rgba(255, 230, 0, 0.35) !important;
    }
    
    /* Sidebar header */
    .css-1d391kg {
        background-color: #0F172A;
    }
</style>
""", unsafe_allow_html=True)

# Initialize database tables & seed data on startup
if "db_initialized" not in st.session_state:
    init_db()
    st.session_state.db_initialized = True

# Initialize session project container
if "current_project" not in st.session_state or st.session_state.current_project is None:
    all_p = list_all_projects()
    if all_p:
        proj = get_project(all_p[0]["project_id"])
    else:
        proj = create_project("Industrial Expansion Assessment 2026")
    st.session_state.current_project = proj
    st.session_state.project_id = proj.project_id
    st.session_state.project_name = proj.project_name
    st.session_state.selected_sector = {
        "nic_code": proj.nic_code or "2310",
        "sector_name": proj.sector_name or "Manufacture of glass and glass products"
    }
    st.session_state.selected_locations = proj.selected_locations or ["Gujarat", "Maharashtra", "Tamil Nadu", "Karnataka"]
    st.session_state.custom_weights = proj.custom_weights or {}

# Sidebar Header with EY Brand Styling
st.sidebar.markdown("""
<div style="background-color: #1E2A38; border-top: 4px solid #FFE600; border-radius: 6px; padding: 14px; text-align: center; margin-bottom: 12px;">
    <h2 style="margin: 0; color: #FFE600; font-weight: 800; letter-spacing: 1px;">🗺️ EY LIDSS</h2>
    <p style="margin: 4px 0 0 0; font-size: 11px; color: #CBD5E1; font-weight: 600; text-transform: uppercase;">Location Intelligence Decision Support</p>
</div>
""", unsafe_allow_html=True)

# Active Project Callout Badge
active_p = st.session_state.get("current_project")
pid_label = active_p.project_id if active_p else "PRJ-DEFAULT"
p_title = st.session_state.get('project_name', 'Assessment Project')[:28]
st.sidebar.markdown(f"""
<div style="background-color: #F8FAFC; border: 1px solid #E2E8F0; border-left: 4px solid #FFE600; padding: 10px 12px; border-radius: 4px; margin-bottom: 12px;">
    <div style="font-size: 11px; color: #64748B; font-weight: 600;">ACTIVE PROJECT</div>
    <div style="font-size: 13px; font-weight: 700; color: #1E2A38;">{p_title}</div>
    <div style="font-size: 11px; color: #0284C7; font-family: monospace;">{pid_label}</div>
</div>
""", unsafe_allow_html=True)

st.sidebar.divider()

# Navigation System Across All 10 Steps
PAGES = {
    "1. 🏠 Home & Project Setup": page_home,
    "2. 🏭 NIC Sector Classification": page_sector_selection,
    "3. 📍 All-India States & Districts": page_location_selection,
    "4. ⚖️ Parameter & Weight Registry": page_parameters_and_weights,
    "5. 📚 Preloaded Knowledge Base": page_document_upload,
    "6. 🤖 ASI Census AI Extraction": page_metric_extraction,
    "7. 🧮 Score Calculation": page_score_calculation,
    "8. 📊 Benchmark Leaderboard": page_ranking_dashboard,
    "9. 📈 Power BI & PowerPoint (.pptx)": page_recommendation_report,
    "10. ⚙️ Admin & Project Continuity": page_admin_metadata,
}

selected_page_title = st.sidebar.radio(
    "Workflow Navigation",
    options=list(PAGES.keys()),
    index=0
)

st.sidebar.divider()
st.sidebar.caption(f"**Sector**: {st.session_state.selected_sector.get('nic_code', '')} - {st.session_state.selected_sector.get('sector_name', '')[:20]}...")
st.sidebar.caption(f"**Locations**: {', '.join(st.session_state.selected_locations[:3])}{'...' if len(st.session_state.selected_locations) > 3 else ''}")

# Route to active page function
page_func = PAGES[selected_page_title]
page_func()
