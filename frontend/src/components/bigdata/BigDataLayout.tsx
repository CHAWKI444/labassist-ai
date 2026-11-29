import { Activity, Clock3, Database, LayoutDashboard, Radio, Upload, type LucideIcon } from "lucide-react";
import { useEffect, useRef } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { BigDataProvider, useBigData } from "../../hooks/useBigData";
import { PageContainer } from "../Layout";
import { ErrorState } from "../dashboard/DashboardCard";
import { Badge, Spinner } from "../ui";

const TABS: { to: string; label: string; icon: LucideIcon; end?: boolean }[] = [
  { to: "/bigdata", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/bigdata/jobs", label: "Upload & process", icon: Upload },
  { to: "/bigdata/streaming", label: "Streaming", icon: Radio },
  { to: "/bigdata/history", label: "History", icon: Clock3 },
];

function StatusChips() {
  const { status, loading } = useBigData();
  if (loading && !status) return <Spinner className="h-4 w-4" />;
  if (!status) return null;
  return (
    <div className="flex flex-wrap gap-2">
      <Badge tone={status.spark_available ? "approved" : "draft"}>
        Spark {status.spark_available ? "ready" : "unavailable"}
      </Badge>
      <Badge tone={status.kafka_reachable ? "approved" : "draft"}>
        Kafka {status.kafka_enabled ? (status.kafka_reachable ? "connected" : "unreachable") : "disabled"}
      </Badge>
      {status.streaming_active ? <Badge tone="approved">Streaming active</Badge> : null}
    </div>
  );
}

function Shell() {
  const { pathname } = useLocation();
  const { error, refresh } = useBigData();
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    root.current?.querySelector(".overflow-y-auto")?.scrollTo?.({ top: 0 });
  }, [pathname]);

  return (
    <div ref={root} className="h-full bg-surface">
      <PageContainer wide>
        <div className="mb-5 flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary text-white shadow-sm">
                <Database className="h-5 w-5" aria-hidden />
              </span>
              <h1 className="font-display text-[1.75rem] font-bold leading-tight text-slate-900">Big Data</h1>
              <span className="inline-flex items-center gap-1 rounded-full bg-secondary/15 px-2.5 py-0.5 text-[11px] font-semibold text-[#1F7A6B] ring-1 ring-secondary/30">
                <Activity className="h-3 w-3" aria-hidden /> Pandas · Spark · Parquet · Kafka
              </span>
            </div>
            <p className="mt-1.5 max-w-3xl text-sm text-slate-500">
              Large-dataset quality analysis with automatic Pandas/Spark routing, Parquet export, and optional Kafka
              streaming. Spark and Kafka are optional — the rest of LabAssist keeps working without them.
            </p>
          </div>
          <StatusChips />
        </div>

        <nav className="mb-5 flex gap-1 overflow-x-auto border-b border-slate-200 pb-px">
          {TABS.map((tab) => (
            <NavLink
              key={tab.to}
              to={tab.to}
              end={tab.end}
              className={({ isActive }) =>
                `inline-flex items-center gap-1.5 whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium transition ${
                  isActive
                    ? "border-primary text-primary"
                    : "border-transparent text-slate-500 hover:border-slate-300 hover:text-slate-800"
                }`
              }
            >
              <tab.icon className="h-4 w-4" aria-hidden />
              {tab.label}
            </NavLink>
          ))}
        </nav>

        {error ? (
          <ErrorState message={error} onRetry={() => void refresh()} />
        ) : (
          <Outlet />
        )}
      </PageContainer>
    </div>
  );
}

export function BigDataLayout() {
  return (
    <BigDataProvider>
      <Shell />
    </BigDataProvider>
  );
}
