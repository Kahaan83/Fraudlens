"""STR draft built from an approved case report (spec §5.8, §5.9).

The draft mirrors the content of an FIU-IND Suspicious Transaction Report. It is a generated
document for a human Principal Officer to complete and file; it does not claim to be the
official format. Unlike everything the agent sees, it names the real accounts: the aliases in the
report are replaced with the account keys from the case's pseudonym map.
"""

from __future__ import annotations

import html
import re
from datetime import UTC, datetime

import psycopg
from pydantic import BaseModel

from fraudlens.agent.report_schema import CaseReport, Citation
from fraudlens.api.auth import User
from fraudlens.tools.masking import PREFIX

ALIAS_RE = re.compile(re.escape(PREFIX) + r"[A-Z2-7]{4,}")

FILING_TIMING = (
    "To be furnished to the Director, FIU-IND promptly once the Principal Officer is satisfied "
    "that the transaction is suspicious, as required by PML Rule 8(2) of the Prevention of Money-"
    "laundering (Maintenance of Records) Rules, 2005, as amended by G.S.R. 745(E) dated "
    "17 October 2023."
)
DISCLAIMER = (
    "Generated draft that mirrors the content of an FIU-IND STR. Not an official format; the "
    "Principal Officer completes and files it."
)


class Party(BaseModel):
    name: str
    registration_no: str


class PrincipalOfficer(BaseModel):
    name: str
    designation: str
    contact: str


class SubjectAccount(BaseModel):
    account_key: str
    role: str  # "subject" or "linked"


class StrTransaction(BaseModel):
    reference: str
    ts: str
    description: str


class StrDraft(BaseModel):
    case_id: int
    alert_id: int
    report_id: int
    reporting_entity: Party
    principal_officer: PrincipalOfficer
    subject_accounts: list[SubjectAccount]
    transactions: list[StrTransaction]
    grounds_of_suspicion: str
    typology: str
    typology_rationale: str
    citations: list[Citation]
    filing_timing: str = FILING_TIMING
    prepared_by: str
    prepared_at: str
    source: str = "agent_report"  # or "analyst_edit": the analyst's edited body, not report_id's
    disclaimer: str = DISCLAIMER


def _alias_map(conn: psycopg.Connection, case_id: int) -> dict[str, str]:
    rows = conn.execute("SELECT alias, account_key FROM pseudonyms WHERE case_id = %s",
                        [case_id]).fetchall()
    return dict(rows)


def _named_aliases(report: CaseReport) -> set[str]:
    """Aliases the report names: network nodes plus any alias in its text fields."""
    texts = [report.summary, report.typology_rationale, report.kyc_mismatch.observed,
             report.kyc_mismatch.declared, report.kyc_mismatch.assessment,
             *(e.event for e in report.timeline), *(c.supports for c in report.citations)]
    found = set(report.network.nodes) | {n for edge in report.network.edges for n in edge}
    for text in texts:
        found.update(ALIAS_RE.findall(text))
    return found


def unmask(text: str, aliases: dict[str, str]) -> str:
    return ALIAS_RE.sub(lambda m: aliases.get(m.group(0), m.group(0)), text)


def current_report(conn: psycopg.Connection, case_id: int) -> tuple[int, dict, bool] | None:
    """The report the case's status rests on: cases.report_id, pinned by the run that finished.

    Falls back to the newest report only for cases from before the pin existed. A report written
    later by a discarded run is never picked while a pin is set.
    """
    return conn.execute(
        "SELECT r.id, r.body, r.valid FROM cases c JOIN reports r ON r.case_id = c.id"
        " WHERE c.id = %s AND (c.report_id IS NULL OR r.id = c.report_id)"
        " ORDER BY r.created_at DESC, r.id DESC LIMIT 1", [case_id]).fetchone()


