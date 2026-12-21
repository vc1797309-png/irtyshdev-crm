from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


class Project(Base):
    __tablename__ = "crm_projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(140), unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    address: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    image_url: Mapped[str | None] = mapped_column(String(600))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    properties: Mapped[list[Property]] = relationship(back_populates="project")


class Property(Base):
    __tablename__ = "crm_properties"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    project_id: Mapped[int] = mapped_column(ForeignKey("crm_projects.id"), nullable=False)
    property_type: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="available")
    area: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    floor: Mapped[int | None] = mapped_column(Integer)
    rooms: Mapped[int | None] = mapped_column(Integer)
    section: Mapped[str] = mapped_column(String(60), nullable=False)
    plan_url: Mapped[str | None] = mapped_column(String(600))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    project: Mapped[Project] = relationship(back_populates="properties")
    price_history: Mapped[list[PriceHistory]] = relationship(
        back_populates="property", cascade="all, delete-orphan", order_by="PriceHistory.changed_at.desc()"
    )


class PriceHistory(Base):
    __tablename__ = "crm_price_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    property_id: Mapped[int] = mapped_column(ForeignKey("crm_properties.id"), nullable=False)
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    changed_by: Mapped[str] = mapped_column(String(160), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(300))

    property: Mapped[Property] = relationship(back_populates="price_history")


class Client(Base):
    __tablename__ = "crm_clients"
    __table_args__ = (UniqueConstraint("fingerprint", name="uq_crm_clients_fingerprint"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(120), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    phone_last4: Mapped[str] = mapped_column(String(4), nullable=False)
    phone_display: Mapped[str] = mapped_column(String(32), nullable=False)
    phone_encrypted: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Fixation(Base):
    __tablename__ = "crm_client_fixations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("crm_clients.id"), nullable=False)
    realtor_id: Mapped[str] = mapped_column(String(100), nullable=False)
    realtor_name: Mapped[str] = mapped_column(String(160), nullable=False)
    agency: Mapped[str] = mapped_column(String(180), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    active_fingerprint: Mapped[str | None] = mapped_column(String(64), unique=True)

    client: Mapped[Client] = relationship()


class Booking(Base):
    __tablename__ = "crm_bookings"

    id: Mapped[int] = mapped_column(primary_key=True)
    property_id: Mapped[int] = mapped_column(ForeignKey("crm_properties.id"), nullable=False)
    client_id: Mapped[int] = mapped_column(ForeignKey("crm_clients.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_by_id: Mapped[str] = mapped_column(String(100), nullable=False)
    created_by_name: Mapped[str] = mapped_column(String(160), nullable=False)
    realtor_id: Mapped[str | None] = mapped_column(String(100))
    realtor_name: Mapped[str | None] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    property: Mapped[Property] = relationship()
    client: Mapped[Client] = relationship()


class Deal(Base):
    __tablename__ = "crm_deals"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("crm_clients.id"), nullable=False)
    property_id: Mapped[int] = mapped_column(ForeignKey("crm_properties.id"), nullable=False)
    realtor_id: Mapped[str] = mapped_column(String(100), nullable=False)
    realtor_name: Mapped[str] = mapped_column(String(160), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    commission_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("2.50"))
    commission_approved: Mapped[bool] = mapped_column(default=False, nullable=False)
    stage: Mapped[str] = mapped_column(String(24), nullable=False, default="lead")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    client: Mapped[Client] = relationship()
    property: Mapped[Property] = relationship()
    timeline: Mapped[list[DealTimeline]] = relationship(
        back_populates="deal", cascade="all, delete-orphan", order_by="DealTimeline.created_at.desc()"
    )


class DealTimeline(Base):
    __tablename__ = "crm_deal_timeline"

    id: Mapped[int] = mapped_column(primary_key=True)
    deal_id: Mapped[int] = mapped_column(ForeignKey("crm_deals.id"), nullable=False)
    action: Mapped[str] = mapped_column(String(180), nullable=False)
    subject: Mapped[str] = mapped_column(String(240), nullable=False)
    user_name: Mapped[str] = mapped_column(String(160), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    deal: Mapped[Deal] = relationship(back_populates="timeline")


class Activity(Base):
    __tablename__ = "crm_activities"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[str] = mapped_column(String(100), nullable=False)
    actor_name: Mapped[str] = mapped_column(String(160), nullable=False)
    action: Mapped[str] = mapped_column(String(180), nullable=False)
    subject: Mapped[str] = mapped_column(String(240), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Asset(Base):
    __tablename__ = "crm_assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    property_id: Mapped[int] = mapped_column(ForeignKey("crm_properties.id"), nullable=False)
    file_name: Mapped[str] = mapped_column(String(240), nullable=False)
    object_path: Mapped[str] = mapped_column(String(700), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(80), nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_type: Mapped[str] = mapped_column(String(12), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(600), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
