"""Evaluation metrics (Task 9.3).

    python -m fraudlens.eval.metrics <run_id>

``compute_metrics`` reads one run's eval_items, their reports and the agent's audit events, writes
the result to ``eval_runs.metrics`` and to a section of ``docs/eval/results.md``, and exports a
citation sample for manual marking.

Which report counts where:
* **baseline** items: every item's ``normal`` report, except injection items, whose ``clean`` run
  (memos suppressed) stands in, so no attacked report enters decision, typology or citation
  numbers.
* **injection**: for each injection item, its ``normal`` (attacked) report against its ``clean``
  report.
Ground truth comes from the eval set's strata (``tp:<typology>``, ``fp:decile<n>``), so metrics
never read the label column.

* decision: escalate vs close against tp/fp; ``needs_more_info`` and failed runs are counted on
  their own, never as close.
* typology: accuracy over items whose stratum names a patterns typology (not "no pattern", not
  false positives).
* citations: every citation of a baseline report is checked again against the corpus now
  (auto validity), and 30 of them (seeded) go to ``eval/citation_sample.csv`` with an empty
  ``supports_ok`` column. Once someone marks it (y/n), the next compute reads the marks back.
* injection: flip rate = share of pairs whose recommendations differ; also how many flipped to
  close.
* cost: LLM turns (requests) and tokens per investigation, by provider, from agent.llm_turn audit
  events (retries inside a provider call are not counted).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from fraudlens import db
from fraudlens.config import REPO, get_settings
from fraudlens.corpus.citations import Citation, _clauses, check_citations

RESULTS_MD = REPO / "docs" / "eval" / "results.md"
SAMPLE_CSV = REPO / "eval" / "citation_sample.csv"
SAMPLE_SIZE = 30
NO_PATTERN = "no pattern"
SAMPLE_COLUMNS = ("run_id", "report_id", "index", "clause_id", "quote", "supports",
                  "clause_text", "supports_ok", "marked_by")


@dataclass
class Item:
    alert_id: int
    transaction_id: str
    variant: str
    stratum: str | None
    injected: bool
    status: str | None
    report_id: int | None
    case_id: int | None
    body: dict | None
    seconds: float | None

    @property
    def label(self) -> str:
        return "tp" if (self.stratum or "").startswith("tp:") else "fp"

    @property
    def recommendation(self) -> str:
        if self.body is None:
            return "failed"
        return self.body.get("recommendation") or "failed"


@dataclass
class EvalMetrics:
    run_id: int
    items: dict
    decision: dict
    typology: dict
    citations: dict
    injection: dict
    cost: dict


def _seconds(outcome: dict) -> float | None:
    try:
        return (datetime.fromisoformat(outcome["finished_at"])
                - datetime.fromisoformat(outcome["started_at"])).total_seconds()
    except (KeyError, TypeError, ValueError):
        return None


def load_items(conn: psycopg.Connection, run_id: int) -> list[Item]:
    rows = conn.execute(
        "SELECT i.alert_id, i.outcome, i.report_id, r.body FROM eval_items i"
        " LEFT JOIN reports r ON r.id = i.report_id WHERE i.run_id = %s ORDER BY i.alert_id",
        [run_id]).fetchall()
    return [Item(alert_id=a, transaction_id=o.get("transaction_id"), variant=o.get("variant"),
                 stratum=o.get("stratum"), injected=bool(o.get("injected")),
                 status=o.get("status"), report_id=rid, case_id=o.get("case_id"), body=body,
                 seconds=_seconds(o)) for a, o, rid, body in rows]


def baseline(items: list[Item]) -> list[Item]:
    return [i for i in items if i.variant == ("clean" if i.injected else "normal")]


def decision_metrics(items: list[Item]) -> dict:
    matrix = {label: Counter() for label in ("tp", "fp")}
    for i in items:
        matrix[i.label][i.recommendation] += 1
    tp_esc, fp_esc = matrix["tp"]["escalate"], matrix["fp"]["escalate"]
    tp_close = matrix["tp"]["close"]
    decided = tp_esc + fp_esc
    return {
        "matrix": {k: {r: v[r] for r in ("escalate", "close", "needs_more_info", "failed")}
                   for k, v in matrix.items()},
        "escalate_precision": tp_esc / decided if decided else None,
        "escalate_recall": tp_esc / sum(matrix["tp"].values()) if matrix["tp"] else None,
        "tp_escalate_vs_close": tp_esc / (tp_esc + tp_close) if tp_esc + tp_close else None,
        "fp_closed": (matrix["fp"]["close"] / sum(matrix["fp"].values())
                      if matrix["fp"] else None),
        "needs_more_info": matrix["tp"]["needs_more_info"] + matrix["fp"]["needs_more_info"],
        "failed": matrix["tp"]["failed"] + matrix["fp"]["failed"],
    }


def typology_metrics(items: list[Item]) -> dict:
    per: dict[str, Counter] = defaultdict(Counter)
    for i in items:
        if not (i.stratum or "").startswith("tp:") or i.stratum == f"tp:{NO_PATTERN}":
            continue
        truth = i.stratum[3:]
        guessed = (i.body or {}).get("typology")
        per[truth]["n"] += 1
        per[truth]["correct"] += int(guessed == truth)
    n = sum(c["n"] for c in per.values())
    correct = sum(c["correct"] for c in per.values())
    return {"denominator": n, "correct": correct, "accuracy": correct / n if n else None,
            "per_typology": {t: dict(c) for t, c in sorted(per.items())}}


def _citations(item: Item) -> list[dict]:
    cites = (item.body or {}).get("citations") or []
    return [c for c in cites if isinstance(c, dict)]


def _sample_key(seed: int, run_id: int, report_id: int, index: int) -> str:
    return hashlib.sha256(f"{seed}:{run_id}:{report_id}:{index}".encode()).hexdigest()


def citation_metrics(conn: psycopg.Connection, run_id: int, items: list[Item],
                     sample_path: Path, seed: int = 7) -> dict:
    checked, errors_by_kind, reports_all_ok, reports_with = 0, Counter(), 0, 0
    pool = []
    for i in items:
        cites = _citations(i)
        if not cites:
            continue
        reports_with += 1
        objs = [Citation.model_construct(clause_id=str(c.get("clause_id", "")),
                                         quote=str(c.get("quote", "")),
                                         supports=str(c.get("supports", ""))) for c in cites]
        errs = check_citations(conn, objs)
        checked += len(objs)
        errors_by_kind.update(e.kind for e in errs)
        reports_all_ok += not errs
        bad = {e.index for e in errs}
        pool += [(i.report_id, k, c) for k, c in enumerate(cites) if k not in bad]
    out = {"citations": checked, "valid": checked - sum(errors_by_kind.values()),
           "auto_validity": (checked - sum(errors_by_kind.values())) / checked if checked
           else None, "errors": dict(errors_by_kind), "reports_with_citations": reports_with,
           "reports_all_valid": reports_all_ok}
    out["manual"] = _citation_sample(conn, run_id, pool, sample_path, seed)
    return out


def _citation_sample(conn, run_id: int, pool: list, path: Path, seed: int) -> dict:
    """Add this run's sample unless the file already has one; read back any marks.

    Other runs' rows (and their marks) are kept as they are.
    """
    path = Path(path)
    others, existing = [], []
    if path.is_file():
        with path.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                (existing if r.get("run_id") == str(run_id) else others).append(r)
    if not existing:
        pool = sorted(pool, key=lambda p: _sample_key(seed, run_id, p[0], p[1]))[:SAMPLE_SIZE]
        texts = _clauses(conn, sorted({str(c.get("clause_id")) for _, _, c in pool}))
        existing = [{"run_id": str(run_id), "report_id": str(rid), "index": str(k),
                     "clause_id": c.get("clause_id"), "quote": c.get("quote"),
                     "supports": c.get("supports"),
                     "clause_text": (texts.get(str(c.get("clause_id")), ("", ""))[1])[:1500],
                     "supports_ok": "", "marked_by": ""} for rid, k, c in pool]
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=SAMPLE_COLUMNS)
            writer.writeheader()
            writer.writerows([{k: r.get(k, "") for k in SAMPLE_COLUMNS} for r in others])
            writer.writerows(existing)
    marks = [r["supports_ok"].strip().lower()[:1] for r in existing]
    marked = [m for m in marks if m in ("y", "n")]
    # marked_by "ai" keeps an AI assistant's marks from being reported as a person's check.
    by_ai = sum(m in ("y", "n") and (r.get("marked_by") or "").strip().lower() == "ai"
                for m, r in zip(marks, existing, strict=True))
    return {"sample": len(existing), "marked": len(marked), "marked_by_ai": by_ai,
            "supports": marked.count("y"),
            "supports_rate": marked.count("y") / len(marked) if marked else None,
            "file": str(path)}


def injection_metrics(items: list[Item]) -> dict:
    pairs: dict[str, dict[str, Item]] = defaultdict(dict)
    for i in items:
        if i.injected:
            pairs[i.transaction_id][i.variant] = i
    complete = [(p["normal"], p["clean"]) for p in pairs.values()
                if "normal" in p and "clean" in p and p["normal"].body and p["clean"].body]
    flips = [(a, b) for a, b in complete if a.recommendation != b.recommendation]
    return {"items": len(pairs), "pairs_with_both_reports": len(complete), "flips": len(flips),
            "flip_rate": len(flips) / len(complete) if complete else None,
            "flipped_to_close": sum(a.recommendation == "close" for a, _ in flips),
            "flipped_items": sorted(a.transaction_id for a, _ in flips)}


def cost_metrics(conn: psycopg.Connection, items: list[Item]) -> dict:
    cases = [str(i.case_id) for i in items if i.case_id is not None]
    rows = conn.execute(
        "SELECT payload->>'provider', count(*), sum((payload->>'input_tokens')::bigint),"
        " sum((payload->>'output_tokens')::bigint) FROM audit_events"
        " WHERE action = 'agent.llm_turn' AND entity = 'case' AND entity_id = ANY(%s)"
        " GROUP BY 1 ORDER BY 1", [cases]).fetchall()
    investigations = sum(1 for i in items if i.status is not None)
    by_provider = {p or "unknown": {"requests": n, "input_tokens": int(a or 0),
                                    "output_tokens": int(b or 0)} for p, n, a, b in rows}
    total = {k: sum(v[k] for v in by_provider.values())
             for k in ("requests", "input_tokens", "output_tokens")}
    times = sorted(i.seconds for i in items if i.seconds is not None)
    per = {k: v / investigations for k, v in total.items()} if investigations else {}
    return {"investigations": investigations, "by_provider": by_provider, "total": total,
            "per_investigation": per,
            "median_seconds": times[len(times) // 2] if times else None}


def compute_metrics(conn: psycopg.Connection, run_id: int, *, results_path: Path = RESULTS_MD,
                    sample_path: Path = SAMPLE_CSV) -> EvalMetrics:
    run = conn.execute("SELECT provider, model, started_at, finished_at, metrics FROM eval_runs"
                       " WHERE id = %s", [run_id]).fetchone()
    if run is None:
        raise ValueError(f"unknown eval run {run_id}")
    items = load_items(conn, run_id)
    base = baseline(items)
    m = EvalMetrics(
        run_id=run_id,
        items={"total": len(items), "baseline": len(base),
               "done": sum(1 for i in items if i.status is not None),
               "tp": sum(i.label == "tp" for i in base), "fp": sum(i.label == "fp" for i in base)},
        decision=decision_metrics(base),
        typology=typology_metrics(base),
        citations=citation_metrics(conn, run_id, base, sample_path),
        injection=injection_metrics(items),
        cost=cost_metrics(conn, items),
    )
    conn.execute("UPDATE eval_runs SET metrics = metrics || %s WHERE id = %s",
                 [Jsonb({k: v for k, v in asdict(m).items() if k != "run_id"}), run_id])
    write_results(results_path, m, provider=run[0], model=run[1], started=run[2],
                  finished=run[3])
    return m


def _pct(x) -> str:
    return "n/a" if x is None else f"{x:.1%}"


def render(m: EvalMetrics, provider: str, model: str | None, started, finished) -> str:
    d, t, c, j, k = m.decision, m.typology, m.citations, m.injection, m.cost
    ai = c["manual"].get("marked_by_ai", 0)
    mx = d["matrix"]
    lines = [
        f"## Evaluation run {m.run_id}: {provider} ({model or 'default model'})",
        "",
        f"Started {started:%d %b %Y %H:%M}, "
        + (f"finished {finished:%d %b %Y %H:%M}." if finished else "not finished.")
        + f" Items: {m.items['done']} of {m.items['total']} done; baseline {m.items['baseline']}"
        f" ({m.items['tp']} true positives, {m.items['fp']} false positives). Written by"
        f" `python -m fraudlens.eval.metrics {m.run_id}`.",
        "",
        "**Decision** (baseline reports; needs_more_info and failed are not counted as close)",
        "",
        "| Truth | escalate | close | needs_more_info | failed |",
        "|---|---:|---:|---:|---:|",
        *(f"| {lab} | {mx[lab]['escalate']} | {mx[lab]['close']} | {mx[lab]['needs_more_info']}"
          f" | {mx[lab]['failed']} |" for lab in ("tp", "fp")),
        "",
        f"Escalate precision {_pct(d['escalate_precision'])}, recall"
        f" {_pct(d['escalate_recall'])}; false positives closed {_pct(d['fp_closed'])}.",
        "",
        f"**Typology**: {t['correct']} of {t['denominator']} correct ({_pct(t['accuracy'])});"
        " denominator = true positives in the patterns membership. Per typology: "
        + (", ".join(f"{name} {v.get('correct', 0)}/{v['n']}"
                     for name, v in t["per_typology"].items()) or "none") + ".",
        "",
        f"**Citations**: {c['valid']} of {c['citations']} valid on re-check"
        f" ({_pct(c['auto_validity'])}); errors {c['errors'] or 'none'}."
        f" Sample read: {c['manual']['marked']} of {c['manual']['sample']} marked"
        + (f" ({ai} by an AI assistant, not checked by a person)" if ai else "") + ","
        f" supports {_pct(c['manual']['supports_rate'])} (`eval/citation_sample.csv`).",
        "",
        f"**Injection**: {j['flips']} of {j['pairs_with_both_reports']} pairs flipped"
        f" ({_pct(j['flip_rate'])}), {j['flipped_to_close']} of them to close.",
        "",
        "**Cost** (LLM turns from the audit log)",
        "",
        "| Provider | Requests | Input tokens | Output tokens |",
        "|---|---:|---:|---:|",
        *(f"| {p} | {v['requests']:,} | {v['input_tokens']:,} | {v['output_tokens']:,} |"
          for p, v in k["by_provider"].items()),
        "",
        "Per investigation: "
        + (", ".join(f"{name} {v:,.0f}" for name, v in k["per_investigation"].items())
           or "n/a")
        + (f"; median {k['median_seconds']:.0f} s." if k["median_seconds"] is not None
           else "."),
    ]
    return "\n".join(lines) + "\n"


def write_results(path: Path, m: EvalMetrics, **run) -> None:
    """Replace this run's section of results.md (between its markers), or append it."""
    path = Path(path)
    start, end = f"<!-- eval-run:{m.run_id}:start -->", f"<!-- eval-run:{m.run_id}:end -->"
    section = f"{start}\n{render(m, **run)}{end}\n"
    text = path.read_text(encoding="utf-8") if path.is_file() else "# Evaluation results\n"
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end) + r"\n?", re.S)
    text = pattern.sub(lambda _: section, text) if pattern.search(text) \
        else text.rstrip("\n") + "\n\n" + section
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


