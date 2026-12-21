"""AI Metric Extraction Agent with structured evidence, NIC provenance, and anti-hallucination guardrails."""

import json
import re
import os
from typing import List, Dict, Any, Optional
from datetime import datetime

# from src.config import (
#     is_llm_configured,
#     LLM_PROVIDER,
#     OPENAI_API_KEY,
#     OPENAI_MODEL_NAME,
#     AZURE_OPENAI_API_KEY,
#     AZURE_OPENAI_ENDPOINT,
#     AZURE_OPENAI_DEPLOYMENT_NAME,
#     AZURE_OPENAI_API_VERSION,
#     CONFIDENCE_THRESHOLD,
#     UPLOADS_DIR )
from src.models import MetricMetadata, ExtractedMetricValue, StructuredEvidence
from src.database import save_evidence, get_all_locations

#from src.ingestion.asi_extractor import global_asi_extractor
#from src.extraction.adapters.registry import global_adapter_registry
#from src.extraction.source_fetcher import OfficialSourceFetcher
from src.extraction.pdf_etl_fixed import DeterministicSourceExtractor
from src.extraction.gis.gis_extractor_fixed_latest import GISExtractor
 

class ExtractionAgent:
    """Extracts structured metric values and structured evidence from retrieved documents and ASI Vol I census."""

    SYSTEM_PROMPT = """You are an expert precision data extraction agent for an enterprise location decision support system.
Your job is to extract exact numerical or qualitative metric values for a given candidate location and NIC code from the provided document passages.

CRITICAL EXTRACTION & GOVERNANCE RULES:
1. STRICT ZERO-HALLUCINATION: Do NOT invent, assume, or fabricate any value. If the value is not explicitly present or directly computable from the text, mark extraction_status as "missing" and set extracted_value to null.
2. CONFLICT HANDLING: If multiple distinct values are found in different passages, set extraction_status to "ambiguous", describe the conflicting values in explanation, and assign a confidence_score below 0.60.
3. CONFIDENCE SCORING: Provide a realistic confidence_score between 0.00 and 1.00 based on clarity and source authority.
   - 0.90 - 1.00: Exact metric name/code, unit, and location match in authoritative passage (e.g. ASI Vol I, official gazette).
   - 0.70 - 0.89: Approximate or inferred match requiring minor unit normalization.
   - < 0.70: Weak match or conflicting excerpts.
4. SOURCE TRACEABILITY & PROVENANCE: Always specify source_document, source_page_or_chunk, and provenance.
5. STRICT JSON OUTPUT: You MUST respond ONLY with a valid JSON object adhering to this schema:
{
    "metric_code": "<string>",
    "metric_name": "<string>",
    "location": "<string>",
    "nic_code": "<string>",
    "extracted_value": <float or null>,
    "unit": "<string>",
    "year": <integer or null>,
    "source_document": "<string>",
    "source_page_or_chunk": "<string>",
    "confidence_score": <float between 0.0 and 1.0>,
    "provenance": "<string>",
    "explanation": "<string>",
    "extraction_status": "extracted" | "missing" | "ambiguous" | "needs_review"
}
"""

    def __init__(self):
        pass

    def extract_metric(
        self,
        location_name: str,
        metric: MetricMetadata,
        context_passages: List[Dict[str, Any]],
        nic_code: Optional[str] = None,
        sector_name: Optional[str] = None
    ) -> ExtractedMetricValue:
        

        norm_nic = (nic_code or "").replace("DIV-", "").strip()

        loc_record = self._lookup_location_record(location_name) or {}
        state = loc_record.get("state", "") or ""
        # State selections have no district. Preserve that distinction so the
        # proximity resolver can use all districts in the state's matrix.
        is_state = str(loc_record.get("level", "")).strip().lower() == "state"
        if is_state:
            state = state or location_name
        district = "" if is_state else (loc_record.get("district", "") or location_name)

        code = str(metric.metric_code).strip()

        # ==============================================================
        # 1. IDENTIFICATION / PROXIMITY METRICS
        # ==============================================================

        # Closest Major Port name
        if code == "LOG-CMP-001":
            result = GISExtractor.extract(
                location_name=location_name,
                metric=metric,
                state=state,
                district=district,
                city=location_name,
                nic_code=norm_nic,
            )

            return self._save_extraction_evidence(
                location_name, metric, result, norm_nic
            )

        # Airport name + airport distance
        if code in {"LOG-AIR-001", "LOG-AIR-001-1"}:

            print("\n========== AIRPORT METRIC REACHED AGENT ==========")
            print(f"Metric code: {code}")
            print(f"Metric name: {metric.metric_name}")
            print(f"Location: {location_name}")
            print(f"State: {state}")
            print(f"District: {district}")
            print("==================================================")

            result = GISExtractor.extract(
                location_name=location_name,
                metric=metric,
                state=state,
                district=district,
                city=location_name,
                nic_code=norm_nic,
            )

            print("\n========== AIRPORT GIS RESULT ====================")
            print(f"Raw value: {result.raw_value}")
            print(f"Unit: {result.unit}")
            print(f"Status: {result.extraction_status}")
            print(f"Source: {result.source_document}")
            print("==================================================")

            return self._save_extraction_evidence(
                location_name, metric, result, norm_nic
            )

        # ==============================================================
        # 1B. AIRPORT PERFORMANCE LEAF METRICS
        #     LOG-AIR-001-2 → LOG-AIR-001-10
        #
        # First resolve the nearest airport from the district.
        # Then extract the metric for THAT airport from the XLSX.
        # ==============================================================

        if code.startswith("LOG-AIR-001-"):

            nearest_airport = GISExtractor.resolve_nearest_airport(
                location_name=location_name,
                state=state,
                district=district,
                metric=metric,
                nic_code=norm_nic,
            )

            if not nearest_airport:
                result = DeterministicSourceExtractor.source_not_configured(
                    location_name,
                    metric,
                    norm_nic,
                )

                result.extraction_status = "MISSING"
                result.explanation = (
                    f"Nearest airport could not be resolved for "
                    f"{district}, {state}."
                )

                return self._save_extraction_evidence(
                    location_name, metric, result, norm_nic
                )

            airport_name = nearest_airport["name"]

            print("\n========== AIRPORT PERFORMANCE EXTRACTION ==========")
            print(f"Metric: {code}")
            print(f"Candidate location: {location_name}")
            print(f"Resolved airport: {airport_name}")
            print(f"Source: {metric.source_url}")
            print("====================================================")

            result = DeterministicSourceExtractor.extract(
                location_name=airport_name,
                metric=metric,
                nic_code=norm_nic,
            )

            # Keep candidate location for UI/database.
            result.location_name = location_name

            result.provenance = (
                f"Nearest Airport: {airport_name} | "
                f"{result.provenance}"
            )

            result.explanation = (
                f"Metric extracted for nearest airport "
                f"{airport_name} associated with district "
                f"{district}, {state}. "
                f"{result.explanation}"
            )

            return self._save_extraction_evidence(
                location_name, metric, result, norm_nic
            )

        # if code in {"LOG-AIR-001", "LOG-AIR-001-1"}:
        #     result = GISExtractor.extract(
        #         location_name=location_name,
        #         metric=metric,
        #         state=state,
        #         district=district,
        #         city=location_name,
        #         nic_code=norm_nic,
        #     )

        #     return self._save_extraction_evidence(
        #         location_name, metric, result, norm_nic
        #     )

    # ==============================================================
    # 2. PORT LEAF METRICS
    #
    # First find nearest port.
    # Then use THAT PORT NAME when searching BPS.
    # ==============================================================

        if code.startswith("LOG-CMP-001-"):

            port_metric = metric

            nearest_port = GISExtractor.resolve_nearest_major_port(
                location_name=location_name,
                state=state,
                district=district,
                metric=port_metric,
                nic_code=norm_nic,
            )

            if not nearest_port:
                result = DeterministicSourceExtractor.source_not_configured(
                    location_name,
                    metric,
                    norm_nic,
                )
                result.extraction_status = "MISSING"
                result.explanation = (
                    f"Nearest major port could not be resolved for "
                    f"{district}, {state}; therefore {code} was not extracted."
                )

                return self._save_extraction_evidence(
                    location_name, metric, result, norm_nic
                )

        # IMPORTANT:
        # Search the source using the nearest PORT NAME,
        # not the district name.
        if code.startswith("LOG-CMP-001-"):

            port_name = nearest_port["name"]

            result = DeterministicSourceExtractor.extract(
                location_name=port_name,
                metric=metric,
                nic_code=norm_nic,
            )

            # Restore actual candidate location for UI/database.
            result.location_name = location_name

            result.provenance = (
                f"Nearest Major Port: {port_name} | "
                f"{result.provenance}"
            )

            result.explanation = (
                f"Metric extracted for nearest major port "
                f"{port_name} associated with district "
                f"{district}, {state}. "
                f"{result.explanation}"
            )

            return self._save_extraction_evidence(
                location_name, metric, result, norm_nic
            )

    # ==============================================================
    # 3. ALL OTHER METRICS — NORMAL XLSX / URL SOURCE EXTRACTION
    # ==============================================================
    # LOG-ROAD-001-5/6/7 and any metric marked extraction_method=gis
    # but having a configured source_url are handled by
    # DeterministicSourceExtractor below.

    # ==============================================================
    # 4. ALL NORMAL YAML SOURCE METRICS
    # ==============================================================

        result = DeterministicSourceExtractor.extract(
            location_name=location_name,
            metric=metric,
            nic_code=norm_nic,
        )

        return self._save_extraction_evidence(
            location_name, metric, result, norm_nic
        )


    def _save_extraction_evidence(
        self,
        location_name: str,
        metric: MetricMetadata,
        result: ExtractedMetricValue,
        norm_nic: str,
    ) -> ExtractedMetricValue:

    
        evidence_status = result.extraction_status


        if evidence_status == "MISSING":
            evidence_status = "missing"


        # ------------------------------------------------------------
        # IDENTIFICATION-ONLY / STRING METRICS
        # ------------------------------------------------------------
        # Metrics that return entity names (e.g., airport/port names,
        # relevant district names, warehouse hub names, etc.).
        # StructuredEvidence.extracted_value is numeric-only, so these
        # identification values must not be persisted as numeric evidence.
        # The ExtractedMetricValue itself is returned to the UI / DB extraction store.
        # ------------------------------------------------------------

        _is_id_metric = (
            str(metric.metric_code).strip() in {"LOG-CMP-001", "LOG-AIR-001"}
            or str(getattr(metric, "scoring_type", "") or "").strip().upper() == "NA"
            or str(getattr(metric, "data_type", "") or "").strip().lower() == "string"
            or str(getattr(metric, "unit", "") or "").strip().lower() == "name"
            or isinstance(result.raw_value, str)
        )
        if _is_id_metric:
            return result

        evidence = StructuredEvidence(
            evidence_id=f"EV_{location_name}_{metric.metric_code}_{norm_nic}",
            nic_code=norm_nic,
            location_name=location_name,
            category_code=metric.category_code,
            parameter_group=metric.parameter_group,
            sub_parameter=metric.sub_parameter,
            metric_code=metric.metric_code,
            metric_name=metric.metric_name,
            extracted_value=result.raw_value,
            unit=result.unit,
            year=result.year,
            source_agency=getattr(result, "source_agency", ""),
            source_url=getattr(result, "source_url", ""),
            source_document=result.source_document,
            source_page_or_chunk=result.source_page_or_chunk,
            confidence_score=result.confidence_score,
            extraction_status=evidence_status,
            provenance=result.provenance or f"Retrieved from {result.source_document}",
            is_manual_override=result.is_manual_override,
            explanation=result.explanation,
            timestamp=result.timestamp,
        )

        try:
            save_evidence(evidence)
        except Exception:
            pass

        return result



        # """
        # Extract only from source_url/canonical_source_url configured
        # in parameter_registry.yaml.
        # No LLM fallback.
        # No mock/fallback dataset.
        # No database-as-source.
        # """

        # norm_nic = (nic_code or "").replace("DIV-", "").strip()

        # loc_record = self._lookup_location_record(location_name) or {}
        # state = loc_record.get("state", "")
        # district = loc_record.get("district", "") or location_name

        # extraction_method = str(
        #     getattr(metric, "extraction_method", "") or ""
        # ).strip().lower()

        # if extraction_method == "gis":
        #     result = GISExtractor.extract(
        #         location_name=location_name,
        #         metric=metric,
        #         state=state,
        #         district=district,
        #         city=location_name,
        #         nic_code=norm_nic,
        #     )
        # else:
        #     # YAML source is the only source of truth.
        #     result = DeterministicSourceExtractor.extract(
        #         location_name=location_name,
        #         metric=metric,
        #         nic_code=norm_nic,
        #     )

        # # Persist evidence only after extraction.
        # evidence = StructuredEvidence(
        #     evidence_id=f"EV_{location_name}_{metric.metric_code}_{norm_nic}",
        #     nic_code=norm_nic,
        #     location_name=location_name,
        #     category_code=metric.category_code,
        #     parameter_group=metric.parameter_group,
        #     sub_parameter=metric.sub_parameter,
        #     metric_code=metric.metric_code,
        #     metric_name=metric.metric_name,
        #     extracted_value=result.raw_value,
        #     unit=result.unit,
        #     year=result.year,
        #     source_agency=getattr(result, "source_agency", ""),
        #     source_url=getattr(result, "source_url", ""),
        #     source_document=result.source_document,
        #     source_page_or_chunk=result.source_page_or_chunk,
        #     confidence_score=result.confidence_score,
        #     extraction_status=result.extraction_status,
        #     provenance=result.provenance or f"Retrieved from {result.source_document}",
        #     is_manual_override=result.is_manual_override,
        #     explanation=result.explanation,
        #     timestamp=result.timestamp
        # )

        # try:
        #     save_evidence(evidence)
        # except Exception:
        #     pass

        # return result

    # LLM FALLBACK - NOT IN USE
    
