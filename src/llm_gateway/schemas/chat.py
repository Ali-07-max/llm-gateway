"""OpenAI-compatible chat completion request and response schemas."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ChatMessage(BaseModel):
    """A message supplied to the chat completion API."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "developer", "user", "assistant"]
    content: str = Field(min_length=1)


class ChatCompletionRequest(BaseModel):
    """Public chat completion request."""

    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
    )

    model: str = Field(min_length=1, max_length=150)
    messages: list[ChatMessage] = Field(min_length=1)

    temperature: float | None = Field(
        default=None,
        ge=0,
        le=2,
    )

    max_tokens: int | None = Field(
        default=None,
        gt=0,
    )

    stream: bool = False
    provider: str | None = Field(
        default=None,
        min_length=1,
        max_length=50,
    )


class ChatCompletionMessage(BaseModel):
    """Assistant message in a completion response."""

    role: Literal["assistant"] = "assistant"
    content: str


class ChatCompletionChoice(BaseModel):
    """One generated completion choice."""

    index: int = 0
    message: ChatCompletionMessage
    finish_reason: Literal["stop", "length", "content_filter"]


class ChatCompletionUsage(BaseModel):
    """Token usage information."""

    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)


class GatewayMetadata(BaseModel):
    """Gateway-specific response metadata."""

    request_id: str
    provider: str
    actual_model: str
    fallback_used: bool
    attempt_count: int = Field(ge=1)
    usage_estimated: bool = False


class ChatCompletionResponse(BaseModel):
    """OpenAI-compatible chat completion response."""

    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int = Field(ge=0)
    model: str

    choices: list[ChatCompletionChoice] = Field(min_length=1)
    usage: ChatCompletionUsage

    gateway: GatewayMetadata
