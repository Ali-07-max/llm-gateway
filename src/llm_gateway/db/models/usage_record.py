import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from llm_gateway.db.base import Base


class UsageRecord(Base):
    """ORM representation of the usage_records table."""

    __tablename__ = "usage_records"

    __table_args__ = (
        UniqueConstraint(
            "request_attempt_id",
            name="uq_usage_attempt",
        ),
        CheckConstraint(
            "input_tokens IS NULL OR input_tokens >= 0",
            name="ck_usage_input_tokens",
        ),
        CheckConstraint(
            "output_tokens IS NULL OR output_tokens >= 0",
            name="ck_usage_output_tokens",
        ),
        CheckConstraint(
            "cached_input_tokens >= 0 "
            "AND (input_tokens IS NOT NULL OR cached_input_tokens = 0) "
            "AND (input_tokens IS NULL OR cached_input_tokens <= input_tokens)",
            name="ck_usage_cached_tokens",
        ),
        CheckConstraint(
            "(input_cost IS NULL AND output_cost IS NULL "
            "AND total_cost IS NULL) OR "
            "(input_cost IS NOT NULL AND output_cost IS NOT NULL "
            "AND total_cost IS NOT NULL AND input_cost >= 0 "
            "AND output_cost >= 0 "
            "AND total_cost = input_cost + output_cost)",
            name="ck_usage_costs",
        ),
        CheckConstraint(
            "currency ~ '^[A-Z]{3}$'",
            name="ck_usage_currency",
        ),
        CheckConstraint(
            "usage_source IN ('provider_reported', 'gateway_estimated', 'unknown')",
            name="ck_usage_source",
        ),
        Index(
            "idx_usage_recorded_at",
            text("recorded_at DESC"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )

    request_attempt_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "request_attempts.id",
            name="fk_usage_attempt",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    input_tokens: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )

    output_tokens: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )

    cached_input_tokens: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        server_default=text("0"),
    )

    input_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 8),
        nullable=True,
    )

    output_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 8),
        nullable=True,
    )

    total_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 8),
        nullable=True,
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        server_default=text("'USD'"),
    )

    pricing_config_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "pricing_configs.id",
            name="fk_usage_pricing",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )

    usage_source: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("'unknown'"),
    )

    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
