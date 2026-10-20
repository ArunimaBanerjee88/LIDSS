"""Base Source Adapter Interface for EY LIDSS."""

from abc import ABC, abstractmethod
from typing import List, Optional, Tuple, Dict, Any
from src.models import MetricMetadata, ExtractedMetricValue
from src.extraction.source_fetcher import global_source_fetcher


class BaseSourceAdapter(ABC):
    """Abstract base class for all official government data source adapters."""

    adapter_name: str = "BaseAdapter"
    agency_name: str = "Official Agency"
    canonical_url: str = ""
    source_type: str = "Govt Report / Policy"
    supported_metrics: List[str] = []

    def __init__(self):
        self.fetcher = global_source_fetcher

    def check_reachability(self) -> Tuple[bool, str]:
        """Verify whether the official agency portal is currently reachable."""
        if not self.canonical_url:
            return False, "No canonical URL registered"
        ok, code, msg = self.fetcher.check_reachability(self.canonical_url)
        return ok, msg

    @abstractmethod
    def extract(
        self,
        metric: MetricMetadata,
        location_name: str,
        geography_level: str = "State",
        force_refresh: bool = False
    ) -> Optional[ExtractedMetricValue]:
        """Extract evidence-grounded metric value for candidate location.
        
        Must return None if data is not available from this official source.
        Must NEVER substitute synthetic or guessed benchmark values.
        """
        pass
