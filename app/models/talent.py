import uuid
from datetime import datetime, date
from typing import List, Optional

from sqlalchemy import String, Integer, Float, DateTime, Date, ForeignKey, Boolean, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class Talent(Base):
    __tablename__ = "talents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    native_language: Mapped[str] = mapped_column(String(16), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    weekly_capacity_hours: Mapped[float] = mapped_column(Float, nullable=False)
    hourly_rate_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    historical_rating: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    language_directions: Mapped[List["LanguageDirection"]] = relationship(
        back_populates="talent", cascade="all, delete-orphan", lazy="selectin"
    )
    domain_experiences: Mapped[List["DomainExperience"]] = relationship(
        back_populates="talent", cascade="all, delete-orphan", lazy="selectin"
    )
    certifications: Mapped[List["Certification"]] = relationship(
        back_populates="talent", cascade="all, delete-orphan", lazy="selectin"
    )
    blacklisted_clients: Mapped[List["ClientBlacklist"]] = relationship(
        back_populates="talent", cascade="all, delete-orphan", lazy="selectin"
    )


class LanguageDirection(Base):
    __tablename__ = "language_directions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    talent_id: Mapped[str] = mapped_column(String(36), ForeignKey("talents.id", ondelete="CASCADE"), nullable=False)
    source_language: Mapped[str] = mapped_column(String(16), nullable=False)
    target_language: Mapped[str] = mapped_column(String(16), nullable=False)

    talent: Mapped["Talent"] = relationship(back_populates="language_directions")


class DomainExperience(Base):
    __tablename__ = "domain_experiences"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    talent_id: Mapped[str] = mapped_column(String(36), ForeignKey("talents.id", ondelete="CASCADE"), nullable=False)
    domain: Mapped[str] = mapped_column(String(64), nullable=False)
    years: Mapped[float] = mapped_column(Float, nullable=False)
    level: Mapped[int] = mapped_column(Integer, nullable=False)

    talent: Mapped["Talent"] = relationship(back_populates="domain_experiences")


class Certification(Base):
    __tablename__ = "certifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    talent_id: Mapped[str] = mapped_column(String(36), ForeignKey("talents.id", ondelete="CASCADE"), nullable=False)
    cert_type: Mapped[str] = mapped_column(String(64), nullable=False)
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    talent: Mapped["Talent"] = relationship(back_populates="certifications")


class ClientBlacklist(Base):
    __tablename__ = "client_blacklist"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    talent_id: Mapped[str] = mapped_column(String(36), ForeignKey("talents.id", ondelete="CASCADE"), nullable=False)
    client_id: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    talent: Mapped["Talent"] = relationship(back_populates="blacklisted_clients")
