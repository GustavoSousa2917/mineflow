"""A generic and extensible library for mining software repositories."""

from ._version import __version__
from .contracts import Collector, ContextProvider, Enricher, Provider
from .errors import (
    ConfigurationError,
    InvalidRequestError,
    MineFlowError,
    OperationalError,
    UnknownResourceError,
)
from .filters import RecordFilter
from .miner import Miner
from .models import (
    CollectionContext,
    CollectionFailure,
    CollectionRequest,
    CollectionResult,
    CollectionStatus,
    Enrichment,
    EnrichmentAttempt,
    ExecutionManifest,
)

__all__ = [
    "CollectionContext",
    "CollectionFailure",
    "CollectionRequest",
    "CollectionResult",
    "CollectionStatus",
    "Collector",
    "ConfigurationError",
    "ContextProvider",
    "Enricher",
    "Enrichment",
    "EnrichmentAttempt",
    "ExecutionManifest",
    "InvalidRequestError",
    "MineFlowError",
    "Miner",
    "OperationalError",
    "Provider",
    "RecordFilter",
    "UnknownResourceError",
    "__version__",
]
