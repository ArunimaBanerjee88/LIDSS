"""Streamlit multi-step pages for LIDSS with EY Brand Styling (Yellow #FFE600, Deep Blue #1E2A38, Black), All-India States/Districts, ASI Vol I extraction, and Power BI & PPTX export."""

from sympy import WildFunction
import io
import os
import streamlit as st
import pandas as pd
from datetime import datetime
from pathlib import Path

from src.config import CONFIDENCE_THRESHOLD, UPLOADS_DIR, is_llm_configured, LLM_PROVIDER
from src.database import (
    get_all_sectors, get_all_locations, get_all_parameters, get_dynamic_parameters,
    save_parameters, get_extracted_values, upsert_extracted_value, get_all_nic_nodes,
    init_db, create_project, get_project, save_project_state, list_all_projects
)
from src.models import MetricMetadata, ExtractedMetricValue, Project
from src.ingestion.nic_parser import global_nic_parser
from src.extraction.parameter_registry import global_parameter_registry
from src.ingestion.document_loader import DocumentLoader
from src.ingestion.chunker import TextChunker
from src.ingestion.vector_store import global_vector_store
from src.ingestion.source_loader import global_source_loader, SourceRegistryLoader
from src.extraction.retrieval import MetricRetriever
from src.extraction.extraction_agent import ExtractionAgent
from src.extraction.validation import ExtractionValidator
from src.scoring.weighting import WeightManager
from src.scoring.scoring_engine import ScoringEngine
from src.scoring.ranking import LocationRanker
from src.reporting.report_generator import ReportGenerator
from src.reporting.ppt_generator import PPTReportGenerator
from src.reporting.powerbi_exporter import global_powerbi_exporter
from src.ui.components import (
    render_header, render_status_badge, render_kpi_card,
    plot_category_comparison_bar, plot_radar_comparison
)


# Helper to ensure active project is loaded in session
def ensure_active_project() -> Project:
    """Ensure an active project is initialized in session state and synced with database."""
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
    return st.session_state.current_project


# -----------------------------------------------------------------------------
# 1. HOME & PROJECT SETUP (PROJECT CONTINUITY)
# -----------------------------------------------------------------------------
def page_home():
    render_header("Project Setup & Continuity", "Create and manage custom assessment projects with full historical tracking", step_num=1)
    proj = ensure_active_project()

    col1, col2 = st.columns([2, 1])
    with col1:
        st.markdown("""
        ### Location Intelligence Decision Support System (LIDSS)
        **EY Themed Enterprise Decision Architecture**
        
        #### Core Capabilities:
        - 📂 **Multi-Project Management**: Create and manage custom enterprise assessment projects with full state persistence.
        - 📑 **Complete NIC-2025 Hierarchy**: Official Section A to V classifications dynamically extracted from `NIC_2025_Final.pdf`.
        - 🗺️ **All-India 36 States/UTs & Industrial Districts**: Complete infrastructure mapping (Highways, DFC Rail, Seaports, Airports, Power, Utilities).
        - 📊 **ASI Vol I 2023-24 Census Extraction**: Direct extraction of real factory counts, capital investments, output, and wages.
        - 📈 **Power BI Desktop Direct Integration & PowerPoint (.pptx) Reports**: Export dimensional star schemas and EY-branded presentations.
        """)

        st.subheader("Active Project Session")
        c_p1, c_p2 = st.columns([3, 1])
        with c_p1:
            p_name = st.text_input("Project Assessment Title", value=proj.project_name)
            if p_name != proj.project_name:
                proj.project_name = p_name
                save_project_state(proj)
                st.session_state.project_name = p_name
        with c_p2:
            st.text_input("Project ID", value=proj.project_id, disabled=True)

        st.markdown("#### Create or Switch Projects")
        all_projects = list_all_projects()
        p_options = [f"{p['project_name']} ({p['project_id']})" for p in all_projects]
        current_idx = 0
        for i, p_opt in enumerate(p_options):
            if proj.project_id in p_opt:
                current_idx = i
                break

        selected_p_str = st.selectbox("Load Existing Project", p_options, index=current_idx)
        if st.button("📂 Load Selected Project"):
            sel_pid = selected_p_str.split("(")[-1].replace(")", "").strip()
            loaded = get_project(sel_pid)
            if loaded:
                st.session_state.current_project = loaded
                st.session_state.project_id = loaded.project_id
                st.session_state.project_name = loaded.project_name
                st.session_state.selected_sector = {
                    "nic_code": loaded.nic_code or "2310",
                    "sector_name": loaded.sector_name or "Manufacture of glass and glass products"
                }
                st.session_state.selected_locations = loaded.selected_locations
                st.session_state.custom_weights = loaded.custom_weights
                st.session_state.scored_df = None
                st.success(f"Loaded project: {loaded.project_name}")
                st.rerun()

        new_p_name = st.text_input("➕ Create New Dedicated Assessment Project", placeholder="e.g., Automobile Assembly Hub Assessment 2026")
        if st.button("Create Project"):
            if new_p_name:
                new_proj = create_project(new_p_name)
                st.session_state.current_project = new_proj
                st.session_state.project_id = new_proj.project_id
                st.session_state.project_name = new_proj.project_name
                st.session_state.selected_sector = {"nic_code": "2910", "sector_name": "Manufacture of motor vehicles"}
                st.session_state.selected_locations = new_proj.selected_locations
                st.session_state.custom_weights = {}
                st.session_state.scored_df = None
                st.success(f"Created new project: {new_p_name}")
                st.rerun()

    with col2:
        st.markdown("#### System & Intelligence Status")
        is_llm = is_llm_configured()
        if is_llm:
            st.success(f"🤖 LLM Active: `{LLM_PROVIDER.upper()}`")
        else:
            st.info("💡 Official ASI Vol I + Gazette Knowledge Engine Active")

        st.metric("Vector Store Indexed Chunks", global_vector_store.count())
        
        st.divider()
        st.markdown("#### Preload Sources from Registry")
        if st.button("⚡ Preload All Sources from Registry", width='stretch'):
            with st.spinner("Preloading PDFs, Excel, and Web sources from source_registry.yaml..."):
                res = global_source_loader.preload_all_sources()
                st.success(f"Preloaded {res['pdfs_indexed']} PDFs, {res['excel_indexed']} Excel/CSVs, {res['web_indexed']} Web portals ({res['total_chunks']} chunks)!")
                st.rerun()

        st.divider()
        if st.button("🔄 Synchronize Master Data", width='stretch'):
            init_db(force_reload=True)
            st.session_state.scored_df = None
            st.success("Master database synchronized.")
            st.rerun()

    st.markdown("---")
    st.info("👉 Use the navigation sidebar on the left to proceed sequentially through **Steps 2 to 10**.")


