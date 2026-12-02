"""Public errors for configuration, requests, and expected operational failures."""

from pathlib import Path


class MineFlowError(Exception):
    """Base exception for invalid MineFlow operations."""


class ConfigurationError(MineFlowError):
    """Invalid miner configuration or collector registration."""


class InvalidRequestError(MineFlowError):
    """Invalid collection request."""


class UnknownResourceError(InvalidRequestError):
    """No collector is registered for the requested resource."""


class OperationalError(MineFlowError):
    """Expected source or collector failure eligible for partial results."""


class ExportError(MineFlowError):
    """Expected export failure, separate from the collection outcome."""

    def __init__(self, message: str, *, published_paths: tuple[Path, ...] = ()) -> None:
        super().__init__(message)
        self.published_paths = published_paths


class ExportConfigurationError(ExportError, ConfigurationError):
    """Invalid export format or options."""


class ExportFormatError(ExportConfigurationError):
    """An unknown or conflicting export format."""


class ExportSerializationError(ExportError):
    """A value cannot be represented by the selected schema."""


class ExportDestinationError(ExportError):
    """The destination or its directory is invalid."""


class ExportConflictError(ExportDestinationError):
    """A destination entry already exists and overwrite was refused."""


class ExportWriteError(ExportError):
    """Writing or publishing a staged file failed."""
