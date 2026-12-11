"""Central Prometheus metrics for the LLM Gateway."""

from prometheus_client import (
    REGISTRY,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
)


class GatewayMetrics:
    """Owns all gateway metric definitions and their registry."""

    def __init__(
        self,
        registry: CollectorRegistry | None = None,
    ) -> None:
        self.registry = registry if registry is not None else REGISTRY

        # HTTP metrics
        self.http_requests_total = Counter(
            "llm_gateway_http_requests_total",
            "Total number of completed HTTP requests.",
            ("method", "route", "status_code"),
            registry=self.registry,
        )

        self.http_request_duration_seconds = Histogram(
            "llm_gateway_http_request_duration_seconds",
            "HTTP request duration in seconds.",
            ("method", "route"),
            buckets=(
                0.005,
                0.01,
                0.025,
                0.05,
                0.1,
                0.25,
                0.5,
                1,
                2.5,
                5,
                10,
                30,
            ),
            registry=self.registry,
        )

        self.http_requests_in_progress = Gauge(
            "llm_gateway_http_requests_in_progress",
            "Number of HTTP requests currently being processed.",
            ("method",),
            registry=self.registry,
        )

        # Chat completion metrics
        self.chat_completions_total = Counter(
            "llm_gateway_chat_completions_total",
            "Total number of chat completion operations by outcome.",
            ("outcome",),
            registry=self.registry,
        )

        # Provider metrics
        self.provider_attempts_total = Counter(
            "llm_gateway_provider_attempts_total",
            "Total number of actual outbound provider calls by outcome.",
            ("provider", "outcome"),
            registry=self.registry,
        )

        self.provider_attempt_duration_seconds = Histogram(
            "llm_gateway_provider_attempt_duration_seconds",
            "Duration of actual outbound provider calls in seconds.",
            ("provider", "outcome"),
            buckets=(
                0.01,
                0.025,
                0.05,
                0.1,
                0.25,
                0.5,
                1,
                2.5,
                5,
                10,
                20,
                30,
                60,
            ),
            registry=self.registry,
        )

        self.provider_attempts_in_progress = Gauge(
            "llm_gateway_provider_attempts_in_progress",
            "Number of currently executing outbound provider calls.",
            ("provider",),
            registry=self.registry,
        )

        self.provider_adapter_unavailable_total = Counter(
            "llm_gateway_provider_adapter_unavailable_total",
            "Selected provider targets whose adapters are not registered.",
            ("provider",),
            registry=self.registry,
        )

        # Fallback metrics
        self.fallback_requests_total = Counter(
            "llm_gateway_fallback_requests_total",
            "Requests that begin an actual outbound call to a non-primary provider.",
            registry=self.registry,
        )

        # Circuit-breaker metrics
        self.circuit_checks_total = Counter(
            "llm_gateway_circuit_checks_total",
            "Circuit-breaker admission decisions by provider.",
            ("provider", "decision"),
            registry=self.registry,
        )

        self.circuit_transitions_total = Counter(
            "llm_gateway_circuit_transitions_total",
            "Circuit-breaker state transitions by provider.",
            ("provider", "from_state", "to_state"),
            registry=self.registry,
        )

        self.circuit_blocked_total = Counter(
            "llm_gateway_circuit_blocked_total",
            "Provider requests rejected by an open circuit breaker.",
            ("provider",),
            registry=self.registry,
        )

        # Redis metrics
        self.redis_errors_total = Counter(
            "llm_gateway_redis_errors_total",
            "Redis errors encountered by circuit-breaker operations.",
            ("operation",),
            registry=self.registry,
        )

        # Token usage metrics
        self.tokens_total = Counter(
            "llm_gateway_tokens_total",
            "Total input and output tokens by provider and usage source.",
            ("provider", "direction", "source"),
            registry=self.registry,
        )


# One shared production instance.
# Tests should construct GatewayMetrics with an isolated CollectorRegistry.
metrics = GatewayMetrics()
