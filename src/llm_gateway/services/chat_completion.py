"""Database-driven chat completion orchestration with persistence."""

import asyncio
import logging
import time
import uuid
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from llm_gateway.db.models import (
    GatewayModel,
    GatewayRequest,
    Provider,
    ProviderHealthEvent,
    ProviderModel,
    RequestAttempt,
    RoutingPolicy,
    RoutingPolicyTarget,
    UsageRecord,
)
from llm_gateway.infrastructure.circuit_breaker import (
    CircuitBreakerManager,
    CircuitPermission,
)
from llm_gateway.providers import (
    ProviderError,
    ProviderMessage,
    ProviderNotRegisteredError,
    ProviderRegistry,
    ProviderRequest,
)
from llm_gateway.schemas.chat import (
    ChatCompletionChoice,
    ChatCompletionMessage,
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatCompletionUsage,
    GatewayMetadata,
)

logger = logging.getLogger("llm_gateway.routing")


class ChatCompletionServiceError(Exception):
    """Base exception for chat completion service errors."""

    def __init__(self, message: str, code: str) -> None:
        super().__init__(message)
        self.code = code


class GatewayModelNotFoundError(ChatCompletionServiceError):
    """Raised when the requested gateway model does not exist."""

    def __init__(self, alias: str) -> None:
        super().__init__(
            f"Gateway model '{alias}' was not found or is disabled.",
            "model_not_found",
        )


class ProviderHintNotAllowedError(ChatCompletionServiceError):
    """Raised when a provider hint is not an enabled routing target."""

    def __init__(self, provider: str) -> None:
        super().__init__(
            f"Provider '{provider}' is not an enabled target for this model.",
            "provider_not_allowed",
        )


class StreamingNotSupportedError(ChatCompletionServiceError):
    """Raised when streaming is requested before streaming is implemented."""

    def __init__(self) -> None:
        super().__init__(
            "Streaming is not implemented yet.",
            "streaming_not_supported",
        )


class NoAvailableProviderError(ChatCompletionServiceError):
    """Raised when no eligible provider target is available."""

    def __init__(self) -> None:
        super().__init__(
            "No enabled provider targets are available.",
            "no_provider_available",
        )


class ProviderExecutionFailedError(ChatCompletionServiceError):
    """Raised when all eligible provider attempts fail."""

    def __init__(self, last_error: ProviderError | None) -> None:
        self.last_error = last_error
        code = last_error.code if last_error else "provider_execution_failed"

        super().__init__(
            "All eligible provider attempts failed.",
            code,
        )


