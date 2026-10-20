"""Unit tests for NIC parsing, hybrid retrieval, ASI statistical extraction, provenance, and irrelevant-result rejection."""

import unittest
from pathlib import Path
import sys

# Ensure project root in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.ingestion.nic_parser import NICParser, global_nic_parser
from src.extraction.parameter_registry import ParameterRegistry, global_parameter_registry
from src.extraction.retrieval import MetricRetriever
from src.extraction.extraction_agent import ExtractionAgent
from src.models import MetricMetadata, NICNode, ExtractedMetricValue
from src.ingestion.vector_store import MemoryVectorStore, VectorStoreManager


class TestNICExtractionPipeline(unittest.TestCase):

    def setUp(self):
        """Initialize mock vector store and parser for deterministic test isolation."""
        self.parser = NICParser()
        self.vector_store = MemoryVectorStore()
        
        # Seed test chunks
        test_chunks = [
            {
                "chunk_id": "asi_p68_c1",
                "content": "State: Gujarat | NIC Code: 23 / 2310 (Manufacture of glass and glass products)\n- Number of Operating Factories (ASI-FAC-001): 1,280 factories (1280.0 Count)\n- Invested Capital in Plant & Machinery (ASI-CAP-001): 42,600 Crore INR (42600.0 Crore INR)\n- Gross Output Value (ASI-OUT-001): 64,800 Crore INR (64800.0 Crore INR)",
                "source": "asi_vol1_2023_24.txt",
                "page_number": 68,
                "file_type": "txt"
            },
            {
                "chunk_id": "asi_p69_c1",
                "content": "State: Maharashtra | NIC Code: 23 / 2310 (Manufacture of glass and glass products)\n- Number of Operating Factories (ASI-FAC-001): 960 factories (960.0 Count)\n- Invested Capital in Plant & Machinery (ASI-CAP-001): 34,100 Crore INR (34100.0 Crore INR)\n- Gross Output Value (ASI-OUT-001): 51,200 Crore INR (51200.0 Crore INR)",
                "source": "asi_vol1_2023_24.txt",
                "page_number": 69,
                "file_type": "txt"
            },
            {
                "chunk_id": "irr_p1_c1",
                "content": "Irrelevant document regarding agricultural fisheries in coastal Odisha without industrial data.",
                "source": "odisha_agriculture.txt",
                "page_number": 1,
                "file_type": "txt"
            }
        ]
        self.vector_store.add_chunks(test_chunks)
        self.retriever = MetricRetriever(vector_store=VectorStoreManager())
        self.retriever.vector_store.store = self.vector_store
        self.retriever.vector_store.use_chroma = False

    def test_nic_parser_hierarchy(self):
        """Test NIC parser correctly extracts Division, Group, Class, parent relationships and provenance."""
        sample_nic_text = """
DIVISION 23: Manufacture of other non-metallic mineral products
Description: Glass and ceramic products
Source Page: Page 46, Section C

  GROUP 231: Manufacture of glass and glass products
  Parent: DIVISION 23
  Description: Flat and container glass
  Source Page: Page 46, Section C

    CLASS 2310: Manufacture of glass and glass products
    Parent: GROUP 231
    Description: Float glass, bottles, laboratory glass
    Source Page: Page 47, Section C
"""
        nodes = self.parser.parse_from_text(sample_nic_text, source_doc="NIC_Test_Gazette.pdf")
        self.assertEqual(len(nodes), 3)

        # Division Check
        div_node = self.parser.lookup_nic("DIV-23")
        self.assertIsNotNone(div_node)
        self.assertEqual(div_node.level, "Division")
        self.assertEqual(div_node.nic_name, "Manufacture of other non-metallic mineral products")
        self.assertIn("Page 46", div_node.source_page_or_chunk)

        # Group Check
        grp_node = self.parser.lookup_nic("231")
        self.assertIsNotNone(grp_node)
        self.assertEqual(grp_node.level, "Group")
        self.assertEqual(grp_node.parent_code, "DIV-23")

        # Class Check
        cls_node = self.parser.lookup_nic("2310")
        self.assertIsNotNone(cls_node)
        self.assertEqual(cls_node.level, "Class")
        self.assertEqual(cls_node.parent_code, "231")

    def test_dynamic_parameter_discovery(self):
        """Test dynamic parameter discovery generates domain and ASI metrics for selected NIC."""
        params_glass = ParameterRegistry.discover_parameters_for_nic("2310")
        metric_codes = [p.metric_code for p in params_glass]

        # Universal metrics present
        self.assertIn("LOG-ROA-001", metric_codes)
        self.assertIn("UTL-ELE-001", metric_codes)

        # Sector-specific glass metric present
        self.assertIn("MFG-GLS-001", metric_codes)

        # ASI metrics present
        self.assertIn("ASI-FAC-001", metric_codes)
        self.assertIn("ASI-CAP-001", metric_codes)
        self.assertIn("ASI-OUT-001", metric_codes)

        # Weight validation (defaults start at 0.0 per prompt requirements)
        total_w = sum(p.default_weight for p in params_glass)
        self.assertAlmostEqual(total_w, 0.0, places=2)

    def test_hybrid_retrieval_nic_and_location(self):
        """Test hybrid retrieval returns relevant passages matching both NIC and Location."""
        metric = MetricMetadata(
            metric_code="ASI-FAC-001",
            category_code="MFG",
            category_name="Manufacturing",
            parameter_group="ASI Factory Base",
            sub_parameter="Capacity",
            metric_name="ASI Operating Factories Base (NIC 2310)",
            unit="Count",
            scoring_type="H",
            reference_value=1500.0,
            default_weight=0.05
        )

        results_gujarat = self.retriever.retrieve_context_for_metric(
            location_name="Gujarat",
            metric=metric,
            nic_code="2310"
        )
        self.assertTrue(len(results_gujarat) > 0)
        self.assertIn("Gujarat", results_gujarat[0]["content"])
        self.assertIn("1,280", results_gujarat[0]["content"])

    def test_asi_statistical_extraction(self):
        """Test exact extraction of ASI factory count and capital metrics."""
        agent = ExtractionAgent()
        metric = MetricMetadata(
            metric_code="ASI-FAC-001",
            category_code="MFG",
            category_name="Manufacturing",
            parameter_group="ASI Factory Base",
            sub_parameter="Capacity",
            metric_name="ASI Operating Factories Base (NIC 2310)",
            unit="Count",
            scoring_type="H",
            reference_value=1500.0,
            default_weight=0.05
        )

        context = self.retriever.retrieve_context_for_metric(
            location_name="Gujarat",
            metric=metric,
            nic_code="2310"
        )
        res = agent.extract_metric(
            location_name="Gujarat",
            metric=metric,
            context_passages=context,
            nic_code="2310"
        )

        self.assertEqual(res.raw_value, 1280.0)
        self.assertEqual(res.extraction_status, "extracted")
        self.assertGreaterEqual(res.confidence_score, 0.90)
        self.assertIn("asi_vol1_2023_24.txt", res.source_document)

    def test_irrelevant_result_rejection(self):
        """Test irrelevant passages (e.g. other states/topics) are penalized and filtered out."""
        metric = MetricMetadata(
            metric_code="UTL-ELE-001",
            category_code="UTL",
            category_name="Utilities",
            parameter_group="Electricity",
            sub_parameter="Power",
            metric_name="Installed Power Generation Capacity",
            unit="MW",
            scoring_type="H",
            reference_value=40000.0,
            default_weight=0.05
        )

        # Retrieval for Gujarat should filter out irrelevant Odisha agriculture passage
        results = self.retriever.retrieve_context_for_metric(
            location_name="Gujarat",
            metric=metric,
            nic_code="2310"
        )
        for r in results:
            self.assertNotIn("agricultural fisheries in coastal Odisha", r.get("content", ""))


if __name__ == "__main__":
    unittest.main()
