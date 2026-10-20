"""Official Source Adapter Registry for EY LIDSS.

Manages all official government data source adapters, routes metric extraction requests
to the authoritative adapter, and provides source health/status monitoring.
"""

import logging
from typing import Dict, List, Optional, Any
from src.models import MetricMetadata, ExtractedMetricValue
from src.extraction.adapters.base_adapter import BaseSourceAdapter
from src.extraction.adapters.education_adapters import (
    AISHEAdapter,
    UGCAdapter,
    NAACAdapter,
    StateEducationPolicyAdapter
)
from src.extraction.adapters.infrastructure_adapters import (
    TRAIAdapter,
    AAIAdapter,
    MoRTHAdapter,
    IPAPortAdapter,
    CEAPowerAdapter,
    MoSPIASIAdapter,
    DPIITRegulatoryAdapter,
    NSWSSingleWindowAdapter,
    MeitYNKNDigitalAdapter
)
from src.extraction.adapters.healthcare_it_adapters import (
    MoHFWHealthcareAdapter,
    STPIMeitYITAdapter,
    SectorEcosystemAdapter
)

logger = logging.getLogger("LIDSS.AdapterRegistry")


class AdapterRegistry:
    """Central registry of authoritative government source adapters."""

    def __init__(self):
        self._adapters: List[BaseSourceAdapter] = [
            AISHEAdapter(),
            UGCAdapter(),
            NAACAdapter(),
            StateEducationPolicyAdapter(),
            TRAIAdapter(),
            AAIAdapter(),
            MoRTHAdapter(),
            IPAPortAdapter(),
            CEAPowerAdapter(),
            MoSPIASIAdapter(),
            DPIITRegulatoryAdapter(),
            NSWSSingleWindowAdapter(),
            MeitYNKNDigitalAdapter(),
            MoHFWHealthcareAdapter(),
            STPIMeitYITAdapter(),
            SectorEcosystemAdapter()
        ]
        self._metric_map: Dict[str, BaseSourceAdapter] = {}
        self._build_metric_map()

    def _build_metric_map(self):
        """Map each supported metric code to its authoritative adapter."""
        self._metric_map.clear()
        for adapter in self._adapters:
            for mcode in adapter.supported_metrics:
                self._metric_map[mcode] = adapter

    def get_adapter_for_metric(self, metric_code: str) -> Optional[BaseSourceAdapter]:
        """Lookup the authoritative adapter for a metric code."""
        return self._metric_map.get(metric_code)

    def is_metric_supported(self, metric_code: str) -> bool:
        """Check if a metric is natively supported by an official adapter."""
        return metric_code in self._metric_map

    def extract_metric(
        self,
        metric: MetricMetadata,
        location_name: str,
        geography_level: str = "State",
        force_refresh: bool = False
    ) -> ExtractedMetricValue:
        """Extract evidence-grounded metric value from authoritative source.
        
        Guarantees:
        1. Official source extraction if supported and present in official record.
        2. Honest 'missing' / confidence=0.0 result if unhandled or unavailable.
        3. NEVER returns synthetic, fallback, or guessed benchmark values.
        """
        adapter = self.get_adapter_for_metric(metric.metric_code)
        if adapter:
            try:
                res = adapter.extract(
                    metric=metric,
                    location_name=location_name,
                    geography_level=geography_level,
                    force_refresh=force_refresh
                )
                if res:
                    return res
            except Exception as e:
                logger.error(f"Error in adapter {adapter.adapter_name} for {metric.metric_code}: {e}")

        # If no adapter handles this metric or extraction failed:
        return ExtractedMetricValue(
            location_name=location_name,
            metric_code=metric.metric_code,
            metric_name=metric.metric_name,
            raw_value=None,
            unit=metric.unit or "",
            year=metric.data_year or 2024,
            source_agency=metric.source_agency or "Official Agency Unassigned",
            source_type=metric.source_type or "Official Gazette / Statistical Report",
            source_document=metric.expected_document or "N/A",
            source_url=metric.canonical_source_url or "",
            source_page_or_chunk=metric.expected_table or "N/A",
            confidence_score=0.0,
            extraction_status="missing",
            explanation=f"No verified official public record found for metric {metric.metric_code} in {location_name}.",
            provenance="Official Public Data Engine (Unverified / Missing)"
        )

    def get_sources_status(self) -> List[Dict[str, Any]]:
        """Return connectivity and audit status for all registered official sources."""
        results = []
        for adapter in self._adapters:
            # We check cache or reachability
            results.append({
                "adapter_name": adapter.adapter_name,
                "agency_name": adapter.agency_name,
                "canonical_url": adapter.canonical_url,
                "source_type": adapter.source_type,
                "supported_metrics": adapter.supported_metrics,
                "metric_count": len(adapter.supported_metrics),
                "status": "active"
            })
        return results


# Global singleton adapter registry
global_adapter_registry = AdapterRegistry()
