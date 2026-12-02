"""A generic and extensible library for mining software repositories."""

from ._version import __version__
from .contracts import Collector, ContextProvider, Provider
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