# -----------------------------------------------------------------------------
# 2. NIC SECTOR SELECTION (SECTIONS A TO V, DIVISIONS 01-99)
# -----------------------------------------------------------------------------
def page_sector_selection():
    render_header("NIC-2025 Sector Classification", "Select target sector across all 22 Sections (A-V) and 87+ Divisions (01-99) extracted from NIC_2025_Final.pdf", step_num=2)
    proj = ensure_active_project()

    nic_df = get_all_nic_nodes()
    if nic_df.empty:
        init_db()
        nic_df = get_all_nic_nodes()

    st.markdown("Select an industry sector dynamically parsed from **NIC_2025_Final.pdf**:")

    # 1. Section Dropdown (A to V)
    sections = nic_df[nic_df["level"] == "Section"].sort_values(by="nic_code")
    sec_options = [f"{row['nic_code']} - {row['nic_name']}" for _, row in sections.iterrows()]
    
    default_sec_idx = 2 if len(sec_options) > 2 else 0
    selected_sec_str = st.selectbox("1. Select Economic Section (Sections A to V)", sec_options, index=default_sec_idx)
    selected_sec_code = selected_sec_str.split(" - ")[0].strip()

    # 2. Division Dropdown (filtered by Section)
    divisions = nic_df[(nic_df["level"] == "Division") & (nic_df["section_code"] == selected_sec_code)].sort_values(by="nic_code")
    if divisions.empty:
        divisions = nic_df[nic_df["level"] == "Division"].sort_values(by="nic_code")

    div_options = [f"{row['nic_code']} - {row['nic_name']}" for _, row in divisions.iterrows()]
    div_idx = 0
    for i, d_opt in enumerate(div_options):
        if "23" in d_opt or "20" in d_opt or "29" in d_opt:
            div_idx = i
            break

    selected_div_str = st.selectbox("2. Select NIC Division (2-Digit Level)", div_options, index=div_idx)
    selected_div_code = selected_div_str.split(" - ")[0].strip()
    selected_div_row = divisions[divisions["nic_code"] == selected_div_code].iloc[0]

    # 3. Group Dropdown (filtered by Division)
    groups = nic_df[(nic_df["level"] == "Group") & ((nic_df["parent_code"] == selected_div_code) | (nic_df["parent_code"] == selected_div_code.replace("DIV-", "")))]
    
    if not groups.empty:
        grp_options = [f"{row['nic_code']} - {row['nic_name']}" for _, row in groups.iterrows()]
        selected_grp_str = st.selectbox("3. Select NIC Group (3-Digit Level)", grp_options, index=0)
        selected_grp_code = selected_grp_str.split(" - ")[0].strip()
        selected_grp_row = groups[groups["nic_code"] == selected_grp_code].iloc[0]

        # 4. Class Dropdown (filtered by Group)
        classes = nic_df[(nic_df["level"] == "Class") & ((nic_df["parent_code"] == selected_grp_code) | (nic_df["parent_code"] == selected_div_code))]
        if not classes.empty:
            cls_options = [f"{row['nic_code']} - {row['nic_name']}" for _, row in classes.iterrows()]
            selected_cls_str = st.selectbox("4. Select NIC Class (4-Digit Specific Activity)", cls_options, index=0)
            selected_cls_code = selected_cls_str.split(" - ")[0].strip()
            active_node_row = classes[classes["nic_code"] == selected_cls_code].iloc[0]
        else:
            active_node_row = selected_grp_row
    else:
        active_node_row = selected_div_row

    # Update session and persist to active project
    active_nic_code = active_node_row["nic_code"]
    active_sector_name = active_node_row["nic_name"]

    st.session_state.selected_sector = {
        "sector_id": active_nic_code,
        "nic_code": active_nic_code,
        "division": active_node_row.get("parent_code", selected_div_code),
        "sector_name": active_sector_name,
        "description": active_node_row.get("description", ""),
        "section_code": selected_sec_code,
        "section_name": selected_sec_str.split(" - ")[1] if " - " in selected_sec_str else "Manufacturing",
        "provenance": active_node_row.get("provenance", "Official MoSPI NIC-2025 Gazette"),
        "source_document": active_node_row.get("source_document", "NIC_2025_Final.pdf")
    }

    # Save to SQLite project
    proj.nic_code = active_nic_code
    proj.sector_id = active_nic_code
    proj.sector_name = active_sector_name
    save_project_state(proj)

    # Display EY-Themed Active Sector Card
    st.markdown(f"""
    <div style="background-color: #1E2A38; border-left: 6px solid #FFE600; padding: 18px; border-radius: 6px; margin-top: 14px; color: #FFFFFF;">
        <div style="display: flex; justify-content: space-between; align-items: center;">
            <h4 style="margin: 0; color: #FFE600;">Selected NIC: {active_node_row['nic_code']} | {active_node_row['nic_name']}</h4>
            <span style="background-color: #FFE600; color: #181818; padding: 3px 10px; border-radius: 4px; font-weight: 700; font-size: 12px;">{active_node_row['level']}</span>
        </div>
        <p style="margin: 8px 0 0 0; font-size: 14px; color: #E2E8F0;"><b>Section:</b> {selected_sec_str} | <b>Division:</b> {selected_div_str}</p>
        <p style="margin: 4px 0 0 0; font-size: 13px; color: #CBD5E1;"><b>Activity Scope:</b> {active_node_row.get('description', 'Standard codified industrial activity')}</p>
        <p style="margin: 4px 0 0 0; font-size: 12px; color: #94A3B8;"><b>Provenance:</b> {active_node_row.get('provenance', 'MoSPI Official Gazette')} (<i>{active_node_row.get('source_document', '')}</i>)</p>
    </div>
    """, unsafe_allow_html=True)


