import type { Schemas } from "../lib/api";

/** A case ready for an analyst's decision, shaped like GET /cases/{id}. */
export function caseDetail(over: Partial<Schemas["CaseDetail"]> = {}): Schemas["CaseDetail"] {
  return {
    case: { id: 42, alert_id: 7, status: "report_ready", version: 3, as_of: "2022-09-08T19:13:00Z",
      subject_account_key: "8000ABC10", updated_at: "2022-09-08T19:20:00Z", report_id: 11 },
    alert: { id: 7, transaction_id: "TX-0007", ts: "2022-09-08T19:13:00Z", score: 0.97, rule_ids: ["R1", "R3"] },
    report: {
      id: 11, valid: true, errors: [], prompt_version: "p1", provider: "gemini", model: "gemini-2.5-flash",
      created_at: "2022-09-08T19:17:00Z",
      body: {
        summary: "ACC-7F3A received 14 small credits and forwarded them to ACC-91D2 within an hour.",
        timeline: [
          { ts: "2022-09-09T09:05:00", event: "14 credits into ACC-7F3A", evidence_ref: "tx:summary" },
          { ts: "2022-09-09T10:15:00", event: "ACC-7F3A sends 9,800 USD to ACC-91D2", evidence_ref: "tx:T-1" },
        ],
        network: { nodes: ["ACC-7F3A", "ACC-91D2"], edges: [["ACC-7F3A", "ACC-91D2"]], highlighted_patterns: ["FAN-IN"] },
        typology: "FAN-IN",
        typology_rationale: "Many small inbound credits gathered then moved on.",
        kyc_mismatch: { observed: "turnover 40x declared", declared: "B1 band", assessment: "inconsistent with profile" },
        citations: [{ clause_id: "PMLR2005:R8(2)", quote: "furnish the information promptly", supports: "STR timing" }],
        recommendation: "escalate",
        mule_hold_suggested: false,
        confidence: "high",
        confidence_score: 0.8,
        evidence_refs: ["tx:T-1"],
      },
    },
    report_count: 1,
    tool_trace: [
      { step: 2, tool: "get_transactions", args: { account: "ACC-7F3A", hours: 72 }, result_summary: { is_error: false, bytes: 900 },
        latency_ms: 1200, provider: "gemini", model: "gemini-2.5-flash", created_at: "2022-09-08T19:15:02Z" },
      { step: 1, tool: "get_account_profile", args: { account: "ACC-7F3A" }, result_summary: { is_error: false, bytes: 300 },
        latency_ms: 600, provider: "gemini", model: "gemini-2.5-flash", created_at: "2022-09-08T19:15:00Z" },
    ],
    decisions: [],
    str_id: null,
    str_status: null,
    pseudonyms: { "ACC-7F3A": "8000ABC10", "ACC-91D2": "8000XYZ20" },
    graph: {
      nodes: [{ id: "ACC-7F3A", account_key: "8000ABC10", subject: true }, { id: "ACC-91D2", account_key: "8000XYZ20", subject: false }],
      edges: [{ source: "ACC-7F3A", target: "ACC-91D2" }],
      highlighted_patterns: ["FAN-IN"],
    },
    clauses: { "PMLR2005:R8(2)": { doc_title: "PML (Maintenance of Records) Rules, 2005", doc_date: "2005-07-01",
      clause_no: "8(2)", heading: "", status: "current" } },
    ...over,
  };
}
