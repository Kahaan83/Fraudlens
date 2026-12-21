"""The case report the agent drafts (spec §5.7, Task 3.5).

`CaseReport.model_json_schema()` is the `report` argument's schema on the `draft_report` tool.
Citations use `fraudlens.corpus.citations.Citation`; `draft_report` checks them against the
regulation corpus before the report counts as valid.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from fraudlens.corpus.citations import Citation

# IBM's eight patterns, then the Indian dataset's two (P13: added, so stored reports still
# validate).
Typology = Literal[
    "FAN-OUT", "FAN-IN", "GATHER-SCATTER", "SCATTER-GATHER", "CYCLE", "RANDOM", "BIPARTITE",
    "STACK", "NONE", "UNCLEAR", "MULE", "STRUCTURING",
]
Recommendation = Literal["escalate", "close", "needs_more_info"]


class TimelineEvent(BaseModel):
    ts: str
    event: str
    evidence_ref: str


_ALIAS = re.compile(r"SUBJECT|ACC-[A-Z0-9]+")


class NetworkView(BaseModel):
    """Aliases and [src, dst, ...] edges. get_network's own shapes are accepted (nodes as
    [alias, hop], edges with numeric count and total, an edge written as "A -> B") and stored
    as strings."""

    nodes: list[str | list[str | int]]
    edges: list[list[str | int | float] | str]
    highlighted_patterns: list[str]

    @field_validator("nodes")
    @classmethod
    def _node_aliases(cls, value: list) -> list[str]:
        return [str(n[0]) if isinstance(n, list) and n else str(n) for n in value]

    @field_validator("edges")
    @classmethod
    def _edge_strings(cls, value: list) -> list[list[str]]:
        out = []
        for e in value:
            if isinstance(e, str):  # "ACC-1 -> SUBJECT (Euro, 3)": keep the two aliases
                e = _ALIAS.findall(e)[:2]
                if len(e) < 2:
                    raise ValueError("an edge is [src, dst, ...] with two account aliases")
            out.append([str(x) for x in e])
        return out


class KycMismatch(BaseModel):
    observed: str
    declared: str
    assessment: str


class CaseReport(BaseModel):
    summary: str
    timeline: list[TimelineEvent]
    network: NetworkView
    typology: Typology
    typology_rationale: str
    kyc_mismatch: KycMismatch
    citations: list[Citation]
    recommendation: Recommendation
    mule_hold_suggested: bool
    confidence: Literal["low", "medium", "high"]
    confidence_score: float = Field(ge=0, le=1)
    evidence_refs: list[str]

    @model_validator(mode="after")
    def _escalate_needs_citation(self) -> CaseReport:
        if self.recommendation == "escalate" and not self.citations:
            raise ValueError("escalate requires at least one citation")
        return self


def lift_nested_fields(report: object) -> object:
    """Move top-level report fields the model put inside `network` back to the top.

    Run 3 (21 Dec) lost 3 investigations to drafts with summary, timeline, typology,
    typology_rationale and recommendation inside `network`, repeated on every retry. A field
    already at the top level wins; anything else is left for validation to report.
    """
    if not isinstance(report, dict) or not isinstance(report.get("network"), dict):
        return report
    top = set(CaseReport.model_fields) - {"network"}
    stray = {k: v for k, v in report["network"].items() if k in top and k not in report}
    if not stray:
        return report
    network = {k: v for k, v in report["network"].items() if k not in stray}
    return {**report, **stray, "network": network}


__all__ = ["CaseReport", "Citation", "KycMismatch", "NetworkView", "Recommendation",
           "TimelineEvent", "Typology", "lift_nested_fields"]
