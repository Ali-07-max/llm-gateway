from prometheus_client import CollectorRegistry

from llm_gateway.observability.metrics import GatewayMetrics


def test_metrics_register_all_expected_collectors() -> None:
    registry = CollectorRegistry()
    gateway_metrics = GatewayMetrics(registry=registry)

    expected_metrics = {
        "llm_gateway_http_requests",
        "llm_gateway_http_request_duration_seconds",
        "llm_gateway_http_requests_in_progress",
        "llm_gateway_chat_completions",
        "llm_gateway_provider_attempts",
        "llm_gateway_provider_attempt_duration_seconds",
        "llm_gateway_provider_attempts_in_progress",
        "llm_gateway_provider_adapter_unavailable",
        "llm_gateway_fallback_requests",
        "llm_gateway_circuit_checks",
        "llm_gateway_circuit_transitions",
        "llm_gateway_circuit_blocked",
        "llm_gateway_redis_errors",
        "llm_gateway_tokens",
    }

    registered_metrics = {family.name for family in registry.collect()}

    assert registered_metrics == expected_metrics
    assert gateway_metrics.registry is registry


def test_http_counter_records_labeled_requests() -> None:
    registry = CollectorRegistry()
    gateway_metrics = GatewayMetrics(registry=registry)

    gateway_metrics.http_requests_total.labels(
        method="POST",
        route="/v1/chat/completions",
        status_code="200",
    ).inc(3)

    value = registry.get_sample_value(
        "llm_gateway_http_requests_total",
        {
            "method": "POST",
            "route": "/v1/chat/completions",
            "status_code": "200",
        },
    )

    assert value == 3


def test_histogram_records_observations() -> None:
    registry = CollectorRegistry()
    gateway_metrics = GatewayMetrics(registry=registry)

    gateway_metrics.provider_attempt_duration_seconds.labels(
        provider="mock",
        outcome="success",
    ).observe(0.25)

    count = registry.get_sample_value(
        "llm_gateway_provider_attempt_duration_seconds_count",
        {"provider": "mock", "outcome": "success"},
    )
    total = registry.get_sample_value(
        "llm_gateway_provider_attempt_duration_seconds_sum",
        {"provider": "mock", "outcome": "success"},
    )

    assert count == 1
    assert total == 0.25


def test_gauge_tracks_in_progress_requests() -> None:
    registry = CollectorRegistry()
    gateway_metrics = GatewayMetrics(registry=registry)

    request_gauge = gateway_metrics.http_requests_in_progress.labels(
        method="POST",
    )

    request_gauge.inc()

    assert request_gauge._value.get() == 1

    request_gauge.dec()

    assert request_gauge._value.get() == 0


def test_separate_instances_support_isolated_registries() -> None:
    first_registry = CollectorRegistry()
    second_registry = CollectorRegistry()

    first_metrics = GatewayMetrics(registry=first_registry)
    second_metrics = GatewayMetrics(registry=second_registry)

    first_metrics.chat_completions_total.labels(
        outcome="success",
    ).inc(2)

    first_value = first_registry.get_sample_value(
        "llm_gateway_chat_completions_total",
        {"outcome": "success"},
    )
    second_value = second_registry.get_sample_value(
        "llm_gateway_chat_completions_total",
        {"outcome": "success"},
    )

    assert first_value == 2
    assert second_value is None
    assert first_metrics.registry is not second_metrics.registry


def test_fallback_counter_records_actual_fallback_calls() -> None:
    registry = CollectorRegistry()
    gateway_metrics = GatewayMetrics(registry=registry)

    gateway_metrics.fallback_requests_total.inc()

    value = registry.get_sample_value(
        "llm_gateway_fallback_requests_total",
    )

    assert value == 1


def test_token_counter_separates_usage_sources() -> None:
    registry = CollectorRegistry()
    gateway_metrics = GatewayMetrics(registry=registry)

    gateway_metrics.tokens_total.labels(
        provider="mock",
        direction="input",
        source="provider_reported",
    ).inc(100)

    gateway_metrics.tokens_total.labels(
        provider="mock",
        direction="input",
        source="gateway_estimated",
    ).inc(50)

    reported = registry.get_sample_value(
        "llm_gateway_tokens_total",
        {
            "provider": "mock",
            "direction": "input",
            "source": "provider_reported",
        },
    )

    estimated = registry.get_sample_value(
        "llm_gateway_tokens_total",
        {
            "provider": "mock",
            "direction": "input",
            "source": "gateway_estimated",
        },
    )

    assert reported == 100
    assert estimated == 50
