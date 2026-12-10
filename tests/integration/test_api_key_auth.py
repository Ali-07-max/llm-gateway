from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete

from llm_gateway.api.dependencies import authenticate_api_key
from llm_gateway.core.security import generate_api_key
from llm_gateway.db.models import APIKey, Team, TeamMembership, User
from llm_gateway.db.session import SessionFactory, engine

TEST_PEPPER = "integration-test-pepper-0123456789abcdef"


@dataclass(frozen=True)
class AuthContext:
    user_id: UUID
    team_id: UUID


@pytest_asyncio.fixture
async def auth_context():
    """Create isolated user and team records for an authentication test."""

    await engine.dispose()

    suffix = uuid4().hex

    async with SessionFactory() as session:
        async with session.begin():
            user = User(
                email=f"auth-{suffix}@example.test",
                full_name="Authentication Test User",
                password_hash="test-only-password-hash",
                is_active=True,
            )
            session.add(user)
            await session.flush()

            team = Team(
                name="Authentication Test Team",
                slug=f"auth-{suffix}",
                created_by_user_id=user.id,
            )
            session.add(team)
            await session.flush()

            membership = TeamMembership(
                user_id=user.id,
                team_id=team.id,
                role="member",
            )
            session.add(membership)
            await session.flush()

            context = AuthContext(
                user_id=user.id,
                team_id=team.id,
            )

    try:
        yield context
    finally:
        async with SessionFactory() as session:
            async with session.begin():
                await session.execute(
                    delete(APIKey).where(APIKey.user_id == context.user_id)
                )
                await session.execute(
                    delete(TeamMembership).where(
                        TeamMembership.user_id == context.user_id
                    )
                )
                await session.execute(delete(Team).where(Team.id == context.team_id))
                await session.execute(delete(User).where(User.id == context.user_id))

        await engine.dispose()


async def create_test_key(
    user_id: UUID,
    team_id: UUID | None = None,
    *,
    created_at: datetime | None = None,
    expires_at: datetime | None = None,
    revoked_at: datetime | None = None,
) -> str:
    """Create a test API key and return its raw secret."""

    generated = generate_api_key(TEST_PEPPER)

    async with SessionFactory() as session:
        async with session.begin():
            session.add(
                APIKey(
                    user_id=user_id,
                    team_id=team_id,
                    name="Integration Test Key",
                    key_prefix=generated.key_prefix,
                    key_hash=generated.key_hash,
                    created_at=created_at or datetime.now(UTC),
                    expires_at=expires_at,
                    revoked_at=revoked_at,
                )
            )

    return generated.raw_key


@pytest.mark.asyncio
async def test_valid_api_key_authenticates(auth_context):
    raw_key = await create_test_key(auth_context.user_id)

    async with SessionFactory() as session:
        principal = await authenticate_api_key(
            raw_key,
            session,
            TEST_PEPPER,
        )

        assert principal is not None
        assert principal.user_id == auth_context.user_id
        assert principal.team_id is None
        assert principal.team_role is None

        api_key = await session.get(APIKey, principal.api_key_id)
        assert api_key is not None
        assert api_key.last_used_at is not None


@pytest.mark.asyncio
async def test_invalid_api_key_is_rejected(auth_context):
    raw_key = await create_test_key(auth_context.user_id)

    # Change the last character while preserving its lookup prefix.
    replacement = "A" if raw_key[-1] != "A" else "B"
    invalid_key = raw_key[:-1] + replacement

    async with SessionFactory() as session:
        principal = await authenticate_api_key(
            invalid_key,
            session,
            TEST_PEPPER,
        )

    assert principal is None


@pytest.mark.asyncio
async def test_expired_api_key_is_rejected(auth_context):
    created_at = datetime.now(UTC) - timedelta(hours=2)

    raw_key = await create_test_key(
        auth_context.user_id,
        created_at=created_at,
        expires_at=created_at + timedelta(minutes=30),
    )

    async with SessionFactory() as session:
        principal = await authenticate_api_key(
            raw_key,
            session,
            TEST_PEPPER,
        )

    assert principal is None


@pytest.mark.asyncio
async def test_revoked_api_key_is_rejected(auth_context):
    created_at = datetime.now(UTC) - timedelta(hours=2)

    raw_key = await create_test_key(
        auth_context.user_id,
        created_at=created_at,
        revoked_at=created_at + timedelta(minutes=30),
    )

    async with SessionFactory() as session:
        principal = await authenticate_api_key(
            raw_key,
            session,
            TEST_PEPPER,
        )

    assert principal is None


@pytest.mark.asyncio
async def test_inactive_user_api_key_is_rejected(auth_context):
    raw_key = await create_test_key(auth_context.user_id)

    async with SessionFactory() as session:
        user = await session.get(User, auth_context.user_id)
        assert user is not None

        user.is_active = False
        await session.commit()

        principal = await authenticate_api_key(
            raw_key,
            session,
            TEST_PEPPER,
        )

    assert principal is None


@pytest.mark.asyncio
async def test_team_scoped_api_key_authenticates(auth_context):
    raw_key = await create_test_key(
        auth_context.user_id,
        team_id=auth_context.team_id,
    )

    async with SessionFactory() as session:
        principal = await authenticate_api_key(
            raw_key,
            session,
            TEST_PEPPER,
        )

    assert principal is not None
    assert principal.user_id == auth_context.user_id
    assert principal.team_id == auth_context.team_id
    assert principal.team_role == "member"
