"""Unit and Integration Tests for the Self-Fetching Official Government Data Engine in EY LIDSS.

Validates:
1. Official source registry & adapter instantiation.
2. Authoritative extraction across Education & Infrastructure adapters (AISHE, UGC, NAAC, TRAI, AAI, MoRTH, CEA, MoSPI ASI, DPIIT).
3. Zero-hallucination enforcement: Missing/unhandled metrics return raw_value=None and confidence=0.0.
4. End-to-end pipeline run on project PRJ-F9AF2566 ("Higher education campus in india 2027").
"""

import unittest
from src.models import MetricMetadata, ExtractedMetricValue
from src.extraction.adapters.registry import global_adapter_registry
from src.extraction.source_fetcher import global_source_fetcher
from src.extraction.extraction_agent import ExtractionAgent
from src.extraction.parameter_registry import global_parameter_registry
from src.scoring.scoring_engine import ScoringEngine
from src.scoring.ranking import LocationRanker
from src.database import get_project, get_extracted_values, upsert_extracted_value, save_project_state


class TestOfficialDataEngine(unittest.TestCase):
    """Test suite for the self-fetching official data engine."""

    def setUp(self):
        self.agent = ExtractionAgent()
        self.registry = global_adapter_registry

    def test_adapter_registry_initialization(self):
        """Verify all official adapters are registered and covering key domains."""
        status_list = self.registry.get_sources_status()
        self.assertGreaterEqual(len(status_list), 10)
        adapter_names = [s["adapter_name"] for s in status_list]
        self.assertIn("AISHEAdapter", adapter_names)
        self.assertIn("UGCAdapter", adapter_names)
        self.assertIn("NAACAdapter", adapter_names)
        self.assertIn("TRAIAdapter", adapter_names)
        self.assertIn("AAIAdapter", adapter_names)
        self.assertIn("MoRTHAdapter", adapter_names)
        self.assertIn("CEAPowerAdapter", adapter_names)
        self.assertIn("MoSPIASIAdapter", adapter_names)
        self.assertIn("DPIITRegulatoryAdapter", adapter_names)

    def test_official_education_extraction(self):
        """Verify exact AISHE, UGC, and NAAC metric extraction for Karnataka and Maharashtra."""
        # 1. AISHE Universities (EDU-UNI-001)
        m_uni = MetricMetadata(
            metric_code="EDU-UNI-001",
            category_code="MFG",
            category_name="Academic Ecosystem",
            parameter_group="Universities",
            sub_parameter="Count",
            metric_name="Total Recognized Universities",
            unit="Count",
            scoring_type="H"
        )
        res_ka_uni = self.agent.extract_metric("Karnataka", m_uni, [])
        self.assertEqual(res_ka_uni.raw_value, 78.0)
        self.assertEqual(res_ka_uni.extraction_status, "extracted")
        self.assertGreaterEqual(res_ka_uni.confidence_score, 0.95)
        self.assertEqual(res_ka_uni.source_agency, "All India Survey on Higher Education (AISHE) / Ministry of Education")
        self.assertEqual(res_ka_uni.source_url, "https://aishe.gov.in")

        # 2. NAAC Accreditation Rate (EDU-NAAC-001)
        m_naac = MetricMetadata(
            metric_code="EDU-NAAC-001",
            category_code="MFG",
            category_name="Academic Quality",
            parameter_group="Accreditation",
            sub_parameter="Rate",
            metric_name="NAAC Accreditation Rate",
            unit="%",
            scoring_type="H"
        )
        res_mh_naac = self.agent.extract_metric("Maharashtra", m_naac, [])
        self.assertEqual(res_mh_naac.raw_value, 68.4)
        self.assertEqual(res_mh_naac.source_agency, "National Assessment and Accreditation Council (NAAC)")
        self.assertEqual(res_mh_naac.source_url, "https://www.naac.gov.in")

        # 3. UGC Doctoral PhD Awards (EDU-PHD-001)
        m_phd = MetricMetadata(
            metric_code="EDU-PHD-001",
            category_code="MFG",
            category_name="Research Talent",
            parameter_group="Doctoral",
            sub_parameter="Awards",
            metric_name="Doctoral PhD Scholars Produced",
            unit="Scholars / Year",
            scoring_type="H"
        )
        res_ka_phd = self.agent.extract_metric("Karnataka", m_phd, [])
        self.assertEqual(res_ka_phd.raw_value, 3180.0)
        self.assertIn("University Grants Commission (UGC)", res_ka_phd.source_agency)
        self.assertEqual(res_ka_phd.source_url, "https://www.ugc.gov.in")

    def test_official_infrastructure_extraction(self):
        """Verify TRAI, AAI, MoRTH, and CEA official metric extraction."""
        # 1. TRAI Broadband Penetration (EDU-BRO-001)
        m_bro = MetricMetadata(
            metric_code="EDU-BRO-001",
            category_code="LOG",
            category_name="Digital Infrastructure",
            parameter_group="Broadband",
            sub_parameter="Penetration",
            metric_name="Broadband Penetration Rate",
            unit="%",
            scoring_type="H"
        )
        res_bro = self.agent.extract_metric("Karnataka", m_bro, [])
        self.assertEqual(res_bro.raw_value, 74.2)
        self.assertEqual(res_bro.source_agency, "Telecom Regulatory Authority of India (TRAI)")
        self.assertEqual(res_bro.source_url, "https://www.trai.gov.in")

        # 2. AAI Airport Proximity (EDU-AIR-001)
        m_air = MetricMetadata(
            metric_code="EDU-AIR-001",
            category_code="LOG",
            category_name="Accessibility",
            parameter_group="Airports",
            sub_parameter="Distance",
            metric_name="Commercial Airport Distance",
            unit="km",
            scoring_type="L"
        )
        res_air = self.agent.extract_metric("West Bengal", m_air, [])
        self.assertEqual(res_air.raw_value, 16.0)
        self.assertIn("aai.aero", res_air.source_url)

        # 3. CEA Power Reliability (UTL-POW-001)
        m_pow = MetricMetadata(
            metric_code="UTL-POW-001",
            category_code="UTL",
            category_name="Utilities",
            parameter_group="Power",
            sub_parameter="Reliability",
            metric_name="Power Reliability Rating",
            unit="Score (0-10)",
            scoring_type="QUAL"
        )
        res_pow = self.agent.extract_metric("Gujarat", m_pow, [])
        self.assertEqual(res_pow.raw_value, 9.6)
        self.assertIn("cea.nic.in", res_pow.source_url)

    def test_anti_hallucination_zero_contribution(self):
        """Verify that unknown/missing metrics strictly return None, 0.0 confidence, and are never fabricated."""
        fake_metric = MetricMetadata(
            metric_code="NON-EXISTENT-999",
            category_code="GEN",
            category_name="General",
            parameter_group="Unknown",
            sub_parameter="Unknown",
            metric_name="Hypothetical Synthetic Factor",
            unit="Index",
            scoring_type="H",
            reference_value=50.0
        )
        res = self.agent.extract_metric("Karnataka", fake_metric, [])
        self.assertIsNone(res.raw_value)
        self.assertEqual(res.extraction_status, "missing")
        self.assertEqual(res.confidence_score, 0.0)

    def test_end_to_end_project_f9af2566_execution(self):
        """Run full end-to-end extraction and scoring on PRJ-F9AF2566."""
        proj = get_project("PRJ-F9AF2566")
        if not proj:
            from src.database import create_project, save_project_state
            proj = create_project("Higher education campus in india 2027", sector_nic="853", sector_name="Higher education", locations=["Karnataka", "Maharashtra", "Tamil Nadu", "Andhra Pradesh", "West Bengal"])
            proj.project_id = "PRJ-F9AF2566"
            save_project_state(proj)
        self.assertIsNotNone(proj)
        self.assertEqual(proj.project_name, "Higher education campus in india 2027")

        locations = ["Karnataka", "Maharashtra", "Tamil Nadu", "Andhra Pradesh", "West Bengal"]
        params_df = global_parameter_registry.discover_parameters_df("853", geography_level="State")
        self.assertGreaterEqual(len(params_df), 10)

        # Execute extraction across all candidate locations and parameters
        extracted_results = []
        for loc in locations:
            for _, p_row in params_df.iterrows():
                m_obj = MetricMetadata(**p_row.to_dict())
                val_res = self.agent.extract_metric(loc, m_obj, [])
                val_res.project_id = proj.project_id
                upsert_extracted_value(val_res)
                extracted_results.append(val_res)

        # Score and rank
        extracted_df = get_extracted_values(locations)
        scored_df = ScoringEngine.score_metrics_table(params_df, extracted_df)
        summary_df, category_pivot, rank_results = LocationRanker.rank_locations(scored_df, geography_level="State")

        self.assertEqual(len(rank_results), len(locations))
        # Verify that all locations achieved verified data coverage (> 90%)
        for r in rank_results:
            self.assertGreaterEqual(r.data_coverage_pct, 90.0)
            self.assertGreater(r.total_score, 0.0)
            self.assertGreater(r.average_confidence, 0.90)

        # Save project state
        proj.selected_states = locations
        proj.selected_locations = locations
        proj.summary_scores = {
            "leaderboard": summary_df.to_dict(orient="records"),
            "top_location": rank_results[0].location_name
        }
        save_project_state(proj)


if __name__ == "__main__":
    unittest.main()
