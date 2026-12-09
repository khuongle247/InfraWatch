import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, CreatedAtMixin, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin
from .enums import EnvironmentTypeEnum, ServiceProtocolEnum


class Environment(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "environments"

    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    type: Mapped[EnvironmentTypeEnum] = mapped_column(
        Enum(EnvironmentTypeEnum, name="environment_type_enum"),
        nullable=False,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb")
    )

    # Relationships
    nodes: Mapped[list["Node"]] = relationship(back_populates="environment", lazy="selectin")
    services: Mapped[list["Service"]] = relationship(back_populates="environment", lazy="selectin")


class Node(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "nodes"
    __table_args__ = (
        Index(
            "idx_nodes_env_dc_rack",
            "environment_id",
            "dc",
            "rack",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "idx_nodes_env_provider_region",
            "environment_id",
            "provider",
            "region",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    node_id: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    environment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("environments.id"),
        nullable=False,
    )
    hostname: Mapped[str] = mapped_column(String(255), nullable=False)
    ip_address: Mapped[str] = mapped_column(INET, nullable=False)
    provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    region: Mapped[str | None] = mapped_column(String(80), nullable=True)
    dc: Mapped[str | None] = mapped_column(String(80), nullable=True)
    rack: Mapped[str | None] = mapped_column(String(80), nullable=True)
    os_info: Mapped[str | None] = mapped_column(String(150), nullable=True)
    agent_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    is_monitored: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    environment: Mapped["Environment"] = relationship(back_populates="nodes")
    tags: Mapped[list["NodeTag"]] = relationship(
        back_populates="node", cascade="all, delete-orphan"
    )
    containers: Mapped[list["Container"]] = relationship(
        back_populates="node", cascade="all, delete-orphan"
    )
    services: Mapped[list["Service"]] = relationship(
        secondary="service_nodes", back_populates="nodes"
    )


class NodeTag(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "node_tags"
    __table_args__ = (
        UniqueConstraint("node_id", "tag_key", name="uq_node_tags_node_key"),
    )

    node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("nodes.id", ondelete="CASCADE"),
        nullable=False,
    )
    tag_key: Mapped[str] = mapped_column(String(80), nullable=False)
    tag_value: Mapped[str] = mapped_column(String(255), nullable=False)

    node: Mapped["Node"] = relationship(back_populates="tags")


class Container(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "containers"
    __table_args__ = (
        Index("uq_containers_node_runtime", "node_id", "runtime_id", unique=True),
    )

    node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("nodes.id", ondelete="CASCADE"),
        nullable=False,
    )
    runtime_id: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    image: Mapped[str | None] = mapped_column(String(255), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    node: Mapped["Node"] = relationship(back_populates="containers")
    services: Mapped[list["Service"]] = relationship(
        secondary="service_containers", back_populates="containers"
    )


class Service(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "services"
    __table_args__ = (
        Index(
            "uq_services_env_name",
            "environment_id",
            "name",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    environment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("environments.id"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    protocol: Mapped[ServiceProtocolEnum] = mapped_column(
        Enum(ServiceProtocolEnum, name="service_protocol_enum"),
        nullable=False,
        default=ServiceProtocolEnum.HTTP,
        server_default=text("'HTTP'"),
    )
    endpoint_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_monitored: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    # Relationships
    environment: Mapped["Environment"] = relationship(back_populates="services")
    nodes: Mapped[list["Node"]] = relationship(
        secondary="service_nodes", back_populates="services"
    )
    containers: Mapped[list["Container"]] = relationship(
        secondary="service_containers", back_populates="services"
    )


class ServiceNode(Base, CreatedAtMixin):
    __tablename__ = "service_nodes"

    service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("services.id", ondelete="CASCADE"),
        primary_key=True,
    )
    node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("nodes.id", ondelete="CASCADE"),
        primary_key=True,
    )


class ServiceContainer(Base, CreatedAtMixin):
    __tablename__ = "service_containers"

    service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("services.id", ondelete="CASCADE"),
        primary_key=True,
    )
    container_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("containers.id", ondelete="CASCADE"),
        primary_key=True,
    )