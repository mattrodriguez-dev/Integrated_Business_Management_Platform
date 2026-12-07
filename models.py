"""Modelo de datos. Lead != Cliente != Oportunidad.
- Lead: persona que contacta (puede hacer varias solicitudes).
- RFQ: cada solicitud de cotización enviada por un lead.
- Customer: empresa que ya compró/fue calificada. Se vincula al lead al convertirse.
- Opportunity: negocio concreto de un cliente (puede originarse en una RFQ)."""
import uuid
from datetime import datetime
from sqlalchemy import String, Text, Integer, Boolean, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID, ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    legal_name: Mapped[str] = mapped_column(String(200))
    cuit: Mapped[str | None] = mapped_column(String(13), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    leads: Mapped[list["Lead"]] = relationship(back_populates="customer")
    opportunities: Mapped[list["Opportunity"]] = relationship(back_populates="customer")


class Lead(Base):
    __tablename__ = "leads"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)  # lo envía la página
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(20))
    company: Mapped[str] = mapped_column(String(200))
    cuit: Mapped[str | None] = mapped_column(String(13), index=True)
    client_type: Mapped[str] = mapped_column(String(40))
    marketing_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="new")  # new/qualified/converted/discarded
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    customer: Mapped[Customer | None] = relationship(back_populates="leads")
    rfqs: Mapped[list["RFQ"]] = relationship(back_populates="lead")


class RFQ(Base):
    __tablename__ = "rfq_requests"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"), index=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # fecha/hora enviada por la página
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    categories: Mapped[list[str]] = mapped_column(ARRAY(String(60)))
    products: Mapped[str] = mapped_column(Text)
    quantity: Mapped[int | None] = mapped_column(Integer)
    budget: Mapped[str | None] = mapped_column(String(40))
    needed_by: Mapped[str] = mapped_column(String(30))
    notes: Mapped[str | None] = mapped_column(Text)
    lead: Mapped[Lead] = relationship(back_populates="rfqs")


class Opportunity(Base):
    __tablename__ = "opportunities"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    rfq_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("rfq_requests.id"))
    stage: Mapped[str] = mapped_column(String(20), default="open")
    amount: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    customer: Mapped[Customer] = relationship(back_populates="opportunities")
