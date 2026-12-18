/** The demo case the landing page tells. Every value was read from case 1 of the Mumbai project
 *  (read-only), see `source`. Nothing here is invented; Task 11.3 writes the final beat copy. */
export type StoryCase = {
  caseNo: string;
  account: string;
  amount: { value: number; currency: string };
  hops: number;
  score: number;
  typology: string;
  recommendation: "escalate" | "close";
  steps: { tool: string; seconds: number }[];
  citations: string[];
  deciderInitials: string;
  source: string;
};

export const STORY: StoryCase = {
  caseNo: "1",
  account: "ACC-BRLW",
  amount: { value: 15362.86, currency: "US Dollar" },
  hops: 2,
  score: 0.985456,
  typology: "FAN-OUT",
  recommendation: "escalate",
  steps: [
    { tool: "get_transactions", seconds: 2.988 },
    { tool: "get_network", seconds: 3.927 },
    { tool: "get_customer_profile", seconds: 2.039 },
    { tool: "search_regulations", seconds: 2.276 },
    { tool: "search_regulations", seconds: 1.788 },
    { tool: "draft_report", seconds: 0.613 },
  ],
  citations: ["PMLR2005:R8(2)"],
  // The demo decider's initials, illustrating the human sign-off (spec 5.2). Not a value from case 1:
  // no decision is recorded on it.
  deciderInitials: "KS",
  source:
    "case 1 (alert 25), investigated 16 Dec 2026, read from the Mumbai project on 18 Dec 2026. " +
    "Amount is the alert's transaction; hops is the get_network call's setting; call times are the recorded latencies. " +
    "Synthetic data (IBM AML HI-Small), pseudonymised account ids.",
};

/** Placeholder sentences; Task 11.3 writes the final copy. */
export const BEATS: { id: "catch" | "investigate" | "report" | "decide"; title: string; body: string }[] = [
  { id: "catch", title: "The model flags a transaction", body: "A scored alert comes in and one flow stands out from the rest." },
  { id: "investigate", title: "The agent investigates", body: "It works through a series of tool calls, each one recorded with its time." },
  { id: "report", title: "It writes up a cited report", body: "Every claim in the report points to a tool call or a regulation clause." },
  { id: "decide", title: "A person decides", body: "The agent recommends. A named analyst makes the decision." },
];
