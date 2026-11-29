# Big Data Setup (Windows)

## 1. Base application (required)

Follow the main [README](../README.md) for PostgreSQL, Ollama, backend venv, and frontend. Then apply the Big Data migration:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
alembic upgrade head
```

Copy any new `BIGDATA_*` variables from `.env.example` into your `.env`. Defaults keep Big Data **enabled** with Spark preferred when available and Kafka **disabled**.

## 2. Optional Spark (local)

1. Install a **JDK 17+** and set `JAVA_HOME` (example: `C:\Program Files\Java\jdk-17`).
2. Install Python packages into the same venv:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements-bigdata.txt
```

3. Keep memory modest on 16 GB machines:

```env
BIGDATA_SPARK_ENABLED=true
BIGDATA_SPARK_MASTER=local[2]
BIGDATA_SPARK_DRIVER_MEMORY=2g
BIGDATA_SPARK_ROW_THRESHOLD=50000
```

4. Restart the backend. `GET /api/bigdata/status` should show `spark_available: true`.

If Java/PySpark is missing, the API still works: large jobs fall back to capped Pandas and surface a warning.

## 3. Optional Kafka

1. Run Apache Kafka (or Redpanda) locally so brokers listen on `127.0.0.1:9092`.
2. Create topic `labassist.lab.events` (or change `BIGDATA_KAFKA_TOPIC`).
3. Configure:

```env
BIGDATA_KAFKA_ENABLED=true
BIGDATA_KAFKA_BROKERS=127.0.0.1:9092
BIGDATA_KAFKA_TOPIC=labassist.lab.events
```

4. Restart the backend (consumer starts automatically when brokers are reachable).
5. Demo producer:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python -m app.services.bigdata.demo_producer --rate 20 --seconds 60
```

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
