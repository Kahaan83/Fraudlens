/** The demo case the landing page tells. Every value was read from case 1 of the Mumbai project
 *  (read-only), see `source`. Nothing here is invented. */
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

/** The sign-off is a picture of the human step; case 1 has none recorded (PRODUCT.md: never invent). */
export const ILLUSTRATIVE = {
  decide: "The sign-off is illustrative: case 1 has no recorded decision. Its figures are case 1's.",
  phone: "Illustrative sign-off on case 1's figures.",
};

/** The four beats of the scroll story. The scene and the still frames show the same words. */
export const BEATS: { id: "catch" | "investigate" | "report" | "decide"; title: string; body: string }[] = [
  {
    id: "catch",
    title: "The model flags a transfer",
    body: `A detection model scores every transaction with features of the account's network. This one, out of ${STORY.account}, scores ${STORY.score.toFixed(4)}.`,
  },
  {
    id: "investigate",
    title: "The agent investigates the alert",
    body: "It pulls the account's transactions, maps its network two hops out, reads the KYC profile and searches the regulations. Six tool calls, each logged with its time.",
  },
  {
    id: "report",
    title: "It drafts a cited case report",
    body: `Each claim points to the tool call that found it or to the clause that applies. The pattern is a ${STORY.typology.toLowerCase()}, cited to ${STORY.citations.join(", ")}.`,
  },
  {
    id: "decide",
    title: "An analyst decides",
    body: "The agent recommends escalation. You decide, and the audit log records the decision under your name.",
  },
];

/** HI-Small writes currencies by name; the page shows the ISO code. */
const CURRENCY_CODES: Record<string, string> = {
  "US Dollar": "USD", Euro: "EUR", Rupee: "INR", "UK Pound": "GBP", Yuan: "CNY", Yen: "JPY",
  "Swiss Franc": "CHF", "Australian Dollar": "AUD", "Canadian Dollar": "CAD", "Mexican Peso": "MXN",
  "Brazil Real": "BRL", "Saudi Riyal": "SAR", Shekel: "ILS", Ruble: "RUB", Bitcoin: "BTC",
};

export function currencyCode(name: string): string {
  return CURRENCY_CODES[name] ?? name;
}

/** An amount with its currency code: "15,362.86 USD". */
export function money(value: number, currency: string): string {
  return `${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${currencyCode(currency)}`;
}

/** The figures the Results section may show. Detection AP is from docs/ml/model_card.md (primary_test,
 *  fl-xgb-graph-9b5806c1). `evalRun` stays null until P9 commits evaluation-run numbers with their
 *  denominators to docs/eval/results.md; alert 1's single recorded run is not one. */
export const RESULTS: {
  detectionAp: { value: number; split: string; model: string; source: string };
  evalRun: null;
} = {
  detectionAp: { value: 0.45, split: "primary_test", model: "fl-xgb-graph-9b5806c1", source: "docs/ml/model_card.md" },
  evalRun: null,
};
