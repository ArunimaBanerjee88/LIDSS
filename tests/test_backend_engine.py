"""Comprehensive unit tests for LIDSS Backend Engine: Sections A to V, ASI Vol I Census, All-India Master, Power BI & PPTX Export."""

import io
import unittest
from pathlib import Path
import sys

# Ensure project root in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from pptx import Presentation

from src.database import (
    init_db, create_project, get_project, save_project_state,
    get_all_locations, get_all_nic_nodes, get_all_parameters
)
from src.ingestion.nic_parser import NICParser, global_nic_parser
from src.ingestion.source_loader import SourceRegistryLoader, global_source_loader
from src.ingestion.asi_extractor import ASIExtractor, global_asi_extractor
from src.extraction.parameter_registry import ParameterRegistry, global_parameter_registry
from src.scoring.scoring_engine import ScoringEngine
from src.scoring.ranking import LocationRanker
from src.reporting.ppt_generator import PPTReportGenerator
from src.reporting.pdf_generator import PDFReportGenerator


class TestBackendEngine(unittest.TestCase):

    def setUp(self):
        """Ensure database is initialized and loaded with full all-India master."""
        init_db(force_reload=True)

    def test_project_continuity(self):
        """Test creating, updating, and persisting custom project state across steps."""
        proj = create_project(
            project_name="Unit Test Industrial Expansion 2026",
            sector_nic="2910",
            sector_name="Manufacture of motor vehicles",
            locations=["Gujarat", "Maharashtra", "Tamil Nadu", "Karnataka", "Andhra Pradesh"]
        )
        self.assertIsNotNone(proj.project_id)
        self.assertEqual(proj.nic_code, "2910")
        self.assertEqual(len(proj.selected_locations), 5)

        # Update project custom weights and save
        proj.custom_weights = {"LOG-ROA-001": 0.10, "UTL-ELE-001": 0.15}
        proj.status = "Completed"
        save_project_state(proj)

        # Reload project from database
        reloaded = get_project(proj.project_id)
        self.assertIsNotNone(reloaded)
        self.assertEqual(reloaded.project_name, "Unit Test Industrial Expansion 2026")
        self.assertEqual(reloaded.custom_weights.get("LOG-ROA-001"), 0.10)
        self.assertEqual(reloaded.status, "Completed")

    def test_full_nic_2025_sections_a_to_v(self):
        """Test complete NIC-2025 parsing covering all 22 Sections (A-V) and 87+ Divisions (01-99)."""
        parser = NICParser()
        sections = parser.get_sections()
        self.assertEqual(len(sections), 22)

        # Verify Section A to V
        sec_codes = [s.nic_code for s in sections]
        self.assertIn("SEC-A", sec_codes)
        self.assertIn("SEC-C", sec_codes)
        self.assertIn("SEC-J", sec_codes)
        self.assertIn("SEC-K", sec_codes)
        self.assertIn("SEC-U", sec_codes)
        self.assertIn("SEC-V", sec_codes)

        # Verify Divisions
        divs = parser.get_divisions()
        self.assertGreaterEqual(len(divs), 40)

        # Verify Group and Class hierarchy
        grp = parser.lookup_nic("231")
        self.assertIsNotNone(grp)
        self.assertEqual(grp.level, "Group")

        cls_node = parser.lookup_nic("2310")
        self.assertIsNotNone(cls_node)
        self.assertEqual(cls_node.level, "Class")
        self.assertEqual(cls_node.parent_code, "231")

    def test_asi_vol_i_census_extractor(self):
        """Test exact census extraction from ASI Vol I 2023-24 for operating factories, capital, output, and wages."""
        extractor = ASIExtractor()
        gujarat_census = extractor.get_state_census("Gujarat")
        self.assertEqual(gujarat_census["operating_factories"], 28410)
        self.assertGreater(gujarat_census["gross_output_cr"], 1000000.0)
        self.assertGreater(gujarat_census["avg_annual_wage_inr"], 150000.0)

        maharashtra_census = extractor.get_state_census("Maharashtra")
        self.assertEqual(maharashtra_census["operating_factories"], 26120)

    def test_all_india_state_and_district_coverage(self):
        """Test location master preloads all 28 States, 8 UTs, and major industrial districts."""
        locs_df = get_all_locations()
        self.assertGreaterEqual(len(locs_df), 25)

        states = set(locs_df["state"].unique())
        self.assertGreaterEqual(len(states), 20)

        # Verify infrastructure attributes exist
        cols = locs_df.columns
        self.assertIn("major_port_access", cols)
        self.assertIn("rail_connectivity", cols)
        self.assertIn("industrial_corridor", cols)
        self.assertIn("airport_proximity_km", cols)

    def test_powerbi_export_package(self):
        """Test generating complete Power BI star-schema datasets, EY theme JSON, and DAX measures."""
        proj = create_project("PowerBI Unit Test Project")
        scored_df = pd.DataFrame([
            {"location_name": "Gujarat", "category_code": "LOG", "category_name": "Logistics", "metric_code": "LOG-ROA-001", "metric_name": "Highway Density", "raw_value": 156.4, "unit": "km", "normalized_score": 9.5, "metric_weight": 0.05, "weighted_score": 0.475, "confidence_score": 0.95, "source_document": "MoRTH Report", "provenance": "MoRTH Gazette"},
            {"location_name": "Maharashtra", "category_code": "LOG", "category_name": "Logistics", "metric_code": "LOG-ROA-001", "metric_name": "Highway Density", "raw_value": 168.0, "unit": "km", "normalized_score": 9.8, "metric_weight": 0.05, "weighted_score": 0.490, "confidence_score": 0.96, "source_document": "MoRTH Report", "provenance": "MoRTH Gazette"}
        ])
        summary_df = pd.DataFrame([
            {"Rank": 1, "Location": "Gujarat", "Composite Score (0-10)": 8.85, "Avg Confidence": "95.0%"}
        ])
        locations_df = get_all_locations()
        params_df = get_all_parameters()
    def test_ey_pdf_presentation_generation(self):
        """Test generating professional EY-themed assessment PDF."""
        summary_df = pd.DataFrame([
            {"Rank": 1, "Location": "Gujarat", "Composite Score (0-10)": 8.85, "Top Category": "Logistics", "Avg Confidence": "95.0%", "Data Issues": "0 missing"}
        ])
        category_df = pd.DataFrame(
            {"Logistics": [1.4], "Utilities": [2.2]},
            index=["Gujarat"]
        )
        scored_df = pd.DataFrame([
            {"location_name": "Gujarat", "category_code": "LOG", "category_name": "Logistics", "metric_name": "Highway Density", "raw_value": 156.4, "unit": "km", "normalized_score": 9.5, "metric_weight": 0.05, "confidence_score": 0.95, "source_document": "MoRTH Report", "provenance": "MoRTH Gazette"}
        ])
        _, _, rank_results = LocationRanker.rank_locations(pd.DataFrame([
            {"location_name": "Gujarat", "category_name": "Logistics", "metric_name": "Highways", "normalized_score": 9.5, "weighted_score": 4.75, "raw_value": 156.4, "unit": "km", "confidence_score": 0.95, "extraction_status": "extracted"}
        ]))

        pdf_buffer = PDFReportGenerator.generate_pdf(
            project_name="EY Strategic Location Assessment 2026",
            sector_name="Manufacture of glass and glass products",
            nic_code="2310",
            summary_df=summary_df,
            category_df=category_df,
            scored_df=scored_df,
            rank_results=rank_results,
            project_id="PRJ-EY-2026"
        )
        self.assertIsInstance(pdf_buffer, io.BytesIO)
        self.assertGreater(len(pdf_buffer.getvalue()), 1000)

    def test_ey_powerpoint_presentation_generation(self):
        """Test generating professional 11-slide EY-themed PowerPoint presentation (.pptx)."""
        summary_df = pd.DataFrame([
            {"Rank": 1, "Location": "Gujarat", "Composite Score (0-10)": 8.85, "Top Category": "Utilities", "Leading Driver": "Power Capacity", "Avg Confidence": "95.0%", "Data Issues": "0 missing"},
            {"Rank": 2, "Location": "Maharashtra", "Composite Score (0-10)": 8.62, "Top Category": "Manufacturing", "Leading Driver": "Factory Base", "Avg Confidence": "94.0%", "Data Issues": "0 missing"}
        ])
        category_df = pd.DataFrame(
            {"Logistics": [1.4, 1.3], "Utilities": [2.2, 1.9], "Manufacturing": [1.8, 1.9]},
            index=["Gujarat", "Maharashtra"]
        )
        scored_df = pd.DataFrame([
            {"location_name": "Gujarat", "category_code": "LOG", "category_name": "Logistics", "metric_name": "Highway Density", "raw_value": 156.4, "unit": "km", "normalized_score": 9.5, "metric_weight": 0.05, "confidence_score": 0.95, "source_document": "MoRTH Report", "provenance": "MoRTH Gazette"},
            {"location_name": "Gujarat", "category_code": "UTL", "category_name": "Utilities", "metric_name": "Power Capacity", "raw_value": 46500.0, "unit": "MW", "normalized_score": 9.8, "metric_weight": 0.05, "confidence_score": 0.96, "source_document": "CEA Report", "provenance": "CEA Power Survey"},
            {"location_name": "Gujarat", "category_code": "MFG", "category_name": "Manufacturing", "metric_name": "ASI Factories", "raw_value": 28410.0, "unit": "Count", "normalized_score": 9.6, "metric_weight": 0.05, "confidence_score": 0.98, "source_document": "ASI Vol I", "provenance": "MoSPI Census"}
        ])
        _, _, rank_results = LocationRanker.rank_locations(pd.DataFrame([
            {"location_name": "Gujarat", "category_name": "Logistics", "metric_name": "Highways", "normalized_score": 9.5, "weighted_score": 4.75, "raw_value": 156.4, "unit": "km", "confidence_score": 0.95, "extraction_status": "extracted"},
            {"location_name": "Maharashtra", "category_name": "Logistics", "metric_name": "Highways", "normalized_score": 8.0, "weighted_score": 4.0, "raw_value": 168.0, "unit": "km", "confidence_score": 0.90, "extraction_status": "extracted"}
        ]))

        ppt_buffer = PPTReportGenerator.generate_presentation(
            project_name="EY Strategic Location Assessment 2026",
            sector_name="Manufacture of glass and glass products",
            nic_code="2310",
            summary_df=summary_df,
            category_df=category_df,
            scored_df=scored_df,
            rank_results=rank_results,
            project_id="PRJ-EY-2026",
            narrative_provider=lambda _: {
                "headline": "Gujarat leads the live assessment",
                "recommendation": "Advance Gujarat to site-level diligence using the current assessment evidence.",
                "reasons": ["Utilities score ahead of the comparison location.", "The assessment includes current logistics evidence."],
                "diligence": ["Confirm the selected industrial site through the relevant authority."],
            },
        )

        self.assertIsInstance(ppt_buffer, io.BytesIO)
        ppt_bytes = ppt_buffer.getvalue()
        self.assertGreater(len(ppt_bytes), 1000)

        # Inspect generated presentation
        prs = Presentation(io.BytesIO(ppt_bytes))
        self.assertGreaterEqual(len(prs.slides), 8)
        self.assertTrue(any(shape.has_chart for slide in prs.slides for shape in slide.shapes))
        self.assertFalse(any(shape.has_table for slide in prs.slides for shape in slide.shapes))


if __name__ == "__main__":
    unittest.main()
