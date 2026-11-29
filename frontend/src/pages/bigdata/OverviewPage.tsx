import { Copy, Database, Gauge, Radio, Rows3, Timer, TriangleAlert } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { KpiCard } from "../../components/dashboard/KpiCard";
import { Panel } from "../../components/dashboard/DashboardCard";
import { useBigData } from "../../hooks/useBigData";
import { formatBytes, Spinner } from "../../components/ui";

const idle = { loading: false, error: null };

export function BigDataOverviewPage() {
  const { overview, status, loading, refresh } = useBigData();

  if (loading && !overview) {
    return (
      <div className="flex justify-center py-16 text-primary">
        <Spinner className="h-6 w-6" />
      </div>
    );
  }

  if (!overview) {
    return (
      <Panel className="p-6 text-sm text-slate-600">
        No overview data yet. Upload a dataset under <strong>Upload &amp; process</strong>.
      </Panel>
    );
  }

  const engineData = Object.entries(overview.engines_used).map(([name, count]) => ({ name, count }));

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          {...idle}
          label="Records processed"
          icon={Rows3}
          value={overview.total_records_processed.toLocaleString()}
          hint={`${overview.completed_jobs} completed jobs · ${formatBytes(overview.total_bytes_processed)}`}
        />
        <KpiCard
          {...idle}
          label="Data quality (avg)"
          icon={Gauge}
          value={overview.avg_quality_score == null ? "—" : String(overview.avg_quality_score)}
          hint={overview.avg_duration_ms != null ? `Avg duration ${Math.round(overview.avg_duration_ms)} ms` : "No completed jobs"}
        />
        <KpiCard
          {...idle}
          label="Anomalies detected"
          icon={TriangleAlert}
          accent="secondary"
          value={overview.total_anomalies.toLocaleString()}
          hint={`${overview.total_missing_cells.toLocaleString()} missing · ${overview.total_duplicate_rows.toLocaleString()} duplicates`}
        />
        <KpiCard
          {...idle}
          label="Streaming EPS"
          icon={Radio}
          value={overview.streaming_events_per_second == null ? "—" : overview.streaming_events_per_second.toFixed(2)}
          hint={overview.kafka_reachable ? "Kafka reachable" : "Kafka unavailable / disabled"}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel className="p-5">
          <h2 className="text-sm font-semibold text-slate-900">Jobs</h2>
          <dl className="mt-3 space-y-2 text-sm">
            {[
              ["Total jobs", overview.total_jobs],
              ["Completed", overview.completed_jobs],
              ["Failed", overview.failed_jobs],
              ["Spark available", overview.spark_available ? "Yes" : "No"],
              ["Row threshold (Spark)", status?.limits.spark_row_threshold?.toLocaleString() ?? "—"],
              ["Avg duration", overview.avg_duration_ms != null ? `${Math.round(overview.avg_duration_ms)} ms` : "—"],
            ].map(([k, v]) => (
              <div key={String(k)} className="flex justify-between border-b border-slate-100 py-1.5">
                <dt className="text-slate-500">{k}</dt>
                <dd className="font-medium text-slate-800">{v}</dd>
              </div>
            ))}
          </dl>
          <button type="button" className="mt-4 text-sm font-medium text-primary hover:underline" onClick={() => void refresh()}>
            Refresh metrics
          </button>
        </Panel>

        <Panel className="p-5">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-900">
            <Database className="h-4 w-4 text-primary" aria-hidden /> Engines used
          </h2>
          {engineData.length === 0 ? (
            <p className="text-sm text-slate-500">No completed jobs yet.</p>
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={engineData}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                  <Tooltip />
                  <Bar dataKey="count" fill="var(--color-primary, #0F766E)" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
          <p className="mt-2 flex items-center gap-1 text-xs text-slate-500">
            <Timer className="h-3.5 w-3.5" aria-hidden />
            <Copy className="h-3.5 w-3.5" aria-hidden />
            Metrics come from completed Big Data jobs only — nothing is estimated.
          </p>
        </Panel>
      </div>
    </div>
  );
}
