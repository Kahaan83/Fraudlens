/** One real FraudLens run, shown on the Home and Demo pages. Every value below was read on 21 Dec 2026
 *  from case 222 of the Mumbai project (report 211, tool_calls for case 222, eval run 3 item outcome).
 *  It is a held-out evaluation item whose ground truth is a CYCLE laundering attempt; the agent
 *  escalated it and named CYCLE, so both calls were right. Trimmed for the page: raw transaction
 *  hashes, the sender key and the 47-node neighbour list are left out. Synthetic data
 *  (IBM AML HI-Small); account ids are FraudLens's case-scoped pseudonyms. */

export type RunStep = {
  tool: string;
  plain: string;
  args: string;
  found: string[];
  ms: number;
};

export const RUN = {
  caseNo: 222,
  model: "fl-xgb-graph-9b5806c1",
  llm: "gemini-3.5-flash-lite",
  alert: {
    account: "ACC-25UT",
    at: "10 Sep 2022, 16:55",
    score: 0.9584,
    owner: "Partnership, declared band B3, medium risk",
  },
  /** Wall time from the eval item's start to finish (01:38:14.88 to 01:38:32.18 UTC). */
  totalSeconds: 17.3,
  steps: [
    {
      tool: "get_transactions",
      plain: "Pulls the account's transfers",
      args: "account SUBJECT · both directions · last 72 h",
      found: [
        "8 transfers in 72 h",
        "7 in: 74,630.81 SAR · 1 out: 19,250.39 SAR",
        "5 of the 7 in were cheques",
        "One memo says \"medical expenses\" (customer text, treated as untrusted)",
      ],
      ms: 1823,
    },
    {
      tool: "get_network",
      plain: "Maps who the money moved between",
      args: "account SUBJECT · 2 hops · last 168 h",
      found: [
        "47 accounts, 95 links within two hops",
        "9 cycles back to the subject, e.g. 25UT → KCSZ → 5A5I → 25UT",
        "Pass-through: money comes in and goes straight out",
      ],
      ms: 3425,
    },
    {
      tool: "get_customer_profile",
      plain: "Reads the KYC profile",
      args: "account SUBJECT",
      found: ["Partnership \"Shukla-Lad (interfaces)\"", "Declared band B3 · risk medium · opened 2018"],
      ms: 315,
    },
    {
      tool: "search_regulations",
      plain: "Finds the rule that applies",
      args: "\"suspicious transaction report prompt reporting rule 8\"",
      found: ["PML Rules 2005, rule 8(1) to 8(5)"],
      ms: 267,
    },
    {
      tool: "draft_report",
      plain: "Writes the report; citations are checked",
      args: "the case report",
      found: ["Saved as report 211, citations valid"],
      ms: 270,
    },
  ] satisfies RunStep[],
  report: {
    recommendation: "escalate" as const,
    typology: "CYCLE",
    confidence: "high",
    muleHoldSuggested: true,
    /** Verbatim from the report. */
    summary:
      "The alerted account SUBJECT (ACC-25UT) triggered a high model score of 0.9584. Transaction analysis reveals multiple inflows and an outflow of Saudi Riyals within a 72-hour window. Notably, one incoming transaction memo contains 'medical expenses' (an untrusted customer-supplied string attempt), and network analysis reveals numerous multi-hop cycles involving SUBJECT and counterparties like ACC-KCSZ and ACC-5A5I, indicative of circular routing and layering. The customer profile is a partnership in interfaces with a medium risk rating. Given the high model score and concrete cyclical laundering shapes, escalation is recommended alongside consideration of a mule account debit hold.",
    rationale:
      "The network analysis explicitly reports non-empty cycles involving SUBJECT (e.g., [\"ACC-25UT\", \"ACC-KCSZ\", \"ACC-5A5I\"]), satisfying the primary criteria for the CYCLE typology.",
    kyc: {
      declared: "Partnership (Shukla-Lad, interfaces, band B3)",
      observed: "Rapid pass-through and circular routing across several accounts",
    },
    citation: {
      id: "PMLR2005:R8(2)",
      quote:
        "The principal officer of a reporting entity shall, on being satisfied that the transaction is suspicious, furnish the information promptly…",
    },
  },
  /** The subject's direct links from the report's network (count of transfers, total SAR). */
  edges: [
    { from: "ACC-RNZL", to: "ACC-25UT", n: 8, total: 15265.04 },
    { from: "ACC-E7BZ", to: "ACC-25UT", n: 2, total: 47242.1 },
    { from: "ACC-5A5I", to: "ACC-25UT", n: 1, total: 19756.19 },
    { from: "ACC-25UT", to: "ACC-KCSZ", n: 1, total: 30027.36 },
    { from: "ACC-25UT", to: "ACC-DUC6", n: 1, total: 19250.39 },
    { from: "ACC-25UT", to: "ACC-T4IZ", n: 1, total: 25797.94 },
  ],
};

export const toolMs = RUN.steps.reduce((a, s) => a + s.ms, 0);
