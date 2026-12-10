
# LLM Gateway — Security Design

## 1. Authentication

- Gateway API keys must be cryptographically random.
- Display newly generated API keys only once.
- Store HMAC-SHA256 hashes rather than plaintext keys.
- Store only non-secret key prefixes for identification.
- Support expiration and revocation.
- Never expose provider credentials.

## 2. Password Security

- Use Argon2id for password hashing.
- Never store plaintext passwords.
- Validate authentication attempts.
- Apply appropriate login rate limits.

## 3. Authorization

- Implement role-based access control.
- Support user and team permissions.
- Enforce team membership.
- Ensure API keys can only access their permitted scope.
- Separate administrative and application permissions.

## 4. Provider Credentials

- Use environment variables during local development.
- Never commit .env files.
- Use Docker secrets or a suitable secret manager
  in production.
- Never log provider credentials.

## 5. Database Security

- Use SQLAlchemy parameterized queries.
- Use a restricted database application account.
- Enforce foreign keys and constraints.
- Restrict database network exposure.
- Protect database credentials.

## 6. Request Security

- Validate requests with Pydantic.
- Apply request size limits.
- Configure provider timeouts.
- Normalize provider errors.
- Protect against SSRF.
- Avoid storing raw prompts by default.

## 7. Rate Limiting and Budgets

- Use Redis for shared rate-limit state.
- Enforce per-user, team and API-key limits.
- Use atomic budget reservations.
- Prevent concurrent requests from overspending.

## 8. Logging and Monitoring

- Use structured logging.
- Generate request IDs and trace IDs.
- Never log API keys or passwords.
- Sanitize provider error messages.
- Avoid logging sensitive user prompts.

## 9. Production Security

- Use HTTPS through Nginx.
- Keep database and Redis private.
- Use secure secret management.
- Run dependency vulnerability checks.
- Configure graceful shutdown.
- Apply least-privilege access.
