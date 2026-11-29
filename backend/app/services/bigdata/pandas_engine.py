"""Pandas-based quality / anomaly / descriptive analysis for Big Data jobs."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.services.bigdata.security import BigDataError

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "#n/a", "nat"}


@dataclass
class EngineResult:
    engine: str
    row_count: int
    column_count: int
    size_bytes: int
    quality_score: float
    missing_cells: int
    duplicate_rows: int
    anomaly_count: int
    warnings: list[str] = field(default_factory=list)
    results: dict[str, Any] = field(default_factory=dict)
    frame: pd.DataFrame | None = None


def _is_missing_series(series: pd.Series) -> pd.Series:
    text = series.astype(str).str.strip().str.lower()
    return series.isna() | text.isin(MISSING_TOKENS)


def _to_numeric(series: pd.Series) -> pd.Series:
    cleaned = series.astype(str).str.replace(",", ".", regex=False).str.strip()
    cleaned = cleaned.mask(_is_missing_series(series), np.nan)
    return pd.to_numeric(cleaned, errors="coerce")


def load_dataframe(path: Path, file_type: str, max_rows: int | None = None) -> pd.DataFrame:
    try:
        if file_type == "csv":
            return pd.read_csv(path, nrows=max_rows, low_memory=False)
        if file_type in ("xlsx", "xls"):
            return pd.read_excel(path, nrows=max_rows)
        if file_type == "parquet":
            df = pd.read_parquet(path)
            return df.head(max_rows) if max_rows is not None else df
    except Exception as exc:  # noqa: BLE001
        raise BigDataError(f"Failed to read dataset: {type(exc).__name__}") from exc
    raise BigDataError("Unsupported file type for Pandas engine.")


def count_csv_rows(path: Path) -> int:
    """Count data rows without loading the full file (header excluded)."""
    with path.open("rb") as fh:
        total = sum(1 for _ in fh)
    return max(0, total - 1)


def probe_dataset(path: Path, file_type: str) -> tuple[int | None, int | None, list[str]]:
    if file_type == "csv":
        rows = count_csv_rows(path)
        sample = pd.read_csv(path, nrows=5)
        return rows, len(sample.columns), [str(c) for c in sample.columns]
    if file_type in ("xlsx", "xls"):
        df = pd.read_excel(path)
        return len(df), len(df.columns), [str(c) for c in df.columns]
    if file_type == "parquet":
        df = pd.read_parquet(path)
        return len(df), len(df.columns), [str(c) for c in df.columns]
    raise BigDataError("Unsupported file type.")


def quality_score(completeness: float, validity: float, uniqueness: float) -> float:
    return round(100.0 * (0.4 * completeness + 0.4 * validity + 0.2 * uniqueness), 2)


def analyze_frame(
    frame: pd.DataFrame,
    *,
    size_bytes: int,
    iqr_k: float = 1.5,
    zscore_threshold: float = 3.0,
    engine: str = "pandas",
    warnings: list[str] | None = None,
) -> EngineResult:
    warnings = list(warnings or [])
    if frame.empty:
        raise BigDataError("Dataset has no rows to analyse.")

    n_rows, n_cols = len(frame), len(frame.columns)
    missing_mask = frame.apply(_is_missing_series)
    missing_cells = int(missing_mask.sum().sum())
    total_cells = max(1, n_rows * n_cols)
    completeness = 1.0 - (missing_cells / total_cells)

    duplicate_rows = int(frame.duplicated(keep="first").sum())
    uniqueness = 1.0 - (duplicate_rows / max(1, n_rows))

    column_profiles: list[dict[str, Any]] = []
    type_issues = 0
    numeric_stats: dict[str, Any] = {}
    anomaly_details: list[dict[str, Any]] = []
    anomaly_count = 0

    for col in frame.columns:
        series = frame[col]
        miss = int(_is_missing_series(series).sum())
        numeric = _to_numeric(series)
        numeric_ok = int(numeric.notna().sum())
        inferred = "numeric" if numeric_ok >= max(5, int(0.6 * (n_rows - miss))) else "text"
        if inferred == "numeric" and miss + numeric_ok < n_rows:
            type_issues += n_rows - miss - numeric_ok

        profile: dict[str, Any] = {
            "name": str(col),
            "inferred_type": inferred,
            "missing": miss,
            "missing_pct": round(100.0 * miss / max(1, n_rows), 2),
            "unique": int(series.nunique(dropna=True)),
        }
        if inferred == "numeric" and numeric_ok >= 5:
            vals = numeric.dropna()
            desc = {
                "count": int(vals.count()),
                "mean": float(vals.mean()),
                "std": float(vals.std(ddof=1)) if len(vals) > 1 else 0.0,
                "min": float(vals.min()),
                "q25": float(vals.quantile(0.25)),
                "median": float(vals.median()),
                "q75": float(vals.quantile(0.75)),
                "max": float(vals.max()),
            }
            numeric_stats[str(col)] = desc
            profile["describe"] = desc

            # IQR outliers
            q1, q3 = desc["q25"], desc["q75"]
            iqr = q3 - q1
            if iqr > 0 and len(vals) >= 10:
                low, high = q1 - iqr_k * iqr, q3 + iqr_k * iqr
                iqr_hits = vals[(vals < low) | (vals > high)]
                if len(iqr_hits):
                    anomaly_count += len(iqr_hits)
                    anomaly_details.append(
                        {
                            "column": str(col),
                            "method": "iqr",
                            "count": int(len(iqr_hits)),
                            "threshold": f"[{low:.4g}, {high:.4g}]",
                        }
                    )

            # Z-score outliers
            std = desc["std"]
            if std > 0 and len(vals) >= 10:
                z = (vals - desc["mean"]) / std
                z_hits = z[z.abs() >= zscore_threshold]
                if len(z_hits):
                    anomaly_count += int(len(z_hits))
                    anomaly_details.append(
                        {
                            "column": str(col),
                            "method": "zscore",
                            "count": int(len(z_hits)),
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
        "anomalies": {
            "total": anomaly_count,
            "by_method": anomaly_details[:100],
        },
        "quality_score_formula": "100 * (0.4*completeness + 0.4*validity + 0.2*uniqueness)",
    }
    return EngineResult(
        engine=engine,
        row_count=n_rows,
        column_count=n_cols,
        size_bytes=size_bytes,
        quality_score=score,
        missing_cells=missing_cells,
        duplicate_rows=duplicate_rows,
        anomaly_count=anomaly_count,
        warnings=warnings,
        results=results,
        frame=frame,
    )


def run_pandas(
    path: Path,
    file_type: str,
    *,
    size_bytes: int,
    max_rows: int | None = None,
    iqr_k: float = 1.5,
    zscore_threshold: float = 3.0,
    warnings: list[str] | None = None,
) -> EngineResult:
    frame = load_dataframe(path, file_type, max_rows=max_rows)
    if max_rows is not None and len(frame) >= max_rows:
        warnings = list(warnings or [])
        warnings.append(f"Pandas analysis capped at {max_rows} rows.")
    return analyze_frame(
        frame,
        size_bytes=size_bytes,
        iqr_k=iqr_k,
        zscore_threshold=zscore_threshold,
        engine="pandas",
        warnings=warnings,
    )
