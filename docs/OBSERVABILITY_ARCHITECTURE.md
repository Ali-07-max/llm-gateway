# Observability Architecture

## 1. Purpose

This document defines the observability architecture for the
LLM Gateway with Intelligent Fallback Routing.

The objective is to make the gateway measurable, diagnosable,
and operationally understandable without introducing unnecessary
complexity or duplicating existing persistence responsibilities.

The initial implementation covers:

- Structured application logging
- HTTP request metrics
- Chat completion metrics
- Provider attempt metrics
- Fallback routing metrics
- Circuit-breaker metrics
- Token usage metrics
- Health and readiness monitoring
- Prometheus metrics collection
- Grafana dashboards

Distributed tracing and advanced alerting are planned for later phases.

---

## 2. Architecture Principles

The observability implementation follows these principles:

1. Observability must not interfere with provider execution.
2. Metrics must have bounded cardinality.
3. Sensitive information must never be exposed through logs or metrics.
4. Existing PostgreSQL records remain the source of truth for individual
   requests, attempts, usage, and historical health events.
5. Redis remains the source of truth for current circuit-breaker state.
6. Prometheus stores aggregate operational measurements.
7. Metrics instrumentation must be centralized and reusable.
8. The initial deployment assumes one application worker.
9. Monitoring infrastructure must be independently manageable.
10. Existing application functionality and API contracts must remain intact.

---

## 3. Responsibility Separation

### 3.1 Structured JSON Logs

Purpose:
- Diagnose individual requests.
- Investigate exceptions.
- Correlate HTTP requests with provider attempts.
- Understand fallback decisions.
- Investigate infrastructure failures.

Existing implementation:
- `core/logging.py`
- `api/middleware.py`

The existing request ID is used for correlation.

Logs must not contain:
- API keys
- Authorization headers
- Provider credentials
- Raw prompts or completions
- Sensitive upstream response bodies

### 3.2 Prometheus

Purpose:
- Measure traffic.
- Measure latency.
- Measure provider reliability.
- Measure fallback activity.
- Measure token consumption.
- Measure circuit-breaker activity.
- Support dashboards and alerts.

Prometheus is not the source of truth for individual request records.

### 3.3 PostgreSQL

PostgreSQL remains responsible for durable application records:

- Gateway requests
- Provider request attempts
- Usage records
- Provider health events
- Circuit-breaker event history

No individual request or attempt records will be copied into Prometheus labels.

### 3.4 Redis

Redis remains responsible for current shared circuit-breaker state.

Prometheus counters will record circuit activity, but a process-local
gauge must not be treated as the authoritative shared circuit state.

### 3.5 Grafana

Grafana consumes Prometheus metrics to provide operational dashboards.

It will initially run as a separate local monitoring service.

---

## 4. Observability Architecture