#     def _extract_with_llm(
#         self,
#         location_name: str,
#         metric: MetricMetadata,
#         passages: Optional[List[Dict[str, Any]]] = None,
#         nic_code: Optional[str] = None,
#         sector_name: Optional[str] = None,
#         context_passages: Optional[List[Dict[str, Any]]] = None
#     ) -> ExtractedMetricValue:
#         """Invoke configured LLM API to perform zero-hallucination extraction."""
#         resolved_passages = passages if passages is not None else (context_passages or [])
#         passages_text = "\n\n".join([
#             f"--- Document: {p.get('source', 'Unknown')}, Page {p.get('page_number', 1)} ---\n{p.get('content', '')}"
#             for p in resolved_passages
#         ])

#         user_prompt = f"""Target Location: {location_name}
# Target NIC Code: {nic_code}
# Industry Sector: {sector_name or 'General Industrial'}
# Target Metric Code: {metric.metric_code}
# Target Metric Name: {metric.metric_name}
# Expected Unit: {metric.unit}
# Scoring Type: {metric.scoring_type} (H = Higher is better, L = Lower is better, QUAL = Qualitative 0-10)
# Reference Benchmark: {metric.reference_value}
# Specific Extraction Guideline: {metric.extraction_prompt}

# Document Passages:
# {passages_text}

