-- =========================================================
-- LLM GATEWAY
-- Migration 003: Operational Database Tables
--
-- Tables:
-- 1. requests
-- 2. request_attempts
-- 3. usage_records
-- 4. budgets
-- 5. provider_health_events
-- =========================================================

BEGIN;

-- =========================================================
-- 0. SUPPORTING CONSTRAINT
-- Ensure a model belongs to the provider recorded
-- in a provider attempt.
-- =========================================================

ALTER TABLE models
ADD CONSTRAINT uq_models_id_provider
UNIQUE (id, provider_id);


-- =========================================================
-- 1. REQUESTS
-- One record for each incoming gateway request.
-- =========================================================

CREATE TABLE requests (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    user_id UUID NOT NULL,

    team_id UUID,

    api_key_id UUID NOT NULL,

    requested_model VARCHAR(150) NOT NULL,

    status VARCHAR(20) NOT NULL DEFAULT 'pending',

    is_streaming BOOLEAN NOT NULL DEFAULT FALSE,

    trace_id VARCHAR(32),

    error_code VARCHAR(80),

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    started_at TIMESTAMPTZ,

    completed_at TIMESTAMPTZ,

    duration_ms BIGINT,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_requests_user
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_requests_team
        FOREIGN KEY (team_id)
        REFERENCES teams(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_requests_api_key
        FOREIGN KEY (api_key_id)
        REFERENCES api_keys(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_requests_status
        CHECK (
            status IN (
                'pending',
                'succeeded',
                'failed',
                'rejected',
                'timed_out',
                'cancelled'
            )
        ),

    CONSTRAINT ck_requests_model_not_blank
        CHECK (length(btrim(requested_model)) > 0),

    CONSTRAINT ck_requests_duration
        CHECK (duration_ms IS NULL OR duration_ms >= 0),

    CONSTRAINT ck_requests_trace_id
        CHECK (
            trace_id IS NULL
            OR trace_id ~ '^[0-9a-f]{32}$'
        ),

    CONSTRAINT ck_requests_timestamps
        CHECK (
            completed_at IS NULL
            OR completed_at >= COALESCE(started_at, created_at)
        )
);

-- Frequently used request queries.

CREATE INDEX idx_requests_user_created
ON requests(user_id, created_at DESC);

CREATE INDEX idx_requests_team_created
ON requests(team_id, created_at DESC);

CREATE INDEX idx_requests_api_key
ON requests(api_key_id);

CREATE INDEX idx_requests_status_created
ON requests(status, created_at DESC);

CREATE UNIQUE INDEX uq_requests_trace_id
ON requests(trace_id)
WHERE trace_id IS NOT NULL;


-- =========================================================
-- 2. REQUEST ATTEMPTS
-- One record for each provider execution attempt.
-- =========================================================

CREATE TABLE request_attempts (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    request_id UUID NOT NULL,

    provider_id UUID NOT NULL,

    model_id UUID NOT NULL,

    attempt_number SMALLINT NOT NULL,

    is_fallback BOOLEAN NOT NULL DEFAULT FALSE,

    status VARCHAR(20) NOT NULL DEFAULT 'pending',

    http_status_code INTEGER,

    error_code VARCHAR(80),

    error_message TEXT,

    started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    completed_at TIMESTAMPTZ,

    latency_ms BIGINT,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_attempts_request
        FOREIGN KEY (request_id)
        REFERENCES requests(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_attempts_provider
        FOREIGN KEY (provider_id)
        REFERENCES providers(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_attempts_model_provider
        FOREIGN KEY (model_id, provider_id)
        REFERENCES models(id, provider_id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_attempts_request_number
        UNIQUE (request_id, attempt_number),

    CONSTRAINT ck_attempts_number
        CHECK (attempt_number > 0),

    CONSTRAINT ck_attempts_status
        CHECK (
            status IN (
                'pending',
                'succeeded',
                'failed',
                'timed_out',
                'cancelled'
            )
        ),

    CONSTRAINT ck_attempts_http_status
        CHECK (
            http_status_code IS NULL
            OR http_status_code BETWEEN 100 AND 599
        ),

    CONSTRAINT ck_attempts_latency
        CHECK (latency_ms IS NULL OR latency_ms >= 0),

    CONSTRAINT ck_attempts_timestamps
        CHECK (
            completed_at IS NULL
            OR completed_at >= started_at
        )
);

CREATE INDEX idx_attempts_request
ON request_attempts(request_id, attempt_number);

CREATE INDEX idx_attempts_provider
ON request_attempts(provider_id, started_at DESC);

CREATE INDEX idx_attempts_fallback
ON request_attempts(request_id)
WHERE is_fallback = TRUE;


-- =========================================================
-- 3. USAGE RECORDS
-- Token consumption and monetary cost per attempt.
-- One usage record per provider attempt.
-- =========================================================

CREATE TABLE usage_records (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    request_attempt_id UUID NOT NULL,

    input_tokens BIGINT,

    output_tokens BIGINT,

    cached_input_tokens BIGINT NOT NULL DEFAULT 0,

    input_cost NUMERIC(18,8),

    output_cost NUMERIC(18,8),

    total_cost NUMERIC(18,8),

    currency VARCHAR(3) NOT NULL DEFAULT 'USD',

    pricing_config_id UUID,

    usage_source VARCHAR(20) NOT NULL DEFAULT 'unknown',

    recorded_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_usage_attempt
        FOREIGN KEY (request_attempt_id)
        REFERENCES request_attempts(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_usage_pricing
        FOREIGN KEY (pricing_config_id)
        REFERENCES pricing_configs(id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_usage_attempt
        UNIQUE (request_attempt_id),

    CONSTRAINT ck_usage_input_tokens
        CHECK (input_tokens IS NULL OR input_tokens >= 0),

    CONSTRAINT ck_usage_output_tokens
        CHECK (output_tokens IS NULL OR output_tokens >= 0),

    CONSTRAINT ck_usage_cached_tokens
        CHECK (
            cached_input_tokens >= 0
            AND (
                input_tokens IS NOT NULL
                OR cached_input_tokens = 0
            )
            AND (
                input_tokens IS NULL
                OR cached_input_tokens <= input_tokens
            )
        ),

    CONSTRAINT ck_usage_costs
        CHECK (
            (
                input_cost IS NULL
                AND output_cost IS NULL
                AND total_cost IS NULL
            )
            OR
            (
                input_cost IS NOT NULL
                AND output_cost IS NOT NULL
                AND total_cost IS NOT NULL
                AND input_cost >= 0
                AND output_cost >= 0
                AND total_cost = input_cost + output_cost
            )
        ),

    CONSTRAINT ck_usage_currency
        CHECK (currency ~ '^[A-Z]{3}$'),

    CONSTRAINT ck_usage_source
        CHECK (
            usage_source IN (
                'provider_reported',
                'gateway_estimated',
                'unknown'
            )
        )
);

CREATE INDEX idx_usage_recorded_at
ON usage_records(recorded_at DESC);


-- =========================================================
-- 4. BUDGETS
-- User-level and team-level spending limits.
-- =========================================================

CREATE TABLE budgets (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    scope_type VARCHAR(10) NOT NULL,

    user_id UUID,

    team_id UUID,

    period_type VARCHAR(10) NOT NULL,

    limit_amount NUMERIC(18,8) NOT NULL,

    currency VARCHAR(3) NOT NULL DEFAULT 'USD',

    alert_threshold_percent SMALLINT NOT NULL DEFAULT 80,

    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_budgets_user
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_budgets_team
        FOREIGN KEY (team_id)
        REFERENCES teams(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_budgets_scope
        CHECK (
            (
                scope_type = 'user'
                AND user_id IS NOT NULL
                AND team_id IS NULL
            )
            OR
            (
                scope_type = 'team'
                AND team_id IS NOT NULL
                AND user_id IS NULL
            )
        ),

    CONSTRAINT ck_budgets_period
        CHECK (period_type IN ('daily', 'monthly')),

    CONSTRAINT ck_budgets_limit
        CHECK (limit_amount > 0),

    CONSTRAINT ck_budgets_currency
        CHECK (currency ~ '^[A-Z]{3}$'),

    CONSTRAINT ck_budgets_alert
        CHECK (alert_threshold_percent BETWEEN 1 AND 100)
);

-- A user can have one enabled or disabled budget
-- per period and currency.

CREATE UNIQUE INDEX uq_budgets_user_period
ON budgets(user_id, period_type, currency)
WHERE scope_type = 'user';

CREATE UNIQUE INDEX uq_budgets_team_period
ON budgets(team_id, period_type, currency)
WHERE scope_type = 'team';


-- =========================================================
-- 5. PROVIDER HEALTH EVENTS
-- Historical provider health and circuit-breaker events.
-- =========================================================

CREATE TABLE provider_health_events (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    provider_id UUID NOT NULL,

    event_type VARCHAR(30) NOT NULL,

    severity VARCHAR(10) NOT NULL DEFAULT 'info',

    error_code VARCHAR(80),

    message TEXT,

    details JSONB NOT NULL DEFAULT '{}'::JSONB,

    observed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    recorded_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_health_provider
        FOREIGN KEY (provider_id)
        REFERENCES providers(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_health_event_type
        CHECK (
            event_type IN (
                'healthy',
                'degraded',
                'unavailable',
                'circuit_opened',
                'circuit_half_open',
                'circuit_closed',
                'recovery_succeeded'
            )
        ),

    CONSTRAINT ck_health_severity
        CHECK (
            severity IN (
                'info',
                'warning',
                'error',
                'critical'
            )
        ),

    CONSTRAINT ck_health_details_object
        CHECK (jsonb_typeof(details) = 'object')
);

CREATE INDEX idx_health_provider_observed
ON provider_health_events(provider_id, observed_at DESC);

CREATE INDEX idx_health_event_type
ON provider_health_events(event_type, observed_at DESC);


-- =========================================================
-- 6. UPDATED_AT TRIGGERS
-- Reuse the function created in migration 001.
-- =========================================================

CREATE TRIGGER requests_set_updated_at
BEFORE UPDATE ON requests
FOR EACH ROW
EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER request_attempts_set_updated_at
BEFORE UPDATE ON request_attempts
FOR EACH ROW
EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER budgets_set_updated_at
BEFORE UPDATE ON budgets
FOR EACH ROW
EXECUTE FUNCTION set_updated_at();


COMMIT;

-- =========================================================
-- MIGRATION 003 COMPLETED
-- =========================================================