def build_str(conn: psycopg.Connection, case_id: int, actor: User, *,
              report_body: dict | None = None) -> StrDraft:
    """The STR draft for a case, from ``report_body`` (an analyst's edit) or the latest report."""
    case = conn.execute(
        "SELECT c.alert_id, c.subject_account_key, a.transaction_id, a.ts, a.score, a.rule_ids"
        " FROM cases c JOIN alerts a ON a.id = c.alert_id WHERE c.id = %s", [case_id]).fetchone()
    if case is None:
        raise LookupError(f"unknown case {case_id}")
    alert_id, subject, tx_id, tx_ts, score, rule_ids = case
    current = current_report(conn, case_id)
    if current is None:
        raise LookupError(f"case {case_id} has no report")
    report_id, stored_body, valid = current
    if report_body is None and not valid:
        # The loop's needs_more_info placeholder: only an analyst's edit can turn it into an STR.
        raise ValueError(f"case {case_id}'s report is not valid: edit it or re-investigate")
    report = CaseReport.model_validate(report_body if report_body is not None else stored_body)
    aliases = _alias_map(conn, case_id)

    # Only accounts the report itself names go to FIU-IND, not every account a tool masked.
    named = _named_aliases(report)
    linked = sorted({aliases[a] for a in named if a in aliases} - {subject})
    accounts = [SubjectAccount(account_key=subject, role="subject")] if subject else []
    accounts += [SubjectAccount(account_key=key, role="linked") for key in linked]

    score_text = f"model score {score:.2f}" if score is not None else "no model score"
    rules_text = ", ".join(rule_ids) if rule_ids else "none"
    transactions = [StrTransaction(
        reference=tx_id, ts=tx_ts.isoformat(),
        description=f"Alerted transaction ({score_text}; rules {rules_text})")]
    transactions += [StrTransaction(reference=e.evidence_ref, ts=e.ts,
                                    description=unmask(e.event, aliases))
                     for e in report.timeline]

    timeline = "\n".join(f"- {e.ts}: {unmask(e.event, aliases)}" for e in report.timeline)
    grounds = unmask(report.summary, aliases)
    if timeline:
        grounds += "\n\nSequence of events:\n" + timeline
    kyc = report.kyc_mismatch
    if kyc.assessment:
        grounds += unmask(f"\n\nProfile: declared {kyc.declared}; observed {kyc.observed};"
                          f" {kyc.assessment}.", aliases)

    return StrDraft(
        case_id=case_id, alert_id=alert_id, report_id=report_id,
        reporting_entity=Party(name="[Reporting entity name]",
                               registration_no="[FIU-IND registration no.]"),
        principal_officer=PrincipalOfficer(name="[Principal Officer name]",
                                           designation="[Designation]",
                                           contact="[Email / phone]"),
        subject_accounts=accounts,
        transactions=transactions,
        grounds_of_suspicion=grounds,
        typology=report.typology,
        typology_rationale=unmask(report.typology_rationale, aliases),
        citations=[c.model_copy(update={"supports": unmask(c.supports, aliases)})
                   for c in report.citations],
        prepared_by=actor.email,
        prepared_at=datetime.now(UTC).isoformat(timespec="seconds"),
        source="analyst_edit" if report_body is not None else "agent_report",
    )


def _rows(cells: list[list[str]]) -> str:
    return "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in row) + "</tr>"
                   for row in cells)


def render_str_html(draft: StrDraft) -> str:
    """A printable HTML page for the draft. Every value is escaped."""
    e = html.escape
    grounds = "".join(f"<p>{e(p)}</p>" for p in draft.grounds_of_suspicion.split("\n\n"))
    grounds = grounds.replace("\n", "<br>")
    citations = "".join(
        f"<li><strong>{e(c.clause_id)}</strong>: &ldquo;{e(c.quote)}&rdquo; ({e(c.supports)})</li>"
        for c in draft.citations)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>STR draft, case {draft.case_id}</title>
<style>
body {{ font-family: system-ui, sans-serif; max-width: 52rem; margin: 2rem auto; color: #111; }}
table {{ border-collapse: collapse; width: 100%; }}
td, th {{ border: 1px solid #999; padding: .3rem .5rem; text-align: left; vertical-align: top; }}
.note {{ color: #555; font-size: .9rem; }}
</style></head><body>
<h1>Suspicious Transaction Report (draft)</h1>
<p class="note">{e(draft.disclaimer)}</p>
<p>Case {draft.case_id} &middot; alert {draft.alert_id} &middot; report {draft.report_id}
&middot; prepared by {e(draft.prepared_by)} at {e(draft.prepared_at)}</p>
<h2>Reporting entity</h2>
<table>{_rows([["Name", draft.reporting_entity.name],
               ["FIU-IND registration", draft.reporting_entity.registration_no],
               ["Principal Officer", draft.principal_officer.name],
               ["Designation", draft.principal_officer.designation],
               ["Contact", draft.principal_officer.contact]])}</table>
<h2>Accounts</h2>
<table><tr><th>Account</th><th>Role</th></tr>{_rows([[a.account_key, a.role]
                                                     for a in draft.subject_accounts])}</table>
<h2>Transactions</h2>
<table><tr><th>Reference</th><th>Time</th><th>Description</th></tr>{_rows(
    [[t.reference, t.ts, t.description] for t in draft.transactions])}</table>
<h2>Grounds of suspicion</h2>
{grounds}
<h2>Typology</h2>
<p><strong>{e(draft.typology)}</strong>: {e(draft.typology_rationale)}</p>
<h2>Regulatory basis</h2>
<ul>{citations}</ul>
<h2>Filing</h2>
<p>{e(draft.filing_timing)}</p>
</body></html>
"""