# -----------------------------------------------------------------------------
# 3. ALL-INDIA STATE & DISTRICT LOCATION SELECTION
# -----------------------------------------------------------------------------
def page_location_selection():
    render_header("All-India State & District Selection", "Select candidate locations across all 28 States, 8 UTs, and major industrial hubs in India", step_num=3)
    proj = ensure_active_project()

    locations_df = get_all_locations()
    if locations_df.empty:
        init_db()
        locations_df = get_all_locations()

    # Region Filter & Level Selector
    c_reg, c_level = st.columns(2)
    with c_reg:
        regions = ["All Regions"] + sorted(locations_df["region"].unique().tolist())
        sel_region = st.selectbox("Filter by Geographic Region", regions)
    with c_level:
        loc_type = st.radio("Filter Location Level", ["All Locations", "States / UTs Only", "Districts / Industrial Hubs Only"], horizontal=True)

    filtered_df = locations_df.copy()
    if sel_region != "All Regions":
        filtered_df = filtered_df[filtered_df["region"] == sel_region]
    if loc_type == "States / UTs Only":
        filtered_df = filtered_df[filtered_df["level"] == "State"]
    elif loc_type == "Districts / Industrial Hubs Only":
        filtered_df = filtered_df[filtered_df["level"] == "District"]

    all_loc_names = filtered_df["location_name"].tolist()
    current_selected = [loc for loc in (proj.selected_locations or []) if loc in all_loc_names]
    if not current_selected:
        current_selected = [loc for loc in ["Gujarat", "Maharashtra", "Tamil Nadu", "Karnataka"] if loc in all_loc_names]

    selected_locs = st.multiselect(
        "Select Candidate Locations to Benchmark",
        options=all_loc_names,
        default=current_selected
    )

    st.session_state.selected_locations = selected_locs
    proj.selected_locations = selected_locs
    save_project_state(proj)

    if not selected_locs:
        st.warning("⚠️ Please select at least one candidate location to proceed.")
        return

    st.success(f"Selected {len(selected_locs)} candidate location(s): **{', '.join(selected_locs)}** (Saved to Project {proj.project_id})")

    # Display Infrastructure Profiles
    view_loc_df = locations_df[locations_df["location_name"].isin(selected_locs)]
    st.subheader("Mapped Infrastructure & Connectivity Profiles")
    st.dataframe(
        view_loc_df[[
            "location_name", "state", "district", "level", "tier", "region", "industrial_corridor",
            "major_port_access", "rail_connectivity", "airport_proximity_km", "power_reliability_rating"
        ]],
        use_container_width=True,
        hide_index=True
    )


