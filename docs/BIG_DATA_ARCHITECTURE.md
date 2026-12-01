# Big Data Architecture — LabAssist AI

## Goals

Add optional large-dataset processing (Pandas / local Spark), Parquet storage, and Kafka streaming **without** replacing LabVision or requiring a Hadoop cluster. The application remains usable on a Windows workstation (~16 GB RAM) when Spark and Kafka are absent.

## Relationship to LabVision

| | LabVision AI | Big Data |
|---|---|---|
| Purpose | Interactive QC on small CSV/Excel | Batch / large-file QC + streaming |
| Storage of raw file | In-memory only (TTL) | Staged on disk under `backend/data/bigdata/` |
| Compute | Pandas (sync HTTP) | Async jobs; Pandas or Spark |
| Output | Findings in PostgreSQL | Metrics JSON + Parquet + job history |
| UI | `/labvision` | `/bigdata` |

LabVision is unchanged. Big Data is a sibling module (`/api/bigdata`, `/bigdata`).

## Component diagram

```
React /bigdata
    │
    ▼
FastAPI /api/bigdata
    ├── upload → staging (disk)
    ├── jobs → JobRunner (thread pool)
    │              ├── EngineRouter
    │              │     ├── PandasEngine
    │              │     └── SparkLocalEngine (optional)
    │              ├── ParquetStore
    │              └── NLP + optional Ollama summary
    ├── PostgreSQL (datasets, jobs, stream metrics)
    └── StreamProcessor ← Kafka (optional) ← kafka_publisher (after job)
                                         ← demo_producer (manual)
```

After a completed job, `kafka_publisher` pushes up to 2500 dataset rows to
`labassist.lab.events` so the Streaming UI updates without a separate producer.
See the French detailed report: [RAPPORT_BIG_DATA_KAFKA.md](RAPPORT_BIG_DATA_KAFKA.md).

## Engine selection

1. `engine=pandas` → Pandas always.
2. `engine=spark` → Spark if available; else job fails with a clear message.
3. `engine=auto` (default):
   - If `row_count >= BIGDATA_SPARK_ROW_THRESHOLD` (default 50 000) and file is CSV/Parquet:
     - Spark when available;
     - otherwise Pandas with `BIGDATA_PANDAS_FALLBACK_MAX_ROWS` cap and a warning.
   - Else Pandas.

Excel is always analysed with Pandas (Spark has no built-in Excel reader).

## Data model (PostgreSQL)

- `bigdata_datasets` — metadata + relative staging path (never expose absolute paths).
- `bigdata_jobs` — status, engine, duration, quality metrics, results JSON, parquet relpath, NLP/AI summaries.
- `bigdata_stream_metrics` — Kafka window aggregates (EPS, anomalies).

Migration: `backend/alembic/versions/0006_bigdata.py`.

## Security

- Staff/admin only (`require_staff`).
- Owner-scoped datasets/jobs (404 cross-user).
- Extension + content checks; size limits; path traversal guard on staging/parquet roots.
- Job timeouts; retention purge of staging, parquet, and DB rows.
- Client errors never include absolute filesystem paths.

## Optional dependencies

Declared in `backend/requirements-bigdata.txt` (`pyspark`, `pyarrow`, `kafka-python`). Core `requirements.txt` is unchanged so a light install still works.

## AI / NLP integration

- Local text stats, keyword extraction, lexicon sentiment on text-like columns.
- Optional quality-report summary via the existing Ollama client (aggregates only, no raw rows).
