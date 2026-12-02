"""Public errors for configuration, requests, and expected operational failures."""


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
