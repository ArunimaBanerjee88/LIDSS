"""Find Table page ranges in ASI Vol I."""
import sys
from pathlib import Path
import pypdf

sys.stdout.reconfigure(encoding='utf-8')

asi_path = Path("documents/uploads/ASI Vol I 2023-24 (1).pdf")
reader = pypdf.PdfReader(str(asi_path))

print(f"Total ASI Pages: {len(reader.pages)}")
for idx, p in enumerate(reader.pages[:40]):
    txt = p.extract_text() or ""
    lines = [l.strip() for l in txt.split("\n") if "Table" in l or "TABLE" in l]
    if lines:
        print(f"Page {idx+1}: {lines[:3]}")
