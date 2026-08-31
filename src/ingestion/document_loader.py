"""Document loader module supporting PDF, TXT, CSV, Excel, and Markdown files."""

import os
from pathlib import Path
from typing import List, Dict, Any
import pandas as pd


class DocumentLoader:
    """Loads text and structured content from multiple file formats."""

    @staticmethod
    def load_pdf(file_path: Path) -> List[Dict[str, Any]]:
        """Load text from a PDF file page by page using pypdf or pdfplumber."""
        pages_content = [] 
        filename = file_path.name
        
        # Try pypdf first
        try:
            import pypdf
            reader = pypdf.PdfReader(str(file_path))
            for idx, page in enumerate(reader.pages):
                text = page.extract_text() or ""
                if text.strip():
                    pages_content.append({
                        "content": text.strip(),
                        "source": filename,
                        "page_number": idx + 1,
                        "file_type": "pdf"
                    })
            if pages_content:
                return pages_content
        except Exception as e:
            pass

        # Fallback to pdfplumber
        try:
            import pdfplumber
            with pdfplumber.open(str(file_path)) as pdf:
                for idx, page in enumerate(pdf.pages):
                    text = page.extract_text() or ""
                    if text.strip():
                        pages_content.append({
                            "content": text.strip(),
                            "source": filename,
                            "page_number": idx + 1,
                            "file_type": "pdf"
                        })
            return pages_content
        except Exception as e:
            return [{"content": f"Error loading PDF {filename}: {str(e)}", "source": filename, "page_number": 1, "file_type": "pdf"}]

    @staticmethod
    def load_txt(file_path: Path) -> List[Dict[str, Any]]:
        """Load plain text or markdown file."""
        filename = file_path.name
        try:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
            return [{
                "content": text.strip(),
                "source": filename,
                "page_number": 1,
                "file_type": "txt"
            }]
        except Exception as e:
            return [{"content": f"Error loading text file {filename}: {str(e)}", "source": filename, "page_number": 1, "file_type": "txt"}]

    @staticmethod
    def load_csv(file_path: Path) -> List[Dict[str, Any]]:
        """Load CSV and convert rows to structured descriptive text."""
        filename = file_path.name
        try:
            df = pd.read_csv(file_path)
            rows_text = []
            for idx, row in df.iterrows():
                row_str = " | ".join([f"{col}: {val}" for col, val in row.items() if pd.notna(val)])
                rows_text.append(f"Row {idx+1}: {row_str}")
            
            combined_text = f"Dataset: {filename}\nTotal Rows: {len(df)}\n\n" + "\n".join(rows_text)
            return [{
                "content": combined_text,
                "source": filename,
                "page_number": 1,
                "file_type": "csv"
            }]
        except Exception as e:
            return [{"content": f"Error loading CSV {filename}: {str(e)}", "source": filename, "page_number": 1, "file_type": "csv"}]

    @staticmethod
    def load_excel(file_path: Path) -> List[Dict[str, Any]]:
        """Load Excel workbook sheet by sheet."""
        filename = file_path.name
        results = []
        try:
            excel_file = pd.ExcelFile(file_path)
            for sheet_idx, sheet_name in enumerate(excel_file.sheet_names):
                df = pd.read_excel(file_path, sheet_name=sheet_name)
                rows_text = []
                for idx, row in df.iterrows():
                    row_str = " | ".join([f"{col}: {val}" for col, val in row.items() if pd.notna(val)])
                    rows_text.append(f"Row {idx+1}: {row_str}")
                
                sheet_text = f"Workbook: {filename} | Sheet: {sheet_name}\n" + "\n".join(rows_text)
                results.append({
                    "content": sheet_text,
                    "source": f"{filename} ({sheet_name})",
                    "page_number": sheet_idx + 1,
                    "file_type": "excel"
                })
            return results
        except Exception as e:
            return [{"content": f"Error loading Excel {filename}: {str(e)}", "source": filename, "page_number": 1, "file_type": "excel"}]

    @classmethod
    def load_file(cls, file_path: Path) -> List[Dict[str, Any]]:
        """Automatically route file to appropriate loader based on extension."""
        ext = file_path.suffix.lower()
        if ext == ".pdf":
            return cls.load_pdf(file_path)
        elif ext in [".txt", ".md", ".json"]:
            return cls.load_txt(file_path)
        elif ext == ".csv":
            return cls.load_csv(file_path)
        elif ext in [".xlsx", ".xls"]:
            return cls.load_excel(file_path)
        else:
            return cls.load_txt(file_path)
