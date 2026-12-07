from datetime import datetime, timezone
import uuid

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class PavementRecord(Base):
    __tablename__ = "pavement_records"
    __table_args__ = {"schema": "engineering"}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_fact_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    evidence_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    parameter: Mapped[str] = mapped_column(String(64), nullable=False)
    layer_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    original_value: Mapped[str] = mapped_column(Text, nullable=False)
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    publication_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    approval_status: Mapped[str] = mapped_column(String(32), default="APPROVED", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class TrafficRecord(Base):
    __tablename__ = "traffic_records"
    __table_args__ = {"schema": "engineering"}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_fact_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    evidence_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    vehicle_category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    traffic_volume: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    original_value: Mapped[str] = mapped_column(Text, nullable=False)
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    publication_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    approval_status: Mapped[str] = mapped_column(String(32), default="APPROVED", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ChainageSection(Base):
    __tablename__ = "chainage_sections"
    __table_args__ = {"schema": "engineering"}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_fact_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    evidence_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    start_chainage_original: Mapped[str] = mapped_column(String(64), nullable=False)
    start_chainage_m: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    end_chainage_original: Mapped[str] = mapped_column(String(64), nullable=False)
    end_chainage_m: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    alignment_reference: Mapped[str] = mapped_column(String(32), default="PROPOSED", nullable=False)
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    publication_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    approval_status: Mapped[str] = mapped_column(String(32), default="APPROVED", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class StructureRecord(Base):
    __tablename__ = "structures"
    __table_args__ = {"schema": "engineering"}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_fact_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    evidence_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    structure_type: Mapped[str] = mapped_column(String(64), nullable=False)
    chainage_original: Mapped[str] = mapped_column(String(64), nullable=False)
    chainage_m: Mapped[int] = mapped_column(Integer, nullable=False)
    span_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    width_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    publication_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    approval_status: Mapped[str] = mapped_column(String(32), default="APPROVED", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class BoqItem(Base):
    __tablename__ = "boq_items"
    __table_args__ = {"schema": "engineering"}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_fact_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    evidence_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    item_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    rate_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    amount_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    publication_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    approval_status: Mapped[str] = mapped_column(String(32), default="APPROVED", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class SpatialFeature(Base):
    __tablename__ = "spatial_features"
    __table_args__ = {"schema": "engineering"}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_geometry_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    evidence_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    feature_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    geometry_type: Mapped[str] = mapped_column(String(64), nullable=False)
    wkt: Mapped[str] = mapped_column(Text, nullable=False)
    srid: Mapped[int] = mapped_column(Integer, default=4326, nullable=False)
    properties: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    publication_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    approval_status: Mapped[str] = mapped_column(String(32), default="APPROVED", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
