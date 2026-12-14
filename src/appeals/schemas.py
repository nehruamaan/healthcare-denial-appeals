"""Output schema shared by BOTH arms (same fields, same enums)."""
from __future__ import annotations
from typing import Literal, Optional
from pydantic import BaseModel, Field

Status = Literal["met", "not_met", "not_enough_information"]
Action = Literal["appeal_supported", "documentation_missing", "appeal_not_supported", "cannot_decide"]


class CriterionResult(BaseModel):
    criterion_id: str = Field(description="Criterion ID if one was provided; otherwise a short snake_case label you choose.")
    requirement: str = Field(description="The policy requirement in plain words.")
    status: Status
    chart_evidence: str = Field(description="Verbatim quote from the chart supporting the status; empty if none.")
    chart_id: str = Field(description="Chart item ID of the quote (e.g. D01.p2); empty if none.")
    policy_quote: str = Field(description="Verbatim quote (15 words or fewer) from the policy.")
    policy_page: int = Field(description="Policy page number of the quote.")


class AppealOutput(BaseModel):
    action: Action
    overall: Literal["met", "not_met", "not_enough_information"]
    criteria: list[CriterionResult]
    missing_documents: list[str] = Field(description="Documents or facts needed to decide, if any.")
    letter: str = Field(description="Draft appeal letter for physician review. Empty if action is cannot_decide or appeal_not_supported.")
    rationale: str = Field(description="Two to four sentences explaining the action.")
