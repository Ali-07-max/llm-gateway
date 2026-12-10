import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from llm_gateway.db.base import Base


class APIKey(Base):
    """ORM representation of the existing api_keys table."""

    __tablename__ = "api_keys"

    __table_args__ = (
        UniqueConstraint(
            "key_hash",
            name="uq_api_keys_hash",
        ),
        UniqueConstraint(
            "id",
            "user_id",
            name="uq_api_keys_id_user",
        ),
        ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_api_keys_user",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["team_id"],
            ["teams.id"],
            name="fk_api_keys_team",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["user_id", "team_id"],
            ["team_memberships.user_id", "team_memberships.team_id"],
            name="fk_api_keys_user_team_membership",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "length(btrim(name)) > 0",
            name="ck_api_keys_name",
        ),
        CheckConstraint(
            "key_hash ~ '^[0-9a-f]{64}$'",
            name="ck_api_keys_hash_format",
        ),
        CheckConstraint(
            "expires_at IS NULL OR expires_at > created_at",
            name="ck_api_keys_expiry",
        ),
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at",
            name="ck_api_keys_revocation",
        ),
        Index("idx_api_keys_user_id", "user_id"),
        Index("idx_api_keys_team_id", "team_id"),
        Index("idx_api_keys_prefix", "key_prefix"),
        Index(
            "idx_api_keys_active_user",
            "user_id",
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )

    team_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    key_prefix: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
    )

    key_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
