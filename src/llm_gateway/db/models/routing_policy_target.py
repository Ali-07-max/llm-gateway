import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    SmallInteger,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from llm_gateway.db.base import Base


class RoutingPolicyTarget(Base):
    """ORM representation of routing_policy_targets."""

    __tablename__ = "routing_policy_targets"

    __table_args__ = (
        UniqueConstraint(
            "routing_policy_id",
            "priority",
            name="uq_routing_target_priority",
        ),
        UniqueConstraint(
            "routing_policy_id",
            "provider_id",
            "model_id",
            name="uq_routing_target_model",
        ),
        ForeignKeyConstraint(
            ["model_id", "provider_id"],
            ["models.id", "models.provider_id"],
            name="fk_routing_targets_model_provider",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "priority > 0",
            name="ck_routing_target_priority",
        ),
        Index(
            "idx_routing_targets_policy",
            "routing_policy_id",
            "priority",
            postgresql_where=text("is_enabled = TRUE"),
        ),
        Index(
            "idx_routing_targets_provider",
            "provider_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )

    routing_policy_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "routing_policies.id",
            name="fk_routing_targets_policy",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    provider_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "providers.id",
            name="fk_routing_targets_provider",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    model_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )

    priority: Mapped[int] = mapped_column(
        SmallInteger,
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