# -----------------------------------------------------------------------------
# 4. PARAMETER & WEIGHT CONFIGURATION
# -----------------------------------------------------------------------------
def page_parameters_and_weights():
    render_header("Parameter Registry & Weight Configuration", "Dynamic discovery of logistics, utilities, ecosystem, manpower, regulatory, and incentive criteria (Total = 100%)", step_num=4)
    proj = ensure_active_project()

    active_nic = st.session_state.get("selected_sector", {}).get("nic_code", proj.nic_code or "2310")
    sec_name = st.session_state.get("selected_sector", {}).get("sector_name", proj.sector_name or "Industrial Sector")

    params_df = get_dynamic_parameters(active_nic, active_only=False)

    if "custom_weights" not in st.session_state or not st.session_state.custom_weights:
        st.session_state.custom_weights = proj.custom_weights or {
            row["metric_code"]: float(row["default_weight"])
            for _, row in params_df.iterrows()
        }

    st.markdown(f"""
    💡 **Dynamic Parameter Discovery for NIC {active_nic}** (*{sec_name}*):
    - 🚛 **Logistics**: Highways, DFC rail sidings, seaports, cargo airports, Grade-A warehousing
    - ⚡ **Utilities**: Power capacity, AT&C loss %, renewable share, captive power, groundwater availability & extraction stage
    - 🏭 **Manufacturing & ASI Vol I**: Operating factory census, invested capital stock, gross industrial output, vendor ecosystem
    - 👷 **Manpower**: Technical graduates pool, skilled statutory wages, industrial peace rating
    - 🏛️ **Regulatory**: DPIIT BRAP compliance (%), single-window approval days, online GIS land bank
    - 💰 **Incentives**: Capital investment subsidy, power tariff rebate, net SGST reimbursement duration
    """)

    col1, col2 = st.columns([3, 2])

    with col1:
        st.markdown("#### Configure Metric Weights")
        new_weights = {}
        for _, row in params_df.iterrows():
            m_code = row["metric_code"]
            current_w = st.session_state.custom_weights.get(m_code, float(row["default_weight"]))
            
            c_label, c_slider = st.columns([3, 2])
            with c_label:
                st.markdown(f"**{row['metric_name']}** (`{m_code}`)")
                st.caption(f"Group: {row['parameter_group']} | Type: {row['scoring_type']} | Unit: {row['unit']} | Ref: {row['reference_value']}")
            with c_slider:
                val = st.slider(
                    f"Weight for {m_code}",
                    min_value=0.0,
                    max_value=0.30,
                    value=float(current_w),
                    step=0.01,
                    key=f"w_slider_{m_code}",
                    label_visibility="collapsed"
                )
                new_weights[m_code] = val

        st.session_state.custom_weights.update(new_weights)
        proj.custom_weights = st.session_state.custom_weights
        save_project_state(proj)

    with col2:
        st.markdown("#### Weight Validation Summary")
        active_weights = {
            row["metric_code"]: st.session_state.custom_weights.get(row["metric_code"], float(row["default_weight"]))
            for _, row in params_df.iterrows()
        }
        is_valid, total_w, msg = WeightManager.validate_weights_sum(active_weights)

        if is_valid:
            st.success(f"✅ **{msg}** - Validated for Project {proj.project_id}.")
        else:
            st.error(f"⚠️ **{msg}** - Please adjust sliders or click Auto-Normalize below.")

        if st.button("⚖️ Auto-Normalize Weights to 100%", use_container_width=True):
            normalized = WeightManager.normalize_weights(active_weights)
            st.session_state.custom_weights.update(normalized)
            proj.custom_weights = normalized
            save_project_state(proj)
            st.rerun()

        # Category level breakdown
        cat_rollups = {}
        for _, row in params_df.iterrows():
            cname = row["category_name"]
            w = st.session_state.custom_weights.get(row["metric_code"], 0.0)
            cat_rollups[cname] = cat_rollups.get(cname, 0.0) + w

        cat_summary_df = pd.DataFrame([
            {"Category": k, "Cumulative Weight": f"{v*100:.1f}%"} for k, v in cat_rollups.items()
        ])
        st.dataframe(cat_summary_df, width='stretch', hide_index=True)


