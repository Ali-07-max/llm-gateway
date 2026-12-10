import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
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


class RoutingPolicy(Base):
    """ORM representation of the routing_policies table."""

    __tablename__ = "routing_policies"

    __table_args__ = (
        UniqueConstraint(
            "name",
            name="uq_routing_policies_name",
        ),
        CheckConstraint(
            "max_attempts BETWEEN 1 AND 10",
            name="ck_routing_policy_attempts",
        ),
        CheckConstraint(
            "provider_timeout_ms BETWEEN 100 AND 600000",
            name="ck_routing_policy_provider_timeout",
        ),
        CheckConstraint(
            "total_timeout_ms >= provider_timeout_ms AND total_timeout_ms <= 900000",
            name="ck_routing_policy_total_timeout",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )

    name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    max_attempts: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        server_default=text("3"),
    )

    provider_timeout_ms: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("30000"),
    )

    total_timeout_ms: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("90000"),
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
