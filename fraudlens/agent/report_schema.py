"""The case report the agent drafts (spec §5.7, Task 3.5).

`CaseReport.model_json_schema()` is the `report` argument's schema on the `draft_report` tool.
Citations use `fraudlens.corpus.citations.Citation`; `draft_report` checks them against the
regulation corpus before the report counts as valid.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from fraudlens.corpus.citations import Citation

Typology = Literal[
    "FAN-OUT", "FAN-IN", "GATHER-SCATTER", "SCATTER-GATHER", "CYCLE", "RANDOM", "BIPARTITE",
    "STACK", "NONE", "UNCLEAR",
]
Recommendation = Literal["escalate", "close", "needs_more_info"]


class TimelineEvent(BaseModel):
    ts: str
    event: str
    evidence_ref: str


class NetworkView(BaseModel):
    nodes: list[str]
    edges: list[list[str]]
    highlighted_patterns: list[str]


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


__all__ = ["CaseReport", "Citation", "KycMismatch", "NetworkView", "Recommendation",
           "TimelineEvent", "Typology"]
