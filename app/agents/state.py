from typing import TypedDict


class ResearchState(TypedDict, total=False):
    question: str
    plan: dict
    sources: list[dict]
    evidence_pool: list[list]
    evidence_selection: dict
    vision_cache: dict
    vision_review: dict
    analysis: str
    analysis_notes: list[str]
    verification: dict
    report: str
    rounds: int
    query_expansion: dict
