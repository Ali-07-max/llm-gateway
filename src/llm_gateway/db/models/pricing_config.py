import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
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


class PricingConfig(Base):
    """ORM representation of the pricing_configs table."""

    __tablename__ = "pricing_configs"

    __table_args__ = (
        UniqueConstraint(
            "model_id",
            "effective_from",
            name="uq_pricing_model_effective_from",
        ),
        CheckConstraint(
            "input_cost_per_million >= 0",
            name="ck_pricing_input_cost",
        ),
        CheckConstraint(
            "output_cost_per_million >= 0",
            name="ck_pricing_output_cost",
        ),
        CheckConstraint(
            "currency ~ '^[A-Z]{3}$'",
            name="ck_pricing_currency",
        ),
        CheckConstraint(
            "effective_until IS NULL OR effective_until > effective_from",
            name="ck_pricing_effective_period",
        ),
        Index(
            "idx_pricing_model_effective_from",
            "model_id",
            text("effective_from DESC"),
        ),
        Index(
            "uq_pricing_one_open_period",
            "model_id",
            unique=True,
            postgresql_where=text("effective_until IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )

    model_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "models.id",
            name="fk_pricing_model",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    input_cost_per_million: Mapped[Decimal] = mapped_column(
        Numeric(18, 8),
        nullable=False,
    )

    output_cost_per_million: Mapped[Decimal] = mapped_column(
        Numeric(18, 8),
        nullable=False,
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        server_default=text("'USD'"),
    )

    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    effective_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
