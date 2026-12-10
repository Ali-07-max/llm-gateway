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
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.schema import FetchedValue
from sqlalchemy.types import Uuid

from llm_gateway.db.base import Base


class RequestAttempt(Base):
    """ORM representation of the request_attempts table."""

    __tablename__ = "request_attempts"

    __table_args__ = (
        UniqueConstraint(
            "request_id",
            "attempt_number",
            name="uq_attempts_request_number",
        ),
        ForeignKeyConstraint(
            ["model_id", "provider_id"],
            ["models.id", "models.provider_id"],
            name="fk_attempts_model_provider",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "attempt_number > 0",
            name="ck_attempts_number",
        ),
        CheckConstraint(
            "status IN ('pending', 'succeeded', 'failed', 'timed_out', 'cancelled')",
            name="ck_attempts_status",
        ),
        CheckConstraint(
            "http_status_code IS NULL OR http_status_code BETWEEN 100 AND 599",
            name="ck_attempts_http_status",
        ),
        CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0",
            name="ck_attempts_latency",
        ),
        CheckConstraint(
            "completed_at IS NULL OR completed_at >= started_at",
            name="ck_attempts_timestamps",
        ),
        Index(
            "idx_attempts_request",
            "request_id",
            "attempt_number",
        ),
        Index(
            "idx_attempts_provider",
            "provider_id",
            text("started_at DESC"),
        ),
        Index(
            "idx_attempts_fallback",
            "request_id",
            postgresql_where=text("is_fallback = TRUE"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )

    request_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "requests.id",
            name="fk_attempts_request",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    provider_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "providers.id",
            name="fk_attempts_provider",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    model_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )

    attempt_number: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
    )

    is_fallback: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("FALSE"),
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("'pending'"),
    )

    http_status_code: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    error_code: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    latency_ms: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        server_onupdate=FetchedValue(),
    )
