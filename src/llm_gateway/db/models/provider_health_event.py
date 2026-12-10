import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from llm_gateway.db.base import Base


class ProviderHealthEvent(Base):
    """ORM representation of provider_health_events."""

    __tablename__ = "provider_health_events"

    __table_args__ = (
        CheckConstraint(
            "event_type IN ('healthy', 'degraded', 'unavailable', "
            "'circuit_opened', 'circuit_half_open', "
            "'circuit_closed', 'recovery_succeeded')",
            name="ck_health_event_type",
        ),
        CheckConstraint(
            "severity IN ('info', 'warning', 'error', 'critical')",
            name="ck_health_severity",
        ),
        CheckConstraint(
            "jsonb_typeof(details) = 'object'",
            name="ck_health_details_object",
        ),
        Index(
            "idx_health_provider_observed",
            "provider_id",
            text("observed_at DESC"),
        ),
        Index(
            "idx_health_event_type",
            "event_type",
            text("observed_at DESC"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )

    provider_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "providers.id",
            name="fk_health_provider",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    event_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    severity: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        server_default=text("'info'"),
    )

    error_code: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
    )

    message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
    )

    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
