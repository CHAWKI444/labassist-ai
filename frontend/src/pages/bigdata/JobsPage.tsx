import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Panel } from "../../components/dashboard/DashboardCard";
import { useBigData } from "../../hooks/useBigData";
import { bigdataApi } from "../../services/endpoints";
import type { BigDataDataset, EngineChoice, JobDetail } from "../../types/bigdata";
import { ApiError } from "../../services/api";
import { Badge, Button, Field, Notice, Spinner, StatusPill, formatBytes, formatDate } from "../../components/ui";

export function BigDataJobsPage() {
  const { status, jobs, refresh, refreshJob } = useBigData();
  const [file, setFile] = useState<File | null>(null);
  const [progress, setProgress] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const [dataset, setDataset] = useState<BigDataDataset | null>(null);
  const [engine, setEngine] = useState<EngineChoice>("auto");
  const [partition, setPartition] = useState("");
  const [runNlp, setRunNlp] = useState(true);
  const [runAi, setRunAi] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<JobDetail | null>(null);

  const limits = status?.limits;

  function openPicker() {
    inputRef.current?.click();
  }

  async function onUpload(target?: File) {
    const chosen = target ?? file;
    if (!chosen) {
      openPicker();
      return;
    }
    setFile(chosen);
    setUploading(true);
    setError(null);
    setProgress(0);
    setDataset(null);
    try {
      const ds = await bigdataApi.upload(chosen, setProgress);
      setDataset(ds);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Upload failed");
    } finally {
      setUploading(false);
    }
    void refresh();
  }

  function onPicked(list: FileList | null) {
    const chosen = list?.[0] ?? null;
    if (inputRef.current) inputRef.current.value = "";
    if (!chosen) return;
    void onUpload(chosen);
  }

  async function onProcess() {
    if (!dataset) return;
    setBusy(true);
    setError(null);
    try {
      const job = await bigdataApi.startJob({
        dataset_id: dataset.id,
        engine,
        partition_column: partition || null,
        run_nlp: runNlp,
        run_ai_summary: runAi,
      });
      setSelected(job);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to start job");
    } finally {
      setBusy(false);
    }
    void refresh();
  }

  useEffect(() => {
    if (!selected) return;
    if (selected.status !== "queued" && selected.status !== "running") return;
    const t = window.setInterval(() => {
      void refreshJob(selected.id).then((j) => {
        if (j) setSelected(j);
      });
    }, 1500);
    return () => window.clearInterval(t);
  }, [selected, refreshJob]);

  return (
    <div className="grid gap-4 xl:grid-cols-5">
      <div className="space-y-4 xl:col-span-2">
        <Panel className="p-5">
          <h2 className="text-sm font-semibold text-slate-900">1. Upload dataset</h2>
          <p className="mt-1 text-xs text-slate-500">
            CSV, Excel or Parquet. Max {limits?.max_upload_mb ?? "—"} MB. Files are staged on disk (not kept in RAM only).
          </p>
          <label
            onDragOver={(e) => {
              e.preventDefault();
              if (!uploading) setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              if (!uploading) onPicked(e.dataTransfer.files);
            }}
            className={`mt-3 flex cursor-pointer flex-col items-center justify-center gap-1 rounded-xl border-2 border-dashed px-4 py-6 text-center ${
              dragging ? "border-brand-500 bg-brand-50" : "border-slate-300 bg-slate-50 hover:border-brand-400"
            } ${uploading ? "pointer-events-none opacity-70" : ""}`}
          >
            <span className="text-sm font-semibold text-slate-800">
              {file ? file.name : "Drop a CSV, Excel or Parquet file, or browse"}
            </span>
            <span className="text-xs text-slate-500">.csv, .xlsx, .xls, .parquet</span>
            <input
              ref={inputRef}
              type="file"
              accept=".csv,.xlsx,.xls,.parquet"
              className="sr-only"
              aria-label="Choose a dataset file"
              disabled={uploading}
              onChange={(e) => onPicked(e.target.files)}
            />
          </label>
          {uploading ? (
            <div className="mt-3 text-sm text-slate-600">Uploading… {Math.round(progress * 100)}%</div>
          ) : (
            <Button type="button" className="mt-3" onClick={() => (file ? void onUpload() : openPicker())}>
              {file ? "Upload again" : "Choose a file"}
            </Button>
          )}
          {dataset ? (
            <div className="mt-4 rounded-lg bg-surface px-3 py-2 text-sm text-slate-700">
              <div className="font-medium">{dataset.display_name}</div>
              <div className="text-xs text-slate-500">
                #{dataset.id} · {dataset.file_type.toUpperCase()} · {formatBytes(dataset.size_bytes)} ·{" "}
                {(dataset.row_count ?? 0).toLocaleString()} rows · {dataset.column_count} cols
              </div>
            </div>
          ) : null}
        </Panel>

        <Panel className="p-5">
          <h2 className="text-sm font-semibold text-slate-900">2. Process</h2>
          <div className="mt-3 space-y-3">
            <Field label="Engine">
              <select
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                value={engine}
                onChange={(e) => setEngine(e.target.value as EngineChoice)}
              >
                <option value="auto">Auto (Pandas / Spark)</option>
                <option value="pandas">Pandas</option>
                <option value="spark" disabled={!status?.spark_available}>
                  Spark {status?.spark_available ? "" : "(unavailable)"}
                </option>
              </select>
            </Field>
            <Field label="Partition column (optional)" hint="Used when writing Parquet">
              <select
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                value={partition}
                onChange={(e) => setPartition(e.target.value)}
                disabled={!dataset?.columns?.length}
              >
                <option value="">None</option>
                {(dataset?.columns ?? []).map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </Field>
            <label className="flex items-center gap-2 text-sm text-slate-700">
              <input type="checkbox" checked={runNlp} onChange={(e) => setRunNlp(e.target.checked)} />
              Run local text / NLP stats
            </label>
            <label className="flex items-center gap-2 text-sm text-slate-700">
              <input type="checkbox" checked={runAi} onChange={(e) => setRunAi(e.target.checked)} />
              AI quality summary (Ollama)
            </label>
            <Button disabled={!dataset || busy} onClick={() => void onProcess()}>
              {busy ? <Spinner /> : null} Start processing
            </Button>
          </div>
          {error ? (
            <div className="mt-3">
              <Notice tone="warning">{error}</Notice>
            </div>
          ) : null}
          {status && !status.spark_available ? (
            <p className="mt-3 text-xs text-slate-500">
              Spark is unavailable — large files fall back to Pandas with a{" "}
              {status.limits.pandas_fallback_max_rows.toLocaleString()}-row cap. Install JDK + requirements-bigdata.txt to
              enable Spark.
            </p>
          ) : null}
        </Panel>
      </div>

      <div className="space-y-4 xl:col-span-3">
        <Panel className="p-5">
          <h2 className="text-sm font-semibold text-slate-900">Recent jobs</h2>
          <div className="mt-3 overflow-x-auto">
            <table className="min-w-full text-left text-sm">
              <thead className="text-xs uppercase text-slate-500">
                <tr>
                  <th className="py-2 pe-3">Job</th>
                  <th className="py-2 pe-3">Status</th>
                  <th className="py-2 pe-3">Engine</th>
                  <th className="py-2 pe-3">Rows</th>
                  <th className="py-2 pe-3">Quality</th>
                  <th className="py-2">Created</th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((j) => (
                  <tr
                    key={j.id}
                    className="cursor-pointer border-t border-slate-100 hover:bg-slate-50"
                    onClick={() => void refreshJob(j.id).then((d) => d && setSelected(d))}
                  >
                    <td className="py-2 pe-3 font-medium text-slate-800">
                      #{j.id} · {j.dataset_name ?? `dataset ${j.dataset_id}`}
                    </td>
                    <td className="py-2 pe-3">
                      <StatusPill status={j.status} />
                    </td>
                    <td className="py-2 pe-3">{j.engine ?? j.engine_requested}</td>
                    <td className="py-2 pe-3">{j.row_count?.toLocaleString() ?? "—"}</td>
                    <td className="py-2 pe-3">{j.quality_score ?? "—"}</td>
                    <td className="py-2 text-slate-500">{formatDate(j.created_at)}</td>
                  </tr>
                ))}
                {!jobs.length ? (
                  <tr>
                    <td colSpan={6} className="py-6 text-center text-slate-500">
                      No jobs yet.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </Panel>

        {selected ? (
          <Panel className="p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-slate-900">Job #{selected.id}</h2>
              <div className="flex flex-wrap gap-2">
                <StatusPill status={selected.status} />
                {selected.engine ? <Badge tone={selected.engine === "spark" ? "rag" : "cag"}>{selected.engine}</Badge> : null}
                {selected.has_parquet ? (
                  <Button variant="secondary" onClick={() => void bigdataApi.download(selected.id)}>
                    Download Parquet ZIP
                  </Button>
                ) : null}
                <Link className="text-sm font-medium text-primary hover:underline" to="/bigdata/history">
                  Open history
                </Link>
              </div>
            </div>
            <dl className="mt-4 grid gap-2 text-sm sm:grid-cols-2">
              {[
                ["Duration", selected.duration_ms != null ? `${selected.duration_ms} ms` : "—"],
                ["Size", selected.size_bytes != null ? formatBytes(selected.size_bytes) : "—"],
                ["Missing cells", selected.missing_cells?.toLocaleString() ?? "—"],
                ["Duplicates", selected.duplicate_rows?.toLocaleString() ?? "—"],
                ["Anomalies", selected.anomaly_count?.toLocaleString() ?? "—"],
                ["Quality score", selected.quality_score ?? "—"],
              ].map(([k, v]) => (
                <div key={String(k)} className="flex justify-between gap-3 border-b border-slate-100 py-1.5">
                  <dt className="text-slate-500">{k}</dt>
                  <dd className="font-medium text-slate-800">{v}</dd>
                </div>
              ))}
            </dl>
            {selected.warnings?.length ? (
              <Notice tone="warning">
                {selected.warnings.map((w) => (
                  <div key={w}>{w}</div>
                ))}
              </Notice>
            ) : null}
            {selected.error_message ? <Notice tone="warning">{selected.error_message}</Notice> : null}
            {selected.ai_summary ? (
              <div className="mt-4 rounded-lg bg-surface p-3 text-sm whitespace-pre-wrap text-slate-700">{selected.ai_summary}</div>
            ) : null}
          </Panel>
        ) : null}
      </div>
    </div>
  );
}
