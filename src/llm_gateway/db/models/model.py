import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.schema import FetchedValue
from sqlalchemy.types import Uuid

from llm_gateway.db.base import Base


class ProviderModel(Base):
    """ORM representation of the physical models table."""

    __tablename__ = "models"

    __table_args__ = (
        UniqueConstraint(
            "provider_id",
            "provider_model_name",
            name="uq_models_provider_model",
        ),
        UniqueConstraint(
            "id",
            "provider_id",
            name="uq_models_id_provider",
        ),
        CheckConstraint(
            "context_window IS NULL OR context_window > 0",
            name="ck_models_context_window",
        ),
        CheckConstraint(
            "max_output_tokens IS NULL OR max_output_tokens > 0",
            name="ck_models_output_limit",
        ),
        CheckConstraint(
            "length(btrim(display_name)) > 0",
            name="ck_models_display_name",
        ),
        Index("idx_models_provider_id", "provider_id"),
        Index("idx_models_enabled", "provider_id", "is_enabled"),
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
            name="fk_models_provider",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    provider_model_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    display_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    context_window: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    max_output_tokens: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    supports_streaming: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("TRUE"),
    )

    supports_tools: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("FALSE"),
    )

    supports_vision: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("FALSE"),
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
