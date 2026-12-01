"""In-process background job runner for Big Data analyses."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.models.base import utcnow
from app.models.bigdata import BigDataDataset, BigDataJob, JobStatus
from app.services.bigdata.engine_router import run_analysis
from app.services.bigdata.kafka_publisher import publish_dataset_events
from app.services.bigdata.nlp import analyze_text_columns, summarize_quality
from app.services.bigdata.parquet_store import ParquetStore
from app.services.bigdata.security import BigDataError, resolve_under
from app.services.llm import LLMClient

logger = logging.getLogger(__name__)


class JobRunner:
    def __init__(
        self,
        settings: Settings,
        sessions: sessionmaker,
        parquet: ParquetStore,
        llm: LLMClient,
        max_workers: int = 2,
    ):
        self.settings = settings
        self.sessions = sessions
        self.parquet = parquet
        self.llm = llm
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="bigdata-job")
        self._lock = threading.Lock()
        self._futures: dict[int, Any] = {}

    def submit(self, job_id: int) -> None:
        with self._lock:
            if job_id in self._futures:
                return
            fut = self._pool.submit(self._safe_run, job_id)
            self._futures[job_id] = fut
            fut.add_done_callback(lambda _: self._futures.pop(job_id, None))

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _safe_run(self, job_id: int) -> None:
        try:
            self._run(job_id)
        except Exception:  # noqa: BLE001
            logger.exception("Big Data job %s crashed", job_id)
            with self.sessions() as db:
                job = db.get(BigDataJob, job_id)
                if job and job.status == JobStatus.RUNNING:
                    job.status = JobStatus.FAILED
                    job.error_message = "Processing failed unexpectedly."
                    job.finished_at = utcnow()
                    db.commit()

    def _run(self, job_id: int) -> None:
        with self.sessions() as db:
            job = db.get(BigDataJob, job_id)
            if job is None or job.status not in (JobStatus.QUEUED, JobStatus.RUNNING):
                return
            dataset = db.get(BigDataDataset, job.dataset_id)
            if dataset is None:
                job.status = JobStatus.FAILED
                job.error_message = "Dataset not found."
                job.finished_at = utcnow()
                db.commit()
                return

            job.status = JobStatus.RUNNING
            job.started_at = utcnow()
            db.commit()

            path = resolve_under(self.settings.bigdata_staging_dir, dataset.staging_relpath)
            if not path.exists():
                job.status = JobStatus.FAILED
                job.error_message = "Staged file is missing. Upload the dataset again."
                job.finished_at = utcnow()
                db.commit()
                return

            # Snapshot request fields before leaving the session-bound objects.
            user_id = job.user_id
            file_type = dataset.file_type
            size_bytes = int(dataset.size_bytes)
            row_count = dataset.row_count
            engine_requested = job.engine_requested
            results_blob = job.results or {}
            iqr_k = float(results_blob.get("iqr_k", 1.5))
            zscore_threshold = float(results_blob.get("zscore_threshold", 3.0))
            partition_column = job.partition_column
            run_nlp = bool(results_blob.get("run_nlp", True))
            run_ai_summary = bool(results_blob.get("run_ai_summary", False))
            job_id_val = job.id

        started = time.perf_counter()
        try:
            with ThreadPoolExecutor(max_workers=1) as one:
                fut = one.submit(
                    run_analysis,
                    path,
                    file_type,
                    settings=self.settings,
                    size_bytes=size_bytes,
                    row_count=row_count,
                    requested=engine_requested,
                    iqr_k=iqr_k,
                    zscore_threshold=zscore_threshold,
                )
                result = fut.result(timeout=self.settings.bigdata_job_timeout_seconds)
        except TimeoutError:
            with self.sessions() as db:
                job = db.get(BigDataJob, job_id_val)
                if job:
                    job.status = JobStatus.FAILED
                    job.error_message = "Processing timed out."
                    job.finished_at = utcnow()
                    job.duration_ms = int((time.perf_counter() - started) * 1000)
                    db.commit()
            return
        except BigDataError as exc:
            with self.sessions() as db:
                job = db.get(BigDataJob, job_id_val)
                if job:
                    job.status = JobStatus.FAILED
                    job.error_message = str(exc)[:500]
                    job.finished_at = utcnow()
                    job.duration_ms = int((time.perf_counter() - started) * 1000)
                    db.commit()
            return
        except Exception as exc:  # noqa: BLE001
            logger.exception("Job %s failed", job_id_val)
            with self.sessions() as db:
                job = db.get(BigDataJob, job_id_val)
                if job:
                    job.status = JobStatus.FAILED
                    job.error_message = f"Processing error: {type(exc).__name__}"[:500]
                    job.finished_at = utcnow()
                    job.duration_ms = int((time.perf_counter() - started) * 1000)
                    db.commit()
            return

        duration_ms = int((time.perf_counter() - started) * 1000)
        spark_df = (result.results or {}).pop("spark_df", None)
        nlp_summary = None
        if run_nlp and result.frame is not None:
            try:
                nlp_summary = analyze_text_columns(result.frame)
            except Exception:  # noqa: BLE001
                logger.exception("NLP analysis failed for job %s", job_id_val)
                nlp_summary = {"error": "NLP analysis failed"}

        parquet_rel = None
        try:
            if spark_df is not None:
                parquet_rel = self.parquet.write_spark_df(user_id, job_id_val, spark_df, partition_column)
            elif result.frame is not None:
                parquet_rel = self.parquet.write_pandas(user_id, job_id_val, result.frame, partition_column)
        except BigDataError as exc:
            result.warnings.append(str(exc))
        except Exception:  # noqa: BLE001
            logger.exception("Parquet export failed for job %s", job_id_val)
            result.warnings.append("Parquet export failed.")

        ai_summary = None
        if run_ai_summary:
            try:
                ai_summary = asyncio.run(summarize_quality(self.llm, result.results))
            except Exception:  # noqa: BLE001
                logger.exception("AI summary failed for job %s", job_id_val)
                ai_summary = "AI summary unavailable."

        # Feed Kafka so the Streaming page updates when a dataset is processed.
        stream_events = 0
        try:
            stream_events = publish_dataset_events(
                self.settings,
                path,
                file_type,
                job_id=job_id_val,
            )
            if stream_events:
                result.warnings.append(f"Published {stream_events} rows to Kafka streaming topic.")
        except Exception:  # noqa: BLE001
            logger.exception("Kafka publish skipped for job %s", job_id_val)
            result.warnings.append("Kafka streaming publish failed (job still completed).")

        with self.sessions() as db:
            job = db.get(BigDataJob, job_id_val)
            if job is None:
                return
            job.status = JobStatus.COMPLETED
            job.engine = result.engine
            job.warnings = result.warnings
            job.duration_ms = duration_ms
            job.row_count = result.row_count
            job.column_count = result.column_count
            job.size_bytes = result.size_bytes
            job.quality_score = result.quality_score
            job.missing_cells = result.missing_cells
            job.duplicate_rows = result.duplicate_rows
            job.anomaly_count = result.anomaly_count
            job.parquet_relpath = parquet_rel
            job.results = {**(result.results or {}), "kafka_events_published": stream_events}
            job.nlp_summary = nlp_summary
            job.ai_summary = ai_summary
            job.finished_at = utcnow()
            db.commit()
