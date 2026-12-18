const RULES: { term: string; text: string }[] = [
  {
    term: "Recommends, never decides",
    text: "The agent drafts the recommendation. Only an analyst can escalate or close a case.",
  },
  {
    term: "Clause-level citations",
    text: "Every claim cites a tool call or a clause of the PML Rules or RBI directions in force.",
  },
  {
    term: "Hash-chained audit log",
    text: "Each entry carries the hash of the one before, so an admin can verify the audit chain end to end.",
  },
  {
    term: "Four-eyes STR sign-off",
    text: "A reviewer signs off the draft STR, and never the analyst who approved the escalation.",
  },
  {
    term: "Pseudonymised account ids",
    text: "The model sees case-scoped ids such as ACC-BRLW, never the bank's account numbers.",
  },
];

/** What a bank's compliance team asks first, answered as the rules the app enforces. */
export function Guardrails() {
  return (
    <section className="pitch pitch-paper" aria-labelledby="guardrails">
      <div className="wrap pitch-wrap">
        <div className="pitch-head">
          <h2 id="guardrails">Guardrails your compliance team will ask about</h2>
          <p>Five rules hold on every case, in the app and in its API.</p>
        </div>
        <dl className="rules">
          {RULES.map((r) => (
            <div key={r.term}>
              <dt>{r.term}</dt>
              <dd>{r.text}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  );
}