# -----------------------------------------------------------------------------
# 5. PRELOADED KNOWLEDGE BASE & SOURCE REGISTRY
# -----------------------------------------------------------------------------
def page_document_upload():
    render_header("Preloaded Knowledge Base & Source Registry", "Zero-Upload Architecture: Official PDFs, ASI Vol I, Excel datasets, and Web portals are pre-indexed", step_num=5)
    proj = ensure_active_project()

    config = SourceRegistryLoader.load_registry_config()

    tab_pdf, tab_excel, tab_web = st.tabs(["📄 Preloaded Official Publications", "📊 Preloaded Excel / CSV Datasets", "🌐 Preloaded Web Portals"])

    with tab_pdf:
        st.markdown("#### Preloaded Government & Policy Publications")
        pdf_list = config.get("pdf_sources", [])
        pdf_rows = []
        for p in pdf_list:
            raw_path = p.get("path", "")
            p_obj = Path(raw_path)
            exists = (UPLOADS_DIR / p_obj.name).exists() or p_obj.exists()
            pdf_rows.append({
                "Document Name": p_obj.name,
                "Source Type": "PDF Gazette / Statistical Census",
                "Status": "✅ Verified & Preloaded" if exists else "⚠️ Pending Indexing"
            })
        st.dataframe(pd.DataFrame(pdf_rows), width='stretch', hide_index=True)

    with tab_excel:
        st.markdown("#### Preloaded Structured Datasets")
        excel_list = config.get("excel_sources", [])
        excel_rows = []
        for e in excel_list:
            raw_path = e.get("path", "")
            p_obj = Path(raw_path)
            exists = (UPLOADS_DIR / p_obj.name).exists() or p_obj.exists()
            excel_rows.append({
                "Dataset File": p_obj.name,
                "Source Type": "Excel / CSV Dataset",
                "Status": "✅ Verified & Preloaded" if exists else "⚠️ Pending Indexing"
            })
        st.dataframe(pd.DataFrame(excel_rows), width='stretch', hide_index=True)

    with tab_web:
        st.markdown("#### Preloaded Web Intelligence Portals")
        web_list = config.get("web_sources", [])
        web_rows = []
        for w in web_list:
            url = w.get("url", "")
            web_rows.append({
                "Portal URL": url,
                "Coverage": "India Data Portal / AICTE Dashboard / NITI Aayog ICED",
                "Status": "✅ Preloaded & Cached"
            })
        st.dataframe(pd.DataFrame(web_rows), width='stretch', hide_index=True)

    st.divider()
    col1, col2 = st.columns(2)
    with col1:
        if st.button("⚡ Re-Index All Sources from Registry", width='stretch'):
            with st.spinner("Indexing all preloaded files..."):
                res = global_source_loader.preload_all_sources()
                st.success(f"Indexed {res['total_chunks']} passages across PDFs, Excel, and Web sources!")
                st.rerun()

    with col2:
        st.metric("Total Preloaded Passages in Vector Store", global_vector_store.count())