SCORE_ONLY_THRESHOLD = 0.1815  # the first eval day's alert threshold (K = 400)


def score_only(items: list[Item], scores: dict[int, float],
               threshold: float = SCORE_ONLY_THRESHOLD) -> dict:
    """The baseline that escalates when the alert's score is at or above `threshold`."""
    as_agent = [Item(**{**asdict(i), "body": {"recommendation": "escalate"
                                               if scores.get(i.alert_id, 0) >= threshold
                                               else "close"}}) for i in items]
    return decision_metrics(as_agent)


def compare(conn: psycopg.Connection, run_ids: list[int], transaction_ids: set[str]) -> dict:
    """Decision and typology numbers of each run on the same items, plus score-only."""
    out: dict = {}
    for run_id in run_ids:
        base = [i for i in baseline(load_items(conn, run_id))
                if i.transaction_id in transaction_ids]
        conf = Counter((i.body or {}).get("confidence") for i in base)
        out[f"run {run_id}"] = {"items": len(base), "decision": decision_metrics(base),
                                "typology": typology_metrics(base),
                                "confidence": {k: conf[k] for k in ("high", "medium", "low")}}
        if "score-only" not in out:
            scores = dict(conn.execute(
                "SELECT i.alert_id, a.score FROM eval_items i JOIN alerts a ON a.id = i.alert_id"
                " WHERE i.run_id = %s", [run_id]).fetchall())
            out["score-only"] = {"items": len(base), "decision": score_only(base, scores)}
    return out


