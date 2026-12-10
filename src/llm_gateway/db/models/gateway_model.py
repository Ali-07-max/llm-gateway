import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.schema import FetchedValue
from sqlalchemy.types import Uuid

from llm_gateway.db.base import Base


class GatewayModel(Base):
    """ORM representation of the gateway_models table."""

    __tablename__ = "gateway_models"

    __table_args__ = (
        UniqueConstraint(
            "alias",
            name="uq_gateway_models_alias",
        ),
        CheckConstraint(
            "alias ~ '^[a-z0-9][a-z0-9._-]*$'",
            name="ck_gateway_models_alias",
        ),
        CheckConstraint(
            "length(btrim(display_name)) > 0",
            name="ck_gateway_models_display_name",
        ),
        Index("idx_gateway_models_policy", "routing_policy_id"),
        Index("idx_gateway_models_enabled", "is_enabled"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )

    alias: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    display_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    routing_policy_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "routing_policies.id",
            name="fk_gateway_models_policy",
            ondelete="RESTRICT",
        ),
        nullable=False,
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
