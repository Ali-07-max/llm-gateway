"""Registry for available LLM provider adapters."""

from llm_gateway.providers.base import ProviderAdapter
from llm_gateway.providers.mock import MockProvider


class ProviderNotRegisteredError(LookupError):
    """Raised when a requested provider has no registered adapter."""


class ProviderRegistry:
    """
    Central registry of provider adapters.

    Each provider key must be unique. Registration is explicit,
    making the available adapters easy to inspect and test.
    """

    def __init__(self) -> None:
        self._adapters: dict[str, ProviderAdapter] = {}

    def register(self, adapter: ProviderAdapter) -> None:
        """Register a provider adapter."""

        provider_key = adapter.provider_key

        if (
            not isinstance(provider_key, str)
            or not provider_key
            or provider_key != provider_key.strip()
            or not provider_key.replace("_", "").replace("-", "").isalnum()
            or provider_key.lower() != provider_key
        ):
            raise ValueError(
                "Provider adapter must have a valid lowercase provider_key."
            )

        if provider_key in self._adapters:
            raise ValueError(
                f"Provider adapter '{provider_key}' is already registered."
            )

        self._adapters[provider_key] = adapter

    def get(self, provider_key: str) -> ProviderAdapter:
        """Retrieve a registered adapter by provider key."""

        try:
            return self._adapters[provider_key]
        except KeyError:
            raise ProviderNotRegisteredError(
                f"No adapter registered for provider '{provider_key}'."
            ) from None

    def has(self, provider_key: str) -> bool:
        """Return whether an adapter is registered."""

        return provider_key in self._adapters

    def keys(self) -> tuple[str, ...]:
        """Return registered provider keys."""

        return tuple(sorted(self._adapters))


def create_default_registry() -> ProviderRegistry:
    """Create the application's default provider registry."""

    registry = ProviderRegistry()
    registry.register(MockProvider())
    return registry
