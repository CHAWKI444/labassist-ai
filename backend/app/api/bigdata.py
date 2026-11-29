"""Big Data API: upload, async processing, stats, Parquet download, streaming status."""

from __future__ import annotations

import io
import logging
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_services, require_staff
from app.models import User
from app.models.base import as_utc, utcnow
from app.models.bigdata import BigDataDataset, BigDataJob
from app.schemas.bigdata import (
    BigDataStatus,
    DatasetOut,
    JobOut,
    JobSummary,
    OverviewStats,
    ProcessRequest,
    StreamStatus,
)
from app.services.bigdata.nlp import summarize_quality
from app.services.bigdata.security import BigDataError, BigDataTooLarge
from app.services.container import Services
from app.services.llm import LLMError

router = APIRouter(prefix="/bigdata", tags=["bigdata"])
logger = logging.getLogger(__name__)
MULTIPART_OVERHEAD = 64 * 1024


def _require_enabled(services: Services) -> None:
    if not services.settings.bigdata_enabled:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Big Data module is disabled.")


def _owned_dataset(db: Session, user: User, dataset_id: int) -> BigDataDataset:
    ds = db.scalar(
        select(BigDataDataset).where(BigDataDataset.id == dataset_id, BigDataDataset.user_id == user.id)
    )
    if ds is None or as_utc(ds.expires_at) < utcnow():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dataset not found")
    return ds


def _owned_job(db: Session, user: User, job_id: int) -> BigDataJob:
    job = db.scalar(select(BigDataJob).where(BigDataJob.id == job_id, BigDataJob.user_id == user.id))
    if job is None or as_utc(job.expires_at) < utcnow():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return job


def _dataset_name(db: Session, dataset_id: int) -> str | None:
    ds = db.get(BigDataDataset, dataset_id)
    return ds.display_name if ds else None


def _job_summary(db: Session, job: BigDataJob) -> JobSummary:
    return JobSummary(
        id=job.id,
        dataset_id=job.dataset_id,
        dataset_name=_dataset_name(db, job.dataset_id),
        status=job.status,  # type: ignore[arg-type]
        engine=job.engine,  # type: ignore[arg-type]
        engine_requested=job.engine_requested,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        duration_ms=job.duration_ms,
        row_count=job.row_count,
        column_count=job.column_count,
        size_bytes=job.size_bytes,
        quality_score=job.quality_score,
        missing_cells=job.missing_cells,
        duplicate_rows=job.duplicate_rows,
        anomaly_count=job.anomaly_count,
        error_message=job.error_message,
        warnings=job.warnings or [],
        has_parquet=bool(job.parquet_relpath),
    )


def _job_out(db: Session, job: BigDataJob) -> JobOut:
    base = _job_summary(db, job)
    return JobOut(
        **base.model_dump(),
        results=job.results,
        nlp_summary=job.nlp_summary,
        ai_summary=job.ai_summary,
        partition_column=job.partition_column,
    )


@router.get("/status", response_model=BigDataStatus)
def get_status(_: User = Depends(require_staff), services: Services = Depends(get_services)):
    return BigDataStatus(**services.bigdata.status())


@router.get("/overview", response_model=OverviewStats)
def overview(
    user: User = Depends(require_staff),
    db: Session = Depends(get_db),
    services: Services = Depends(get_services),
):
    _require_enabled(services)
    return OverviewStats(**services.bigdata.overview(db, user.id))


@router.post("/datasets/upload", response_model=DatasetOut, status_code=status.HTTP_201_CREATED)
async def upload_dataset(
    file: UploadFile = File(...),
    user: User = Depends(require_staff),
    db: Session = Depends(get_db),
    services: Services = Depends(get_services),
):
    _require_enabled(services)
    limit = services.settings.bigdata_max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File exceeds the {services.settings.bigdata_max_upload_mb} MB limit.")
    try:
        ds = services.bigdata.save_upload(db, user.id, file.filename or "dataset.csv", data)
    except BigDataTooLarge as exc:
        raise HTTPException(413, str(exc)) from exc
    except BigDataError as exc:
        raise HTTPException(422, str(exc)) from exc
    return DatasetOut.model_validate(ds)


@router.get("/datasets", response_model=list[DatasetOut])
def list_datasets(
    user: User = Depends(require_staff),
    db: Session = Depends(get_db),
    services: Services = Depends(get_services),
):
    _require_enabled(services)
    rows = db.scalars(
        select(BigDataDataset)
        .where(BigDataDataset.user_id == user.id, BigDataDataset.expires_at >= utcnow())
        .order_by(BigDataDataset.created_at.desc())
    ).all()
    return [DatasetOut.model_validate(r) for r in rows]


@router.get("/datasets/{dataset_id}", response_model=DatasetOut)
def get_dataset(
    dataset_id: int,
    user: User = Depends(require_staff),
    db: Session = Depends(get_db),
    services: Services = Depends(get_services),
):
    _require_enabled(services)
    return DatasetOut.model_validate(_owned_dataset(db, user, dataset_id))


