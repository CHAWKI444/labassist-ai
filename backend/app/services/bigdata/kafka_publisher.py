"""Publish lab-row events to Kafka so the Big Data Streaming page reacts to uploads."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.services.bigdata.streaming import kafka_reachable

logger = logging.getLogger(__name__)

# Cap how many rows we stream from a single job so large Spark files stay safe on 16 GB hosts.
_DEFAULT_MAX_EVENTS = 2500


def _row_to_event(row: dict[str, Any], *, job_id: int | None = None) -> dict[str, Any] | None:
    """Map a dataset row to the Kafka consumer payload shape."""
    value = row.get("value")
    if value is None or value == "":
        # Skip empty measurements — consumer treats missing value as invalid.
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None

    ts = row.get("collected_at") or row.get("timestamp")
    if hasattr(ts, "isoformat"):
        ts = ts.isoformat()
    if not ts:
        ts = datetime.now(timezone.utc).isoformat()

    event: dict[str, Any] = {
        "timestamp": str(ts),
        "sample_id": str(row.get("sample_id") or row.get("id") or ""),
        "analyte": str(row.get("analyte") or row.get("analyte_name") or "value"),
        "value": num,
        "unit": str(row.get("unit") or ""),
        "instrument": str(row.get("instrument") or ""),
        "source": "bigdata_job",
    }
    if job_id is not None:
        event["job_id"] = job_id
    return event


def publish_dataset_events(
    settings: Settings,
    path: Path,
    file_type: str,
    *,
    job_id: int | None = None,
    max_events: int = _DEFAULT_MAX_EVENTS,
) -> int:
    """Read a staged dataset and push up to ``max_events`` rows onto the Kafka topic.

    Returns the number of messages successfully queued. No-op when Kafka is off/unreachable.
    """
    if not settings.bigdata_kafka_enabled:
        return 0
    if not kafka_reachable(settings):
        logger.info("Skip Kafka publish for job %s: brokers unreachable", job_id)
        return 0

    try:
        from kafka import KafkaProducer
    except ImportError:
        logger.warning("kafka-python missing; cannot publish dataset events")
        return 0

    try:
        import pandas as pd
    except ImportError:
        logger.warning("pandas missing; cannot publish dataset events")
        return 0

    path_str = str(path.resolve())
    try:
        if file_type == "csv":
            df = pd.read_csv(path_str, nrows=max_events)
        elif file_type == "parquet":
            df = pd.read_parquet(path_str)
            if len(df) > max_events:
                df = df.head(max_events)
        elif file_type in ("xlsx", "xls"):
            df = pd.read_excel(path_str, nrows=max_events)
        else:
            logger.info("Unsupported file type for Kafka publish: %s", file_type)
            return 0
    except Exception:  # noqa: BLE001
        logger.exception("Failed reading dataset for Kafka publish (job %s)", job_id)
        return 0

    if df.empty:
        return 0

    producer = KafkaProducer(
        bootstrap_servers=settings.bigdata_kafka_brokers.split(","),
        value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        linger_ms=50,
        acks=1,
    )
    sent = 0
    try:
        for record in df.to_dict(orient="records"):
            event = _row_to_event(record, job_id=job_id)
            if event is None:
                continue
            producer.send(settings.bigdata_kafka_topic, event)
            sent += 1
        producer.flush(timeout=30)
    except Exception:  # noqa: BLE001
        logger.exception("Kafka publish failed for job %s after %s events", job_id, sent)
    finally:
        try:
            producer.close(timeout=5)
        except Exception:  # noqa: BLE001
            pass

    logger.info("Published %s Kafka events from job %s (%s)", sent, job_id, path.name)
    return sent
