
-- =====================================================
-- LLM GATEWAY
-- Migration 005: Referential Integrity Hardening
-- =====================================================

BEGIN;

-- Allow composite foreign-key validation of API key ownership.

ALTER TABLE api_keys
ADD CONSTRAINT uq_api_keys_id_user
UNIQUE (id, user_id);


-- Team-scoped API keys must belong to a team member.
-- Personal API keys have team_id = NULL.

ALTER TABLE api_keys
ADD CONSTRAINT fk_api_keys_user_team_membership
FOREIGN KEY (user_id, team_id)
REFERENCES team_memberships (user_id, team_id)
ON DELETE RESTRICT;


-- A request must use an API key owned by its user.

ALTER TABLE requests
ADD CONSTRAINT fk_requests_api_key_owner
FOREIGN KEY (api_key_id, user_id)
REFERENCES api_keys (id, user_id)
ON DELETE RESTRICT;


-- A user associated with a team request must
-- actually be a member of that team.

ALTER TABLE requests
ADD CONSTRAINT fk_requests_user_team_membership
FOREIGN KEY (user_id, team_id)
REFERENCES team_memberships (user_id, team_id)
ON DELETE RESTRICT;

COMMIT;