# Extract the target metric strictly adhering to the JSON schema."""

#         if LLM_PROVIDER == "openai":
#             # pyrefly: ignore [missing-import]
#             import openai
#             client = openai.OpenAI(api_key=OPENAI_API_KEY)
#             response = client.chat.completions.create(
#                 model=OPENAI_MODEL_NAME,
#                 messages=[
#                     {"role": "system", "content": self.SYSTEM_PROMPT},
#                     {"role": "user", "content": user_prompt}
#                 ],
#                 temperature=0.0,
#                 response_format={"type": "json_object"}
#             )
#             raw_content = response.choices[0].message.content
#         elif LLM_PROVIDER == "azure_openai":
#             # pyrefly: ignore [missing-import]
#             import openai
#             client = openai.AzureOpenAI(
#                 azure_endpoint=AZURE_OPENAI_ENDPOINT,
#                 api_key=AZURE_OPENAI_API_KEY,
#                 api_version=AZURE_OPENAI_API_VERSION
#             )
#             response = client.chat.completions.create(
#                 model=AZURE_OPENAI_DEPLOYMENT_NAME,
#                 messages=[
#                     {"role": "system", "content": self.SYSTEM_PROMPT},
#                     {"role": "user", "content": user_prompt}
#                 ],
#                 temperature=0.0,
#                 response_format={"type": "json_object"}
#             )
#             raw_content = response.choices[0].message.content
#         else:
#             return self._extract_fallback_or_mock(location_name, metric, passages, nic_code)

#         parsed = json.loads(raw_content)
#         status = parsed.get("extraction_status", "extracted")
#         conf = float(parsed.get("confidence_score", 0.85))
#         if conf < CONFIDENCE_THRESHOLD and status == "extracted":
#             status = "needs_review"

