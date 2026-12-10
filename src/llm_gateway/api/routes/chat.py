"""Authenticated chat completion endpoint."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from llm_gateway.api.circuit_breaker_dependencies import (
    get_circuit_breaker_manager,
)
from llm_gateway.api.dependencies import (
    AuthenticatedPrincipal,
    get_current_principal,
)
from llm_gateway.api.provider_dependencies import get_provider_registry
from llm_gateway.db.session import get_db_session
from llm_gateway.infrastructure.circuit_breaker import CircuitBreakerManager
from llm_gateway.providers import ProviderRegistry
from llm_gateway.schemas.chat import (
    ChatCompletionRequest,
    ChatCompletionResponse,
)
from llm_gateway.services.chat_completion import ChatCompletionService

router = APIRouter(tags=["Chat Completions"])


@router.post(
    "/v1/chat/completions",
    response_model=ChatCompletionResponse,
)
async def create_chat_completion(
    payload: ChatCompletionRequest,
    request: Request,
    circuit_breaker: Annotated[
        CircuitBreakerManager,
        Depends(get_circuit_breaker_manager),
    ],
    principal: Annotated[
        AuthenticatedPrincipal,
        Depends(get_current_principal),
    ],
    session: Annotated[
        AsyncSession,
        Depends(get_db_session),
    ],
    registry: Annotated[
        ProviderRegistry,
        Depends(get_provider_registry),
    ],
) -> ChatCompletionResponse:
    """Authenticate the caller and execute a persisted completion."""

    service = ChatCompletionService(
        session=session,
        registry=registry,
        circuit_breaker=circuit_breaker,
    )

    return await service.complete(
        payload,
        user_id=principal.user_id,
        api_key_id=principal.api_key_id,
        team_id=principal.team_id,
        trace_id=request.state.trace_id,
    )
