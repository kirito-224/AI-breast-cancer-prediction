"""Provider-neutral interface and safe provider errors."""

from abc import ABC, abstractmethod


class ProviderError(RuntimeError):
    """Base class that deliberately carries no prompt or credential content."""


class ProviderConfigurationError(ProviderError):
    pass


class ProviderRateLimited(ProviderError):
    pass


class ProviderUnavailable(ProviderError):
    pass


class BaseProvider(ABC):
    @abstractmethod
    def generate_json(self, prompt: str, schema: dict) -> str:
        """Generate schema-constrained JSON, raising only safe provider errors."""
