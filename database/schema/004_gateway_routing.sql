
-- =====================================================
-- LLM GATEWAY
-- Migration 004: Logical Models and Routing Policies
-- =====================================================

BEGIN;

-- =====================================================
-- 1. ROUTING POLICIES
-- Defines how a logical model selects its providers.
-- =====================================================

CREATE TABLE routing_policies (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    name VARCHAR(120) NOT NULL,

    description TEXT,

    max_attempts SMALLINT NOT NULL DEFAULT 3,

    provider_timeout_ms INTEGER NOT NULL DEFAULT 30000,

    total_timeout_ms INTEGER NOT NULL DEFAULT 90000,

    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_routing_policies_name
        UNIQUE (name),

    CONSTRAINT ck_routing_policy_attempts
        CHECK (max_attempts BETWEEN 1 AND 10),

    CONSTRAINT ck_routing_policy_provider_timeout
        CHECK (provider_timeout_ms BETWEEN 100 AND 600000),

    CONSTRAINT ck_routing_policy_total_timeout
        CHECK (
            total_timeout_ms >= provider_timeout_ms
            AND total_timeout_ms <= 900000
        )
);


-- =====================================================
-- 2. GATEWAY MODELS
-- Public logical model aliases.
-- =====================================================

CREATE TABLE gateway_models (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    alias VARCHAR(150) NOT NULL,

    display_name VARCHAR(150) NOT NULL,

    description TEXT,

    routing_policy_id UUID NOT NULL,

    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_gateway_models_alias
        UNIQUE (alias),

    CONSTRAINT fk_gateway_models_policy
        FOREIGN KEY (routing_policy_id)
        REFERENCES routing_policies(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_gateway_models_alias
        CHECK (alias ~ '^[a-z0-9][a-z0-9._-]*$'),

    CONSTRAINT ck_gateway_models_display_name
        CHECK (length(btrim(display_name)) > 0)
);

CREATE INDEX idx_gateway_models_policy
ON gateway_models(routing_policy_id);

CREATE INDEX idx_gateway_models_enabled
ON gateway_models(is_enabled);


-- =====================================================
-- 3. ROUTING POLICY TARGETS
-- Each target connects a policy to a provider model.
-- Lower priority numbers execute first.
-- =====================================================

CREATE TABLE routing_policy_targets (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    routing_policy_id UUID NOT NULL,

    provider_id UUID NOT NULL,

    model_id UUID NOT NULL,

    priority SMALLINT NOT NULL,

    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_routing_targets_policy
        FOREIGN KEY (routing_policy_id)
        REFERENCES routing_policies(id)
        ON DELETE CASCADE,

    CONSTRAINT fk_routing_targets_provider
        FOREIGN KEY (provider_id)
        REFERENCES providers(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_routing_targets_model_provider
        FOREIGN KEY (model_id, provider_id)
        REFERENCES models(id, provider_id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_routing_target_priority
        UNIQUE (routing_policy_id, priority),

    CONSTRAINT uq_routing_target_model
        UNIQUE (routing_policy_id, provider_id, model_id),

    CONSTRAINT ck_routing_target_priority
        CHECK (priority > 0)
);

CREATE INDEX idx_routing_targets_policy
ON routing_policy_targets(
    routing_policy_id,
    priority
)
WHERE is_enabled = TRUE;

CREATE INDEX idx_routing_targets_provider
ON routing_policy_targets(provider_id);


-- =====================================================
-- 4. LINK REQUESTS TO LOGICAL MODELS AND POLICIES
-- Keep requested_model as a historical text snapshot.
-- =====================================================

ALTER TABLE requests
ADD COLUMN gateway_model_id UUID,
ADD COLUMN routing_policy_id UUID;

ALTER TABLE requests
ADD CONSTRAINT fk_requests_gateway_model
    FOREIGN KEY (gateway_model_id)
    REFERENCES gateway_models(id)
    ON DELETE RESTRICT;

ALTER TABLE requests
ADD CONSTRAINT fk_requests_routing_policy
    FOREIGN KEY (routing_policy_id)
    REFERENCES routing_policies(id)
    ON DELETE RESTRICT;

CREATE INDEX idx_requests_gateway_model
ON requests(gateway_model_id, created_at DESC);

CREATE INDEX idx_requests_routing_policy
ON requests(routing_policy_id);


-- =====================================================
-- 5. AUTOMATIC UPDATED_AT TRIGGERS
-- Reuse set_updated_at() from migration 001.
-- =====================================================

CREATE TRIGGER routing_policies_set_updated_at
BEFORE UPDATE ON routing_policies
FOR EACH ROW
EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER gateway_models_set_updated_at
BEFORE UPDATE ON gateway_models
FOR EACH ROW
EXECUTE FUNCTION set_updated_at();


COMMIT;

-- =====================================================
-- MIGRATION 004 COMPLETED
-- =====================================================