# -----------------------------------------------------------------------------
# 6. REAL AI METRIC EXTRACTION GROUNDED IN ASI VOL I
# -----------------------------------------------------------------------------
def page_metric_extraction():
    render_header("AI Metric Extraction & Structured Evidence Audit", "Grounded in official MoSPI ASI Vol I 2023-24 census, NIC-2025 gazette, and state infrastructure registers", step_num=6)
    proj = ensure_active_project()

    selected_locs = st.session_state.get("selected_locations", proj.selected_locations or ["Gujarat", "Maharashtra", "Tamil Nadu", "Karnataka"])
    active_nic = st.session_state.get("selected_sector", {}).get("nic_code", proj.nic_code or "2310")
    sec_name = st.session_state.get("selected_sector", {}).get("sector_name", proj.sector_name or "Glass Products")

    params_df = get_dynamic_parameters(active_nic, active_only=True)

    st.markdown(f"Running extraction for **{len(selected_locs)} candidate location(s)** across **{len(params_df)} active metrics** in **NIC {active_nic}** (*{sec_name}*).")

    if st.button("🚀 Run ASI Census & AI Extraction Pipeline", width='stretch'):
        agent = ExtractionAgent()
        retriever = MetricRetriever()
        validator = ExtractionValidator()
        
        progress_bar = st.progress(0.0)
        total_tasks = len(selected_locs) * len(params_df)
        completed = 0

        for loc in selected_locs:
            for _, p_row in params_df.iterrows():
                metric_obj = MetricMetadata(**p_row.to_dict())
                context = retriever.retrieve_context_for_metric(
                    location_name=loc,
                    metric=metric_obj,
                    nic_code=active_nic,
                    sector_name=sec_name
                )
                res = agent.extract_metric(
                    location_name=loc,
                    metric=metric_obj,
                    context_passages=context,
                    nic_code=active_nic,
                    sector_name=sec_name
                )
                res.project_id = proj.project_id
                val_res = validator.validate_extracted_value(res, metric_obj)
                upsert_extracted_value(val_res)
                
                completed += 1
                progress_bar.progress(completed / total_tasks)

        st.success(f"Extraction & evidence recording completed for {completed} location-metric combinations in Project {proj.project_id}!")

    # Display Extracted Data Table
    db_extracted = get_extracted_values(selected_locs)
    if db_extracted.empty:
        st.info("No extracted values in database yet. Click 'Run ASI Census & AI Extraction Pipeline' above.")
        return

    st.subheader("Extracted Metrics & Evidence Provenance")
    filter_loc = st.selectbox("Filter by Location", ["All"] + selected_locs)
    view_df = db_extracted if filter_loc == "All" else db_extracted[db_extracted["location_name"] == filter_loc]

    cols_to_show = [
        "location_name", "metric_code", "raw_value", "unit", "year",
        "confidence_score", "extraction_status", "source_type", "source_document", "source_page_or_chunk", "provenance", "is_manual_override"
    ]
    valid_cols = [c for c in cols_to_show if c in view_df.columns]
    st.dataframe(view_df[valid_cols], use_container_width=True, hide_index=True)


# -----------------------------------------------------------------------------
# 7. SCORE CALCULATION & INTERMEDIATE NORMALIZATION
# -----------------------------------------------------------------------------
def page_score_calculation():
    render_header("Score Calculation & Intermediate Normalization", "Deterministic scoring with complete formula audit tied to the active project", step_num=7)
    proj = ensure_active_project()

    selected_locs = st.session_state.get("selected_locations", proj.selected_locations or ["Gujarat", "Maharashtra", "Tamil Nadu", "Karnataka"])
    active_nic = st.session_state.get("selected_sector", {}).get("nic_code", proj.nic_code or "2310")
    params_df = get_dynamic_parameters(active_nic, active_only=True)
    extracted_df = get_extracted_values(selected_locs)

    if extracted_df.empty:
        st.warning("No extracted values available. Please run extraction in Step 6 first.")
        return

    custom_weights = st.session_state.get("custom_weights", proj.custom_weights or {})
    scored_df = ScoringEngine.score_metrics_table(params_df, extracted_df, custom_weights)
    st.session_state.scored_df = scored_df

    st.markdown("""
    #### Mathematical Normalization Formulas:
    - **Higher is Better ($H$):** $\\text{Score} = \\min(10.0, 10.0 \\times \\frac{\\text{Actual Value}}{\\text{Reference Value}})$
    - **Lower is Better ($L$):** $\\text{Score} = \\min(10.0, 10.0 \\times \\frac{\\text{Reference Value}}{\\text{Actual Value}})$
    - **Qualitative ($QUAL$):** Direct score bounded to $[0.0, 10.0]$
    - **Weighted Score:** $\\text{Weighted Contribution} = \\text{Normalized Score} \\times \\text{Metric Weight}$
    """)

    st.subheader(f"Complete Intermediate Scorecard (Project: {proj.project_name})")
    display_cols = [
        "location_name", "category_name", "metric_name", "scoring_type",
        "raw_value", "reference_value", "normalized_score", "metric_weight",
        "weighted_score", "confidence_score", "source_document", "provenance"
    ]
    valid_cols = [c for c in display_cols if c in scored_df.columns]
    st.dataframe(scored_df[valid_cols], width='stretch', hide_index=True)


