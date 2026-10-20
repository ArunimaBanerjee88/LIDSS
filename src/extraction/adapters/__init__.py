"""Official Data Source Adapters for EY LIDSS."""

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
    CEAPowerAdapter,
    MoSPIASIAdapter,
    DPIITRegulatoryAdapter,
    MeitYNKNDigitalAdapter
)
from src.extraction.adapters.healthcare_it_adapters import (
    MoHFWHealthcareAdapter,
    STPIMeitYITAdapter,
    SectorEcosystemAdapter
)
from src.extraction.adapters.registry import (
    AdapterRegistry,
    global_adapter_registry
)

__all__ = [
    "BaseSourceAdapter",
    "AISHEAdapter",
    "UGCAdapter",
    "NAACAdapter",
    "StateEducationPolicyAdapter",
    "TRAIAdapter",
    "AAIAdapter",
    "MoRTHAdapter",
    "CEAPowerAdapter",
    "MoSPIASIAdapter",
    "DPIITRegulatoryAdapter",
    "MeitYNKNDigitalAdapter",
    "MoHFWHealthcareAdapter",
    "STPIMeitYITAdapter",
    "SectorEcosystemAdapter",
    "AdapterRegistry",
    "global_adapter_registry"
]
