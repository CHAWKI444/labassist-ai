"""Pydantic schemas for the Big Data module."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


EngineChoice = Literal["auto", "pandas", "spark"]
JobStatusName = Literal["queued", "running", "completed", "failed", "cancelled"]
EngineNameOut = Literal["pandas", "spark"]


class BigDataLimits(BaseModel):
    max_upload_mb: int
    max_rows: int
    max_columns: int
    spark_row_threshold: int
    pandas_fallback_max_rows: int
    job_timeout_seconds: int
    retention_days: int


class BigDataStatus(BaseModel):
    enabled: bool
    spark_available: bool
    spark_enabled: bool
    spark_master: str | None = None
    kafka_enabled: bool
    kafka_reachable: bool
    kafka_brokers: str | None = None
    kafka_topic: str | None = None
    streaming_active: bool = False
    limits: BigDataLimits


class DatasetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    display_name: str
    file_type: str
    size_bytes: int
    row_count: int | None
    column_count: int | None
    columns: list[str] | None = None
    created_at: datetime
    expires_at: datetime


class ProcessRequest(BaseModel):
    dataset_id: int
    engine: EngineChoice = "auto"
    partition_column: str | None = Field(default=None, max_length=120)
    run_nlp: bool = True
    run_ai_summary: bool = False
    iqr_k: float = Field(default=1.5, ge=0.5, le=5.0)
    zscore_threshold: float = Field(default=3.0, ge=1.0, le=10.0)


class JobSummary(BaseModel):
    id: int
    dataset_id: int
    dataset_name: str | None = None
    status: JobStatusName
    engine: EngineNameOut | None = None
    engine_requested: str
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_ms: int | None = None
    row_count: int | None = None
    column_count: int | None = None
    size_bytes: int | None = None
    quality_score: float | None = None
    missing_cells: int | None = None
    duplicate_rows: int | None = None
    anomaly_count: int | None = None
    error_message: str | None = None
    warnings: list[str] = Field(default_factory=list)
    has_parquet: bool = False


class JobOut(JobSummary):
    results: dict[str, Any] | None = None
    nlp_summary: dict[str, Any] | None = None
    ai_summary: str | None = None
    partition_column: str | None = None


class OverviewStats(BaseModel):
    total_jobs: int
    completed_jobs: int
    failed_jobs: int
    total_records_processed: int
    total_bytes_processed: int
    total_anomalies: int
    total_missing_cells: int
    total_duplicate_rows: int
    avg_quality_score: float | None
    avg_duration_ms: float | None
    engines_used: dict[str, int]
    spark_available: bool
    kafka_reachable: bool
    streaming_events_per_second: float | None = None


class StreamStatus(BaseModel):
    enabled: bool
    reachable: bool
    active: bool
    brokers: str | None = None
    topic: str | None = None
    latest_events_per_second: float | None = None
    latest_events: int | None = None
    latest_anomalies: int | None = None
    recent_windows: list[dict[str, Any]] = Field(default_factory=list)


class AiSummaryRequest(BaseModel):
    pass