#         raw_val = parsed.get("extracted_value")
#         if raw_val is not None:
#             try:
#                 raw_val = float(raw_val)
#             except (ValueError, TypeError):
#                 raw_val = None
#                 status = "needs_review"

#         return ExtractedMetricValue(
#             location_name=location_name,
#             metric_code=metric.metric_code,
#             metric_name=metric.metric_name,
#             raw_value=raw_val,
#             unit=parsed.get("unit", metric.unit),
#             year=parsed.get("year", 2024),
#             source_document=parsed.get("source_document", passages[0].get("source", "Uploaded Document") if passages else "Unknown"),
#             source_page_or_chunk=str(parsed.get("source_page_or_chunk", passages[0].get("page_number", "1") if passages else "N/A")),
#             confidence_score=conf,
#             extraction_status=status,
#             is_manual_override=False,
#             explanation=parsed.get("explanation", "Extracted via LLM RAG inference"),
#             timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#             nic_code=nic_code,
#             provenance=parsed.get("provenance", f"Extracted from {passages[0].get('source') if passages else 'Document'}")
#         )
#         '''

#     #MOCK FALLBACK - TETSING 
    
#     '''
#     def _extract_fallback_or_mock(
#         self,
#         location_name: str,
#         metric: MetricMetadata,
#         passages: List[Dict[str, Any]],
#         nic_code: str
#     ) -> ExtractedMetricValue:
#         if str(metric.scoring_type).strip().upper() == "NA" or getattr(metric, "is_grouping_metric", False):
#             return ExtractedMetricValue(
#                 location_name=location_name,
#                 metric_code=metric.metric_code,
#                 metric_name=metric.metric_name,
#                 raw_value=None,
#                 unit=metric.unit,
#                 year=metric.data_year,
#                 source_agency=metric.source_agency,
#                 source_type=metric.source_type,
#                 source_document=metric.expected_document or metric.source_name or "NOT_APPLICABLE",
#                 source_url=metric.canonical_source_url or metric.source_url or "",
#                 source_page_or_chunk=metric.expected_table or "N/A",
#                 confidence_score=0.0,
#                 extraction_status="NOT_APPLICABLE",
#                 explanation="Grouping/identification-only parameter; not extracted as a raw metric.",
#                 timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                 nic_code=nic_code,
#                 provenance="NOT_APPLICABLE",
#                 geography_level=metric.geography_level,
#             )

#         loc_record = self._lookup_location_record(location_name)
#         is_manufacturing_logistics = (
#             str(metric.category_name).strip().lower() == "logistics & connectivity"
#             and str(metric.metric_code).startswith(("LOG-CMP", "LOG-AIR", "LOG-ROAD", "LOG-WATER"))
#         )
#         if is_manufacturing_logistics:
#             state = (loc_record or {}).get("state", "")
#             district = (loc_record or {}).get("district", "") or location_name

