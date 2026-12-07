from datetime import datetime, timezone
import uuid

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class ExtractionJob(Base):
    """Tracks Stage 1 extraction runs for a registered document."""

    __tablename__ = "extraction_jobs"
    __table_args__ = {"schema": "staging"}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False, index=True)
    extractor_version: Mapped[str] = mapped_column(String(32), default="v1", nullable=False)
    raw_artifact_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    evidences: Mapped[list["SourceEvidence"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    text_blocks: Mapped[list["ExtractedTextBlock"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    tables: Mapped[list["ExtractedTable"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    facts: Mapped[list["ExtractedFact"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    warnings: Mapped[list["ExtractionWarning"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    geometries: Mapped[list["ExtractedGeometry"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )


class SourceEvidence(Base):
    """Immutable provenance record linking extracted items to exact source locations."""

    __tablename__ = "source_evidence"
    __table_args__ = {"schema": "staging"}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    extraction_job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("staging.extraction_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sheet_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    table_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    row_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    column_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cell_ref: Mapped[str | None] = mapped_column(String(32), nullable=True)
    bounding_box: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    job: Mapped["ExtractionJob"] = relationship(back_populates="evidences")


class ExtractedTextBlock(Base):
    """Unapproved extracted text block from a document page or slide."""

    __tablename__ = "extracted_text_blocks"
    __table_args__ = {"schema": "staging"}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    extraction_job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("staging.extraction_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("staging.source_evidence.id", ondelete="CASCADE"), nullable=False
    )
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    block_index: Mapped[int] = mapped_column(Integer, nullable=False)
    section_heading: Mapped[str | None] = mapped_column(String(255), nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    bounding_box: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    review_status: Mapped[str] = mapped_column(
        String(32), default="PENDING_REVIEW", nullable=False, index=True
    )
    corrected_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    evidence: Mapped["SourceEvidence"] = relationship()
    job: Mapped["ExtractionJob"] = relationship(back_populates="text_blocks")


class ExtractedTable(Base):
    """Unapproved extracted table from a PDF page or Excel worksheet."""

    __tablename__ = "extracted_tables"
    __table_args__ = {"schema": "staging"}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    extraction_job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("staging.extraction_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("staging.source_evidence.id", ondelete="CASCADE"), nullable=False
    )
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sheet_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    table_number: Mapped[int] = mapped_column(Integer, nullable=False)
    headers: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    rows: Mapped[list[list[str | None]]] = mapped_column(JSON, nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    col_count: Mapped[int] = mapped_column(Integer, nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    review_status: Mapped[str] = mapped_column(
        String(32), default="PENDING_REVIEW", nullable=False, index=True
    )
    corrected_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    evidence: Mapped["SourceEvidence"] = relationship()
    job: Mapped["ExtractionJob"] = relationship(back_populates="tables")


class ExtractedFact(Base):
    """Unapproved candidate numerical/engineering fact extracted from text, tables, or cells."""

    __tablename__ = "extracted_facts"
    __table_args__ = {"schema": "staging"}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    extraction_job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("staging.extraction_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("staging.source_evidence.id", ondelete="CASCADE"), nullable=False
    )
    fact_type: Mapped[str] = mapped_column(String(64), nullable=False)
    parameter_name: Mapped[str] = mapped_column(String(128), nullable=False)
    raw_value: Mapped[str] = mapped_column(Text, nullable=False)
    numeric_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    context: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    review_status: Mapped[str] = mapped_column(
        String(32), default="PENDING_REVIEW", nullable=False, index=True
    )
    corrected_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    evidence: Mapped["SourceEvidence"] = relationship()
    job: Mapped["ExtractionJob"] = relationship(back_populates="facts")


class ExtractionWarning(Base):
    """Automated extraction-quality check warning (not an engineering compliance check)."""

    __tablename__ = "extraction_warnings"
    __table_args__ = {"schema": "staging"}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    extraction_job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("staging.extraction_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("staging.source_evidence.id", ondelete="SET NULL"), nullable=True
    )
    check_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    job: Mapped["ExtractionJob"] = relationship(back_populates="warnings")


class ExtractedGeometry(Base):
    """Unapproved spatial or vector drawing geometry extracted from KMZ/KML/drawings."""

    __tablename__ = "extracted_geometry"
    __table_args__ = {"schema": "staging"}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    extraction_job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("staging.extraction_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("staging.source_evidence.id", ondelete="CASCADE"), nullable=False
    )
    feature_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    geometry_type: Mapped[str] = mapped_column(String(64), nullable=False)
    wkt: Mapped[str | None] = mapped_column(Text, nullable=True)
    srid: Mapped[int] = mapped_column(Integer, default=4326, nullable=False)
    properties: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    review_status: Mapped[str] = mapped_column(
        String(32), default="PENDING_REVIEW", nullable=False, index=True
    )
    corrected_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    evidence: Mapped["SourceEvidence"] = relationship()
    job: Mapped["ExtractionJob"] = relationship(back_populates="geometries")


class ReviewDecision(Base):
    """Audit trail for human extraction review, corrections, approvals, and rejections."""

    __tablename__ = "review_decisions"
    __table_args__ = {"schema": "staging"}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("core.documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    decision: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    reviewer_id: Mapped[str] = mapped_column(String(128), nullable=False)
    original_value: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    corrected_value: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
