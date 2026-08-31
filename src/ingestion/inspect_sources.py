"""Script to inspect and parse NIC_2025_Final.pdf and ASI Vol I 2023-24 (1).pdf."""

import sys
from pathlib import Path
import pypdf

sys.stdout.reconfigure(encoding='utf-8')

def inspect_nic():
    nic_path = Path("documents/uploads/NIC_2025_Final.pdf")
    if not nic_path.exists():
        print("NIC PDF not found")
        return
    reader = pypdf.PdfReader(str(nic_path))
    print(f"NIC PDF Total Pages: {len(reader.pages)}")
    
    # Search for table of contents or sections
    for i in range(15, 60):
        txt = reader.pages[i].extract_text() or ""
        if "SECTION" in txt.upper() or "DIVISION" in txt.upper():
            print(f"\n--- Page {i+1} ---")
            lines = [l.strip() for l in txt.split("\n") if l.strip()]
            for l in lines[:10]:
                print(l)

def inspect_asi():
    asi_path = Path("documents/uploads/ASI Vol I 2023-24 (1).pdf")
    if not asi_path.exists():
        print("ASI PDF not found")
        return
    reader = pypdf.PdfReader(str(asi_path))
    print(f"\nASI PDF Total Pages: {len(reader.pages)}")
    for i in range(len(reader.pages)):
        txt = reader.pages[i].extract_text() or ""
        if "TABLE" in txt.upper() and ("STATE" in txt.upper() or "GUJARAT" in txt.upper() or "MAHARASHTRA" in txt.upper() or "FACTORIES" in txt.upper()):
            print(f"\n--- ASI Page {i+1} ---")
            lines = [l.strip() for l in txt.split("\n") if l.strip()]
            for l in lines[:12]:
                print(l)
            if i > 25:
                break

if __name__ == "__main__":
    inspect_nic()
    inspect_asi()
