import { useEffect } from "react";
import { Line, LineChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Panel } from "../../components/dashboard/DashboardCard";
import { useBigData } from "../../hooks/useBigData";
import { Badge, Notice, Spinner } from "../../components/ui";

export function BigDataStreamingPage() {
  const { streaming, status, refresh } = useBigData();

  useEffect(() => {
    const t = window.setInterval(() => {
      void refresh();
    }, 5000);
    return () => window.clearInterval(t);
  }, [refresh]);

  if (!streaming && !status) {
    return (
      <div className="flex justify-center py-16 text-primary">
        <Spinner className="h-6 w-6" />
      </div>
    );
  }

  const enabled = streaming?.enabled ?? status?.kafka_enabled ?? false;
  const reachable = streaming?.reachable ?? false;
  const windows = (streaming?.recent_windows ?? []).map((w) => ({
    label: String(w.window_start ?? "").slice(11, 19) || "—",
    eps: Number(w.events_per_second ?? 0),
    events: Number(w.events ?? 0),
    anomalies: Number(w.anomaly_count ?? 0),
  }));

  return (
    <div className="space-y-4">
      {!enabled ? (
        <Notice tone="info">
          Kafka streaming is disabled. Set <code>BIGDATA_KAFKA_ENABLED=true</code> and install{" "}
          <code>requirements-bigdata.txt</code>, then run the demo producer:
          <pre className="mt-2 overflow-x-auto rounded bg-white/70 p-2 text-xs">
            python -m app.services.bigdata.demo_producer --rate 20 --seconds 60
          </pre>
        </Notice>
      ) : !reachable ? (
        <Notice tone="warning">
          Kafka is enabled but not reachable at {status?.kafka_brokers ?? "configured brokers"}. The application
          continues without streaming.
        </Notice>
      ) : (
        <Notice tone="success">
          Consumer {streaming?.active ? "is active" : "is idle"} on topic{" "}
          <strong>{streaming?.topic ?? status?.kafka_topic}</strong>. Process a dataset on{" "}
          <strong>Upload &amp; process</strong> to publish rows here (or run the demo producer).
        </Notice>
      )}

      <div className="grid gap-4 sm:grid-cols-3">
        <Panel className="p-4">
          <div className="text-xs font-medium uppercase text-slate-500">Events / sec</div>
          <div className="mt-1 text-2xl font-semibold text-slate-900">
            {streaming?.latest_events_per_second == null ? "—" : streaming.latest_events_per_second.toFixed(2)}
          </div>
        </Panel>
        <Panel className="p-4">
          <div className="text-xs font-medium uppercase text-slate-500">Events (last window)</div>
          <div className="mt-1 text-2xl font-semibold text-slate-900">{streaming?.latest_events ?? "—"}</div>
        </Panel>
        <Panel className="p-4">
          <div className="text-xs font-medium uppercase text-slate-500">Anomalies (last window)</div>
          <div className="mt-1 flex items-center gap-2 text-2xl font-semibold text-slate-900">
            {streaming?.latest_anomalies ?? "—"}
            <Badge tone={reachable ? "approved" : "draft"}>{reachable ? "live" : "offline"}</Badge>
          </div>
        </Panel>
      </div>

      <Panel className="p-5">
        <h2 className="mb-3 text-sm font-semibold text-slate-900">Recent windows</h2>
        {windows.length === 0 ? (
          <p className="text-sm text-slate-500">No stream windows recorded yet.</p>
        ) : (
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={[...windows].reverse()}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Line type="monotone" dataKey="eps" name="events/s" stroke="#0F766E" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="anomalies" name="anomalies" stroke="#D97706" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </Panel>
    </div>
  );
}