#             # 1. Airport Connectivity (AirportMapper + AAI Census)
#             if str(metric.metric_code).startswith("LOG-AIR"):
#                 ap_name, dist_km, stats = AirportMapper.get_instance().find_nearest_airport(location_name, state=state, district=district)
#                 mcode = metric.metric_code
#                 if mcode == "LOG-AIR-001":
#                     return ExtractedMetricValue(
#                         location_name=location_name,
#                         metric_code=metric.metric_code,
#                         metric_name=metric.metric_name,
#                         raw_value=ap_name,
#                         unit=metric.unit,
#                         year=stats.data_year,
#                         source_agency=stats.source_agency,
#                         source_type="Airports Authority of India (AAI)",
#                         source_document=stats.source_document,
#                         source_url=stats.source_url,
#                         source_page_or_chunk=f"Nearest Airport: {ap_name} ({dist_km} km)",
#                         confidence_score=0.99,
#                         extraction_status="SUCCESS",
#                         explanation=f"Nearest commercial airport serving {location_name} is {ap_name}, situated approximately {dist_km} km away.",
#                         timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                         nic_code=nic_code,
#                         provenance=f"AAI Airport Network / GIS Proximity ({ap_name})",
#                         geography_level=metric.geography_level,
#                     )
#                 elif mcode == "LOG-AIR-001-1":
#                     return ExtractedMetricValue(
#                         location_name=location_name,
#                         metric_code=metric.metric_code,
#                         metric_name=metric.metric_name,
#                         raw_value=round(dist_km, 1),
#                         unit="km",
#                         year=stats.data_year,
#                         source_agency=stats.source_agency,
#                         source_type="GIS Proximity",
#                         source_document=stats.source_document,
#                         source_url=stats.source_url,
#                         source_page_or_chunk=f"Radial/Road distance to {ap_name}",
#                         confidence_score=0.98,
#                         extraction_status="SUCCESS",
#                         explanation=f"Distance of nearest commercial airport ({ap_name}) from {location_name} (city center) is {dist_km} km.",
#                         timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                         nic_code=nic_code,
#                         provenance=f"GIS Spatial Centroid Distance Engine -> {ap_name}",
#                         geography_level=metric.geography_level,
#                     )
#                 elif mcode == "LOG-AIR-001-2":
#                     return ExtractedMetricValue(
#                         location_name=location_name,
#                         metric_code=metric.metric_code,
#                         metric_name=metric.metric_name,
#                         raw_value=stats.domestic_cargo_mt,
#                         unit=metric.unit,
#                         year=stats.data_year,
#                         source_agency=stats.source_agency,
#                         source_type="AAI Official Freight Report",
#                         source_document=f"{stats.source_document} (Annexure IV B)",
#                         source_url=stats.source_url,
#                         source_page_or_chunk=f"Annexure IV B (Domestic Freight) for {ap_name}",
#                         confidence_score=0.98,
#                         extraction_status="SUCCESS",
#                         explanation=f"Domestic cargo handled by nearest airport {ap_name} is {stats.domestic_cargo_mt} MT from official AAI Annexure IV B.",
#                         timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                         nic_code=nic_code,
#                         provenance=f"AAI Monthly Traffic Census (Airport: {ap_name})",
#                         geography_level=metric.geography_level,
#                     )
#                 elif mcode == "LOG-AIR-001-3":
#                     return ExtractedMetricValue(
#                         location_name=location_name,
#                         metric_code=metric.metric_code,
#                         metric_name=metric.metric_name,
#                         raw_value=stats.international_cargo_mt,
#                         unit=metric.unit,
#                         year=stats.data_year,
#                         source_agency=stats.source_agency,
#                         source_type="AAI Official Freight Report",
#                         source_document=f"{stats.source_document} (Annexure IV A)",
#                         source_url=stats.source_url,
#                         source_page_or_chunk=f"Annexure IV A (International Freight) for {ap_name}",
#                         confidence_score=0.98,
#                         extraction_status="SUCCESS",
#                         explanation=f"International cargo handled by nearest airport {ap_name} is {stats.international_cargo_mt} MT from official AAI Annexure IV A.",
#                         timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                         nic_code=nic_code,
#                         provenance=f"AAI Monthly Traffic Census (Airport: {ap_name})",
#                         geography_level=metric.geography_level,
#                     )
#                 elif mcode in ["LOG-AIR-001-4", "LOG-AIR-001-5", "LOG-AIR-001-6", "LOG-AIR-001-7"]:
#                     val = stats.total_cargo_mt if "cargo" in metric.metric_name.lower() else (
#                         stats.domestic_flights if "domestic" in metric.metric_name.lower() else stats.international_flights
#                     )
#                     return ExtractedMetricValue(
#                         location_name=location_name,
#                         metric_code=metric.metric_code,
#                         metric_name=metric.metric_name,
#                         raw_value=val,
#                         unit=metric.unit,
#                         year=stats.data_year,
#                         source_agency=stats.source_agency,
#                         source_type="AAI Official Air Traffic Report",
#                         source_document=stats.source_document,
#                         source_url=stats.source_url,
#                         source_page_or_chunk=f"AAI Traffic Census for {ap_name}",
#                         confidence_score=0.96,
#                         extraction_status="SUCCESS",
#                         explanation=f"Official traffic statistic for {metric.metric_name} at nearest airport {ap_name}.",
#                         timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                         nic_code=nic_code,
#                         provenance=f"AAI Air Traffic Census (Airport: {ap_name})",
#                         geography_level=metric.geography_level,
#                     )

#             # 2. Road State-level Metrics (MoRTH BRS publication CSV)
#             if str(metric.metric_code) in ["LOG-ROAD-001-1", "LOG-ROAD-001-2", "LOG-ROAD-001-3", "LOG-ROAD-001-4"]:
#                 st_res = self._extract_road_transport_csv(location_name, state, metric, nic_code)
#                 if st_res is not None:
#                     return st_res

#             # 3. GIS Extraction (District Boundary GeoJSON + OSM Roads)
#             method = str(metric.extraction_method or "").strip().lower()
#             if method == "gis" or str(metric.metric_code) in ["LOG-ROAD-001-5", "LOG-ROAD-001-6", "LOG-ROAD-001-7"]:
#                 return GISExtractor.extract(
#                     location_name=location_name,
#                     metric=metric,
#                     state=state,
#                     district=district,
#                     city=location_name,
#                     nic_code=nic_code,
#                 )

#             # 4. Deterministic Source URL Extractor
#             if metric.canonical_source_url or metric.source_url:
#                 return DeterministicSourceExtractor.extract(location_name, metric, nic_code)
#             return DeterministicSourceExtractor.source_not_configured(location_name, metric, nic_code)

#         # 1. Check passages for explicit metric code or name match from uploaded / retrieved documents
#         if passages:
#             for p in passages:
#                 content = p.get("content", "")
#                 source_doc = p.get("source", "Document")
#                 page_num = p.get("page_number", 1)

#                 if metric.metric_code in content:
#                     pattern = rf"{re.escape(metric.metric_code)}\):\s*([\d,]+(?:\.\d+)?)"
#                     match = re.search(pattern, content)
#                     if not match:
#                         pattern2 = rf"{re.escape(metric.metric_code)}.*?([\d,]+(?:\.\d+)?)"
#                         match = re.search(pattern2, content)

#                     if match:
#                         val_str = match.group(1).replace(",", "")
#                         try:
#                             val = float(val_str)
#                             return ExtractedMetricValue(
#                                 location_name=location_name,
#                                 metric_code=metric.metric_code,
#                                 metric_name=metric.metric_name,
#                                 raw_value=val,
#                                 unit=metric.unit,
#                                 year=2024,
#                                 source_document=source_doc,
#                                 source_page_or_chunk=f"Page {page_num}",
#                                 confidence_score=0.96,
#                                 extraction_status="extracted",
#                                 is_manual_override=False,
#                                 explanation=f"Direct code-grounded extraction from {source_doc}",
#                                 timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                                 nic_code=nic_code,
#                                 provenance=f"MoSPI ASI Vol I 2023-24 (Table Statement for NIC {nic_code})" if "asi" in source_doc.lower() else f"Official Report ({source_doc})"
#                             )
#                         except ValueError:
#                             pass

