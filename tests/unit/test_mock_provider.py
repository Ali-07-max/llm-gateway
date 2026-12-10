import pytest

from llm_gateway.providers import (
    MockProvider,
    ProviderError,
    ProviderMessage,
    ProviderRequest,
)


@pytest.fixture
def sample_request():
    return ProviderRequest(
        model="mock-chat-v1",
        messages=(
            ProviderMessage(
                role="system",
                content="You are a helpful assistant.",
            ),
            ProviderMessage(
                role="user",
                content="Explain what an LLM gateway does.",
            ),
        ),
        temperature=0,
        max_tokens=100,
    )


@pytest.mark.asyncio
async def test_mock_provider_returns_completion(sample_request):
    provider = MockProvider()

    result = await provider.complete(sample_request)

    assert result.model == "mock-chat-v1"
    assert result.content == ("Mock response to: Explain what an LLM gateway does.")
    assert result.finish_reason == "stop"
    assert result.usage.estimated is True
    assert result.usage.total_tokens == (
        result.usage.input_tokens + result.usage.output_tokens
    )


@pytest.mark.asyncio
async def test_mock_provider_is_deterministic(sample_request):
    provider = MockProvider()

    first_result = await provider.complete(sample_request)
    second_result = await provider.complete(sample_request)

    assert first_result == second_result


@pytest.mark.asyncio
async def test_mock_provider_respects_max_tokens():
    provider = MockProvider()

    request = ProviderRequest(
        model="mock-chat-v1",
        messages=(
            ProviderMessage(
                role="user",
                content="Hello there.",
            ),
        ),
        max_tokens=2,
    )

    result = await provider.complete(request)

    assert result.content == "Mock response"
    assert result.finish_reason == "length"


@pytest.mark.asyncio
async def test_mock_provider_requires_user_message():
    provider = MockProvider()

    request = ProviderRequest(
        model="mock-chat-v1",
        messages=(
            ProviderMessage(
                role="system",
                content="You are helpful.",
            ),
        ),
    )

    with pytest.raises(ProviderError) as error:
        await provider.complete(request)

    assert error.value.code == "invalid_request"
    assert error.value.retryable is False


@pytest.mark.asyncio
async def test_mock_provider_simulates_retryable_failure(sample_request):
    provider = MockProvider(failure_mode="retryable")

    with pytest.raises(ProviderError) as error:
        await provider.complete(sample_request)

    assert error.value.code == "mock_transient_error"
    assert error.value.retryable is True
    assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_mock_provider_simulates_timeout(sample_request):
    provider = MockProvider(failure_mode="timeout")

    with pytest.raises(ProviderError) as error:
        await provider.complete(sample_request)

    assert error.value.code == "provider_timeout"
    assert error.value.retryable is True
    assert error.value.status_code == 504
