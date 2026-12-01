# Big Data Testing

## Automated tests

From `backend/` with the venv active:

```powershell
.\.venv\Scripts\Activate.ps1
pytest app/tests/test_bigdata.py -q
pytest app/tests/test_labvision.py -q   # regression: LabVision unchanged
```

`test_bigdata.py` covers:

1. Small CSV → Pandas job (missing values, duplicates, anomalies, quality score)
2. Excel upload + process
3. `engine=spark` fails clearly when Spark is disabled
4. Auto mode on a file above the Spark threshold → Pandas fallback + warning
5. Bad file extension rejected (422)
6. Kafka streaming status when disabled
7. Staff-only access (patient → 403)
8. Unit check: outlier detection on a synthetic frame

Spark and Kafka are **not** required for the automated suite.

## Manual scenarios

| # | Scenario | How | Expected |
|---|----------|-----|----------|
| 1 | Small CSV / Pandas | Upload `docs/sample-datasets/bigdata-small.csv`, engine Auto | Job completed, engine `pandas` |
| 2 | Large CSV / Spark | Install JDK + `requirements-bigdata.txt`, upload `bigdata-large.csv` | Engine `spark` if available; else Pandas + warning |
| 3 | Excel | Upload any small `.xlsx` | Completed via Pandas |
| 4–6 | Missing / duplicates / outliers | Inspect job quality + anomaly sections | Counts &gt; 0 on sample files |
| 7 | Parquet | Completed job → Download Parquet ZIP | ZIP with `.parquet` parts |
| 8 | Kafka | Enable Kafka + broker; Upload & process a CSV **or** run `demo_producer` | Streaming page shows EPS &gt; 0; job warning `Published N rows to Kafka…` |
| 9 | Dashboard | Overview tab after jobs | KPIs match completed jobs |
| 10 | API validation | Upload `.exe` / oversized file | 422 / 413 |
| 11 | Degraded mode | No Spark, Kafka disabled | Status flags false; app + LabVision OK |
| 12 | Regression | Chat + LabVision import/analyze | Behaviour unchanged |

## Sample generation

```powershell
python -m app.scripts.generate_bigdata_sample
```

## Measured results (development machine — 2026-11-29)

| Check | Result |
|-------|--------|
| `pytest app/tests/test_bigdata.py -q` | **9 passed** (~24 s) |
| `pytest app/tests/test_labvision.py -q` | **54 passed** (regression OK) |
| Frontend `npm run typecheck` | Pass |
| UI live test (SQLite demo backend; Postgres 5433 was down) | Overview / Upload / Streaming / History OK |

| Dataset | Rows | Engine | Duration | Quality | Missing | Anomalies | Notes |
|---------|------|--------|----------|---------|---------|-----------|-------|
| bigdata-small.csv | 500 | pandas | **31 ms** | 98.5 | 131 | 2 | Parquet skipped (pyarrow not installed) |
| bigdata-large.csv | 60 000 | pandas fallback | **876 ms** | 98.49 | 15 812 | 233 | Auto→Spark unavailable warning; row cap 200k |

Screenshots: `docs/screenshots/bigdata-*.png` (overview, upload/process, jobs list, streaming, history, job detail).
