# Big Data Setup (Windows)

## 1. Base application (required)

Follow the main [README](../README.md) for PostgreSQL, Ollama, backend venv, and frontend. Then apply the Big Data migration:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
alembic upgrade head
```

Copy any new `BIGDATA_*` variables from `.env.example` into your `.env`. Defaults keep Big Data **enabled** with Spark preferred when available and Kafka **disabled**.

## 2. Spark + Kafka on Windows (recommended one-shot)

Spark and Kafka failed previously for three concrete reasons:

1. **Packages missing** — `pyspark`, `pyarrow`, `kafka-python` were not installed in the venv.
2. **Wrong / missing JDK** — system Java 25 is too new for Spark 3.5; Spark needs **JDK 17** (or 11/21) via `JAVA_HOME`.
3. **No Kafka broker** — `BIGDATA_KAFKA_ENABLED` was false and nothing listened on port `9092` (Docker is not required).

From the repo root:

```powershell
# 1) Install PySpark/pyarrow/kafka-python + portable JDK 17 under tools/jdk-17
powershell -ExecutionPolicy Bypass -File .\scripts\setup-bigdata.ps1

# 2) Start a local Kafka KRaft broker on 127.0.0.1:9092 (needs Git Bash)
powershell -ExecutionPolicy Bypass -File .\scripts\start-kafka.ps1

# 3) Enable flags in .env (already documented in .env.example)
# BIGDATA_SPARK_ENABLED=true
# BIGDATA_KAFKA_ENABLED=true
# BIGDATA_SPARK_DRIVER_MEMORY=512m   # keep low if Kafka also runs on 16 GB RAM

# 4) Restart the backend, then check:
# GET http://127.0.0.1:8000/api/bigdata/status
# → spark_available: true, kafka_reachable: true
```

Manual package install only:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements-bigdata.txt
```

Demo Kafka producer:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python -m app.services.bigdata.demo_producer --rate 20 --seconds 60
```

Stop Kafka later:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-kafka.ps1 -Stop
```

Notes:

- `lancer.ps1` auto-sets `JAVA_HOME` to `tools\jdk-17` when present.
- On Windows, `tools/hadoop/bin/winutils.exe` is used when present (`HADOOP_HOME` set by `lancer.ps1`).
- On 16 GB RAM keep `BIGDATA_SPARK_DRIVER_MEMORY=512m` and Kafka heap at 512M while both run.

## 4. Sample datasets

```powershell
cd backend
python -m app.scripts.generate_bigdata_sample
```

Produces:

- `docs/sample-datasets/bigdata-small.csv` (500 rows) → Pandas
- `docs/sample-datasets/bigdata-large.csv` (60 000 rows) → Spark when available

## 5. Run

```powershell
# Terminal 1 — backend
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000

# Terminal 2 — frontend
cd frontend
npm run dev
```

Open http://localhost:5173 → Laboratory → **Big Data**.

## 6. Key environment variables

| Variable | Default | Meaning |
|----------|---------|---------|
| `BIGDATA_ENABLED` | `true` | Master switch |
| `BIGDATA_MAX_UPLOAD_MB` | `200` | Staging upload limit |
| `BIGDATA_SPARK_ROW_THRESHOLD` | `50000` | Auto Spark threshold |
| `BIGDATA_PANDAS_FALLBACK_MAX_ROWS` | `200000` | Cap when Spark missing |
| `BIGDATA_JOB_TIMEOUT_SECONDS` | `600` | Job timeout |
| `BIGDATA_RETENTION_DAYS` | `30` | Staging / parquet / DB retention |
| `BIGDATA_KAFKA_ENABLED` | `false` | Enable consumer |

## 7. API quick reference

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/bigdata/status` | Spark/Kafka availability + limits |
| GET | `/api/bigdata/overview` | Dashboard KPIs |
| POST | `/api/bigdata/datasets/upload` | Multipart upload |
| POST | `/api/bigdata/jobs` | Start async processing |
| GET | `/api/bigdata/jobs/{id}` | Job status / results |
| GET | `/api/bigdata/jobs/{id}/download` | Parquet ZIP |
| GET | `/api/bigdata/streaming` | Kafka window metrics |
