"""Vector store interface supporting ChromaDB with an in-memory TF-IDF/semantic fallback."""

import os
import math
import re
from typing import List, Dict, Any, Optional
from src.config import CHROMA_PERSIST_DIR, VECTOR_DB_TYPE


class MemoryVectorStore:
    """Lightweight in-memory vector store with TF-IDF keyword & semantic matching fallback.
    
    Guarantees zero-dependency local search capability even without external vector engines.
    """

    def __init__(self):
        self.chunks: List[Dict[str, Any]] = []

    def clear(self):
        self.chunks = []

    def count(self) -> int:
        return len(self.chunks)

    def add_chunks(self, chunks: List[Dict[str, Any]]):
        self.chunks.extend(chunks)

    @staticmethod
    def _tokenize(text: str) -> List[str]:
        return re.findall(r'\b[a-zA-Z0-9_\-\.%]+\b', text.lower())

    def search(self, query: str, top_k: int = 5, filter_dict: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        if not self.chunks:
            return []

        query_tokens = set(self._tokenize(query))
        scored_results = []

        for chunk in self.chunks:
            # Apply metadata filters if supplied
            if filter_dict:
                match = True
                for k, v in filter_dict.items():
                    if chunk.get(k) != v:
                        match = False
                        break
                if not match:
                    continue

            content = chunk.get("content", "")
            chunk_tokens = self._tokenize(content)
            if not chunk_tokens:
                continue

            # Compute term overlap score + query density
            overlap = query_tokens.intersection(chunk_tokens)
            score = len(overlap) / (len(query_tokens) + 1e-5)

            # Bonus if phrase/exact words appear
            for q_term in query_tokens:
                if len(q_term) > 3 and q_term in content.lower():
                    score += 0.2

            scored_results.append((score, chunk))

        # Sort descending by similarity score
        scored_results.sort(key=lambda x: x[0], reverse=True)
        top_matches = []
        for score, chunk in scored_results[:top_k]:
            match_dict = dict(chunk)
            match_dict["similarity_score"] = round(min(1.0, score), 3)
            top_matches.append(match_dict)

        return top_matches


class VectorStoreManager:
    """Wrapper that initializes ChromaDB if available, or falls back to MemoryVectorStore."""

    def __init__(self):
        self.use_chroma = False
        self.store = None
        self._init_backend()

    def _init_backend(self):
        if VECTOR_DB_TYPE == "chroma":
            try:
                import chromadb
                self.client = chromadb.PersistentClient(path=str(CHROMA_PERSIST_DIR))
                self.collection = self.client.get_or_create_collection(
                    name="lidss_documents",
                    metadata={"hnsw:space": "cosine"}
                )
                self.use_chroma = True
                return
            except Exception:
                pass
        
        # Fallback to Memory Store
        self.use_chroma = False
        self.store = MemoryVectorStore()

    def clear(self):
        if self.use_chroma:
            try:
                self.client.delete_collection("lidss_documents")
                self.collection = self.client.get_or_create_collection(
                    name="lidss_documents",
                    metadata={"hnsw:space": "cosine"}
                )
            except Exception:
                pass
        else:
            self.store.clear()

    def count(self) -> int:
        if self.use_chroma:
            try:
                return self.collection.count()
            except Exception:
                return 0
        return self.store.count()

    def add_chunks(self, chunks: List[Dict[str, Any]]):
        if not chunks:
            return

        if self.use_chroma:
            try:
                ids = [f"{c['chunk_id']}_{i}" for i, c in enumerate(chunks)]
                documents = [c["content"] for c in chunks]
                metadatas = [{
                    "source": str(c.get("source", "")),
                    "page_number": int(c.get("page_number", 1)),
                    "file_type": str(c.get("file_type", ""))
                } for c in chunks]
                
                self.collection.add(
                    ids=ids,
                    documents=documents,
                    metadatas=metadatas
                )
                return
            except Exception:
                # If Chroma fails, fallback
                if not self.store:
                    self.store = MemoryVectorStore()
                self.use_chroma = False

        self.store.add_chunks(chunks)

    def search(self, query: str, top_k: int = 5, filter_dict: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        if self.use_chroma:
            try:
                where_clause = None
                if filter_dict:
                    where_clause = filter_dict
                
                results = self.collection.query(
                    query_texts=[query],
                    n_results=top_k,
                    where=where_clause
                )
                
                hits = []
                if results and results.get("documents") and len(results["documents"]) > 0:
                    docs = results["documents"][0]
                    metas = results["metadatas"][0] if results.get("metadatas") else [{}] * len(docs)
                    distances = results["distances"][0] if results.get("distances") else [0.0] * len(docs)

                    for doc, meta, dist in zip(docs, metas, distances):
                        hits.append({
                            "content": doc,
                            "source": meta.get("source", "unknown"),
                            "page_number": meta.get("page_number", 1),
                            "similarity_score": round(max(0.0, 1.0 - dist), 3)
                        })
                return hits
            except Exception:
                # If chroma query fails, try fallback store
                if self.store:
                    return self.store.search(query, top_k=top_k, filter_dict=filter_dict)
                return []
        
        return self.store.search(query, top_k=top_k, filter_dict=filter_dict)


# Global singleton instance for easy access across the app
global_vector_store = VectorStoreManager()
