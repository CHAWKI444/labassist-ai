"""Optional Big Data processing: Pandas/Spark engines, Parquet storage, Kafka streaming.

Keep this module lazy so lightweight scripts (e.g. demo_producer) do not import
NumPy/Spark just by resolving ``app.services.bigdata``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.services.bigdata.service import BigDataService

__all__ = ["BigDataService"]


def __getattr__(name: str) -> Any:
    if name == "BigDataService":
        from app.services.bigdata.service import BigDataService

        return BigDataService
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
