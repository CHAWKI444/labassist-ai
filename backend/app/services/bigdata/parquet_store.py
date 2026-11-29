"""Parquet write/read helpers — avoid loading entire large datasets into RAM for download."""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from app.services.bigdata.security import BigDataError, resolve_under

logger = logging.getLogger(__name__)


class ParquetStore:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def job_dir(self, user_id: int, job_id: int) -> Path:
        path = self.root / str(user_id) / f"job_{job_id}"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def relpath_for(self, user_id: int, job_id: int) -> str:
        return f"{user_id}/job_{job_id}"

    def write_pandas(
        self,
        user_id: int,
        job_id: int,
        frame: pd.DataFrame,
        partition_column: str | None = None,
    ) -> str:
        out = self.job_dir(user_id, job_id)
        for child in out.iterdir():
            if child.is_file():
                child.unlink(missing_ok=True)
        rel = self.relpath_for(user_id, job_id)
        try:
            if partition_column and partition_column in frame.columns:
                frame.to_parquet(out, engine="pyarrow", index=False, partition_cols=[partition_column])
            else:
                frame.to_parquet(out / "part-00000.parquet", engine="pyarrow", index=False)
        except ImportError as exc:
            raise BigDataError(
                "Parquet export requires pyarrow. Install backend/requirements-bigdata.txt."
            ) from exc
        except Exception as exc:  # noqa: BLE001
            logger.exception("Parquet write failed")
            raise BigDataError("Failed to write Parquet output.") from exc
        return rel

    def write_spark_df(self, user_id: int, job_id: int, spark_df, partition_column: str | None = None) -> str:
        out = self.job_dir(user_id, job_id)
        # Clear previous parts
        for child in list(out.iterdir()):
            if child.is_file():
                child.unlink(missing_ok=True)
            elif child.is_dir():
                for nested in child.rglob("*"):
                    if nested.is_file():
                        nested.unlink(missing_ok=True)
        rel = self.relpath_for(user_id, job_id)
        writer = spark_df.write.mode("overwrite")
        if partition_column and partition_column in spark_df.columns:
            writer = writer.partitionBy(partition_column)
        writer.parquet(str(out))
        return rel

    def absolute(self, relpath: str) -> Path:
        return resolve_under(self.root, relpath)

    def exists(self, relpath: str | None) -> bool:
        if not relpath:
            return False
        path = self.absolute(relpath)
        return path.exists()

    def iter_parquet_files(self, relpath: str):
        path = self.absolute(relpath)
        if path.is_file():
            yield path
            return
        yield from sorted(path.rglob("*.parquet"))

    def read_sample(self, relpath: str, max_rows: int = 100) -> pd.DataFrame:
        files = list(self.iter_parquet_files(relpath))
        if not files:
            raise BigDataError("Parquet output not found.")
        try:
            return pd.read_parquet(files[0]).head(max_rows)
        except ImportError as exc:
            raise BigDataError("Reading Parquet requires pyarrow.") from exc

    def delete(self, relpath: str | None) -> None:
        if not relpath:
            return
        path = self.absolute(relpath)
        if path.is_file():
            path.unlink(missing_ok=True)
            return
        if path.is_dir():
            for child in sorted(path.rglob("*"), reverse=True):
                if child.is_file():
                    child.unlink(missing_ok=True)
                elif child.is_dir():
                    child.rmdir()
            path.rmdir()
