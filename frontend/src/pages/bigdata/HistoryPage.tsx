import { useState } from "react";
import { Panel } from "../../components/dashboard/DashboardCard";
import { useBigData } from "../../hooks/useBigData";
import { bigdataApi } from "../../services/endpoints";
import type { JobDetail } from "../../types/bigdata";
import { ApiError } from "../../services/api";
import { Button, Notice, Spinner, StatusPill, formatBytes, formatDate } from "../../components/ui";

export function BigDataHistoryPage() {
  const { jobs, refresh, refreshJob } = useBigData();
  const [detail, setDetail] = useState<JobDetail | null>(null);
  const [filter, setFilter] = useState<"all" | "completed" | "failed" | "running">("all");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const filtered = jobs.filter((j) => {
    if (filter === "all") return true;
    if (filter === "running") return j.status === "queued" || j.status === "running";
    return j.status === filter;
  });

  async function openJob(id: number) {
    setBusy(true);
    setError(null);
    try {
      const job = await refreshJob(id);
      setDetail(job);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to load job");
    } finally {
      setBusy(false);
    }
  }

  async function removeJob(id: number) {
    setBusy(true);
    try {
      await bigdataApi.removeJob(id);
      if (detail?.id === id) setDetail(null);
      await refresh();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Delete failed");
    } finally {
      setBusy(false);
    }
  }

  async function requestAi(id: number) {
    setBusy(true);
    setError(null);
    try {
      const job = await bigdataApi.aiSummary(id);
      setDetail(job);
      await refresh();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "AI summary failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-4 xl:grid-cols-5">
      <Panel className="p-5 xl:col-span-3">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-slate-900">Processing history</h2>
          <select
            className="rounded-lg border border-slate-200 px-2 py-1.5 text-sm"
            value={filter}
            onChange={(e) => setFilter(e.target.value as typeof filter)}
          >
            <option value="all">All</option>
            <option value="completed">Completed</option>
            <option value="failed">Failed</option>
            <option value="running">In progress</option>
          </select>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full text-left text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="py-2 pe-3">Job</th>
                <th className="py-2 pe-3">Status</th>
                <th className="py-2 pe-3">Engine</th>
                <th className="py-2 pe-3">Duration</th>
                <th className="py-2">Created</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((j) => (
                <tr
                  key={j.id}
                  className="cursor-pointer border-t border-slate-100 hover:bg-slate-50"
                  onClick={() => void openJob(j.id)}
                >
                  <td className="py-2 pe-3 font-medium">
                    #{j.id} · {j.dataset_name ?? j.dataset_id}
                  </td>
                  <td className="py-2 pe-3">
                    <StatusPill status={j.status} />
                  </td>
                  <td className="py-2 pe-3">{j.engine ?? "—"}</td>
                  <td className="py-2 pe-3">{j.duration_ms != null ? `${j.duration_ms} ms` : "—"}</td>
                  <td className="py-2 text-slate-500">{formatDate(j.created_at)}</td>
                </tr>
              ))}
              {!filtered.length ? (
                <tr>
                  <td colSpan={5} className="py-8 text-center text-slate-500">
                    No jobs match this filter.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </Panel>

      <Panel className="p-5 xl:col-span-2">
        <h2 className="text-sm font-semibold text-slate-900">Job detail</h2>
        {busy && !detail ? (
          <div className="flex justify-center py-10 text-primary">
            <Spinner />
          </div>
        ) : !detail ? (
          <p className="mt-3 text-sm text-slate-500">Select a job to inspect metrics, NLP summary and Parquet export.</p>
        ) : (
          <div className="mt-3 space-y-3 text-sm">
            <div className="flex flex-wrap gap-2">
              <StatusPill status={detail.status} />
              {detail.has_parquet ? (
                <Button variant="secondary" onClick={() => void bigdataApi.download(detail.id)}>
                  Download Parquet
                </Button>
              ) : null}
              {detail.status === "completed" ? (
                <Button variant="secondary" disabled={busy} onClick={() => void requestAi(detail.id)}>
                  AI summary
                </Button>
              ) : null}
              <Button variant="secondary" disabled={busy} onClick={() => void removeJob(detail.id)}>
                Delete
              </Button>
            </div>
            <dl className="space-y-1.5">
              {[
                ["Dataset", detail.dataset_name],
                ["Rows", detail.row_count?.toLocaleString()],
                ["Size", detail.size_bytes != null ? formatBytes(detail.size_bytes) : null],
                ["Quality", detail.quality_score],
                ["Missing", detail.missing_cells?.toLocaleString()],
                ["Duplicates", detail.duplicate_rows?.toLocaleString()],
                ["Anomalies", detail.anomaly_count?.toLocaleString()],
                ["Partition", detail.partition_column],
              ].map(([k, v]) =>
                v == null || v === "" ? null : (
                  <div key={String(k)} className="flex justify-between gap-3 border-b border-slate-100 py-1">
                    <dt className="text-slate-500">{k}</dt>
                    <dd className="font-medium text-slate-800">{String(v)}</dd>
                  </div>
                ),
              )}
            </dl>
            {detail.nlp_summary ? (
              <div className="rounded-lg bg-surface p-3">
                <div className="text-xs font-semibold uppercase text-slate-500">NLP</div>
                <pre className="mt-1 max-h-48 overflow-auto text-xs text-slate-700">
                  {JSON.stringify(detail.nlp_summary, null, 2)}
                </pre>
              </div>
            ) : null}
            {detail.ai_summary ? (
              <div className="rounded-lg bg-surface p-3 whitespace-pre-wrap text-slate-700">{detail.ai_summary}</div>
            ) : null}
            {detail.warnings?.length ? (
              <Notice tone="warning">
                {detail.warnings.map((w) => (
                  <div key={w}>{w}</div>
                ))}
              </Notice>
            ) : null}
            {detail.error_message ? <Notice tone="warning">{detail.error_message}</Notice> : null}
          </div>
        )}
        {error ? <div className="mt-3"><Notice tone="warning">{error}</Notice></div> : null}
      </Panel>
    </div>
  );
}