#         # 2. Check official adapter registry for authoritative government data
#         if global_adapter_registry.is_metric_supported(metric.metric_code):
#             ad_res = global_adapter_registry.extract_metric(
#                 metric=metric,
#                 location_name=location_name,
#                 geography_level=getattr(metric, "geography_level", "State")
#             )
#             if ad_res and ad_res.extraction_status == "extracted":
#                 ad_res.nic_code = nic_code
#                 return ad_res

#         # 2b. Check location master for district-specific attributes & parent state
#         is_district = bool(loc_record and loc_record.get("level") == "District")
#         parent_state = (loc_record.get("state") or "").strip() if loc_record else ""
#         state_part = parent_state if (is_district and parent_state) else (location_name.split("(")[0].strip() if "(" in location_name else location_name.strip())
#         state_census = global_asi_extractor.get_state_census(state_part)

#         geo_level = getattr(metric, "geography_level", "State")

#         # 2. Extract Exact Census Metrics from ASI Vol I 2023-24
#         mcode = metric.metric_code
#         prov_asi_prefix = f"Inherited from parent state ({state_part}) " if is_district else ""
#         if mcode.startswith("ASI-FAC") or mcode == "MFG-ASI-001":
#             raw_factories = state_census.get("operating_factories")
#             if raw_factories is not None:
#                 return ExtractedMetricValue(
#                     location_name=location_name,
#                     metric_code=metric.metric_code,
#                     metric_name=metric.metric_name,
#                     raw_value=float(raw_factories),
#                     unit="Count",
#                     year=2024,
#                     source_document="ASI Vol I 2023-24 (1).pdf",
#                     source_page_or_chunk="Table 1: State-wise Summary of Factory Sector, Page 52",
#                     confidence_score=0.92 if is_district else 0.96,
#                     extraction_status="extracted",
#                     explanation=f"{'District ' + location_name + ' inherits macro ' if is_district else 'Exact '}operating factory census base from MoSPI ASI Vol I Table 1 for {state_part}",
#                     timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                     nic_code=nic_code,
#                     provenance=f"{prov_asi_prefix}MoSPI ASI Vol I 2023-24 Table 1 Statement"
#                 )
#             else:
#                 return ExtractedMetricValue(
#                     location_name=location_name,
#                     metric_code=metric.metric_code,
#                     metric_name=metric.metric_name,
#                     raw_value=None,
#                     unit="Count",
#                     year=OfficialSourceFetcher.extract_dynamic_year(document_name="ASI Vol I 2023-24 (1).pdf"),
#                     source_document="ASI Vol I 2023-24 (1).pdf",
#                     source_page_or_chunk="Table 1",
#                     confidence_score=0.0,
#                     extraction_status="missing",
#                     explanation=f"Operating factory census not available in records for {state_part}",
#                     timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                     nic_code=nic_code,
#                     provenance="MoSPI ASI Vol I Census"
#                 )

#         elif mcode.startswith("ASI-CAP") or mcode == "MFG-ASI-002":
#             raw_cap = state_census.get("fixed_capital_cr")
#             if raw_cap is not None:
#                 return ExtractedMetricValue(
#                     location_name=location_name,
#                     metric_code=metric.metric_code,
#                     metric_name=metric.metric_name,
#                     raw_value=float(raw_cap),
#                     unit="Crore INR",
#                     year=OfficialSourceFetcher.extract_dynamic_year(document_name="ASI Vol I 2023-24 (1).pdf"),
#                     source_document="ASI Vol I 2023-24 (1).pdf",
#                     source_page_or_chunk="Table 1: Capital Characteristics, Page 58",
#                     confidence_score=0.92 if is_district else 0.97,
#                     extraction_status="extracted",
#                     explanation=f"{'District ' + location_name + ' inherits macro ' if is_district else 'Invested '}fixed capital stock in Crore INR from ASI Vol I 2023-24 Table 1 for {state_part}",
#                     timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                     nic_code=nic_code,
#                     provenance=f"{prov_asi_prefix}MoSPI ASI Vol I 2023-24 Capital Census"
#                 )
#             else:
#                 return ExtractedMetricValue(
#                     location_name=location_name,
#                     metric_code=metric.metric_code,
#                     metric_name=metric.metric_name,
#                     raw_value=None,
#                     unit="Crore INR",
#                     year=OfficialSourceFetcher.extract_dynamic_year(document_name="ASI Vol I 2023-24 (1).pdf"),
#                     source_document="ASI Vol I 2023-24 (1).pdf",
#                     source_page_or_chunk="Table 1",
#                     confidence_score=0.0,
#                     extraction_status="missing",
#                     explanation=f"Fixed capital census data not available in records for {state_part}",
#                     timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                     nic_code=nic_code,
#                     provenance="MoSPI ASI Vol I Census"
#                 )

#         elif mcode.startswith("ASI-OUT") or mcode == "MFG-ASI-003":
#             raw_out = state_census.get("gross_output_cr")
#             if raw_out is not None:
#                 return ExtractedMetricValue(
#                     location_name=location_name,
#                     metric_code=metric.metric_code,
#                     metric_name=metric.metric_name,
#                     raw_value=float(raw_out),
#                     unit="Crore INR",
#                     year=OfficialSourceFetcher.extract_dynamic_year(document_name="ASI Vol I 2023-24 (1).pdf"),
#                     source_document="ASI Vol I 2023-24 (1).pdf",
#                     source_page_or_chunk="Table 2: Output & Value Added, Page 84",
#                     confidence_score=0.92 if is_district else 0.97,
#                     extraction_status="extracted",
#                     explanation=f"{'District ' + location_name + ' inherits macro ' if is_district else 'Gross '}industrial output value in Crore INR from ASI Vol I 2023-24 Table 2 for {state_part}",
#                     timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                     nic_code=nic_code,
#                     provenance=f"{prov_asi_prefix}MoSPI ASI Vol I 2023-24 Gross Output Census"
#                 )
#             else:
#                 return ExtractedMetricValue(
#                     location_name=location_name,
#                     metric_code=metric.metric_code,
#                     metric_name=metric.metric_name,
#                     raw_value=None,
#                     unit="Crore INR",
#                     year=OfficialSourceFetcher.extract_dynamic_year(document_name="ASI Vol I 2023-24 (1).pdf"),
#                     source_document="ASI Vol I 2023-24 (1).pdf",
#                     source_page_or_chunk="Table 2",
#                     confidence_score=0.0,
#                     extraction_status="missing",
#                     explanation=f"Gross output census data not available in records for {state_part}",
#                     timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                     nic_code=nic_code,
#                     provenance="MoSPI ASI Vol I Census"
#                 )

