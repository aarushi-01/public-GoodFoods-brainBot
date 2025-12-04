"""SQLAlchemy models for the GoodFoods reservation system."""

from datetime import datetime
from enum import Enum
from typing import List, Optional

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    Boolean,
    Column,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    TIMESTAMP,
    UniqueConstraint,
    Index,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.db.session import Base


# Enums for status fields (using Python enums, stored as strings in DB)
class ReservationStatus(str, Enum):
    """Reservation status enum."""

    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    SEATED = "SEATED"
    NO_SHOW = "NO_SHOW"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"


class WaitlistStatus(str, Enum):
    """Waitlist entry status enum."""

    WAITING = "WAITING"
    OFFERED = "OFFERED"
    CONFIRMED = "CONFIRMED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class Restaurant(Base):
    """Restaurant brand/chain model."""

    __tablename__ = "restaurants"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False, index=True)
    brand_name = Column(String(255), nullable=True)
    description = Column(Text, nullable=True)
    cuisines = Column(ARRAY(String), nullable=False, default=[])
    is_active = Column(Boolean, default=True, nullable=False)

    # Relationships
    branches = relationship("Branch", back_populates="restaurant", cascade="all, delete-orphan")


class Branch(Base):
    """Restaurant branch/location model."""

    __tablename__ = "branches"

    id = Column(Integer, primary_key=True, index=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    address = Column(Text, nullable=False)
    city = Column(String(100), nullable=False, index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    phone = Column(String(20), nullable=True)
    opening_hours = Column(JSONB, nullable=True)  # e.g., {"monday": {"open": "09:00", "close": "22:00"}}
    avg_turnover_minutes = Column(Integer, default=60, nullable=False)
    max_capacity = Column(Integer, nullable=False)
    features = Column(JSONB, nullable=True)  # e.g., {"has_bar": true, "outdoor": true, "family_friendly": true}

    # Relationships
    restaurant = relationship("Restaurant", back_populates="branches")
    tables = relationship("Table", back_populates="branch", cascade="all, delete-orphan")
    reservations = relationship("Reservation", back_populates="branch", cascade="all, delete-orphan")
    waitlist_entries = relationship("WaitlistEntry", back_populates="branch", cascade="all, delete-orphan")
    restaurant_embedding = relationship("RestaurantEmbedding", back_populates="branch", uselist=False, cascade="all, delete-orphan")
    user_visit_stats = relationship("UserVisitStats", back_populates="branch", cascade="all, delete-orphan")
    hourly_stats = relationship("BranchHourlyStats", back_populates="branch", cascade="all, delete-orphan")

    # Indexes for location-based queries
    __table_args__ = (
        Index("idx_branch_location", "latitude", "longitude"),
    )


class Table(Base):
    """Table model for a branch."""

    __tablename__ = "tables"

    id = Column(Integer, primary_key=True, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False, index=True)
    table_number = Column(String(50), nullable=False)
    capacity = Column(Integer, nullable=False)
    zone = Column(String(50), nullable=True)  # e.g., "indoor", "outdoor", "window"

    # Relationships
    branch = relationship("Branch", back_populates="tables")
    reservations = relationship("Reservation", back_populates="table")


class User(Base):
    """User model for customer profiles."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    phone_number = Column(String(20), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=True)
    preferred_cuisines = Column(ARRAY(String), nullable=True, default=[])
    blacklist_cuisines = Column(ARRAY(String), nullable=True, default=[])
    preferred_branch_ids = Column(ARRAY(Integer), nullable=True, default=[])
    notes = Column(JSONB, nullable=True)  # e.g., {"seating": "window", "veg": true}
    created_at = Column(TIMESTAMP, default=datetime.utcnow, nullable=False)

    # Relationships
    reservations = relationship("Reservation", back_populates="user")
    waitlist_entries = relationship("WaitlistEntry", back_populates="user")
    user_visit_stats = relationship("UserVisitStats", back_populates="user", cascade="all, delete-orphan")
    memory_embeddings = relationship("UserMemoryEmbedding", back_populates="user", cascade="all, delete-orphan")


class Reservation(Base):
    """Reservation model."""

    __tablename__ = "reservations"

    id = Column(Integer, primary_key=True, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False, index=True)
    table_id = Column(Integer, ForeignKey("tables.id"), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    party_size = Column(Integer, nullable=False)
    start_time = Column(TIMESTAMP(timezone=True), nullable=False, index=True)
    end_time = Column(TIMESTAMP(timezone=True), nullable=False)
    status = Column(String(20), nullable=False, default=ReservationStatus.PENDING.value)
    channel = Column(String(50), nullable=False, default="WHATSAPP")
    special_requests = Column(Text, nullable=True)
    created_at = Column(TIMESTAMP, default=datetime.utcnow, nullable=False)
    no_show_probability = Column(Numeric(5, 2), nullable=True)  # 0.00 to 1.00

    # Relationships
    branch = relationship("Branch", back_populates="reservations")
    table = relationship("Table", back_populates="reservations")
    user = relationship("User", back_populates="reservations")

    # Indexes for common queries
    __table_args__ = (
        Index("idx_reservation_branch_time", "branch_id", "start_time"),
    )


class WaitlistEntry(Base):
    """Waitlist entry model."""

    __tablename__ = "waitlist_entries"

    id = Column(Integer, primary_key=True, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    party_size = Column(Integer, nullable=False)
    requested_time = Column(TIMESTAMP(timezone=True), nullable=False, index=True)
    status = Column(String(20), nullable=False, default=WaitlistStatus.WAITING.value)
    position_when_added = Column(Integer, nullable=True)
    estimated_wait_minutes = Column(Integer, nullable=True)
    created_at = Column(TIMESTAMP, default=datetime.utcnow, nullable=False)

    # Relationships
    branch = relationship("Branch", back_populates="waitlist_entries")
    user = relationship("User", back_populates="waitlist_entries")


class UserVisitStats(Base):
    """User visit statistics per branch."""

    __tablename__ = "user_visit_stats"

    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), primary_key=True)
    visits_count = Column(Integer, default=0, nullable=False)
    last_visit_at = Column(TIMESTAMP, nullable=True)
    avg_spend = Column(Numeric(10, 2), nullable=True)

    # Relationships
    user = relationship("User", back_populates="user_visit_stats")
    branch = relationship("Branch", back_populates="user_visit_stats")


class RestaurantEmbedding(Base):
    """Vector embeddings for restaurant branches (for similarity search)."""

    __tablename__ = "restaurant_embeddings"

    branch_id = Column(Integer, ForeignKey("branches.id"), primary_key=True)
    embedding = Column(Vector(384), nullable=False)  # 384 is common for sentence transformers; adjust as needed
    updated_at = Column(TIMESTAMP, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    # Relationships
    branch = relationship("Branch", back_populates="restaurant_embedding")


class UserMemoryEmbedding(Base):
    """Vector embeddings for user memory/preferences (for long-term context)."""

    __tablename__ = "user_memory_embeddings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    summary_text = Column(Text, nullable=False)
    embedding = Column(Vector(384), nullable=False)  # Same dimension as restaurant embeddings
    created_at = Column(TIMESTAMP, default=datetime.utcnow, nullable=False)

    # Relationships
    user = relationship("User", back_populates="memory_embeddings")


class BranchHourlyStats(Base):
    """Hourly statistics for branches (for peak time prediction)."""

    __tablename__ = "branch_hourly_stats"

    id = Column(Integer, primary_key=True, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False, index=True)
    day_of_week = Column(Integer, nullable=False)  # 0 = Monday, 6 = Sunday
    hour = Column(Integer, nullable=False)  # 0-23
    avg_occupancy = Column(Float, nullable=False)  # 0.0 to 1.0
    avg_wait_minutes = Column(Integer, nullable=True)
    calculated_at = Column(TIMESTAMP, default=datetime.utcnow, nullable=False)

    # Relationships
    branch = relationship("Branch", back_populates="hourly_stats")

    # Unique constraint: one stat per branch/day/hour combination
    __table_args__ = (
        UniqueConstraint("branch_id", "day_of_week", "hour", name="uq_branch_day_hour"),
        Index("idx_branch_hourly_stats", "branch_id", "day_of_week", "hour"),
    )