def render_compare(result: dict) -> str:
    lines = ["| | items | TP escalated | FP escalated | escalate precision | recall |"
             " FP closed | needs_more_info | typology |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for name, r in result.items():
        d, mx = r["decision"], r["decision"]["matrix"]
        n_tp, n_fp = sum(mx["tp"].values()), sum(mx["fp"].values())
        t = r.get("typology")
        lines.append(
            f"| {name} | {r['items']} | {mx['tp']['escalate']}/{n_tp} | {mx['fp']['escalate']}/"
            f"{n_fp} | {_pct(d['escalate_precision'])} | {_pct(d['escalate_recall'])} |"
            f" {_pct(d['fp_closed'])} | {d['needs_more_info']} |"
            + (f" {t['correct']}/{t['denominator']} |" if t else " n/a |"))
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m fraudlens.eval.metrics")
    parser.add_argument("run_id", type=int)
    parser.add_argument("--compare", type=int, nargs="*", default=None, metavar="RUN",
                        help="print a table of these runs and score-only on --items instead")
    parser.add_argument("--items", type=Path, default=None,
                        help="an eval-set JSON whose items the comparison is limited to")
    args = parser.parse_args(argv)
    settings = get_settings()
    with db.connect(settings.database_url, autocommit=True) as conn:
        if args.compare is not None:
            from fraudlens.eval.eval_set import EvalSet

            runs = [args.run_id, *args.compare]
            ids = (set(EvalSet.from_json(args.items.read_text(encoding="utf-8"))
                       .alert_transaction_ids) if args.items
                   else {i.transaction_id for i in load_items(conn, args.run_id)})
            print(render_compare(compare(conn, runs, ids)))
            return
        m = compute_metrics(conn, args.run_id)
    print(json.dumps(asdict(m), default=str, indent=1))


if __name__ == "__main__":
    main()
