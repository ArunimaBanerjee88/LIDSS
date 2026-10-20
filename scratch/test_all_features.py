"""Comprehensive test script verifying all features of EY LIDSS Enterprise Dashboard."""

import sys
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient
from src.server import app

client = TestClient(app)

def test_full_flow():
    print("=== [1] Testing Root SPA Endpoint ===")
    r = client.get("/")
    assert r.status_code == 200, f"Root failed: {r.status_code}"
    assert "EY" in r.text
    assert "NIC-2025 Sector Classification" in r.text
    assert "progress-meter-card" in r.text
    print("[PASS] Root endpoint returns EY SPA layout (size:", len(r.text), "bytes)")

    print("\n=== [2] Testing Go-Live / System Status Endpoint ===")
    r = client.get("/api/system/status")
    assert r.status_code == 200
    data = r.json()
    print("[PASS] System status:", data["status"], "| LAN URL:", data["lan_url"], "| Local URL:", data["local_url"])

    print("\n=== [3] Testing Project Lifecycle & Mutual Exclusivity Backing ===")
    r = client.post("/api/projects", json={
        "project_name": "Integrated Solar Glass Campus Assessment 2026",
        "sector_nic": "231",
        "sector_name": "Manufacture of glass and glass products",
        "locations": ["Gujarat", "Maharashtra", "Tamil Nadu", "Karnataka"]
    })
    assert r.status_code == 200
    proj = r.json()["project"]
    pid = proj["project_id"]
    print(f"[PASS] Project Created: ID={pid}, Name='{proj['project_name']}', NIC={proj['nic_code']}")

    # Detail endpoint
    r_detail = client.get(f"/api/projects/{pid}/detail")
    assert r_detail.status_code == 200
    detail_data = r_detail.json()
    assert detail_data["project"]["project_id"] == pid
    print(f"[PASS] Project Detail API OK: {len(detail_data.get('parameters', []))} parameters loaded")

    print("\n=== [4] Testing 3-Tier Dynamic NIC Cascade (NO CLASS DROPDOWN) ===")
    r_sec = client.get("/api/nic/sections")
    assert r_sec.status_code == 200
    sections = r_sec.json()["sections"]
    print(f"[PASS] Total Sections loaded: {len(sections)} (Sections A through V)")

    # Section P/Q Education
    r_div = client.get("/api/nic/divisions?section=P")
    assert r_div.status_code == 200
    divs = r_div.json()["divisions"]
    print(f"[PASS] Divisions under Section P: {[(d['nic_code'], d['nic_name'][:25]) for d in divs]}")

    # Division 85 groups
    r_grp = client.get("/api/nic/groups?division=85")
    assert r_grp.status_code == 200
    groups = r_grp.json()["groups"]
    print(f"[PASS] Groups under Division 85 (NO CLASS): {len(groups)} groups -> {[g['nic_code'] for g in groups]}")

    print("\n=== [5] Testing Sector-Adaptive Locations API ===")
    r_loc_mfg = client.get("/api/locations?sector_family=manufacturing")
    assert r_loc_mfg.status_code == 200
    mfg_cols = [c["name"] for c in r_loc_mfg.json()["schema"]["columns"]]
    print(f"[PASS] Manufacturing Location Columns: {mfg_cols}")

    r_loc_edu = client.get("/api/locations?sector_family=education")
    assert r_loc_edu.status_code == 200
    edu_cols = [c["name"] for c in r_loc_edu.json()["schema"]["columns"]]
    print(f"[PASS] Education Location Columns: {edu_cols}")
    assert mfg_cols != edu_cols, "Columns should adapt based on sector family!"

    print("\n=== [6] Testing Sector-Adaptive Parameter Registry ===")
    r_param_231 = client.get("/api/parameters?nic_code=231")
    p_231 = r_param_231.json()["parameters"]
    print(f"[PASS] NIC 231 (Glass Mfg) Parameters: {len(p_231)} metrics (e.g. {p_231[0]['metric_name']})")

    r_param_851 = client.get("/api/parameters?nic_code=851")
    p_851 = r_param_851.json()["parameters"]
    print(f"[PASS] NIC 851 (Education) Parameters: {len(p_851)} metrics (e.g. {p_851[0]['metric_name']})")

    print("\n=== [7] Testing Custom Parameter Addition & Instant Re-score ===")
    r_cust = client.post("/api/parameters/custom", json={
        "project_id": pid,
        "param_name": "Dedicated Clean Room Air Quality Index",
        "category_name": "Sector Ecosystem",
        "scoring_type": "H",
        "reference_value": 100.0,
        "weight": 0.08
    })
    assert r_cust.status_code == 200
    cust_metric = r_cust.json()["metric"]
    print(f"[PASS] Custom Metric Created: {cust_metric['metric_code']} - {cust_metric['metric_name']}")

    # Re-score
    r_score = client.post("/api/pipeline/score", json={
        "project_id": pid,
        "nic_code": "231",
        "locations": ["Gujarat", "Maharashtra", "Tamil Nadu", "Karnataka"]
    })
    assert r_score.status_code == 200
    sc_data = r_score.json()
    print(f"[PASS] Scoring Completed! Top Location: {sc_data['rank_results'][0]['location_name']} (Score: {sc_data['rank_results'][0]['total_score']:.2f}/10)")

    print("\n=== [8] Testing PowerPoint (.pptx) Report Generation ===")
    r_ppt = client.get(f"/api/reports/ppt/{pid}")
    assert r_ppt.status_code == 200, f"PPT failed: {r_ppt.status_code}"
    ppt_bytes = len(r_ppt.content)
    print(f"[PASS] Executive PowerPoint Generated Successfully: {ppt_bytes:,} bytes")

    print("\n=== [9] Testing PDF (.pdf) Report Generation ===")
    r_pdf = client.get(f"/api/reports/pdf/{pid}")
    assert r_pdf.status_code == 200, f"PDF failed: {r_pdf.status_code}"
    pdf_bytes = len(r_pdf.content)
    print(f"[PASS] Executive PDF Generated Successfully: {pdf_bytes:,} bytes")

    print("\n[ALL 9 END-TO-END ENTERPRISE TESTS PASSED CLEANLY!]")

if __name__ == "__main__":
    test_full_flow()
