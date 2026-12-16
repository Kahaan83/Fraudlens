import type { Schemas } from "./api";

export type CaseDetail = Schemas["CaseDetail"];
export type ToolCall = Schemas["ToolCallOut"];

/**
 * The agent's report body. The API types it as a plain object, so this mirrors
 * `fraudlens/agent/report_schema.py` (CaseReport) by hand: change both together.
 */
export interface ReportBody {
  summary: string;
  timeline: { ts: string; event: string; evidence_ref: string }[];
  network: { nodes: string[]; edges: string[][]; highlighted_patterns: string[] };
  typology: string;
  typology_rationale: string;
  kyc_mismatch: { observed: string; declared: string; assessment: string };
  citations: { clause_id: string; quote: string; supports: string }[];
  recommendation: "escalate" | "close" | "needs_more_info";
  mule_hold_suggested: boolean;
  confidence: "low" | "medium" | "high";
  confidence_score: number;
  evidence_refs: string[];
}

export function reportBody(detail: CaseDetail): ReportBody | null {
  return detail.report ? (detail.report.body as unknown as ReportBody) : null;
}

/** A step pushed over SSE while the investigation runs (fraudlens/agent/loop.py, type "step"). */
export interface LiveStep {
  step: number;
  tool: string;
  latency_ms: number;
  provider: string | null;
  model: string | null;
  is_error: boolean;
}
