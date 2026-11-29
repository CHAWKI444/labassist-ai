"""Big Data metadata: staged datasets, async jobs, and streaming metrics."""

from datetime import datetime

from sqlalchemy import JSON, BigInteger, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import utcnow


class JobStatus:
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    ALL = (QUEUED, RUNNING, COMPLETED, FAILED, CANCELLED)


class EngineName:
    PANDAS = "pandas"
    SPARK = "spark"
    ALL = (PANDAS, SPARK)


class BigDataDataset(Base):
    """Uploaded or staged dataset. Raw files live under data/bigdata/staging (not in DB)."""

    __tablename__ = "bigdata_datasets"
    __table_args__ = (Index("ix_bigdata_datasets_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    display_name: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(20))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    column_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Relative path under bigdata_dir; never returned as absolute filesystem path to clients.
    staging_relpath: Mapped[str] = mapped_column(String(512))
    columns: Mapped[list | None] = mapped_column(JSON, nullable=True)


class BigDataJob(Base):
    """One processing run against a staged dataset."""

    __tablename__ = "bigdata_jobs"
    __table_args__ = (Index("ix_bigdata_jobs_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("bigdata_datasets.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(20), default=JobStatus.QUEUED, index=True)
    engine: Mapped[str | None] = mapped_column(String(20), nullable=True)
    engine_requested: Mapped[str] = mapped_column(String(20), default="auto")
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    column_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    missing_cells: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duplicate_rows: Mapped[int | None] = mapped_column(Integer, nullable=True)
    anomaly_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Relative parquet directory under bigdata_parquet_dir.
    parquet_relpath: Mapped[str | None] = mapped_column(String(512), nullable=True)
    partition_column: Mapped[str | None] = mapped_column(String(120), nullable=True)
    results: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    nlp_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)


class BigDataStreamMetric(Base):
    """Aggregated streaming window metrics (Kafka consumer)."""

    __tablename__ = "bigdata_stream_metrics"
    __table_args__ = (Index("ix_bigdata_stream_window", "window_start"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    window_seconds: Mapped[int] = mapped_column(Integer)
    events: Mapped[int] = mapped_column(Integer, default=0)
    events_per_second: Mapped[float] = mapped_column(Float, default=0.0)
    anomaly_count: Mapped[int] = mapped_column(Integer, default=0)
    invalid_count: Mapped[int] = mapped_column(Integer, default=0)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
