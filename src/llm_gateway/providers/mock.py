"""Deterministic mock provider for development and testing."""

from typing import Literal

from llm_gateway.providers.base import (
    ProviderAdapter,
    ProviderError,
    ProviderRequest,
    ProviderResult,
    ProviderUsage,
)

FailureMode = Literal["none", "retryable", "timeout"]


class MockProvider(ProviderAdapter):
    """
    Local simulated LLM provider.

    This adapter does not call an external AI service.
    Its responses and token estimates are deterministic.
    """

    provider_key = "mock"

    def __init__(self, failure_mode: FailureMode = "none") -> None:
        if failure_mode not in ("none", "retryable", "timeout"):
            raise ValueError(f"Unsupported mock failure mode: {failure_mode}")

        self.failure_mode = failure_mode

    async def complete(
        self,
        request: ProviderRequest,
    ) -> ProviderResult:

        if self.failure_mode == "retryable":
            raise ProviderError(
                "Simulated temporary mock-provider failure.",
                code="mock_transient_error",
                retryable=True,
                status_code=503,
            )

        if self.failure_mode == "timeout":
            raise ProviderError(
                "Simulated mock-provider timeout.",
                code="provider_timeout",
                retryable=True,
                status_code=504,
            )

        user_messages = [
            message for message in request.messages if message.role == "user"
        ]

        if not user_messages:
            raise ProviderError(
                "At least one user message is required.",
                code="invalid_request",
                retryable=False,
                status_code=400,
            )

        last_user_message = user_messages[-1]

        content = f"Mock response to: {last_user_message.content}"

        output_words = content.split()
        finish_reason = "stop"

        # Use word count as a deterministic approximation.
        # This is NOT a real model tokenizer.
        if request.max_tokens is not None:
            if len(output_words) > request.max_tokens:
                output_words = output_words[: request.max_tokens]
                finish_reason = "length"

        content = " ".join(output_words)

        input_tokens = sum(len(message.content.split()) for message in request.messages)

        output_tokens = len(output_words)

        usage = ProviderUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            estimated=True,
        )

        return ProviderResult(
            content=content,
            model=request.model,
            usage=usage,
            finish_reason=finish_reason,
        )