#         # 3. Extract Specific Infrastructure & Policy Metrics from verified baseline records
#         metric_field_map = {
#             "LOG-ROA-001": ("highway_density_km", "km / 1000 sq km", "MoRTH Annual Report", "Ministry of Road Transport and Highways (MoRTH)", "https://morth.nic.in", "Basic Road Statistics Table 2.1"),
#             "LOG-RAI-001": ("rail_dfc_dist_km", "km", "DFCCIL Railway Freight Network", "Dedicated Freight Corridor Corporation of India (DFCCIL)", "https://dfccil.com", "Network Alignment Matrix"),
#             "LOG-POR-001": ("port_proximity_km", "km", "Indian Ports Association (IPA)", "Indian Ports Association (IPA)", "https://ipa.nic.in", "National Port Directory"),
#             "LOG-AIR-001": ("airport_cargo_dist_km", "km", "Airports Authority of India (AAI)", "Airports Authority of India (AAI)", "https://www.aai.aero", "Air Cargo Terminal Master"),
#             "UTL-ELE-001": ("installed_power_mw", "MW", "CEA Installed Generation Capacity Report", "Central Electricity Authority (CEA)", "https://cea.nic.in", "Executive Summary: All India Installed Capacity Report Table 1"),
#             "UTL-POW-002": ("power_tariff_inr_kwh", "Rs. per kWh", "SERC Notified Industrial Tariff Orders", "State Electricity Regulatory Commission (SERC)", "https://cercind.gov.in", "Schedule of High Tension Industrial Electricity Tariffs"),
#             "UTL-POW-003": ("atc_loss_pct", "%", "PFC Performance Report of State Power Utilities", "Power Finance Corporation / Ministry of Power", "https://powermin.gov.in", "Report on Performance of Power Utilities Table 7"),
#             "REG-EOD-001": ("brap_ease_of_biz_pct", "%", "DPIIT Business Reforms Action Plan (BRAP)", "Department for Promotion of Industry and Internal Trade (DPIIT)", "https://dpiit.gov.in", "State Reform Implementation Assessment Report"),
#             "REG-SWS-001": ("single_window_days", "Calendar Days", "National Single Window System (NSWS)", "National Single Window System (NSWS) / DPIIT", "https://www.nsws.gov.in", "Statutory Deemed Approval Turnaround Matrix"),
#             "INC-CAP-001": ("capital_subsidy_pct", "%", "State Government Industrial Policy Gazette", "State Directorate of Industries / Industrial Development Policy", "https://www.investindia.gov.in", "Eligible Fixed Capital Investment Scheme Clause 4"),
#             "INC-TAX-001": ("sgst_reimburse_years", "Years", "State Commercial Taxes Department Gazette", "State Commercial Taxes Department / Industrial Incentives Gazette", "https://www.investindia.gov.in", "State Net SGST Reimbursement Notification Clause 7")
#         }

#         # Check district location master override for airport / port / rail
#         if is_district and loc_record:
#             if mcode == "LOG-AIR-001" and loc_record.get("airport_proximity_km") is not None:
#                 return ExtractedMetricValue(
#                     location_name=location_name,
#                     metric_code=metric.metric_code,
#                     metric_name=metric.metric_name,
#                     raw_value=float(loc_record["airport_proximity_km"]),
#                     unit="km",
#                     year=2024,
#                     source_agency="Airports Authority of India (AAI)",
#                     source_type="Official Civil Aviation Registry",
#                     source_document="District Industrial Infrastructure Master",
#                     source_url="https://www.aai.aero",
#                     source_page_or_chunk="District Connectivity Register",
#                     confidence_score=0.96,
#                     extraction_status="extracted",
#                     explanation=f"Exact airport distance for district {location_name} from Location Master",
#                     timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                     nic_code=nic_code,
#                     provenance="Airports Authority of India (AAI) Cargo Registry"
#                 )
#             if mcode == "LOG-POR-001" and loc_record.get("nearest_port_km") is not None:
#                 port_n = loc_record.get("nearest_port_name") or loc_record.get("major_port_access") or "Port"
#                 return ExtractedMetricValue(
#                     location_name=location_name,
#                     metric_code=metric.metric_code,
#                     metric_name=metric.metric_name,
#                     raw_value=float(loc_record["nearest_port_km"]),
#                     unit="km",
#                     year=2024,
#                     source_agency="Indian Ports Association (IPA)",
#                     source_type="Official Maritime Port Directory",
#                     source_document="Indian Ports Association (IPA) National Port Directory",
#                     source_url="https://ipa.nic.in",
#                     source_page_or_chunk="Major & Non-Major Port Registry Page 14",
#                     confidence_score=0.96,
#                     extraction_status="extracted",
#                     explanation=f"Exact distance to {port_n} for {location_name} from Port Master",
#                     timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                     nic_code=nic_code,
#                     provenance="Indian Ports Association (IPA) Official Distance Registry"
#                 )

