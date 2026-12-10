import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.schema import FetchedValue
from sqlalchemy.types import Uuid

from llm_gateway.db.base import Base


class GatewayRequest(Base):
    """ORM representation of the existing requests table."""

    __tablename__ = "requests"

    __table_args__ = (
        ForeignKeyConstraint(
            ["api_key_id", "user_id"],
            ["api_keys.id", "api_keys.user_id"],
            name="fk_requests_api_key_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["user_id", "team_id"],
            ["team_memberships.user_id", "team_memberships.team_id"],
            name="fk_requests_user_team_membership",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('pending', 'succeeded', 'failed', "
            "'rejected', 'timed_out', 'cancelled')",
            name="ck_requests_status",
        ),
        CheckConstraint(
            "length(btrim(requested_model)) > 0",
            name="ck_requests_model_not_blank",
        ),
        CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_requests_duration",
        ),
        CheckConstraint(
            "trace_id IS NULL OR trace_id ~ '^[0-9a-f]{32}$'",
            name="ck_requests_trace_id",
        ),
        CheckConstraint(
            "completed_at IS NULL OR completed_at >= COALESCE(started_at, created_at)",
            name="ck_requests_timestamps",
        ),
        Index(
            "idx_requests_user_created",
            "user_id",
            text("created_at DESC"),
        ),
        Index(
            "idx_requests_team_created",
            "team_id",
            text("created_at DESC"),
        ),
        Index("idx_requests_api_key", "api_key_id"),
        Index(
            "idx_requests_status_created",
            "status",
            text("created_at DESC"),
        ),
        Index(
            "uq_requests_trace_id",
            "trace_id",
            unique=True,
            postgresql_where=text("trace_id IS NOT NULL"),
        ),
        Index(
            "idx_requests_gateway_model",
            "gateway_model_id",
            text("created_at DESC"),
        ),
        Index(
            "idx_requests_routing_policy",
            "routing_policy_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "users.id",
            name="fk_requests_user",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    team_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "teams.id",
            name="fk_requests_team",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )

    api_key_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "api_keys.id",
            name="fk_requests_api_key",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    requested_model: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("'pending'"),
    )

    is_streaming: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("FALSE"),
    )

    trace_id: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
    )

    error_code: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    duration_ms: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        server_onupdate=FetchedValue(),
    )

    gateway_model_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "gateway_models.id",
            name="fk_requests_gateway_model",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )

    routing_policy_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "routing_policies.id",
            name="fk_requests_routing_policy",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
