"""Text chunking and passage splitting module."""

from typing import List, Dict, Any


class TextChunker:
    """Splits document contents into manageable semantic chunks with overlap."""

    def __init__(self, chunk_size: int = 600, chunk_overlap: int = 100):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def split_text(self, text: str) -> List[str]:
        """Split raw text into chunks by sentences/paragraphs or fixed character length."""
        if not text or len(text) <= self.chunk_size:
            return [text] if text else []

        chunks = []
        start = 0
        text_length = len(text)

        while start < text_length:
            end = start + self.chunk_size
            if end >= text_length:
                chunks.append(text[start:].strip())
                break

            # Try to break at a paragraph or sentence boundary
            cut = text.rfind("\n\n", start, end)
            if cut == -1 or cut <= start:
                cut = text.rfind(". ", start, end)
            if cut == -1 or cut <= start:
                cut = text.rfind("\n", start, end)
            if cut == -1 or cut <= start:
                cut = text.rfind(" ", start, end)
            if cut == -1 or cut <= start:
                cut = end

            chunk_content = text[start:cut].strip()
            if chunk_content:
                chunks.append(chunk_content)

            # Advance by step respecting overlap
            start = max(start + 1, cut - self.chunk_overlap)

        return chunks

    def chunk_documents(self, documents: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Process a list of loaded documents and return structured chunk dictionaries."""
        all_chunks = []
        chunk_counter = 1

        for doc in documents:
            content = doc.get("content", "")
            source = doc.get("source", "unknown")
            page_number = doc.get("page_number", 1)
            file_type = doc.get("file_type", "txt")

            raw_chunks = self.split_text(content)
            for idx, chunk_text in enumerate(raw_chunks):
                if chunk_text.strip():
                    all_chunks.append({
                        "chunk_id": f"{source}_p{page_number}_c{idx+1}",
                        "content": chunk_text,
                        "source": source,
                        "page_number": page_number,
                        "chunk_index": idx + 1,
                        "file_type": file_type
                    })
                    chunk_counter += 1

        return all_chunks
