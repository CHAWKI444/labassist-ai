import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { bigdataApi } from "../services/endpoints";
import type { BigDataStatus, JobDetail, JobSummary, OverviewStats, StreamStatus } from "../types/bigdata";
import { ApiError } from "../services/api";

interface BigDataContextValue {
  status: BigDataStatus | null;
  overview: OverviewStats | null;
  jobs: JobSummary[];
  streaming: StreamStatus | null;
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
  refreshJob: (id: number) => Promise<JobDetail | null>;
}

const BigDataContext = createContext<BigDataContextValue | null>(null);

function errMessage(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  if (e instanceof Error) return e.message;
  return "Unexpected error";
}

export function BigDataProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<BigDataStatus | null>(null);
  const [overview, setOverview] = useState<OverviewStats | null>(null);
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [streaming, setStreaming] = useState<StreamStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [st, ov, jb, sm] = await Promise.all([
        bigdataApi.status(),
        bigdataApi.overview().catch(() => null),
        bigdataApi.jobs().catch(() => []),
        bigdataApi.streaming().catch(() => null),
      ]);
      setStatus(st);
      setOverview(ov);
      setJobs(jb);
      setStreaming(sm);
    } catch (e) {
      setError(errMessage(e));
    } finally {
      setLoading(false);
    }
  }, []);

  const refreshJob = useCallback(async (id: number) => {
    try {
      const job = await bigdataApi.job(id);
      setJobs((prev) => {
        const others = prev.filter((j) => j.id !== id);
        return [job, ...others].sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
      });
      return job;
    } catch {
      return null;
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Poll while any job is queued/running.
  useEffect(() => {
    const busy = jobs.some((j) => j.status === "queued" || j.status === "running");
    if (!busy) return;
    const t = window.setInterval(() => {
      void bigdataApi.jobs().then(setJobs).catch(() => undefined);
    }, 2000);
    return () => window.clearInterval(t);
  }, [jobs]);

  const value = useMemo(
    () => ({ status, overview, jobs, streaming, loading, error, refresh, refreshJob }),
    [status, overview, jobs, streaming, loading, error, refresh, refreshJob],
  );

  return <BigDataContext.Provider value={value}>{children}</BigDataContext.Provider>;
}

export function useBigData() {
  const ctx = useContext(BigDataContext);
  if (!ctx) throw new Error("useBigData must be used within BigDataProvider");
  return ctx;
}
