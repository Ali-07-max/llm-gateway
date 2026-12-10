"""FastAPI dependencies for authentication and authorization."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from llm_gateway.core.config import get_settings
from llm_gateway.core.security import (
    API_KEY_LOOKUP_LENGTH,
    API_KEY_PREFIX,
    verify_api_key,
)
from llm_gateway.db.models import APIKey, TeamMembership, User
from llm_gateway.db.session import get_db_session

bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="GatewayAPIKey",
)


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    """Identity and scope established by a valid gateway API key."""

    api_key_id: UUID
    user_id: UUID
    team_id: UUID | None
    team_role: str | None


def unauthorized() -> HTTPException:
    """Create a generic authentication failure response."""

    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or inactive API key.",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def authenticate_api_key(
    raw_key: str,
    session: AsyncSession,
    pepper: str,
) -> AuthenticatedPrincipal | None:
    """
    Authenticate an API key against PostgreSQL.

    Returns None for every invalid, expired, revoked or inactive credential.
    """

    if not raw_key.startswith(API_KEY_PREFIX) or len(raw_key) <= API_KEY_LOOKUP_LENGTH:
        return None

    prefix = raw_key[:API_KEY_LOOKUP_LENGTH]

    candidates = (
        await session.scalars(select(APIKey).where(APIKey.key_prefix == prefix))
    ).all()

    # Verify every candidate using constant-time digest comparison.
    matching_keys = [
        candidate
        for candidate in candidates
        if verify_api_key(raw_key, candidate.key_hash, pepper)
    ]

    # A prefix should identify one key. Reject ambiguous matches.
    if len(matching_keys) != 1:
        return None

    api_key = matching_keys[0]
    now = datetime.now(UTC)

    if api_key.revoked_at is not None:
        return None

    if api_key.expires_at is not None and api_key.expires_at <= now:
        return None

    user = await session.scalar(select(User).where(User.id == api_key.user_id))

    if user is None or not user.is_active:
        return None

    team_role: str | None = None

    if api_key.team_id is not None:
        membership = await session.scalar(
            select(TeamMembership).where(
                TeamMembership.user_id == api_key.user_id,
                TeamMembership.team_id == api_key.team_id,
            )
        )

        if membership is None:
            return None

        team_role = membership.role

    # Update usage only after every authentication check succeeds.
    api_key.last_used_at = now
    await session.commit()

    return AuthenticatedPrincipal(
        api_key_id=api_key.id,
        user_id=api_key.user_id,
        team_id=api_key.team_id,
        team_role=team_role,
    )


async def get_current_principal(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
    session: Annotated[
        AsyncSession,
        Depends(get_db_session),
    ],
) -> AuthenticatedPrincipal:
    """Authenticate the Bearer token and provide the current principal."""

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized()

    settings = get_settings()

    if settings.api_key_pepper is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Gateway authentication is not configured.",
        )

    principal = await authenticate_api_key(
        raw_key=credentials.credentials,
        session=session,
        pepper=settings.api_key_pepper.get_secret_value(),
    )

    if principal is None:
        raise unauthorized()

    return principal
