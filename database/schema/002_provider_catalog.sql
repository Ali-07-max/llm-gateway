
-- =====================================================
-- LLM GATEWAY
-- Migration 002: API keys, providers, models, pricing
-- =====================================================

BEGIN;

-- =====================================================
-- 1. API KEYS
-- =====================================================

CREATE TABLE api_keys (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    user_id UUID NOT NULL,

    team_id UUID,

    name VARCHAR(100) NOT NULL,

    key_prefix VARCHAR(24) NOT NULL,

    key_hash VARCHAR(64) NOT NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    last_used_at TIMESTAMPTZ,

    expires_at TIMESTAMPTZ,

    revoked_at TIMESTAMPTZ,

    CONSTRAINT fk_api_keys_user
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_api_keys_team
        FOREIGN KEY (team_id)
        REFERENCES teams(id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_api_keys_hash
        UNIQUE (key_hash),

    CONSTRAINT ck_api_keys_name
        CHECK (length(btrim(name)) > 0),

    CONSTRAINT ck_api_keys_hash_format
        CHECK (key_hash ~ '^[0-9a-f]{64}$'),

    CONSTRAINT ck_api_keys_expiry
        CHECK (expires_at IS NULL OR expires_at > created_at),

    CONSTRAINT ck_api_keys_revocation
        CHECK (revoked_at IS NULL OR revoked_at >= created_at)
);

CREATE INDEX idx_api_keys_user_id
ON api_keys(user_id);

CREATE INDEX idx_api_keys_team_id
ON api_keys(team_id);

CREATE INDEX idx_api_keys_prefix
ON api_keys(key_prefix);

CREATE INDEX idx_api_keys_active_user
ON api_keys(user_id)
WHERE revoked_at IS NULL;


-- =====================================================
-- 2. PROVIDERS
-- =====================================================

CREATE TABLE providers (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    provider_key VARCHAR(50) NOT NULL,

    display_name VARCHAR(100) NOT NULL,

    base_url TEXT,

    credential_ref VARCHAR(255),

    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_providers_provider_key
        UNIQUE(provider_key),

    CONSTRAINT ck_providers_key_format
        CHECK (provider_key ~ '^[a-z0-9_-]+$'),

    CONSTRAINT ck_providers_display_name
        CHECK (length(btrim(display_name)) > 0)
);


-- =====================================================
-- 3. MODELS
-- =====================================================

CREATE TABLE models (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    provider_id UUID NOT NULL,

    provider_model_name VARCHAR(150) NOT NULL,

    display_name VARCHAR(150) NOT NULL,

    context_window INTEGER,

    max_output_tokens INTEGER,

    supports_streaming BOOLEAN NOT NULL DEFAULT TRUE,

    supports_tools BOOLEAN NOT NULL DEFAULT FALSE,

    supports_vision BOOLEAN NOT NULL DEFAULT FALSE,

    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_models_provider
        FOREIGN KEY (provider_id)
        REFERENCES providers(id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_models_provider_model
        UNIQUE(provider_id, provider_model_name),

    CONSTRAINT ck_models_context_window
        CHECK (context_window IS NULL OR context_window > 0),

    CONSTRAINT ck_models_output_limit
        CHECK (max_output_tokens IS NULL OR max_output_tokens > 0),

    CONSTRAINT ck_models_display_name
        CHECK (length(btrim(display_name)) > 0)
);

CREATE INDEX idx_models_provider_id
ON models(provider_id);

CREATE INDEX idx_models_enabled
ON models(provider_id, is_enabled);


-- =====================================================
-- 4. PRICING CONFIGURATIONS
-- =====================================================

CREATE TABLE pricing_configs (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    model_id UUID NOT NULL,

    input_cost_per_million NUMERIC(18,8) NOT NULL,

    output_cost_per_million NUMERIC(18,8) NOT NULL,

    currency VARCHAR(3) NOT NULL DEFAULT 'USD',

    effective_from TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    effective_until TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_pricing_model
        FOREIGN KEY (model_id)
        REFERENCES models(id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_pricing_model_effective_from
        UNIQUE(model_id, effective_from),

    CONSTRAINT ck_pricing_input_cost
        CHECK (input_cost_per_million >= 0),

    CONSTRAINT ck_pricing_output_cost
        CHECK (output_cost_per_million >= 0),

    CONSTRAINT ck_pricing_currency
        CHECK (currency ~ '^[A-Z]{3}$'),

    CONSTRAINT ck_pricing_effective_period
        CHECK (
            effective_until IS NULL
            OR effective_until > effective_from
        )
);

CREATE INDEX idx_pricing_model_effective_from
ON pricing_configs(model_id, effective_from DESC);

-- Only one open-ended pricing record per model.

CREATE UNIQUE INDEX uq_pricing_one_open_period
ON pricing_configs(model_id)
WHERE effective_until IS NULL;


-- =====================================================
-- 5. UPDATED_AT TRIGGERS
-- Reuse set_updated_at() from migration 001.
-- =====================================================

CREATE TRIGGER providers_set_updated_at
BEFORE UPDATE ON providers
FOR EACH ROW
EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER models_set_updated_at
BEFORE UPDATE ON models
FOR EACH ROW
EXECUTE FUNCTION set_updated_at();


-- =====================================================
-- 6. INSERT INITIAL PROVIDER CATALOG
-- No actual credentials are stored here.
-- =====================================================

INSERT INTO providers (
    provider_key,
    display_name,
    base_url,
    credential_ref
)
VALUES
(
    'openai',
    'OpenAI',
    'https://api.openai.com/v1',
    'OPENAI_API_KEY'
),
(
    'anthropic',
    'Anthropic',
    'https://api.anthropic.com',
    'ANTHROPIC_API_KEY'
),
(
    'ollama',
    'Ollama',
    NULL,
    NULL
)
ON CONFLICT (provider_key) DO NOTHING;

COMMIT;