class ChatCompletionService:
    """Resolve logical models, execute providers and persist observations."""

    def __init__(
        self,
        session: AsyncSession,
        registry: ProviderRegistry,
        circuit_breaker: CircuitBreakerManager | None = None,
    ) -> None:
        self.session = session
        self.registry = registry
        self.circuit_breaker = circuit_breaker

    @staticmethod
    def _duration_ms(started_monotonic: float) -> int:
        """Calculate elapsed time using a monotonic clock."""

        return max(0, int((time.perf_counter() - started_monotonic) * 1000))

    def _finish_request(
        self,
        request_record: GatewayRequest,
        *,
        final_status: str,
        error_code: str | None,
        started_monotonic: float,
    ) -> None:
        """Finalize a persisted gateway request."""

        request_record.status = final_status
        request_record.error_code = error_code
        request_record.completed_at = datetime.now(UTC)
        request_record.duration_ms = self._duration_ms(started_monotonic)

    async def _persist_health_events(
        self,
        *,
        provider_id: UUID,
        event_types: tuple[str, ...],
        previous_state: str,
        current_state: str,
        trace_id: str,
        model_name: str,
        attempt_number: int,
        failure_count: int | None = None,
        error_code: str | None = None,
    ) -> None:
        """Persist circuit-breaker transitions in PostgreSQL."""

        if not event_types:
            return

        for event_type in event_types:
            severity = (
                "critical"
                if event_type == "circuit_opened"
                else "warning"
                if event_type == "circuit_half_open"
                else "info"
            )

            self.session.add(
                ProviderHealthEvent(
                    provider_id=provider_id,
                    event_type=event_type,
                    severity=severity,
                    error_code=error_code,
                    message=f"Provider circuit transitioned to {current_state}.",
                    details={
                        "previous_state": previous_state,
                        "current_state": current_state,
                        "request_id": f"req_{trace_id}",
                        "model": model_name,
                        "attempt_number": attempt_number,
                        "failure_count": failure_count,
                    },
                )
            )

        try:
            await self.session.commit()

        except Exception:
            await self.session.rollback()

            logger.exception(
                "Failed to persist provider health events",
                extra={
                    "event": "provider_health_event_persistence_failed",
                    "provider": str(provider_id),
                    "request_id": f"req_{trace_id}",
                    "error_code": "health_event_persistence_failed",
                },
            )

    async def _record_circuit_failure(
        self,
        *,
        provider: Provider,
        model: ProviderModel,
        permission: CircuitPermission | None,
        trace_id: str,
        attempt_number: int,
        error_code: str,
    ) -> None:
        """Record a retryable provider failure in the circuit breaker."""

        if self.circuit_breaker is None or permission is None:
            return

        transition = await self.circuit_breaker.record_failure(
            provider.provider_key,
            permission,
        )

        if transition is None:
            return

        await self._persist_health_events(
            provider_id=provider.id,
            event_types=transition.event_types,
            previous_state=transition.previous_state,
            current_state=transition.current_state,
            trace_id=trace_id,
            model_name=model.provider_model_name,
            attempt_number=attempt_number,
            failure_count=transition.failure_count,
            error_code=error_code,
        )

    async def _record_circuit_success(
        self,
        *,
        provider: Provider,
        model: ProviderModel,
        permission: CircuitPermission | None,
        trace_id: str,
        attempt_number: int,
    ) -> None:
        """Record successful provider execution and recovery."""

        if self.circuit_breaker is None or permission is None:
            return

        transition = await self.circuit_breaker.record_success(
            provider.provider_key,
            permission,
        )

        if transition is None:
            return

        await self._persist_health_events(
            provider_id=provider.id,
            event_types=transition.event_types,
            previous_state=transition.previous_state,
            current_state=transition.current_state,
            trace_id=trace_id,
            model_name=model.provider_model_name,
            attempt_number=attempt_number,
            failure_count=transition.failure_count,
        )

    async def complete(
        self,
        request: ChatCompletionRequest,
        *,
        user_id: UUID,
        api_key_id: UUID,
        team_id: UUID | None,
        trace_id: str,
    ) -> ChatCompletionResponse:
        """Execute a completion and persist its request lifecycle."""

        if request.stream:
            raise StreamingNotSupportedError()

        request_started = time.perf_counter()
        request_started_at = datetime.now(UTC)

        # 1. Resolve the logical gateway model.
        gateway_model = await self.session.scalar(
            select(GatewayModel).where(
                GatewayModel.alias == request.model,
                GatewayModel.is_enabled.is_(True),
            )
        )

        if gateway_model is None:
            raise GatewayModelNotFoundError(request.model)

        # 2. Resolve its enabled routing policy.
        policy = await self.session.scalar(
            select(RoutingPolicy).where(
                RoutingPolicy.id == gateway_model.routing_policy_id,
                RoutingPolicy.is_enabled.is_(True),
            )
        )

        if policy is None:
            raise NoAvailableProviderError()

        request_record = GatewayRequest(
            user_id=user_id,
            team_id=team_id,
            api_key_id=api_key_id,
            requested_model=request.model,
            status="pending",
            is_streaming=False,
            trace_id=trace_id,
            started_at=request_started_at,
            gateway_model_id=gateway_model.id,
            routing_policy_id=policy.id,
        )

        self.session.add(request_record)
        await self.session.flush()
        await self.session.commit()

        # 4. Load enabled targets in priority order.
        result = await self.session.execute(
            select(
                RoutingPolicyTarget,
                Provider,
                ProviderModel,
            )
            .join(
                Provider,
                Provider.id == RoutingPolicyTarget.provider_id,
            )
            .join(
                ProviderModel,
                (ProviderModel.id == RoutingPolicyTarget.model_id)
                & (ProviderModel.provider_id == RoutingPolicyTarget.provider_id),
            )
            .where(
                RoutingPolicyTarget.routing_policy_id == policy.id,
                RoutingPolicyTarget.is_enabled.is_(True),
                Provider.is_enabled.is_(True),
                ProviderModel.is_enabled.is_(True),
            )
            .order_by(RoutingPolicyTarget.priority.asc())
        )

        targets = result.all()

        if request.provider:
            targets = [
                target
                for target in targets
                if target[1].provider_key == request.provider
            ]

            if not targets:
                self._finish_request(
                    request_record,
                    final_status="rejected",
                    error_code="provider_not_allowed",
                    started_monotonic=request_started,
                )
                await self.session.commit()
                raise ProviderHintNotAllowedError(request.provider)

        if not targets:
            self._finish_request(
                request_record,
                final_status="failed",
                error_code="no_provider_available",
                started_monotonic=request_started,
            )
            await self.session.commit()
            raise NoAvailableProviderError()

        # 5. Normalize the request for provider adapters.
        provider_messages = tuple(
            ProviderMessage(
                role=message.role,
                content=message.content,
            )
            for message in request.messages
        )

        max_attempts = min(policy.max_attempts, len(targets))
        attempt_count = 0
        skipped_circuit_count = 0
        last_error: ProviderError | None = None

        successful_result = None
        successful_provider = None
        fallback_used = False

        loop = asyncio.get_running_loop()
        deadline = loop.time() + policy.total_timeout_ms / 1000

        # 6. Execute eligible provider targets in priority order.
        for target_index, (_, provider, model) in enumerate(targets):
            # Only actual provider executions consume the attempt limit.
            if attempt_count >= max_attempts:
                break

            remaining_time = deadline - loop.time()

            if remaining_time <= 0:
                last_error = ProviderError(
                    "Gateway total timeout exceeded.",
                    code="gateway_timeout",
                    retryable=True,
                    status_code=504,
                )
                break

            timeout_seconds = min(
                policy.provider_timeout_ms / 1000,
                remaining_time,
            )

            # Check Redis before creating a provider attempt.
            circuit_permission = None

            if self.circuit_breaker is not None:
                circuit_permission = await self.circuit_breaker.allow_request(
                    provider.provider_key,
                    probe_lease_ms=int(timeout_seconds * 1000) + 5000,
                )

                if not circuit_permission.allowed:
                    skipped_circuit_count += 1
                    logger.warning(
                        "Provider skipped by circuit breaker",
                        extra={
                            "event": "provider_circuit_blocked",
                            "request_id": f"req_{trace_id}",
                            "provider": provider.provider_key,
                            "model": model.provider_model_name,
                            "attempt_number": attempt_count + 1,
                            "error_code": "circuit_open",
                        },
                    )

                    continue

                # Record admission of a half-open recovery probe.
                if circuit_permission.state == "half_open":
                    await self._persist_health_events(
                        provider_id=provider.id,
                        event_types=("circuit_half_open",),
                        previous_state="open",
                        current_state="half_open",
                        trace_id=trace_id,
                        model_name=model.provider_model_name,
                        attempt_number=attempt_count + 1,
                    )

            if target_index > 0:
                fallback_used = True

            attempt_count += 1
            attempt_started = time.perf_counter()
            attempt_started_at = datetime.now(UTC)
            attempt_record = RequestAttempt(
                request_id=request_record.id,
                provider_id=provider.id,
                model_id=model.id,
                attempt_number=attempt_count,
                is_fallback=target_index > 0,
                status="pending",
                started_at=attempt_started_at,
            )

            self.session.add(attempt_record)
            await self.session.flush()

            # Commit the pending attempt before contacting the provider.
            await self.session.commit()
            logger.info(
                "Provider attempt started",
                extra={
                    "event": "provider_attempt_started",
                    "request_id": f"req_{trace_id}",
                    "provider": provider.provider_key,
                    "model": model.provider_model_name,
                    "attempt_number": attempt_count,
                },
            )
            try:
                adapter = self.registry.get(provider.provider_key)

            except ProviderNotRegisteredError:
                error = ProviderError(
                    "No adapter is registered for this provider.",
                    code="provider_adapter_unavailable",
                    retryable=True,
                    status_code=503,
                )

                attempt_record.status = "failed"
                attempt_record.http_status_code = 503
                attempt_record.error_code = error.code
                attempt_record.error_message = str(error)
                attempt_record.completed_at = datetime.now(UTC)
                attempt_record.latency_ms = self._duration_ms(attempt_started)

                await self.session.commit()
                if (
                    self.circuit_breaker is not None
                    and circuit_permission is not None
                    and circuit_permission.state == "half_open"
                ):
                    await self.circuit_breaker.release_probe(
                        provider.provider_key,
                        circuit_permission,
                    )
                logger.warning(
                    "Provider attempt failed",
                    extra={
                        "event": "provider_attempt_failed",
                        "request_id": f"req_{trace_id}",
                        "provider": provider.provider_key,
                        "model": model.provider_model_name,
                        "attempt_number": attempt_count,
                        "error_code": error.code,
                    },
                )
                last_error = error
                continue

            try:
                async with asyncio.timeout(timeout_seconds):
                    provider_result = await adapter.complete(
                        ProviderRequest(
                            model=model.provider_model_name,
                            messages=provider_messages,
                            temperature=request.temperature,
                            max_tokens=request.max_tokens,
                        )
                    )

            except TimeoutError:
                error = ProviderError(
                    "Provider execution timed out.",
                    code="provider_timeout",
                    retryable=True,
                    status_code=504,
                )

                attempt_record.status = "timed_out"
                attempt_record.http_status_code = 504
                attempt_record.error_code = error.code
                attempt_record.error_message = str(error)
                attempt_record.completed_at = datetime.now(UTC)
                attempt_record.latency_ms = self._duration_ms(attempt_started)

                await self.session.commit()
                await self._record_circuit_failure(
                    provider=provider,
                    model=model,
                    permission=circuit_permission,
                    trace_id=trace_id,
                    attempt_number=attempt_count,
                    error_code=error.code,
                )
                logger.warning(
                    "Provider attempt timed out",
                    extra={
                        "event": "provider_attempt_timed_out",
                        "request_id": f"req_{trace_id}",
                        "provider": provider.provider_key,
                        "model": model.provider_model_name,
                        "attempt_number": attempt_count,
                        "error_code": error.code,
                    },
                )
                last_error = error
                continue

            except ProviderError as error:
                timed_out = error.status_code == 504 or error.code in (
                    "provider_timeout",
                    "gateway_timeout",
                )

                attempt_record.status = "timed_out" if timed_out else "failed"
                attempt_record.http_status_code = error.status_code
                attempt_record.error_code = error.code
                attempt_record.error_message = str(error)
                attempt_record.completed_at = datetime.now(UTC)
                attempt_record.latency_ms = self._duration_ms(attempt_started)

                await self.session.commit()
                if error.retryable:
                    await self._record_circuit_failure(
                        provider=provider,
                        model=model,
                        permission=circuit_permission,
                        trace_id=trace_id,
                        attempt_number=attempt_count,
                        error_code=error.code,
                    )
                else:
                    # The provider responded, so availability is demonstrated.
                    # Do not count a client or configuration error as a health failure.
                    await self._record_circuit_success(
                        provider=provider,
                        model=model,
                        permission=circuit_permission,
                        trace_id=trace_id,
                        attempt_number=attempt_count,
                    )
                event_name = (
                    "provider_attempt_timed_out"
                    if timed_out
                    else "provider_attempt_failed"
                )

                log_message = (
                    "Provider attempt timed out"
                    if timed_out
                    else "Provider attempt failed"
                )

                logger.warning(
                    log_message,
                    extra={
                        "event": event_name,
                        "request_id": f"req_{trace_id}",
                        "provider": provider.provider_key,
                        "model": model.provider_model_name,
                        "attempt_number": attempt_count,
                        "error_code": error.code,
                    },
                )
                last_error = error

                if not error.retryable:
                    break

                continue
            except Exception:
                # Do not persist or log the raw exception message because it
                # could contain sensitive upstream response information.
                error = ProviderError(
                    "Provider adapter encountered an unexpected error.",
                    code="provider_adapter_error",
                    retryable=True,
                    status_code=502,
                )

                attempt_record.status = "failed"
                attempt_record.http_status_code = 502
                attempt_record.error_code = error.code
                attempt_record.error_message = str(error)
                attempt_record.completed_at = datetime.now(UTC)
                attempt_record.latency_ms = self._duration_ms(attempt_started)

                await self.session.commit()

                await self._record_circuit_failure(
                    provider=provider,
                    model=model,
                    permission=circuit_permission,
                    trace_id=trace_id,
                    attempt_number=attempt_count,
                    error_code=error.code,
                )

                logger.error(
                    "Provider adapter raised an unexpected exception",
                    extra={
                        "event": "provider_adapter_error",
                        "request_id": f"req_{trace_id}",
                        "provider": provider.provider_key,
                        "model": model.provider_model_name,
                        "attempt_number": attempt_count,
                        "error_code": error.code,
                    },
                )

                last_error = error
                continue
            # 7. Persist successful attempt and usage.
            attempt_record.status = "succeeded"
            attempt_record.http_status_code = 200
            attempt_record.completed_at = datetime.now(UTC)
            attempt_record.latency_ms = self._duration_ms(attempt_started)

            usage_record = UsageRecord(
                request_attempt_id=attempt_record.id,
                input_tokens=provider_result.usage.input_tokens,
                output_tokens=provider_result.usage.output_tokens,
                usage_source=(
                    "gateway_estimated"
                    if provider_result.usage.estimated
                    else "provider_reported"
                ),
                # Monetary cost stays unknown until pricing is implemented.
                input_cost=None,
                output_cost=None,
                total_cost=None,
            )

            self.session.add(usage_record)

            self._finish_request(
                request_record,
                final_status="succeeded",
                error_code=None,
                started_monotonic=request_started,
            )

            # Commit attempt, usage and request finalization together.
            await self.session.commit()
            await self._record_circuit_success(
                provider=provider,
                model=model,
                permission=circuit_permission,
                trace_id=trace_id,
                attempt_number=attempt_count,
            )
            successful_result = provider_result
            successful_provider = provider
            logger.info(
                "Provider attempt succeeded",
                extra={
                    "event": "provider_attempt_succeeded",
                    "request_id": f"req_{trace_id}",
                    "provider": successful_provider.provider_key,
                    "model": successful_result.model,
                    "attempt_number": attempt_count,
                },
            )
            break

        if successful_result is None or successful_provider is None:
            if attempt_count == 0 and skipped_circuit_count > 0:
                self._finish_request(
                    request_record,
                    final_status="failed",
                    error_code="circuit_open",
                    started_monotonic=request_started,
                )

                await self.session.commit()

                raise NoAvailableProviderError()
            final_status = (
                "timed_out"
                if last_error is not None and last_error.status_code == 504
                else "failed"
            )

            self._finish_request(
                request_record,
                final_status=final_status,
                error_code=(last_error.code if last_error is not None else None),
                started_monotonic=request_started,
            )

            await self.session.commit()

            raise ProviderExecutionFailedError(last_error) from last_error

        # 8. Build the OpenAI-compatible response.
        return ChatCompletionResponse(
            id=f"chatcmpl-{uuid.uuid4().hex}",
            created=int(time.time()),
            model=request.model,
            choices=[
                ChatCompletionChoice(
                    index=0,
                    message=ChatCompletionMessage(
                        content=successful_result.content,
                    ),
                    finish_reason=successful_result.finish_reason,
                )
            ],
            usage=ChatCompletionUsage(
                prompt_tokens=successful_result.usage.input_tokens,
                completion_tokens=successful_result.usage.output_tokens,
                total_tokens=successful_result.usage.total_tokens,
            ),
            gateway=GatewayMetadata(
                request_id=f"req_{trace_id}",
                provider=successful_provider.provider_key,
                actual_model=successful_result.model,
                fallback_used=fallback_used,
                attempt_count=attempt_count,
                usage_estimated=successful_result.usage.estimated,
            ),
        )
