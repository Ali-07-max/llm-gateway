
-- =====================================================
-- LLM GATEWAY
-- Initial database schema
-- Users, Teams and Team Memberships
-- =====================================================

BEGIN;

-- =====================================================
-- 1. USERS TABLE
-- =====================================================

CREATE TABLE IF NOT EXISTS users (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    email VARCHAR(320) NOT NULL,

    full_name VARCHAR(120) NOT NULL,

    password_hash VARCHAR(255) NOT NULL,

    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT ck_users_email_not_blank
        CHECK (length(btrim(email)) > 0),

    CONSTRAINT ck_users_full_name_not_blank
        CHECK (length(btrim(full_name)) > 0)
);

-- Prevent duplicate emails, including different letter casing.

CREATE UNIQUE INDEX IF NOT EXISTS uq_users_email_lower_idx
ON users (LOWER(email));


-- =====================================================
-- 2. TEAMS TABLE
-- =====================================================

CREATE TABLE IF NOT EXISTS teams (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    name VARCHAR(120) NOT NULL,

    slug VARCHAR(120) NOT NULL,

    created_by_user_id UUID NOT NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_teams_created_by
        FOREIGN KEY (created_by_user_id)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_teams_slug
        UNIQUE (slug),

    CONSTRAINT ck_teams_name_not_blank
        CHECK (length(btrim(name)) > 0),

    CONSTRAINT ck_teams_slug_format
        CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$')
);

CREATE INDEX IF NOT EXISTS idx_teams_created_by_user_id
ON teams(created_by_user_id);


-- =====================================================
-- 3. TEAM MEMBERSHIPS TABLE
-- =====================================================

CREATE TABLE IF NOT EXISTS team_memberships (

    user_id UUID NOT NULL,

    team_id UUID NOT NULL,

    role VARCHAR(20) NOT NULL DEFAULT 'member',

    joined_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT pk_team_memberships
        PRIMARY KEY (user_id, team_id),

    CONSTRAINT fk_memberships_user
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE CASCADE,

    CONSTRAINT fk_memberships_team
        FOREIGN KEY (team_id)
        REFERENCES teams(id)
        ON DELETE CASCADE,

    CONSTRAINT ck_memberships_role
        CHECK (role IN ('owner', 'admin', 'member'))
);

-- The primary key already supports user_id lookups.
-- This index helps find members of a particular team.

CREATE INDEX IF NOT EXISTS idx_team_memberships_team_id
ON team_memberships(team_id);


-- =====================================================
-- 4. AUTOMATIC UPDATED_AT TIMESTAMPS
-- =====================================================

CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS users_set_updated_at ON users;

CREATE TRIGGER users_set_updated_at
BEFORE UPDATE ON users
FOR EACH ROW
EXECUTE FUNCTION set_updated_at();


DROP TRIGGER IF EXISTS teams_set_updated_at ON teams;

CREATE TRIGGER teams_set_updated_at
BEFORE UPDATE ON teams
FOR EACH ROW
EXECUTE FUNCTION set_updated_at();


COMMIT;