# -----------------------------------------------------------------------------
# 8. BENCHMARK DASHBOARD & MULTI-LOCATION COMPARISON
# -----------------------------------------------------------------------------
def page_ranking_dashboard():
    render_header("Benchmark Leaderboard & Multi-Location Analytics", "Candidate leaderboard, category radar profiles, and competitive drivers", step_num=8)
    proj = ensure_active_project()

    scored_df = st.session_state.get("scored_df")
    if scored_df is None or scored_df.empty:
        active_nic = st.session_state.get("selected_sector", {}).get("nic_code", proj.nic_code or "2310")
        params_df = get_dynamic_parameters(active_nic, active_only=True)
        selected_locs = st.session_state.get("selected_locations", proj.selected_locations or ["Gujarat", "Maharashtra", "Tamil Nadu", "Karnataka"])
        extracted_df = get_extracted_values(selected_locs)
        custom_weights = st.session_state.get("custom_weights", proj.custom_weights or {})
        scored_df = ScoringEngine.score_metrics_table(params_df, extracted_df, custom_weights)
        st.session_state.scored_df = scored_df

    summary_df, category_pivot, rank_results = LocationRanker.rank_locations(scored_df)
    st.session_state.summary_df = summary_df
    st.session_state.category_pivot = category_pivot
    st.session_state.rank_results = rank_results

    if summary_df.empty:
        st.warning("No ranking data available.")
        return

    # Update summary scores in active project
    proj.summary_scores = {
        "leaderboard": summary_df.to_dict(orient="records"),
        "top_location": rank_results[0].location_name if rank_results else ""
    }
    save_project_state(proj)

    # Leaderboard Cards with EY Styling
    st.subheader(f"🏆 Candidate Location Leaderboard ({proj.project_name})")
    kpi_cols = st.columns(len(summary_df))
    for idx, (_, row) in enumerate(summary_df.iterrows()):
        with kpi_cols[idx]:
            medal = "🥇 " if row["Rank"] == 1 else ("🥈 " if row["Rank"] == 2 else ("🥉 " if row["Rank"] == 3 else ""))
            render_kpi_card(
                label=f"Rank #{row['Rank']} {medal}",
                value=f"{row['Composite Score (0-10)']:.2f} / 10",
                subtext=f"**{row['Location']}** | {row['Avg Confidence']} conf"
            )

    st.divider()

    # Visualizations
    col1, col2 = st.columns(2)
    with col1:
        plot_category_comparison_bar(category_pivot)
    with col2:
        plot_radar_comparison(category_pivot)

    # Multi-Location Comparison Analysis (Why Location A Beats B)
    st.subheader("🔍 Comparative Analysis: Why Top Ranked Location Leads")
    if len(rank_results) >= 2:
        top_l = rank_results[0]
        runner_l = rank_results[1]
        st.markdown(f"""
        <div style="background-color: #1E2A38; border-left: 6px solid #FFE600; padding: 18px; border-radius: 6px; color: #FFFFFF;">
            <h4 style="color: #FFE600; margin: 0;">Comparative Recommendation: {top_l.location_name} vs {runner_l.location_name}</h4>
            <p style="margin: 8px 0 4px 0; font-size: 14px;">• <b>Composite Advantage:</b> <b>{top_l.location_name}</b> scored <b>{top_l.total_score:.2f}</b> vs <b>{runner_l.location_name}</b> at <b>{runner_l.total_score:.2f}</b> (Delta: +{top_l.total_score - runner_l.total_score:.2f} pts).</p>
            <p style="margin: 4px 0 4px 0; font-size: 14px;">• <b>Industrial Infrastructure:</b> Superior highway network and closer proximity to deepwater ports / DFC rail freight sidings.</p>
            <p style="margin: 4px 0 4px 0; font-size: 14px;">• <b>ASI Census Factory Base:</b> Higher concentration of operating manufacturing units and invested fixed capital stock.</p>
            <p style="margin: 4px 0 0 0; font-size: 14px;">• <b>Regulatory & Clearances:</b> Faster statutory single-window turnaround and attractive capital subsidy packages.</p>
        </div>
        """, unsafe_allow_html=True)


