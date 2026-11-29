"""Big Data module tests: Pandas path, fallback without Spark/Kafka, API validation."""

from __future__ import annotations

import io
import time

import pytest
from openpyxl import Workbook

from app.tests.conftest import auth


def _csv_bytes(rows: int = 20) -> bytes:
    lines = ["sample_id,value,note"]
    for i in range(rows):
        val = "" if i % 7 == 0 else str(5 + (i % 5))
        note = "good specimen" if i % 3 else "possible hemolysis"
        lines.append(f"S{i},{val},{note}")
    # duplicate row
    lines.append(lines[1])
    return ("\n".join(lines) + "\n").encode("utf-8")


def _xlsx_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(["sample_id", "value"])
    for i in range(15):
        ws.append([f"S{i}", 10 + i if i != 5 else None])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture()
def bigdata_client(client, users, settings):
    settings.bigdata_enabled = True
    settings.bigdata_spark_enabled = False
    settings.bigdata_kafka_enabled = False
    settings.bigdata_spark_row_threshold = 50
    settings.bigdata_pandas_fallback_max_rows = 10_000
    settings.bigdata_staging_dir.mkdir(parents=True, exist_ok=True)
    settings.bigdata_parquet_dir.mkdir(parents=True, exist_ok=True)
    return client, auth(users["staff"])


def test_status_without_spark_kafka(bigdata_client):
    client, headers = bigdata_client
    res = client.get("/api/bigdata/status", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["enabled"] is True
    assert body["spark_available"] is False
    assert body["kafka_reachable"] is False


def test_patient_forbidden(client, users):
    res = client.get("/api/bigdata/status", headers=auth(users["patient"]))
    assert res.status_code == 403


def test_small_csv_pandas_job(bigdata_client):
    client, headers = bigdata_client
    upload = client.post(
        "/api/bigdata/datasets/upload",
        headers=headers,
        files={"file": ("small.csv", _csv_bytes(40), "text/csv")},
    )
    assert upload.status_code == 201, upload.text
    dataset = upload.json()
    assert dataset["row_count"] == 41  # 40 + duplicate line
    assert dataset["file_type"] == "csv"

    job_res = client.post(
        "/api/bigdata/jobs",
        headers=headers,
        json={"dataset_id": dataset["id"], "engine": "pandas", "run_nlp": True, "run_ai_summary": False},
    )
    assert job_res.status_code == 202, job_res.text
    job_id = job_res.json()["id"]

    final = None
    for _ in range(40):
        time.sleep(0.25)
        got = client.get(f"/api/bigdata/jobs/{job_id}", headers=headers)
        assert got.status_code == 200
        final = got.json()
        if final["status"] in ("completed", "failed"):
            break
    assert final is not None
    assert final["status"] == "completed", final
    assert final["engine"] == "pandas"
    assert final["missing_cells"] is not None and final["missing_cells"] >= 1
    assert final["duplicate_rows"] is not None and final["duplicate_rows"] >= 1
    assert final["anomaly_count"] is not None
    assert final["quality_score"] is not None
    assert final["results"]["metrics"]["rows"] >= 40

    stats = client.get(f"/api/bigdata/jobs/{job_id}/stats", headers=headers)
    assert stats.status_code == 200
    quality = client.get(f"/api/bigdata/jobs/{job_id}/quality", headers=headers)
    assert quality.status_code == 200

    overview = client.get("/api/bigdata/overview", headers=headers)
    assert overview.status_code == 200
    assert overview.json()["completed_jobs"] >= 1


def test_excel_upload_and_process(bigdata_client):
    client, headers = bigdata_client
    upload = client.post(
        "/api/bigdata/datasets/upload",
        headers=headers,
        files={"file": ("sheet.xlsx", _xlsx_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert upload.status_code == 201, upload.text
    ds = upload.json()
    assert ds["file_type"] == "xlsx"
    job_res = client.post(
        "/api/bigdata/jobs",
        headers=headers,
        json={"dataset_id": ds["id"], "engine": "pandas"},
    )
    assert job_res.status_code == 202
    job_id = job_res.json()["id"]
    for _ in range(40):
        time.sleep(0.25)
        final = client.get(f"/api/bigdata/jobs/{job_id}", headers=headers).json()
        if final["status"] in ("completed", "failed"):
            break
    assert final["status"] == "completed", final


def test_spark_request_fails_gracefully_when_unavailable(bigdata_client):
    client, headers = bigdata_client
    upload = client.post(
        "/api/bigdata/datasets/upload",
        headers=headers,
        files={"file": ("a.csv", _csv_bytes(10), "text/csv")},
    )
    ds = upload.json()
    job_res = client.post(
        "/api/bigdata/jobs",
        headers=headers,
        json={"dataset_id": ds["id"], "engine": "spark"},
    )
    assert job_res.status_code == 202
    job_id = job_res.json()["id"]
    for _ in range(40):
        time.sleep(0.25)
        final = client.get(f"/api/bigdata/jobs/{job_id}", headers=headers).json()
        if final["status"] in ("completed", "failed"):
            break
    assert final["status"] == "failed"
    assert "Spark" in (final["error_message"] or "")


def test_auto_fallback_warning_for_large_csv(bigdata_client, settings, tmp_path):
    client, headers = bigdata_client
    # Build a CSV above spark threshold; Spark disabled => pandas fallback warning.
    rows = settings.bigdata_spark_row_threshold + 5
    upload = client.post(
        "/api/bigdata/datasets/upload",
        headers=headers,
        files={"file": ("large.csv", _csv_bytes(rows), "text/csv")},
    )
    assert upload.status_code == 201
    ds = upload.json()
    job_res = client.post(
        "/api/bigdata/jobs",
        headers=headers,
        json={"dataset_id": ds["id"], "engine": "auto"},
    )
    assert job_res.status_code == 202
    job_id = job_res.json()["id"]
    for _ in range(60):
        time.sleep(0.25)
        final = client.get(f"/api/bigdata/jobs/{job_id}", headers=headers).json()
        if final["status"] in ("completed", "failed"):
            break
    assert final["status"] == "completed", final
    assert final["engine"] == "pandas"
    assert any("Spark" in w or "fallback" in w.lower() or "Falling" in w for w in final["warnings"])


def test_upload_rejects_bad_extension(bigdata_client):
    client, headers = bigdata_client
    res = client.post(
        "/api/bigdata/datasets/upload",
        headers=headers,
        files={"file": ("notes.exe", b"MZ\x00\x00not-a-dataset", "application/octet-stream")},
    )
    assert res.status_code == 422


def test_streaming_status_when_kafka_disabled(bigdata_client):
    client, headers = bigdata_client
    res = client.get("/api/bigdata/streaming", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["enabled"] is False
    assert body["reachable"] is False


def test_pandas_engine_detects_outliers():
    from app.services.bigdata.pandas_engine import analyze_frame
    import pandas as pd

    df = pd.DataFrame({"value": [10, 11, 10.5, 9.8, 10.2, 10.1, 9.9, 10.3, 10.0, 11.1, 100.0]})
    result = analyze_frame(df, size_bytes=100)
    assert result.anomaly_count >= 1
    assert result.missing_cells == 0
