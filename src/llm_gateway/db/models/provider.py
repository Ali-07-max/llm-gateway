import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.schema import FetchedValue
from sqlalchemy.types import Uuid

from llm_gateway.db.base import Base


class Provider(Base):
    """ORM representation of the providers table."""

    __tablename__ = "providers"

    __table_args__ = (
        UniqueConstraint(
            "provider_key",
            name="uq_providers_provider_key",
        ),
        CheckConstraint(
            "provider_key ~ '^[a-z0-9_-]+$'",
            name="ck_providers_key_format",
        ),
        CheckConstraint(
            "length(btrim(display_name)) > 0",
            name="ck_providers_display_name",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )

    provider_key: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    display_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    base_url: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    credential_ref: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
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
