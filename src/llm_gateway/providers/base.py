"""Common contracts for all LLM provider adapters."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal

ProviderRole = Literal["system", "developer", "user", "assistant"]

FinishReason = Literal["stop", "length", "content_filter"]


@dataclass(frozen=True, slots=True)
class ProviderMessage:
    """Normalized message passed to a provider."""

    role: ProviderRole
    content: str


@dataclass(frozen=True, slots=True)
class ProviderRequest:
    """Normalized completion request."""

    model: str
    messages: tuple[ProviderMessage, ...]
    temperature: float | None = None
    max_tokens: int | None = None


@dataclass(frozen=True, slots=True)
class ProviderUsage:
    """Provider token usage or deterministic usage estimate."""

    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated: bool = False


@dataclass(frozen=True, slots=True)
class ProviderResult:
    """Normalized result returned by a provider."""

    content: str
    model: str
    usage: ProviderUsage
    finish_reason: FinishReason = "stop"


class ProviderError(Exception):
    """Normalized provider execution error."""

    def __init__(
        self,
        message: str,
        *,
        code: str,
        retryable: bool,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)

        self.code = code
        self.retryable = retryable
        self.status_code = status_code


class ProviderAdapter(ABC):
    """Abstract interface implemented by every provider adapter."""

    provider_key: str

    @abstractmethod
    async def complete(
        self,
        request: ProviderRequest,
    ) -> ProviderResult:
        """Execute a non-streaming completion request."""

        raise NotImplementedError
