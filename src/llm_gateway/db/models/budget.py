import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.schema import FetchedValue
from sqlalchemy.types import Uuid

from llm_gateway.db.base import Base


class Budget(Base):
    """ORM representation of the budgets table."""

    __tablename__ = "budgets"

    __table_args__ = (
        CheckConstraint(
            "(scope_type = 'user' AND user_id IS NOT NULL "
            "AND team_id IS NULL) OR "
            "(scope_type = 'team' AND team_id IS NOT NULL "
            "AND user_id IS NULL)",
            name="ck_budgets_scope",
        ),
        CheckConstraint(
            "period_type IN ('daily', 'monthly')",
            name="ck_budgets_period",
        ),
        CheckConstraint(
            "limit_amount > 0",
            name="ck_budgets_limit",
        ),
        CheckConstraint(
            "currency ~ '^[A-Z]{3}$'",
            name="ck_budgets_currency",
        ),
        CheckConstraint(
            "alert_threshold_percent BETWEEN 1 AND 100",
            name="ck_budgets_alert",
        ),
        Index(
            "uq_budgets_user_period",
            "user_id",
            "period_type",
            "currency",
            unique=True,
            postgresql_where=text("scope_type = 'user'"),
        ),
        Index(
            "uq_budgets_team_period",
            "team_id",
            "period_type",
            "currency",
            unique=True,
            postgresql_where=text("scope_type = 'team'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )

    scope_type: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "users.id",
            name="fk_budgets_user",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )

    team_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "teams.id",
            name="fk_budgets_team",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )

    period_type: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
    )

    limit_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 8),
        nullable=False,
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        server_default=text("'USD'"),
    )

    alert_threshold_percent: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        server_default=text("80"),
    )

    is_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("TRUE"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        server_onupdate=FetchedValue(),
    )
