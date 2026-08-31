#Search Engine for NIC + Metric + Location Context Retrieval
"""Hybrid NIC-Aware Information Retrieval Engine.

Queries ASI Vol I 2023–24, official NIC standards, and all uploaded user/web documents
using NIC code + parameter keywords + location with relevance scoring and irrelevant-result rejection.
"""

from typing import List, Dict, Any, Optional
import re
from pathlib import Path
from src.ingestion.vector_store import VectorStoreManager, global_vector_store
from src.ingestion.document_loader import DocumentLoader
from src.ingestion.chunker import TextChunker
from src.models import MetricMetadata


class MetricRetriever:
    """Hybrid NIC-aware retrieval engine that retrieves and filters context passages."""

    def __init__(self, vector_store: Optional[VectorStoreManager] = None):
        self.vector_store = vector_store or global_vector_store
        self._ensure_reference_docs_indexed()

    def _ensure_reference_docs_indexed(self):
        """Index bundled ASI Vol I and NIC extract documents if vector store is empty."""
        if self.vector_store.count() == 0:
            chunker = TextChunker(chunk_size=500, chunk_overlap=80)
            sample_paths = [
                Path("documents/sample_pdfs/asi_vol1_2023_24.txt"),
                Path("documents/sample_pdfs/nic_2008_official_extract.txt"),
                Path("documents/sample_pdfs/gujarat_industrial_profile.txt")
            ]
            all_chunks = []
            for p in sample_paths:
                if p.exists():
                    docs = DocumentLoader.load_file(p)
                    chunks = chunker.chunk_documents(docs)
                    all_chunks.extend(chunks)
            if all_chunks:
                self.vector_store.add_chunks(all_chunks)

    def retrieve_context_for_metric(
        self,
        location_name: str,
        metric: MetricMetadata,
        nic_code: Optional[str] = None,
        sector_name: Optional[str] = None,
        top_k: int = 5,
        min_relevance_score: float = 0.05
    ) -> List[Dict[str, Any]]:
        """Retrieve relevant context chunks with hybrid keyword + NIC + location matching and irrelevant result rejection."""
        norm_nic = (nic_code or "").replace("DIV-", "").strip()
        
        # 1. Build prioritized search queries
        queries = []
        
        # Query A: Location + NIC code + Metric Name / Group (Targeted for ASI and sectoral reports)
        queries.append(f"{location_name} NIC {norm_nic} {metric.metric_name} {metric.parameter_group}")
        
        # Query B: Location + Metric Name + Unit (Targeted for state infrastructure reports)
        queries.append(f"{location_name} {metric.metric_name} {metric.unit}")
        
        # Query C: Metric Extraction Prompt
        if metric.extraction_prompt:
            queries.append(f"{location_name} {metric.extraction_prompt}")

        raw_hits: List[Dict[str, Any]] = []
        seen_chunks = set()

        for q in queries:
            results = self.vector_store.search(query=q, top_k=top_k)
            for res in results:
                c_content = res.get("content", "")
                if c_content not in seen_chunks:
                    seen_chunks.add(c_content)
                    raw_hits.append(res)

        # 2. Hybrid relevance scoring and irrelevant-result rejection
        filtered_hits = []
        loc_lower = location_name.lower()
        m_tokens = set(re.findall(r'\b[a-zA-Z0-9_\-\.%]+\b', metric.metric_name.lower()))
        m_code_lower = metric.metric_code.lower()

        for hit in raw_hits:
            content = hit.get("content", "")
            content_lower = content.lower()
            score = float(hit.get("similarity_score", 0.0))

            # Bonus for exact metric code presence (e.g. ASI-FAC-001, UTL-ELE-001)
            if m_code_lower in content_lower:
                score += 0.50

            # Bonus for exact location match
            if loc_lower in content_lower:
                score += 0.30

            # Bonus for exact NIC code match
            if norm_nic and norm_nic in content_lower:
                score += 0.30

            # Term overlap with metric keywords
            c_tokens = set(re.findall(r'\b[a-zA-Z0-9_\-\.%]+\b', content_lower))
            overlap_count = len(m_tokens.intersection(c_tokens))
            score += (overlap_count / (len(m_tokens) + 1e-5)) * 0.25

            # IRRELEVANT RESULT REJECTION:
            # If the chunk explicitly discusses a DIFFERENT state and has NO mention of target location, penalize
            other_states = ["gujarat", "maharashtra", "karnataka", "tamil nadu", "andhra pradesh", "uttar pradesh"]
            has_other_state = any(s in content_lower for s in other_states if s != loc_lower)
            has_target_state = loc_lower in content_lower

            if has_other_state and not has_target_state:
                # Chunk is about a different state, heavily penalize or reject
                score -= 0.60

            # Filter out chunks with score below minimum relevance threshold
            if score >= min_relevance_score:
                hit_copy = dict(hit)
                hit_copy["hybrid_score"] = round(score, 3)
                filtered_hits.append(hit_copy)

        # Sort by hybrid score descending
        filtered_hits.sort(key=lambda x: x.get("hybrid_score", 0), reverse=True)
        return filtered_hits[:top_k]
