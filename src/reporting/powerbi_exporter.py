"""Power BI Data Model, Star-Schema Dataset, and EY-Themed Presentation Exporter for LIDSS.

Generates complete dimensional star-schema datasets (CSV/Excel/SQLite), Power BI DAX measures,
and the official EY Brand Theme file (EY Yellow #FFE600, Deep Blue #1E2A38, Dark Charcoal #181818)
ready to open and visualize inside Power BI Desktop.
"""

import json
import os
from pathlib import Path
from typing import List, Dict, Any, Optional
import pandas as pd
from datetime import datetime

from src.config import DOCUMENTS_DIR, DATA_DIR
from src.models import Project, LocationRankResult


class PowerBIExporter:
    """Exports dimensional data models, DAX measures, and EY theme files for Power BI Desktop."""

    POWERBI_DIR = DOCUMENTS_DIR / "powerbi_export"

    EY_THEME_JSON = {
        "name": "EY Location Intelligence Theme",
        "dataColors": [
            "#FFE600",  # EY Yellow
            "#1E2A38",  # EY Deep Blue / Dark Slate
            "#0A192F",  # Navy Blue
            "#2E384D",  # Steel Blue
            "#16A34A",  # Positive Green
            "#DC2626",  # Alert Red
            "#64748B",  # Muted Slate
            "#F3F4F6"   # Neutral Light
        ],
        "background": "#FFFFFF",
        "foreground": "#181818",
        "tableAccent": "#FFE600",
        "visualStyles": {
            "*": {
                "*": {
                    "outspace": [{ "color": { "solid": { "color": "#F8FAFC" } } }],
                    "background": [{ "transparency": 0, "color": { "solid": { "color": "#FFFFFF" } } }],
                    "title": [{
                        "fontColor": { "solid": { "color": "#1E2A38" } },
                        "fontSize": 14,
                        "fontFamily": "Segoe UI Semibold"
                    }]
                }
            }
        }
    }

    DAX_MEASURES = """// ==============================================================================
// LIDSS POWER BI DAX MEASURES (EY BRANDED STRATEGIC LOCATION ASSESSMENT)
// ==============================================================================

// 1. Composite Weighted Score (0-10)
Composite Score = 
SUM(Fact_Scorecard[weighted_score])

// 2. Data Confidence Index (%)
Avg Data Confidence = 
AVERAGE(Fact_Scorecard[confidence_score]) * 100

// 3. Category Level Score Subtotals
Logistics Score = 
CALCULATE(SUM(Fact_Scorecard[weighted_score]), Dim_Parameters[category_code] = "LOG")

Utilities Score = 
CALCULATE(SUM(Fact_Scorecard[weighted_score]), Dim_Parameters[category_code] = "UTL")

Manufacturing Ecosystem Score = 
CALCULATE(SUM(Fact_Scorecard[weighted_score]), Dim_Parameters[category_code] = "MFG")

Manpower Score = 
CALCULATE(SUM(Fact_Scorecard[weighted_score]), Dim_Parameters[category_code] = "MAN")

Regulatory Score = 
CALCULATE(SUM(Fact_Scorecard[weighted_score]), Dim_Parameters[category_code] = "REG")

Incentives Score = 
CALCULATE(SUM(Fact_Scorecard[weighted_score]), Dim_Parameters[category_code] = "INC")

// 4. Dynamic Location Rank
Location Rank = 
RANKX(ALL(Dim_Location[location_name]), [Composite Score], , DESC, Dense)

// 5. Recommended Status Flag
Is Top Ranked = 
IF([Location Rank] = 1, "🥇 Top Recommendation", "Alternative Site")
"""

    @classmethod
    def export_powerbi_package(
        cls,
        project: Project,
        scored_df: pd.DataFrame,
        summary_df: pd.DataFrame,
        locations_df: pd.DataFrame,
        params_df: pd.DataFrame,
        nic_df: pd.DataFrame
    ) -> Dict[str, str]:
        """Export all Star-Schema CSVs, Power BI Theme JSON, and DAX template."""
        cls.POWERBI_DIR.mkdir(parents=True, exist_ok=True)
        paths = {}

        # 1. Dim_Project.csv
        dim_project = pd.DataFrame([{
            "project_id": project.project_id,
            "project_name": project.project_name,
            "sector_nic": project.nic_code or "2310",
            "sector_name": project.sector_name or "Manufacture of glass and glass products",
            "status": project.status,
            "created_at": project.created_at,
            "updated_at": project.updated_at
        }])
        p_proj = cls.POWERBI_DIR / "Dim_Project.csv"
        dim_project.to_csv(p_proj, index=False)
        paths["Dim_Project"] = str(p_proj)

        # 2. Dim_Location.csv
        p_loc = cls.POWERBI_DIR / "Dim_Location.csv"
        locations_df.to_csv(p_loc, index=False)
        paths["Dim_Location"] = str(p_loc)

        # 3. Dim_Parameters.csv
        p_param = cls.POWERBI_DIR / "Dim_Parameters.csv"
        params_df.to_csv(p_param, index=False)
        paths["Dim_Parameters"] = str(p_param)

        # 4. Dim_Sector_NIC.csv
        p_nic = cls.POWERBI_DIR / "Dim_Sector_NIC.csv"
        nic_df.to_csv(p_nic, index=False)
        paths["Dim_Sector_NIC"] = str(p_nic)

        # 5. Fact_Scorecard.csv
        if not scored_df.empty:
            fact_scorecard = scored_df.copy()
            fact_scorecard["project_id"] = project.project_id
            p_fact = cls.POWERBI_DIR / "Fact_Scorecard.csv"
            fact_scorecard.to_csv(p_fact, index=False)
            paths["Fact_Scorecard"] = str(p_fact)

        # 6. Fact_Leaderboard_Summary.csv
        if not summary_df.empty:
            p_sum = cls.POWERBI_DIR / "Fact_Leaderboard_Summary.csv"
            summary_df.to_csv(p_sum, index=False)
            paths["Fact_Leaderboard_Summary"] = str(p_sum)

        # 7. EY Power BI Theme JSON
        p_theme = cls.POWERBI_DIR / "EY_PowerBI_Theme.json"
        with open(p_theme, "w", encoding="utf-8") as f:
            json.dump(cls.EY_THEME_JSON, f, indent=2)
        paths["EY_PowerBI_Theme"] = str(p_theme)

        # 8. DAX Measures Script
        p_dax = cls.POWERBI_DIR / "LIDSS_PowerBI_Measures.dax"
        with open(p_dax, "w", encoding="utf-8") as f:
            f.write(cls.DAX_MEASURES)
        paths["DAX_Measures"] = str(p_dax)

        # 9. Power BI Setup Quickstart Guide
        p_guide = cls.POWERBI_DIR / "PowerBI_Setup_Guide.md"
        guide_content = f"""# LIDSS Power BI Desktop Quickstart Guide
**Project:** {project.project_name} (`{project.project_id}`)  
**Theme:** EY Executive Brand (Yellow `#FFE600`, Deep Blue `#1E2A38`, Black `#181818`)

## How to Import into Power BI Desktop:
1. Open **Power BI Desktop**.
2. Click **Get Data** -> **Text/CSV** -> Select `Fact_Scorecard.csv`, `Dim_Location.csv`, `Dim_Parameters.csv`, `Dim_Project.csv`.
3. In Model View, create relationships:
   - `Fact_Scorecard[location_name]` -> `Dim_Location[location_name]`
   - `Fact_Scorecard[metric_code]` -> `Dim_Parameters[metric_code]`
   - `Fact_Scorecard[project_id]` -> `Dim_Project[project_id]`
4. Go to **View** -> **Themes** -> **Browse for Themes** -> Select `EY_PowerBI_Theme.json`.
5. Copy DAX measures from `LIDSS_PowerBI_Measures.dax`.
"""
        with open(p_guide, "w", encoding="utf-8") as f:
            f.write(guide_content)
        paths["Setup_Guide"] = str(p_guide)

        return paths


# Global singleton
global_powerbi_exporter = PowerBIExporter()
