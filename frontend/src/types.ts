export type Mode = "dense" | "bm25" | "hybrid";
export type EvidenceType = "text" | "table" | "figure";
export interface Selection {
  mode: "fixed" | "auto";
  requested_limit: number;
  actual_count: number;
  stop_reason: string;
  evidence_counts: Record<EvidenceType, number>;
}
export interface Source {
  chunk_id: string;
  document_id: string | null;
  filename: string;
  page: number | null;
  page_end?: number | null;
  section_path?: string[] | null;
  content: string;
  evidence_type?: EvidenceType;
  evidence_number?: string | null;
  evidence_label?: string;
  caption?: string;
  crop_id?: string;
  extraction_limited?: boolean;
  table_headers?: (string | null)[][];
  table_rows?: (string | null)[][];
  visual_review?: {
    status: string;
    observation?: {
      description: string;
      labels: string[];
      trends: string[];
      limitations: string[];
    };
  };
  vision_status?: string;
  score?: number;
  score_kind?: "dense" | "bm25" | "rrf" | "reranker";
  scores?: Record<string, number>;
  url?: string;
  parser_version?: string | null;
  extraction_warnings?: string[];
}
export interface EvidenceContext {
  document_id: string;
  filename: string;
  anchor_id: string;
  chunks: {
    id: string;
    chunk_index: number;
    page: number | null;
    page_end?: number | null;
    section_path?: string[] | null;
    content: string;
    is_match: boolean;
  }[];
}
export interface Document {
  id: string;
  filename: string;
  status: string;
  chunk_count: number;
  created_at: string;
  error?: string;
  embedding_model: string;
}
export interface Progress {
  stage: string;
  status: string;
  message: string;
  elapsed_ms: number;
  duration_ms?: number;
  completed?: number;
  total?: number;
  mode?: string;
}
export interface Diagnostics {
  error_code?: number;
  mode: string;
  queries: string[];
  warnings: string[];
  message?: string;
  no_results_reason?: string;
  candidate_counts: Record<string, number>;
  timings: Record<string, number>;
  reranker_applied: boolean;
  expansion: { model_calls: number; elapsed_ms: number };
  selection?: Selection;
  configuration?: Record<string, unknown>;
  context?: {
    unit: string;
    limit: number;
    input_characters: number;
    history_messages: number;
    dropped_history_messages: number;
    truncated_sources: number[];
  };
}
export interface Conversation {
  id: string;
  title: string;
}
export interface Message {
  id?: string;
  role: string;
  content: string;
  metadata?: { sources?: Source[]; diagnostics?: Diagnostics };
  interrupted?: boolean;
  error?: string;
}
export interface Task {
  id: string;
  status: string;
  question?: string;
  created_at?: string;
  started_at?: string;
  finished_at?: string;
  attempts?: number;
  state?: {
    sources?: Source[];
    evidence_selection?: Selection;
    plan?: { steps: string[] };
    query_expansion?: {
      queries: string[];
      warnings: string[];
      model_calls: number;
      elapsed_ms: number;
    };
    verification?: { citations_valid: boolean; review: string };
  };
  result?: {
    report: string;
    evidence_selection?: Selection;
    verification?: { citations_valid: boolean; review: string };
  };
  error?: string;
}
export interface TaskEvent {
  id: number;
  kind: string;
  data: Record<string, unknown>;
}
export interface ReportPayload {
  markdown: string;
  title?: string;
  created_at?: string;
  sources?: Source[];
  task_id?: string;
}