@router.post("/jobs", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def start_job(
    body: ProcessRequest,
    user: User = Depends(require_staff),
    db: Session = Depends(get_db),
    services: Services = Depends(get_services),
):
    _require_enabled(services)
    _owned_dataset(db, user, body.dataset_id)
    try:
        job = services.bigdata.enqueue_job(
            db,
            user.id,
            body.dataset_id,
            engine=body.engine,
            partition_column=body.partition_column,
            run_nlp=body.run_nlp,
            run_ai_summary=body.run_ai_summary,
            iqr_k=body.iqr_k,
            zscore_threshold=body.zscore_threshold,
        )
    except BigDataError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _job_out(db, job)


@router.get("/jobs", response_model=list[JobSummary])
def list_jobs(
    user: User = Depends(require_staff),
    db: Session = Depends(get_db),
    services: Services = Depends(get_services),
):
    _require_enabled(services)
    rows = db.scalars(
        select(BigDataJob)
        .where(BigDataJob.user_id == user.id, BigDataJob.expires_at >= utcnow())
        .order_by(BigDataJob.created_at.desc())
        .limit(100)
    ).all()
    return [_job_summary(db, j) for j in rows]


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(
    job_id: int,
    user: User = Depends(require_staff),
    db: Session = Depends(get_db),
    services: Services = Depends(get_services),
):
    _require_enabled(services)
    return _job_out(db, _owned_job(db, user, job_id))


@router.get("/jobs/{job_id}/stats")
def job_stats(
    job_id: int,
    user: User = Depends(require_staff),
    db: Session = Depends(get_db),
    services: Services = Depends(get_services),
):
    _require_enabled(services)
    job = _owned_job(db, user, job_id)
    return {
        "job_id": job.id,
        "status": job.status,
        "engine": job.engine,
        "row_count": job.row_count,
        "column_count": job.column_count,
        "size_bytes": job.size_bytes,
        "duration_ms": job.duration_ms,
        "quality_score": job.quality_score,
        "missing_cells": job.missing_cells,
        "duplicate_rows": job.duplicate_rows,
        "anomaly_count": job.anomaly_count,
        "metrics": (job.results or {}).get("metrics"),
        "anomalies": (job.results or {}).get("anomalies"),
    }


@router.get("/jobs/{job_id}/quality")
def job_quality(
    job_id: int,
    user: User = Depends(require_staff),
    db: Session = Depends(get_db),
    services: Services = Depends(get_services),
):
    _require_enabled(services)
    job = _owned_job(db, user, job_id)
    return {
        "quality_score": job.quality_score,
        "metrics": (job.results or {}).get("metrics"),
        "column_profiles": (job.results or {}).get("column_profiles"),
        "formula": (job.results or {}).get("quality_score_formula"),
        "warnings": job.warnings or [],
    }


@router.post("/jobs/{job_id}/ai-summary", response_model=JobOut)
async def job_ai_summary(
    job_id: int,
    user: User = Depends(require_staff),
    db: Session = Depends(get_db),
    services: Services = Depends(get_services),
):
    _require_enabled(services)
    job = _owned_job(db, user, job_id)
    if job.status != "completed" or not job.results:
        raise HTTPException(422, "AI summary requires a completed job with results.")
    try:
        text = await summarize_quality(services.llm, job.results)
    except LLMError as exc:
        raise HTTPException(503, str(exc)) from exc
    job.ai_summary = text
    db.commit()
    db.refresh(job)
    return _job_out(db, job)


@router.get("/jobs/{job_id}/download")
def download_parquet(
    job_id: int,
    user: User = Depends(require_staff),
    db: Session = Depends(get_db),
    services: Services = Depends(get_services),
):
    _require_enabled(services)
    job = _owned_job(db, user, job_id)
    root = services.bigdata.parquet_path(job)
    if root is None:
        raise HTTPException(404, "Parquet output not available for this job.")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if root.is_file():
            zf.write(root, arcname=root.name)
        else:
            for file in services.bigdata.parquet.iter_parquet_files(job.parquet_relpath or ""):
                arc = str(file.relative_to(root))
                zf.write(file, arcname=arc)
    buf.seek(0)
    filename = f"bigdata-job-{job.id}.zip"
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/streaming", response_model=StreamStatus)
def streaming_status(
    _: User = Depends(require_staff),
    services: Services = Depends(get_services),
):
    _require_enabled(services)
    return StreamStatus(**services.bigdata.stream.status())


@router.delete("/jobs/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(
    job_id: int,
    user: User = Depends(require_staff),
    db: Session = Depends(get_db),
    services: Services = Depends(get_services),
):
    _require_enabled(services)
    job = _owned_job(db, user, job_id)
    try:
        services.bigdata.parquet.delete(job.parquet_relpath)
    except Exception:  # noqa: BLE001
        logger.exception("Failed deleting parquet for job %s", job_id)
    db.delete(job)
    db.commit()
