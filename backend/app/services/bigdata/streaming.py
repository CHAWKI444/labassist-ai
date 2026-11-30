"""Optional Kafka consumer that aggregates lab events into window metrics."""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.models.base import utcnow
from app.models.bigdata import BigDataStreamMetric

logger = logging.getLogger(__name__)


# A down broker used to be probed with KafkaAdminClient on every status refresh.
# Each probe blocked for about 10s and opened its own client thread, which filled
# the browser's connection limit and made later requests fail as "server unreachable".
_PROBE_TIMEOUT_SECONDS = 0.4
_CACHE_TTL_SECONDS = 15.0
_cache_lock = threading.Lock()
_cache: tuple[float, str, bool] | None = None


def _tcp_open(brokers: str) -> bool:
    for item in brokers.split(","):
        item = item.strip()
        if not item:
            continue
        host, sep, port_text = item.rpartition(":")
        if not sep:
            host, port_text = item, "9092"
        try:
            port = int(port_text)
        except ValueError:
            continue
        try:
            with socket.create_connection((host, port), timeout=_PROBE_TIMEOUT_SECONDS):
                return True
        except OSError:
            continue
    return False


def kafka_reachable(settings: Settings) -> bool:
    """True when a broker accepts a TCP connection. Result is cached briefly."""
    if not settings.bigdata_kafka_enabled:
        return False
    brokers = settings.bigdata_kafka_brokers
    now = time.monotonic()
    with _cache_lock:
        global _cache
        if _cache is not None and _cache[1] == brokers and now - _cache[0] < _CACHE_TTL_SECONDS:
            return _cache[2]
        ok = _tcp_open(brokers)
        _cache = (time.monotonic(), brokers, ok)
        return ok


class StreamProcessor:
    """Background Kafka consumer. Safe no-op when Kafka is disabled or unreachable."""

    def __init__(self, settings: Settings, sessions: sessionmaker):
        self.settings = settings
        self.sessions = sessions
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._active = False
        self._start_after = 0.0
        self._latest: dict[str, Any] = {}
        self._recent: deque[dict[str, Any]] = deque(maxlen=30)
        self._lock = threading.Lock()

    @property
    def active(self) -> bool:
        return self._active

    def status(self) -> dict[str, Any]:
        reachable = kafka_reachable(self.settings) if self.settings.bigdata_kafka_enabled else False
        if reachable:
            self.start()
        with self._lock:
            latest = dict(self._latest)
            recent = list(self._recent)
        return {
            "enabled": self.settings.bigdata_kafka_enabled,
            "reachable": reachable,
            "active": self._active,
            "brokers": self.settings.bigdata_kafka_brokers if self.settings.bigdata_kafka_enabled else None,
            "topic": self.settings.bigdata_kafka_topic if self.settings.bigdata_kafka_enabled else None,
            "latest_events_per_second": latest.get("events_per_second"),
            "latest_events": latest.get("events"),
            "latest_anomalies": latest.get("anomaly_count"),
            "recent_windows": recent,
        }

    def start(self) -> None:
        if not self.settings.bigdata_kafka_enabled:
            return
        if self._thread and self._thread.is_alive():
            return
        now = time.monotonic()
        if now < self._start_after:
            return
        self._start_after = now + 10
        if not kafka_reachable(self.settings):
            logger.info("Kafka enabled but not reachable; stream processor not started")
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="bigdata-kafka", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._active = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)

    def _run(self) -> None:
        try:
            from kafka import KafkaConsumer
        except ImportError:
            logger.warning("kafka-python not installed; streaming disabled")
            return

        try:
            consumer = KafkaConsumer(
                self.settings.bigdata_kafka_topic,
                bootstrap_servers=self.settings.bigdata_kafka_brokers.split(","),
                group_id=self.settings.bigdata_kafka_group_id,
                auto_offset_reset="latest",
                enable_auto_commit=True,
                value_deserializer=lambda b: b.decode("utf-8", errors="replace"),
                consumer_timeout_ms=1000,
            )
        except Exception:  # noqa: BLE001
            logger.exception("Failed to create Kafka consumer")
            return

        self._active = True
        window_seconds = max(5, self.settings.bigdata_stream_window_seconds)
        window_start = time.time()
        events = anomalies = invalid = 0
        values: list[float] = []

        logger.info("Big Data Kafka consumer started on %s", self.settings.bigdata_kafka_topic)
        try:
            while not self._stop.is_set():
                polled = False
                for msg in consumer:
                    polled = True
                    events += 1
                    try:
                        payload = json.loads(msg.value)
                        val = payload.get("value")
                        if val is None:
                            invalid += 1
                        else:
                            num = float(val)
                            values.append(num)
                            # Simple real-time anomaly: outside 2..30 for glucose-like demo
                            if num < 2 or num > 30:
                                anomalies += 1
                    except (TypeError, ValueError, json.JSONDecodeError):
                        invalid += 1

                    if time.time() - window_start >= window_seconds:
                        self._flush_window(window_start, window_seconds, events, anomalies, invalid, values)
                        window_start = time.time()
                        events = anomalies = invalid = 0
                        values = []
                    if self._stop.is_set():
                        break
                if not polled:
                    if time.time() - window_start >= window_seconds:
                        self._flush_window(window_start, window_seconds, events, anomalies, invalid, values)
                        window_start = time.time()
                        events = anomalies = invalid = 0
                        values = []
                    time.sleep(0.2)
        finally:
            self._active = False
            try:
                consumer.close()
            except Exception:  # noqa: BLE001
                pass

    def _flush_window(
        self,
        window_start: float,
        window_seconds: int,
        events: int,
        anomalies: int,
        invalid: int,
        values: list[float],
    ) -> None:
        eps = round(events / max(1, window_seconds), 3)
        stats = {
            "mean": round(sum(values) / len(values), 4) if values else None,
            "min": min(values) if values else None,
            "max": max(values) if values else None,
            "count": len(values),
        }
        started = datetime.fromtimestamp(window_start, tz=timezone.utc)
        row = {
            "window_start": started.isoformat(),
            "window_seconds": window_seconds,
            "events": events,
            "events_per_second": eps,
            "anomaly_count": anomalies,
            "invalid_count": invalid,
            "stats": stats,
        }
        with self._lock:
            self._latest = row
            self._recent.appendleft(row)
        try:
            with self.sessions() as db:
                db.add(
                    BigDataStreamMetric(
                        created_at=utcnow(),
                        window_start=started,
                        window_seconds=window_seconds,
                        events=events,
                        events_per_second=eps,
                        anomaly_count=anomalies,
                        invalid_count=invalid,
                        stats=stats,
                    )
                )
                db.commit()
        except Exception:  # noqa: BLE001
            logger.exception("Failed to persist stream metrics")