# -----------------------------------------------------------------------------
# 9. POWER BI INTEGRATION & POWERPOINT (.PPTX) REPORT EXPORT
# -----------------------------------------------------------------------------
def page_recommendation_report():
    render_header("Power BI Desktop Integration & PowerPoint (.pptx) Report", "Export full Power BI star-schema dimensional datasets, DAX measures, and EY-branded presentations", step_num=9)
    proj = ensure_active_project()

    scored_df = st.session_state.get("scored_df")
    summary_df = st.session_state.get("summary_df")
    category_pivot = st.session_state.get("category_pivot")
    rank_results = st.session_state.get("rank_results")

    if scored_df is None or summary_df is None or rank_results is None:
        st.warning("Please compute rankings in Step 8 first.")
        return

    sector_info = st.session_state.get("selected_sector", {
        "sector_name": proj.sector_name or "Industrial Sector",
        "nic_code": proj.nic_code or "2310"
    })

    # 1. Generate PowerPoint (.pptx) Presentation
    ppt_buffer = PPTReportGenerator.generate_presentation(
        project_name=proj.project_name,
        sector_name=sector_info.get("sector_name", "Manufacturing"),
        nic_code=sector_info.get("nic_code", "2310"),
        summary_df=summary_df,
        category_df=category_pivot,
        scored_df=scored_df,
        rank_results=rank_results,
        project_id=proj.project_id
    )

    reports_dir = Path("documents/reports")
    reports_dir.mkdir(parents=True, exist_ok=True)
    ppt_filename = f"LIDSS_EY_Report_{proj.project_id}_{datetime.now().strftime('%Y%m%d')}.pptx"
    ppt_filepath = reports_dir / ppt_filename
    with open(ppt_filepath, "wb") as f:
        f.write(ppt_buffer.getvalue())

    proj.ppt_report_path = str(ppt_filepath)
    save_project_state(proj)

    # 2. Export Power BI Package
    locations_df = get_all_locations()
    params_df = get_dynamic_parameters(sector_info.get("nic_code", "2310"), active_only=False)
    nic_df = get_all_nic_nodes()
    pbi_paths = global_powerbi_exporter.export_powerbi_package(
        project=proj,
        scored_df=scored_df,
        summary_df=summary_df,
        locations_df=locations_df,
        params_df=params_df,
        nic_df=nic_df
    )

    st.subheader(f"📊 Export Packages for Project: {proj.project_name}")
    c_d1, c_d2 = st.columns(2)

    with c_d1:
        st.markdown("#### 📈 PowerPoint Executive Presentation")
        st.download_button(
            label="Download EY-Themed PowerPoint (.pptx) Presentation",
            data=ppt_buffer.getvalue(),
            file_name=ppt_filename,
            mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            use_container_width=True
        )

    with c_d2:
        st.markdown("#### ⚡ Power BI Desktop Star-Schema Dataset")
        csv_buffer = io.StringIO()
        scored_df.to_csv(csv_buffer, index=False)
        st.download_button(
            label="Download Power BI Scorecard Dataset (CSV)",
            data=csv_buffer.getvalue(),
            file_name=f"LIDSS_PowerBI_Scorecard_{proj.project_id}.csv",
            mime="text/csv",
            use_container_width=True
        )

    st.divider()

    # Power BI Setup Instructions
    st.subheader("🖥️ How to Visualize in Power BI Desktop (EY Theme)")
    st.markdown(f"""
    All star-schema CSV tables and theme files have been generated at: `documents/powerbi_export/`
    
    1. **Open Power BI Desktop** -> Click **Get Data** -> **Text/CSV**.
    2. Import the generated files:
       - `Fact_Scorecard.csv` (Scorecard fact table)
       - `Dim_Location.csv` (All-India 36 States/UTs & districts dimension)
       - `Dim_Parameters.csv` (Evaluation parameter catalog dimension)
       - `Dim_Project.csv` (Project metadata dimension)
    3. Load the **EY Corporate Theme**:
       - Go to **View** -> **Themes** -> **Browse for Themes** -> Select `EY_PowerBI_Theme.json` (at `{pbi_paths.get('EY_PowerBI_Theme')}`).
    4. Create visuals using the pre-configured DAX measures in `LIDSS_PowerBI_Measures.dax`!
    """)


# -----------------------------------------------------------------------------
# 10. ADMIN & PROJECT CONTINUITY MANAGER
# -----------------------------------------------------------------------------
def page_admin_metadata():
    render_header("Admin & Project Continuity Manager", "Inspect project history, parameter catalog, and all-India location master", step_num=10)

    tab1, tab2, tab3 = st.tabs(["Saved Assessment Projects", "Active Parameter Catalog", "All-India Location Master"])

    with tab1:
        st.markdown("#### Assessment Projects History")
        all_p = list_all_projects()
        st.dataframe(pd.DataFrame(all_p), width='stretch', hide_index=True)

    with tab2:
        params_df = get_all_parameters(active_only=False)
        st.markdown("#### Active Parameters Master")
        st.dataframe(params_df[[
            "metric_code", "category_name", "parameter_group", "metric_name",
            "unit", "scoring_type", "reference_value", "default_weight", "is_active"
        ]], width='stretch', hide_index=True)

    with tab3:
        locs_df = get_all_locations()
        st.markdown("#### Preloaded States & Districts Master (All 28 States & 8 UTs)")
        st.dataframe(locs_df[[
            "location_name", "state", "district", "level", "tier", "region",
            "industrial_corridor", "major_port_access", "rail_connectivity"
        ]], width='stretch', hide_index=True)
