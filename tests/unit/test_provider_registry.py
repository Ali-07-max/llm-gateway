import pytest

from llm_gateway.providers import (
    MockProvider,
    ProviderNotRegisteredError,
    ProviderRegistry,
    create_default_registry,
)


def test_register_and_retrieve_provider():
    registry = ProviderRegistry()
    mock = MockProvider()

    registry.register(mock)

    assert registry.get("mock") is mock
    assert registry.has("mock")


def test_duplicate_provider_registration_is_rejected():
    registry = ProviderRegistry()

    registry.register(MockProvider())

    with pytest.raises(ValueError, match="already registered"):
        registry.register(MockProvider())


def test_unknown_provider_raises_error():
    registry = ProviderRegistry()

    with pytest.raises(ProviderNotRegisteredError):
        registry.get("unknown")


def test_default_registry_contains_mock_provider():
    registry = create_default_registry()

    assert registry.keys() == ("mock",)
    assert isinstance(registry.get("mock"), MockProvider)


def test_provider_key_must_be_lowercase():
    registry = ProviderRegistry()
    provider = MockProvider()
    provider.provider_key = "Mock"

    with pytest.raises(ValueError, match="lowercase"):
        registry.register(provider)