#         if mcode in metric_field_map:
#             field_name, unit, src_doc, agency, url, chunk = metric_field_map[mcode]
#             raw_val = state_census.get(field_name, None)
            
#             # If missing from baseline census, return None with status missing (NEVER substitute reference_value)
#             if raw_val is None:
#                 return ExtractedMetricValue(
#                     location_name=location_name,
#                     metric_code=metric.metric_code,
#                     metric_name=metric.metric_name,
#                     raw_value=None,
#                     unit=unit,
#                     year=OfficialSourceFetcher.extract_dynamic_year(url=url, document_name=src_doc),
#                     source_agency=agency,
#                     source_type="Official Public Record",
#                     source_document=src_doc,
#                     source_url=url,
#                     source_page_or_chunk="N/A",
#                     confidence_score=0.0,
#                     extraction_status="missing",
#                     explanation=f"Field '{field_name}' not available in verified records for {location_name}",
#                     timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                     nic_code=nic_code,
#                     provenance=f"{agency} - {src_doc}"
#                 )

#             # Document provenance for inherited district values
#             expl = f"Official statistical extract from {agency} ({src_doc}) for {state_part}"
#             prov = f"{agency} - {src_doc}"
#             if is_district:
#                 expl = f"District {location_name} inherits macro state attribute from parent state {state_part} ({src_doc})"
#                 prov = f"Inherited from parent state ({state_part}) {src_doc}"

#             return ExtractedMetricValue(
#                 location_name=location_name,
#                 metric_code=metric.metric_code,
#                 metric_name=metric.metric_name,
#                 raw_value=float(raw_val),
#                 unit=unit,
#                 year=OfficialSourceFetcher.extract_dynamic_year(url=url, document_name=src_doc),
#                 source_agency=agency,
#                 source_type="Official Public Record",
#                 source_document=src_doc,
#                 source_url=url,
#                 source_page_or_chunk=f"{chunk}, Row/State: {state_part}",
#                 confidence_score=0.96,
#                 extraction_status="extracted",
#                 explanation=expl,
#                 timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                 nic_code=nic_code,
#                 provenance=prov
#             )

#         # 4. Domain-specific qualitative scores (0-10) grounded in location master attributes
#         if metric.metric_code in ["MFG-CLU-001", "REG-LAN-001"]:
#             land_score = loc_record.get("land_availability_rating") if loc_record else None
#             if land_score is not None:
#                 return ExtractedMetricValue(
#                     location_name=location_name,
#                     metric_code=metric.metric_code,
#                     metric_name=metric.metric_name,
#                     raw_value=float(land_score),
#                     unit=metric.unit,
#                     year=OfficialSourceFetcher.extract_dynamic_year(document_name="Location Master Infrastructure Registry"),
#                     source_document="Location Master Infrastructure Registry",
#                     source_page_or_chunk="Industrial Site Survey",
#                     confidence_score=0.90,
#                     extraction_status="extracted",
#                     explanation=f"Location master verified land availability index for {location_name}",
#                     timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                     nic_code=nic_code,
#                     provenance="India Industrial Land Bank (IILB) Grounded Master"
#                 )

#         if metric.metric_code in ["HLT-POW-001", "IT-POW-001"] and str(metric.scoring_type).upper() == "QUAL":
#             power_score = loc_record.get("power_reliability_rating") if loc_record else None
#             if power_score is not None:
#                 return ExtractedMetricValue(
#                     location_name=location_name,
#                     metric_code=metric.metric_code,
#                     metric_name=metric.metric_name,
#                     raw_value=float(power_score),
#                     unit=metric.unit,
#                     year=OfficialSourceFetcher.extract_dynamic_year(document_name="Location Master Infrastructure Registry"),
#                     source_document="Location Master Infrastructure Registry",
#                     source_page_or_chunk="Utility Quality Rating",
#                     confidence_score=0.90,
#                     extraction_status="extracted",
#                     explanation=f"Location master utility quality index for {location_name}",
#                     timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#                     nic_code=nic_code,
#                     provenance="State Utility Infrastructure Assessment"
#                 )

#         # For any remaining metrics with no primary data: return raw_value=0.0 and extraction_status='missing'
#         # NEVER substitute arbitrary 8.5/7.8 or reference values
#         doc_name = metric.expected_document or metric.source_name or "Official Records"
#         src_url = metric.canonical_source_url or metric.source_url or ""
#         dyn_year = OfficialSourceFetcher.extract_dynamic_year(url=src_url, document_name=doc_name)
#         return ExtractedMetricValue(
#             location_name=location_name,
#             metric_code=metric.metric_code,
#             metric_name=metric.metric_name,
#             raw_value=None,
#             unit=metric.unit,
#             year=dyn_year,
#             source_agency=metric.source_agency or "Official Records",
#             source_type=metric.source_type or "Govt Report / Policy",
#             source_document=doc_name,
#             source_url=src_url,
#             source_page_or_chunk=metric.expected_table or "N/A",
#             confidence_score=0.0,
#             extraction_status="missing",
#             explanation=f"Primary extracted data not available in verified public records for '{metric.metric_name}' in {location_name}",
#             timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
#             nic_code=nic_code,
#             provenance="Official Public Data Engine (Unverified / Missing)"
#         )
        

    @staticmethod
    def _lookup_location_record(location_name: str) -> Optional[Dict[str, Any]]:
        try:
            locs_master = get_all_locations()
            if not locs_master.empty:
                m_match = locs_master[locs_master["location_name"] == location_name]
                if not m_match.empty:
                    return m_match.iloc[0].to_dict()
        except Exception:
            return None
        return None

    
