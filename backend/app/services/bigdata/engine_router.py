"""Choose Pandas vs Spark and execute the analysis."""

from __future__ import annotations

from pathlib import Path

from app.core.config import Settings
from app.services.bigdata.pandas_engine import EngineResult, run_pandas
from app.services.bigdata.security import BigDataError
from app.services.bigdata.spark_engine import run_spark, spark_availability


def choose_engine(
    settings: Settings,
    *,
    row_count: int | None,
    file_type: str,
    requested: str = "auto",
) -> tuple[str, list[str]]:
    """Return (engine_name, warnings)."""
    warnings: list[str] = []
    spark_ok, spark_err = spark_availability(settings)

    if requested == "pandas":
        return "pandas", warnings
    if requested == "spark":
        if file_type in ("xlsx", "xls"):
            raise BigDataError("Spark cannot read Excel directly. Use CSV/Parquet or engine=auto/pandas.")
        if not spark_ok:
            raise BigDataError(f"Spark was requested but is unavailable ({spark_err}).")
        return "spark", warnings

    # auto
    threshold = settings.bigdata_spark_row_threshold
    rows = row_count or 0
    if rows >= threshold and file_type in ("csv", "parquet"):
        if spark_ok:
            return "spark", warnings
        warnings.append(
            f"Dataset has {rows} rows (>= {threshold}) but Spark is unavailable "
            f"({spark_err}). Falling back to Pandas with a row cap."
        )
        return "pandas", warnings
    return "pandas", warnings


def run_analysis(
    path: Path,
    file_type: str,
    *,
    settings: Settings,
    size_bytes: int,
    row_count: int | None,
    requested: str = "auto",
    iqr_k: float = 1.5,
    zscore_threshold: float = 3.0,
) -> EngineResult:
    engine, warnings = choose_engine(settings, row_count=row_count, file_type=file_type, requested=requested)
    if engine == "spark":
        return run_spark(
            path,
            file_type,
            settings=settings,
            size_bytes=size_bytes,
            iqr_k=iqr_k,
            zscore_threshold=zscore_threshold,
            warnings=warnings,
        )

    max_rows = None
    rows = row_count or 0
    if rows > settings.bigdata_pandas_fallback_max_rows or (
        rows >= settings.bigdata_spark_row_threshold and "Falling back" in " ".join(warnings)
    ):
        max_rows = settings.bigdata_pandas_fallback_max_rows
        if f"capped at {max_rows}" not in " ".join(warnings):
            warnings.append(f"Pandas fallback limited to {max_rows} rows.")

    return run_pandas(
        path,
        file_type,
        size_bytes=size_bytes,
        max_rows=max_rows,
        iqr_k=iqr_k,
        zscore_threshold=zscore_threshold,
        warnings=warnings,
    )
