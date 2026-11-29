"""Optional local PySpark engine. Import is lazy so the app runs without Spark."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.services.bigdata.pandas_engine import EngineResult, quality_score
from app.services.bigdata.security import BigDataError

logger = logging.getLogger(__name__)

_spark_session = None
_spark_checked = False
_spark_available = False
_spark_error: str | None = None


def spark_availability(settings: Settings) -> tuple[bool, str | None]:
    """Return (available, error_message). Caches the probe result."""
    global _spark_checked, _spark_available, _spark_error
    if not settings.bigdata_spark_enabled:
        return False, "Spark disabled by configuration"
    if _spark_checked:
        return _spark_available, _spark_error
    _spark_checked = True
    try:
        import pyspark  # noqa: F401
        from pyspark.sql import SparkSession

        spark = (
            SparkSession.builder.master(settings.bigdata_spark_master)
            .appName("LabAssistBigDataProbe")
            .config("spark.driver.memory", settings.bigdata_spark_driver_memory)
            .config("spark.sql.shuffle.partitions", "4")
            .config("spark.ui.enabled", "false")
            .config("spark.driver.host", "127.0.0.1")
            .getOrCreate()
        )
        spark.range(1).count()
        spark.stop()
        _spark_available = True
        _spark_error = None
    except Exception as exc:  # noqa: BLE001
        _spark_available = False
        _spark_error = f"{type(exc).__name__}: {exc}"[:300]
        logger.info("Spark unavailable: %s", _spark_error)
    return _spark_available, _spark_error


def get_spark(settings: Settings):
    global _spark_session
    ok, err = spark_availability(settings)
    if not ok:
        raise BigDataError(f"Spark is not available ({err}).")
    if _spark_session is not None:
        return _spark_session
    from pyspark.sql import SparkSession

    _spark_session = (
        SparkSession.builder.master(settings.bigdata_spark_master)
        .appName("LabAssistBigData")
        .config("spark.driver.memory", settings.bigdata_spark_driver_memory)
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.ui.enabled", "false")
        .config("spark.driver.host", "127.0.0.1")
        .getOrCreate()
    )
    _spark_session.sparkContext.setLogLevel("ERROR")
    return _spark_session


def stop_spark() -> None:
    global _spark_session
    if _spark_session is not None:
        try:
            _spark_session.stop()
        except Exception:  # noqa: BLE001
            logger.exception("Failed to stop Spark session")
        _spark_session = None


def _load_spark_df(spark, path: Path, file_type: str):
    path_str = str(path.resolve())
    if file_type == "csv":
        return spark.read.option("header", True).option("inferSchema", True).csv(path_str)
    if file_type == "parquet":
        return spark.read.parquet(path_str)
    if file_type in ("xlsx", "xls"):
        # Spark has no native Excel reader; convert via Pandas sample path is handled by router.
        raise BigDataError("Excel files are processed with Pandas. Convert to CSV/Parquet for Spark.")
    raise BigDataError("Unsupported file type for Spark.")


def run_spark(
    path: Path,
    file_type: str,
    *,
    settings: Settings,
    size_bytes: int,
    iqr_k: float = 1.5,
    zscore_threshold: float = 3.0,
    warnings: list[str] | None = None,
) -> EngineResult:
    from pyspark.sql import functions as F

    warnings = list(warnings or [])
    spark = get_spark(settings)
    df = _load_spark_df(spark, path, file_type)
    n_rows = df.count()
    columns = df.columns
    n_cols = len(columns)
    if n_rows == 0:
        raise BigDataError("Dataset has no rows to analyse.")

    # Missing: nulls + common string tokens
    missing_expr = None
    for col in columns:
        c = F.col(col)
        cond = c.isNull() | F.lower(F.trim(c.cast("string"))).isin(
            "", "na", "n/a", "nan", "null", "none", "#n/a", "nat"
        )
        missing_expr = cond.cast("int") if missing_expr is None else (missing_expr + cond.cast("int"))
    missing_cells = int(df.select(F.sum(missing_expr).alias("m")).collect()[0]["m"] or 0)
    total_cells = max(1, n_rows * n_cols)
    completeness = 1.0 - (missing_cells / total_cells)

    duplicate_rows = int(n_rows - df.dropDuplicates().count())
    uniqueness = 1.0 - (duplicate_rows / max(1, n_rows))

    column_profiles: list[dict[str, Any]] = []
    numeric_stats: dict[str, Any] = {}
    anomaly_details: list[dict[str, Any]] = []
    anomaly_count = 0
    type_issues = 0

    for col in columns:
        c = F.col(col)
        miss = int(
            df.filter(
                c.isNull()
                | F.lower(F.trim(c.cast("string"))).isin("", "na", "n/a", "nan", "null", "none", "#n/a", "nat")
            ).count()
        )
        numeric_col = F.regexp_replace(c.cast("string"), ",", ".").cast("double")
        numeric_ok = int(df.select(numeric_col.alias("v")).where(F.col("v").isNotNull()).count())
        inferred = "numeric" if numeric_ok >= max(5, int(0.6 * (n_rows - miss))) else "text"
        if inferred == "numeric" and miss + numeric_ok < n_rows:
            type_issues += n_rows - miss - numeric_ok

        profile: dict[str, Any] = {
            "name": col,
            "inferred_type": inferred,
            "missing": miss,
            "missing_pct": round(100.0 * miss / max(1, n_rows), 2),
            "unique": int(df.select(col).distinct().count()),
        }
        if inferred == "numeric" and numeric_ok >= 5:
            tmp = df.select(numeric_col.alias("_v")).where(F.col("_v").isNotNull())
            agg = tmp.agg(
                F.count("_v").alias("count"),
                F.mean("_v").alias("mean"),
                F.stddev("_v").alias("std"),
                F.min("_v").alias("min"),
                F.max("_v").alias("max"),
            ).collect()[0]
            try:
                q = tmp.approxQuantile("_v", [0.25, 0.5, 0.75], 0.01)
            except Exception:  # noqa: BLE001
                q = [float(agg["min"] or 0), float(agg["mean"] or 0), float(agg["max"] or 0)]
            desc = {
                "count": int(agg["count"]),
                "mean": float(agg["mean"] or 0),
                "std": float(agg["std"] or 0),
                "min": float(agg["min"] or 0),
                "q25": float(q[0]) if q else 0.0,
                "median": float(q[1]) if len(q) > 1 else 0.0,
                "q75": float(q[2]) if len(q) > 2 else 0.0,
                "max": float(agg["max"] or 0),
            }
            numeric_stats[col] = desc
            profile["describe"] = desc

            iqr = desc["q75"] - desc["q25"]
            if iqr > 0 and desc["count"] >= 10:
                low, high = desc["q25"] - iqr_k * iqr, desc["q75"] + iqr_k * iqr
                hits = tmp.where((F.col("_v") < low) | (F.col("_v") > high)).count()
                if hits:
                    anomaly_count += int(hits)
                    anomaly_details.append(
                        {"column": col, "method": "iqr", "count": int(hits), "threshold": f"[{low:.4g}, {high:.4g}]"}
                    )
            std = desc["std"]
            if std > 0 and desc["count"] >= 10:
                hits = tmp.where(F.abs((F.col("_v") - desc["mean"]) / std) >= zscore_threshold).count()
                if hits:
                    anomaly_count += int(hits)
                    anomaly_details.append(
                        {
                            "column": col,
                            "method": "zscore",
                            "count": int(hits),
                            "threshold": str(zscore_threshold),
                        }
                    )
        column_profiles.append(profile)

    filled = max(1, total_cells - missing_cells)
    validity = 1.0 - (type_issues / filled)
    score = quality_score(completeness, validity, uniqueness)

    results = {
        "column_profiles": column_profiles,
        "numeric_stats": numeric_stats,
        "metrics": {
            "rows": n_rows,
            "columns": n_cols,
            "missing_cells": missing_cells,
            "duplicate_rows": duplicate_rows,
            "type_issues": type_issues,
            "completeness": round(completeness, 4),
            "validity": round(validity, 4),
            "uniqueness": round(uniqueness, 4),
            "quality_score": score,
        },
        "anomalies": {"total": anomaly_count, "by_method": anomaly_details[:100]},
        "quality_score_formula": "100 * (0.4*completeness + 0.4*validity + 0.2*uniqueness)",
        "spark_df": df,  # consumed by job runner for parquet write; stripped before persist
    }
    return EngineResult(
        engine="spark",
        row_count=n_rows,
        column_count=n_cols,
        size_bytes=size_bytes,
        quality_score=score,
        missing_cells=missing_cells,
        duplicate_rows=duplicate_rows,
        anomaly_count=anomaly_count,
        warnings=warnings,
        results=results,
        frame=None,
    )
