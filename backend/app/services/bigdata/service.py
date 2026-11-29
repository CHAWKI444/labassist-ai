"""Big Data façade: upload, jobs, overview, retention, streaming status."""

from __future__ import annotations

import logging
import shutil
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.models.base import as_utc, utcnow
from app.models.bigdata import BigDataDataset, BigDataJob, JobStatus
from app.services.bigdata.job_runner import JobRunner
from app.services.bigdata.pandas_engine import probe_dataset
from app.services.bigdata.parquet_store import ParquetStore
from app.services.bigdata.security import (
    BigDataError,
    BigDataTooLarge,
    detect_file_type,
    new_staging_name,
    resolve_under,
    safe_display_name,
    sha256_file,
)
from app.services.bigdata.spark_engine import spark_availability, stop_spark
from app.services.bigdata.streaming import StreamProcessor, kafka_reachable
from app.services.llm import LLMClient

logger = logging.getLogger(__name__)


class BigDataService:
    def __init__(self, settings: Settings, sessions: sessionmaker, llm: LLMClient):
        self.settings = settings
        self.sessions = sessions
        self.llm = llm
        self.parquet = ParquetStore(settings.bigdata_parquet_dir)
        self.runner = JobRunner(settings, sessions, self.parquet, llm)
        self.stream = StreamProcessor(settings, sessions)

    def start(self) -> None:
        if self.settings.bigdata_enabled and self.settings.bigdata_kafka_enabled:
            self.stream.start()

    def stop(self) -> None:
        self.stream.stop()
        self.runner.shutdown()
        stop_spark()

    def limits(self) -> dict:
        s = self.settings
        return {
            "max_upload_mb": s.bigdata_max_upload_mb,
            "max_rows": s.bigdata_max_rows,
            "max_columns": s.bigdata_max_columns,
            "spark_row_threshold": s.bigdata_spark_row_threshold,
            "pandas_fallback_max_rows": s.bigdata_pandas_fallback_max_rows,
            "job_timeout_seconds": s.bigdata_job_timeout_seconds,
            "retention_days": s.bigdata_retention_days,
        }

    def status(self) -> dict:
        spark_ok, _ = spark_availability(self.settings)
        stream = self.stream.status()
        return {
            "enabled": self.settings.bigdata_enabled,
            "spark_available": spark_ok,
            "spark_enabled": self.settings.bigdata_spark_enabled,
            "spark_master": self.settings.bigdata_spark_master if self.settings.bigdata_spark_enabled else None,
            "kafka_enabled": self.settings.bigdata_kafka_enabled,
            "kafka_reachable": stream["reachable"],
            "kafka_brokers": stream["brokers"],
            "kafka_topic": stream["topic"],
            "streaming_active": stream["active"],
            "limits": self.limits(),
        }

    def save_upload(self, db: Session, user_id: int, filename: str, data: bytes) -> BigDataDataset:
        if not self.settings.bigdata_enabled:
            raise BigDataError("Big Data module is disabled.")
        if len(data) > self.settings.bigdata_max_upload_bytes:
            raise BigDataTooLarge(
                f"File exceeds the {self.settings.bigdata_max_upload_mb} MB Big Data upload limit."
            )
        head = data[:4096]
        file_type = detect_file_type(filename, head)
        display = safe_display_name(filename)
        token = new_staging_name(user_id, display)
        ext = Path(display).suffix.lower() or f".{file_type}"
        rel = f"{token}{ext}"
        dest = resolve_under(self.settings.bigdata_staging_dir, rel)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)

        try:
            rows, cols, columns = probe_dataset(dest, file_type)
        except BigDataError:
            dest.unlink(missing_ok=True)
            raise
        except Exception as exc:  # noqa: BLE001
            dest.unlink(missing_ok=True)
            raise BigDataError(f"Failed to inspect dataset: {type(exc).__name__}") from exc

        if cols and cols > self.settings.bigdata_max_columns:
            dest.unlink(missing_ok=True)
            raise BigDataTooLarge(f"Dataset has too many columns (max {self.settings.bigdata_max_columns}).")
        if rows and rows > self.settings.bigdata_max_rows:
            dest.unlink(missing_ok=True)
            raise BigDataTooLarge(f"Dataset has too many rows (max {self.settings.bigdata_max_rows}).")

        dataset = BigDataDataset(
            user_id=user_id,
            created_at=utcnow(),
            expires_at=utcnow() + timedelta(days=self.settings.bigdata_retention_days),
            display_name=display,
            file_type=file_type,
            size_bytes=len(data),
            sha256=sha256_file(dest),
            row_count=rows,
            column_count=cols,
            staging_relpath=rel,
            columns=columns,
        )
        db.add(dataset)
        db.commit()
        db.refresh(dataset)
        return dataset

    def enqueue_job(
        self,
        db: Session,
        user_id: int,
        dataset_id: int,
        *,
        engine: str = "auto",
        partition_column: str | None = None,
        run_nlp: bool = True,
        run_ai_summary: bool = False,
        iqr_k: float = 1.5,
        zscore_threshold: float = 3.0,
    ) -> BigDataJob:
        dataset = db.scalar(
            select(BigDataDataset).where(BigDataDataset.id == dataset_id, BigDataDataset.user_id == user_id)
        )
        if dataset is None or as_utc(dataset.expires_at) < utcnow():
            raise BigDataError("Dataset not found.")
        if partition_column and dataset.columns and partition_column not in dataset.columns:
            raise BigDataError("partition_column is not present in the dataset.")

        job = BigDataJob(
            user_id=user_id,
            dataset_id=dataset.id,
            created_at=utcnow(),
            expires_at=utcnow() + timedelta(days=self.settings.bigdata_retention_days),
            status=JobStatus.QUEUED,
            engine_requested=engine,
            warnings=[],
            partition_column=partition_column,
            results={
                "iqr_k": iqr_k,
                "zscore_threshold": zscore_threshold,
                "run_nlp": run_nlp,
                "run_ai_summary": run_ai_summary,
            },
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        self.runner.submit(job.id)
        return job

    def overview(self, db: Session, user_id: int) -> dict:
        jobs = list(db.scalars(select(BigDataJob).where(BigDataJob.user_id == user_id)).all())
        completed = [j for j in jobs if j.status == JobStatus.COMPLETED]
        failed = [j for j in jobs if j.status == JobStatus.FAILED]
        engines: dict[str, int] = {}
        for j in completed:
            if j.engine:
                engines[j.engine] = engines.get(j.engine, 0) + 1
        scores = [j.quality_score for j in completed if j.quality_score is not None]
        durations = [j.duration_ms for j in completed if j.duration_ms is not None]
        stream = self.stream.status()
        spark_ok, _ = spark_availability(self.settings)
        return {
            "total_jobs": len(jobs),
            "completed_jobs": len(completed),
            "failed_jobs": len(failed),
            "total_records_processed": sum(j.row_count or 0 for j in completed),
            "total_bytes_processed": sum(j.size_bytes or 0 for j in completed),
            "total_anomalies": sum(j.anomaly_count or 0 for j in completed),
            "total_missing_cells": sum(j.missing_cells or 0 for j in completed),
            "total_duplicate_rows": sum(j.duplicate_rows or 0 for j in completed),
            "avg_quality_score": round(sum(scores) / len(scores), 2) if scores else None,
            "avg_duration_ms": round(sum(durations) / len(durations), 1) if durations else None,
            "engines_used": engines,
            "spark_available": spark_ok,
            "kafka_reachable": stream["reachable"],
            "streaming_events_per_second": stream.get("latest_events_per_second"),
        }

    def parquet_path(self, job: BigDataJob) -> Path | None:
        if not job.parquet_relpath:
            return None
        path = self.parquet.absolute(job.parquet_relpath)
        return path if path.exists() else None

    def purge_expired(self, db: Session) -> None:
        now = utcnow()
        expired_jobs = list(db.scalars(select(BigDataJob).where(BigDataJob.expires_at < now)).all())
        for job in expired_jobs:
            try:
                self.parquet.delete(job.parquet_relpath)
            except Exception:  # noqa: BLE001
                logger.exception("Failed to delete parquet for job %s", job.id)
            db.delete(job)
        expired_ds = list(db.scalars(select(BigDataDataset).where(BigDataDataset.expires_at < now)).all())
        for ds in expired_ds:
            try:
                path = resolve_under(self.settings.bigdata_staging_dir, ds.staging_relpath)
                path.unlink(missing_ok=True)
            except Exception:  # noqa: BLE001
                logger.exception("Failed to delete staging for dataset %s", ds.id)
            db.delete(ds)
        db.commit()
