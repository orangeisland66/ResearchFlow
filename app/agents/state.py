from typing import TypedDict


class ResearchState(TypedDict, total=False):
    question: str
    plan: dict
    sources: list[dict]
    analysis: str
    analysis_notes: list[str]
    verification: dict
    report: str
    rounds: int
    query_expansion: dict
