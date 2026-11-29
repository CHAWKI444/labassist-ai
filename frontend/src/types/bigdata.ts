export type EngineChoice = "auto" | "pandas" | "spark";
export type JobStatus = "queued" | "running" | "completed" | "failed" | "cancelled";
export type EngineName = "pandas" | "spark";

export interface BigDataLimits {
  max_upload_mb: number;
  max_rows: number;
  max_columns: number;
  spark_row_threshold: number;
  pandas_fallback_max_rows: number;
  job_timeout_seconds: number;
  retention_days: number;
}

export interface BigDataStatus {
  enabled: boolean;
  spark_available: boolean;
  spark_enabled: boolean;
  spark_master: string | null;
  kafka_enabled: boolean;
  kafka_reachable: boolean;
  kafka_brokers: string | null;
  kafka_topic: string | null;
  streaming_active: boolean;
  limits: BigDataLimits;
}

export interface BigDataDataset {
  id: number;
  display_name: string;
  file_type: string;
  size_bytes: number;
  row_count: number | null;
  column_count: number | null;
  columns: string[] | null;
  created_at: string;
  expires_at: string;
}

export interface ProcessRequest {
  dataset_id: number;
  engine?: EngineChoice;
  partition_column?: string | null;
  run_nlp?: boolean;
  run_ai_summary?: boolean;
  iqr_k?: number;
  zscore_threshold?: number;
}

export interface JobSummary {
  id: number;
  dataset_id: number;
  dataset_name: string | null;
  status: JobStatus;
  engine: EngineName | null;
  engine_requested: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  row_count: number | null;
  column_count: number | null;
  size_bytes: number | null;
  quality_score: number | null;
  missing_cells: number | null;
  duplicate_rows: number | null;
  anomaly_count: number | null;
  error_message: string | null;
  warnings: string[];
  has_parquet: boolean;
}

export interface JobDetail extends JobSummary {
  results: Record<string, unknown> | null;
  nlp_summary: Record<string, unknown> | null;
  ai_summary: string | null;
  partition_column: string | null;
}

export interface OverviewStats {
  total_jobs: number;
  completed_jobs: number;
  failed_jobs: number;
  total_records_processed: number;
  total_bytes_processed: number;
  total_anomalies: number;
  total_missing_cells: number;
  total_duplicate_rows: number;
  avg_quality_score: number | null;
  avg_duration_ms: number | null;
  engines_used: Record<string, number>;
  spark_available: boolean;
  kafka_reachable: boolean;
  streaming_events_per_second: number | null;
}

export interface StreamStatus {
  enabled: boolean;
  reachable: boolean;
  active: boolean;
  brokers: string | null;
  topic: string | null;
  latest_events_per_second: number | null;
  latest_events: number | null;
  latest_anomalies: number | null;
  recent_windows: Array<Record<string, unknown>>;
}