```text
                    Applications / Clients
                             |
                             v
                     FastAPI LLM Gateway
                             |
             +---------------+----------------+
             |               |                |
             v               v                v
       HTTP Middleware  Chat Completion   Circuit Breaker
             |             Service             |
             |               |                 |
             +---------------+-----------------+
                             |
                     Observability Layer
                             |
              +--------------+---------------+
              |              |               |
              v              v               v
         JSON Logging    Prometheus       Health Checks
              |          Metrics              |
              v              |                |
          Log Output         v                v
                         Prometheus       Operational
                              |             Status
                              v
                           Grafana

       PostgreSQL: durable request, attempt, usage and event records

       Redis: shared current circuit-breaker state
---

## 5. Metric Catalogue

All metric names use the `llm_gateway_` prefix.

Metrics are defined centrally and use bounded labels.

### 5.1 HTTP Metrics

**llm_gateway_http_requests_total**

Type: Counter

Labels:
- method
- route
- status_code

Counts completed HTTP requests.

The route label must use the FastAPI route template, such as `/v1/chat/completions`, rather than the raw URL path.

**llm_gateway_http_request_duration_seconds**

Type: Histogram

Labels:
- method
- route

Measures total HTTP request duration.

Initial buckets:
0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30 seconds.

**llm_gateway_http_requests_in_progress**

Type: Gauge

Labels:
- method
- route

Measures currently active HTTP requests.

### 5.2 Chat Completion Metrics

**llm_gateway_chat_completions_total**

Type: Counter

Label:
- outcome

Allowed outcomes:
- success
- failure
- timeout
- rejected
- no_provider_available

Counts chat completion operations reaching the completion orchestration service.

Requests rejected before reaching that service remain visible through HTTP metrics.

### 5.3 Provider Metrics

**llm_gateway_provider_attempts_total**

Type: Counter

Labels:
- provider
- outcome

Allowed outcomes:
- success
- failure
- timeout
- adapter_error

Counts actual outbound provider adapter calls.

A provider attempt begins immediately before invoking the adapter's
`complete()` method.

**llm_gateway_provider_attempt_duration_seconds**

Type: Histogram

Labels:
- provider
- outcome

Measures the duration of actual outbound provider calls.

Initial buckets:
0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 30, 60 seconds.

**llm_gateway_provider_attempts_in_progress**

Type: Gauge

Label:
- provider

Measures currently executing outbound provider calls.

**llm_gateway_provider_adapter_unavailable_total**

Type: Counter

Label:
- provider

Counts cases where a provider target was selected but its adapter was not registered.

These cases are persisted as gateway attempt records but are not counted as outbound provider calls.

### 5.4 Fallback Metrics

**llm_gateway_fallback_requests_total**

Type: Counter

No labels.

Increments once when a request begins its first actual non-primary provider attempt.

A request that only encounters circuit-blocked providers does not increment this metric.

### 5.5 Circuit Breaker Metrics

**llm_gateway_circuit_checks_total**

Type: Counter

Labels:
- provider
- decision

Allowed decisions:
- allowed
- blocked
- redis_unavailable

Counts circuit-breaker admission decisions.

**llm_gateway_circuit_transitions_total**

Type: Counter

Labels:
- provider
- from_state
- to_state

Allowed states:
- closed
- open
- half_open

Counts actual state transitions.

**llm_gateway_circuit_blocked_total**

Type: Counter

Label:
- provider

Counts provider requests rejected by an open circuit.

This is a convenience metric derived from blocked admission decisions.

### 5.6 Redis Metrics

**llm_gateway_redis_errors_total**

Type: Counter

Label:
- operation

Allowed operations:
- allow_request
- record_failure
- record_success
- release_probe

Counts Redis errors encountered by circuit-breaker operations.

### 5.7 Token Usage Metrics

**llm_gateway_tokens_total**

Type: Counter

Labels:
- provider
- direction
- source

Allowed directions:
- input
- output

Allowed sources:
- provider_reported
- gateway_estimated

Counts tokens from successfully completed requests after usage persistence succeeds.

Estimated and provider-reported usage must remain distinguishable.

Token metrics must not include request IDs, user IDs, prompts, or other request-specific labels.

---

## 6. Cardinality and Security

Prometheus labels must have a small, bounded set of possible values.

Allowed examples:
- HTTP method
- FastAPI route template
- HTTP status code
- Configured provider key
- Normalized operation outcome
- Circuit state

The following must never be metric labels:
- Request IDs
- Trace IDs
- User IDs
- Team IDs
- API key IDs
- Raw URLs or paths containing identifiers
- Prompts or completions
- Model-generated text
- Exception messages
- Authorization headers
- Provider response bodies

Model labels are intentionally omitted from the initial implementation.

Provider labels must come from the configured provider catalogue, not arbitrary client input.

Logs must also avoid secrets, credentials, raw prompts, completions, and sensitive upstream response bodies.

---

## 7. Instrumentation Ownership

Instrumentation must have clear ownership to avoid duplicate measurements.

| Component | Responsibility |
|---|---|
| HTTP middleware | HTTP request count, duration, in-progress requests |
| ChatCompletionService | Completion outcomes, provider calls, provider duration, fallback, token usage |
| CircuitBreakerManager | Circuit admission decisions and Redis errors |
| Circuit-breaker integration | Actual circuit state transitions |
| Health routes | PostgreSQL and Redis dependency status |
| Metrics endpoint | Prometheus exposition |

Metric definitions and registration belong in a central observability module.

Application services should receive or import a stable metrics interface rather than creating collectors independently.

Instrumentation must not change business decisions or provider routing behavior.

---

## 8. Health and Readiness

The gateway exposes separate liveness and readiness endpoints.

### 8.1 Liveness

Endpoint:

`GET /health/live`

Purpose:
- Confirm that the application process is alive.
- Avoid checking external dependencies.
- Return HTTP 200 while the process is functioning.

A database or Redis outage must not independently cause liveness failure.

### 8.2 Readiness

Endpoint:

`GET /health/ready`

PostgreSQL is required for normal request processing.

Redis is used for shared circuit-breaker state, but the existing circuit breaker intentionally fails open when Redis becomes unavailable.

Expected behavior:

| PostgreSQL | Redis | HTTP status | State |
|---|---|---|---|
| Available | Available | 200 | ready |
| Available | Unavailable | 200 | degraded |
| Unavailable | Available | 503 | not_ready |
| Unavailable | Unavailable | 503 | not_ready |

Redis checks must use bounded timeouts.

The response must not expose credentials, connection strings, or internal exception details.

The existing startup behavior, which fails startup if Redis is unavailable, remains unchanged in the initial implementation. Startup policy can be reconsidered separately after the runtime observability behavior is verified.

---

## 9. Middleware and Application Lifecycle

The existing `RequestContextMiddleware` provides request IDs and structured access logging.

HTTP metrics will be added without replacing this behavior.

The middleware registration currently occurs outside `create_app()` at module scope.

During implementation, middleware registration must move inside `create_app()` so every application instance receives the same middleware configuration.

The middleware must:
- Capture the HTTP method.
- Resolve the matched FastAPI route template.
- Measure request duration.
- Track in-progress requests.
- Count completed responses.
- Avoid recording raw URL paths as metric labels.
- Preserve the existing request ID response header.
- Record metrics for handled error responses.

Metrics collection must not consume or interfere with request bodies.

The `/metrics` endpoint must be excluded from ordinary HTTP request metrics to avoid monitoring traffic distorting application traffic measurements.

---

## 10. Process Model and Registry Strategy

The initial deployment uses one Uvicorn worker.

A central module-level Prometheus registry will own metric definitions.

Collectors must be registered once during module initialization, not every time `create_app()` is called.

Tests that instantiate multiple application objects must not trigger duplicate collector registration.

Metric values may persist across application instances within the same test process. Tests that assert exact metric values must use controlled metric state or isolated registries.

If the deployment later uses multiple workers, the metrics collection strategy must be revisited.

Prometheus multiprocess mode or another aggregation strategy will be evaluated before enabling multiple workers.

Process-local gauges must never be presented as authoritative shared circuit-breaker state.

---

## 11. Monitoring Infrastructure

The local monitoring stack will initially contain:

- Prometheus
- Grafana

Both services will run independently from the application database and Redis containers.

Prometheus will scrape the gateway's `/metrics` endpoint.

Grafana will use Prometheus as its data source.

The initial setup will use Docker Compose for monitoring infrastructure only.

Existing PostgreSQL and Redis containers and volumes must remain untouched.

The metrics endpoint must not be publicly accessible.

In local development, access should be restricted to the host or monitoring network.

In production, network policy or reverse-proxy configuration must restrict access to authorized monitoring infrastructure.

Monitoring services must not become runtime dependencies of the gateway.

If Prometheus or Grafana becomes unavailable, the gateway must continue processing requests normally.

---

## 12. Dashboards

The initial Grafana dashboards will cover:

1. Gateway Overview
   - Request rate
   - Error rate
   - HTTP latency
   - Active requests

2. HTTP Performance
   - Request volume by route
   - Status-code distribution
   - Latency percentiles

3. Provider Reliability
   - Provider call volume
   - Success and failure rates
   - Provider latency
   - Adapter availability

4. Fallback Routing
   - Fallback request count
   - Fallback rate
   - Provider attempt distribution

5. Token Usage
   - Input tokens
   - Output tokens
   - Estimated versus provider-reported usage

6. Circuit Breaker
   - Admission decisions
   - Blocked requests
   - State transitions
   - Redis operation errors

Dashboards must use Prometheus queries and must not expose request-specific data.

---

## 13. Distributed Tracing

Distributed tracing is intentionally deferred.

The existing request ID supports log correlation but is not an OpenTelemetry trace ID.

A future tracing phase may introduce:
- OpenTelemetry SDK
- FastAPI instrumentation
- SQLAlchemy instrumentation
- Redis instrumentation
- Provider-call spans
- Trace context propagation

Trace identifiers must not become Prometheus labels.

Tracing must be sampled and configured to avoid capturing prompts, completions, credentials, or sensitive request attributes.

---

## 14. Failure Isolation

Observability must never become a critical dependency of request processing.

The following failures must not cause provider execution to fail:

- Prometheus is unavailable.
- Grafana is unavailable.
- Metrics scraping is unavailable.
- A dashboard cannot load.
- A monitoring query fails.

Metric updates should be local in-process operations.

No network calls to Prometheus or Grafana should occur inside request instrumentation.

Logging failures should also be handled without exposing sensitive information or changing provider-routing behavior.

Existing database persistence and Redis circuit-breaker behavior remain separate from metrics collection.

---

## 15. Implementation Roadmap

Implementation will follow small, verifiable milestones.

### Phase 1: Metrics Foundation
- Add `prometheus-client`.
- Create the central observability package.
- Define and register metrics.
- Add unit tests for metric definitions and labels.

### Phase 2: HTTP Instrumentation
- Integrate metrics with request middleware.
- Move middleware registration into `create_app()`.
- Add the `/metrics` endpoint.
- Add middleware and endpoint tests.

### Phase 3: Application Instrumentation
- Instrument chat completion outcomes.
- Instrument actual outbound provider calls.
- Instrument provider duration and adapter availability.
- Instrument fallback decisions.
- Instrument token usage.
- Add circuit-breaker and Redis metrics.

### Phase 4: Health Monitoring
- Extend readiness checks.
- Add bounded Redis health checks.
- Test all dependency availability combinations.

### Phase 5: Monitoring Infrastructure
- Add Prometheus configuration.
- Add Grafana service configuration.
- Connect Prometheus as a Grafana data source.
- Verify successful scraping.

### Phase 6: Dashboards and Verification
- Create the initial dashboards.
- Validate metric values against controlled requests.
- Run the complete test suite.
- Run Ruff checks.
- Verify monitoring failure isolation.
- Verify metrics endpoint access restrictions.

Each phase must be tested before moving to the next.

---

## 16. Acceptance Criteria

The observability implementation is complete when:

1. HTTP request volume and latency are measurable.
2. Chat completion outcomes are measurable.
3. Actual outbound provider calls are counted accurately.
4. Provider latency and outcomes are measurable.
5. Adapter-unavailable cases are distinguishable from outbound calls.
6. Fallback routing activity is measurable.
7. Circuit-breaker decisions and transitions are measurable.
8. Redis circuit-breaker errors are measurable.
9. Input and output token usage is measurable.
10. Estimated and provider-reported tokens are distinguishable.
11. Liveness and readiness accurately represent dependency health.
12. Metrics labels have bounded cardinality.
13. Sensitive data is absent from metrics and logs.
14. The metrics endpoint is restricted to monitoring access.
15. Prometheus successfully scrapes the gateway.
16. Grafana dashboards display the expected measurements.
17. Monitoring failures do not interrupt gateway request processing.
18. Existing API behavior and database persistence remain intact.
19. All existing and new tests pass.
20. Ruff checks pass.

---

## Final Architecture Decision

The initial observability stack is:

- Structured JSON logging for diagnostic events.
- Prometheus for aggregate metrics.
- PostgreSQL for durable request, attempt, usage, and health-event records.
- Redis for shared circuit-breaker state.
- Grafana for operational dashboards.

The initial deployment uses one application worker and a centrally registered Prometheus metrics registry.

Distributed tracing and advanced alerting are deferred.

This architecture prioritizes operational visibility, bounded resource usage, security, and minimal interference with the existing gateway.
