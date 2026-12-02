"""A generic and extensible library for mining software repositories."""

from ._version import __version__
from .contracts import (
    Collector,
    ContextProvider,
    Enricher,
    Exporter,
    Provider,
    RequestProvider,
    RequestSession,
)
from .errors import (
    ConfigurationError,
    ExportConfigurationError,
    ExportConflictError,
    ExportDestinationError,
    ExportError,
    ExportFormatError,
    ExportSerializationError,
    ExportWriteError,
    InvalidRequestError,
    MineFlowError,
    OperationalError,
    UnknownResourceError,
)
from .exporters import CSVExporter, JSONExporter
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
    "ExportConfigurationError",
    "ExportConflictError",
    "ExportDestinationError",
    "ExportError",
    "ExportFormatError",
    "ExportSerializationError",
    "ExportWriteError",
    "Exporter",
    "CSVExporter",
    "JSONExporter",
    "InvalidRequestError",
    "MineFlowError",
    "Miner",
    "OperationalError",
    "Provider",
    "RequestProvider",
    "RequestSession",
    "RecordFilter",
    "UnknownResourceError",
    "__version__",
]
