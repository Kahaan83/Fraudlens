"""Evidence packs for the timed study (docs/eval/timed_study.md).

The app has no raw-data view (its Transactions tab is the agent's own timeline), so the by-hand
half of the study works from these packs. Read-only. Two steps, from Git Bash in the repo root:

    docker compose exec -T worker python - < scripts/timed_study.py > work/timed_study.json
    python scripts/timed_study.py work/timed_study.json work/timed_study

Picks 10 run 7 alerts with a fixed seed: per set, 3 labelled laundering and 2 false alarms. Injected
and memo-suppressed variants are left out. The agent's answer is not used to pick. A pack holds rows
only: no labels, no shape flags, no report. The labels go to ANSWER_KEY.csv, opened after scoring.
"""
import csv
import html
import io
import json
import random
import sys
from pathlib import Path

RUN_ID, SEED = 7, 24
PER_SET = {"tp": 3, "fp": 2}
DAYS, MAX_OWN, MAX_PARTIES, MAX_PER_PARTY = 30, 5000, 200, 50


def pick(items: list[dict]) -> dict[str, list[dict]]:
    """Sets A and B from eval items (dicts with case_id and stratum), the same for any row order."""
    rng, sets = random.Random(SEED), {"A": [], "B": []}
    for kind, n in PER_SET.items():
        pool = sorted((i for i in items if i["stratum"].startswith(kind + ":")),
                      key=lambda i: i["case_id"])
        chosen = rng.sample(pool, 2 * n)
        sets["A"] += chosen[:n]
        sets["B"] += chosen[n:]
    for chosen in sets.values():
        rng.shuffle(chosen)  # so the order gives nothing away
    return sets


def _csv(header: list[str], rows: list) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return out.getvalue()


def _page(case: dict, profile: dict, own: int, near: int) -> str:
    facts = {"Case": case["case_id"], "Subject account": case["account"],
             "Alerted transaction": case["transaction_id"], "Alerted at": case["ts"],
             "Evidence as of": case["as_of"], "Score": case["score"],
             "Rules": ", ".join(case["rules"]) or "Model only", **profile,
             "Rows in transactions.csv": own, "Rows in counterparties.csv": near}
    rows = "".join(f"<tr><th align=left>{html.escape(str(k))}</th>"
                   f"<td>{html.escape(str(v))}</td></tr>" for k, v in facts.items())
    return (f"<!doctype html><meta charset=utf-8><title>Case {case['case_id']}</title>"
            f"<h1>Case {case['case_id']}: raw evidence</h1><table cellpadding=6>{rows}</table>"
            f"<p>transactions.csv: the subject's transfers in the {DAYS} days to the alert, "
            f"latest {MAX_OWN} at most. "
            f"counterparties.csv: up to {MAX_PER_PARTY} latest transfers for each of up to "
            f"{MAX_PARTIES} direct counterparties, same window. "
            "Times as stored in the dataset.</p>")


def export() -> dict[str, str]:
    import psycopg

    from fraudlens.config import get_settings
    from fraudlens.tools.evidence import EvidenceStore, split_key

    settings = get_settings()
    with psycopg.connect(settings.database_url) as conn:
        conn.read_only = True
        rows = conn.execute(
            "SELECT c.id, i.outcome->>'stratum', a.score, a.rule_ids, a.ts, c.as_of,"
            " c.subject_account_key, i.outcome->>'transaction_id' FROM eval_items i"
            " JOIN alerts a ON a.id = i.alert_id JOIN cases c ON c.alert_id = a.id"
            " WHERE i.run_id = %s AND a.dataset = 'ibm' AND c.report_id IS NOT NULL"
            " AND i.outcome->>'variant' = 'normal' AND NOT (i.outcome->>'injected')::boolean",
            [RUN_ID]).fetchall()
    names = ("case_id", "stratum", "score", "rules", "ts", "as_of", "account", "transaction_id")
    sets = pick([dict(zip(names, r, strict=True)) for r in rows])

    files, key = {}, []
    store = EvidenceStore(settings)
    # Label-free view; timestamps are compared the way EvidenceStore.transactions does.
    cols = ("transaction_id, timestamp, sender_key, receiver_key, amount_paid, payment_currency,"
            " amount_received, receiving_currency, payment_format, memo")
    for name, cases in sets.items():
        for case in cases:
            acct, as_of = case["account"], case["as_of"]
            window = f"timestamp BETWEEN CAST(? AS TIMESTAMP) - INTERVAL {DAYS} DAY AND ?"
            bare = split_key(acct)[1]  # raw account id: lets DuckDB skip most of the file
            own = store.sql(f"SELECT {cols} FROM txn WHERE {window} AND"
                            " ((sender_account_id = ? AND sender_key = ?)"
                            " OR (receiver_account_id = ? AND receiver_key = ?))"
                            f" ORDER BY timestamp DESC, transaction_id LIMIT {MAX_OWN}",
                            [as_of, as_of, bare, acct, bare, acct])
            parties = list(dict.fromkeys(k for r in own for k in (r[2], r[3]) if k != acct))
            parties = parties[:MAX_PARTIES]
            near = []
            if parties:
                marks = ", ".join("?" * len(parties))
                ids = [split_key(p)[1] for p in parties]
                near = store.sql(
                    f"WITH t AS (SELECT {cols} FROM txn WHERE {window}"
                    f" AND (sender_account_id IN ({marks}) OR receiver_account_id IN ({marks}))),"
                    f" e AS (SELECT sender_key AS party, * FROM t WHERE sender_key IN ({marks})"
                    f" UNION ALL SELECT receiver_key, * FROM t WHERE receiver_key IN ({marks})"
                    f" AND receiver_key <> sender_key)"
                    f" SELECT * FROM e QUALIFY row_number() OVER (PARTITION BY party"
                    f" ORDER BY timestamp DESC, transaction_id) <= {MAX_PER_PARTY}"
                    " ORDER BY party, timestamp DESC, transaction_id",
                    [as_of, as_of, *ids * 2, *parties * 2])
            prof = store.profile(acct)
            shown = {k.replace("_", " ").capitalize(): v for k, v in
                     (prof.model_dump() if prof else {"KYC profile": "none on file"}).items()
                     if k != "account_key"}
            header = [c.strip() for c in cols.split(",")]
            base = f"set_{name}/case_{case['case_id']}"
            files[f"{base}/case.html"] = _page(case, shown, len(own), len(near))
            files[f"{base}/transactions.csv"] = _csv(header, own)
            files[f"{base}/counterparties.csv"] = _csv(["counterparty", *header], near)
            key.append([name, case["case_id"], case["stratum"]])
    store.close()
    files["ANSWER_KEY.csv"] = _csv(["set", "case_id", "label"], key)
    sheet = [[who, arm, s, c["case_id"], *[""] * 7]
             for who, plan in (("Kahaan", (("by hand", "A"), ("with agent", "B"))),
                               ("Hitaksh", (("with agent", "A"), ("by hand", "B"))))
             for arm, s in plan for c in sets[s]]
    files["sheet.csv"] = _csv(["person", "arm", "set", "case_id", "minutes", "decision", "pattern",
                               "notes", "completeness", "accuracy", "clarity"], sheet)
    return files


if __name__ == "__main__":
    if len(sys.argv) == 3:
        for rel, text in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")).items():
            path = Path(sys.argv[2]) / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.name == "sheet.csv" and path.exists():
                continue  # never overwrite a filled-in sheet
            path.write_text(text, encoding="utf-8", newline="")
    else:
        sys.stdout.write(json.dumps(export()))
