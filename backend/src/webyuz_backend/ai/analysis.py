"""Structured output the AI model must return, and its post-validation.

The schema is sent to the API as a JSON Schema (structured outputs), so the
model cannot return free-form text. After parsing we still check everything
the model could get wrong on its own: references to findings that were not in
the input are dropped, and over-long texts are cut. The output contains only
words: no API operations, no entity IDs to act on. Applying anything stays a
human decision (CLAUDE.md rule 8).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

Level = Literal["low", "medium", "high"]

MAX_SUMMARY = 1200
MAX_TEXT = 800
MAX_TITLE = 160
MAX_ITEMS = 12


class AIPriority(BaseModel):
    model_config = ConfigDict(extra="forbid")
    finding_ref: str
    why: str
    expected_effect: Level
    effort: Level


class AISuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    detail: str
    related_findings: list[str]
    risk: Level


class AccountAnalysis(BaseModel):
    """What the model returns for one account."""

    model_config = ConfigDict(extra="forbid")
    summary: str
    priorities: list[AIPriority]
    suggestions: list[AISuggestion]
    data_gaps: list[str]


def _cut(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def sanitize(analysis: AccountAnalysis, known_refs: set[str]) -> tuple[AccountAnalysis, int]:
    """Drop references to unknown findings and cut texts. Returns the cleaned
    analysis and how many references were dropped."""
    dropped = 0
    priorities: list[AIPriority] = []
    seen: set[str] = set()
    for p in analysis.priorities:
        if p.finding_ref not in known_refs or p.finding_ref in seen:
            dropped += 1
            continue
        seen.add(p.finding_ref)
        priorities.append(p.model_copy(update={"why": _cut(p.why, MAX_TEXT)}))
    suggestions: list[AISuggestion] = []
    for s in analysis.suggestions[:MAX_ITEMS]:
        refs = [r for r in dict.fromkeys(s.related_findings) if r in known_refs]
        dropped += len(set(s.related_findings)) - len(refs)
        suggestions.append(
            AISuggestion(
                title=_cut(s.title, MAX_TITLE),
                detail=_cut(s.detail, MAX_TEXT),
                related_findings=refs,
                risk=s.risk,
            )
        )
    cleaned = AccountAnalysis(
        summary=_cut(analysis.summary, MAX_SUMMARY),
        priorities=priorities[:MAX_ITEMS],
        suggestions=suggestions,
        data_gaps=[_cut(g, MAX_TEXT) for g in analysis.data_gaps[:MAX_ITEMS]],
    )
    return cleaned, dropped


MAX_ANSWER = 4000


class ChatAnswer(BaseModel):
    """One assistant turn in the account chat."""

    model_config = ConfigDict(extra="forbid")
    answer: str
    finding_refs: list[str]


def sanitize_answer(answer: ChatAnswer, known_refs: set[str]) -> tuple[ChatAnswer, int]:
    refs = [r for r in dict.fromkeys(answer.finding_refs) if r in known_refs]
    dropped = len(set(answer.finding_refs)) - len(refs)
    text = answer.answer.strip()
    if len(text) > MAX_ANSWER:
        text = text[: MAX_ANSWER - 1].rstrip() + "…"
    return ChatAnswer(answer=text, finding_refs=refs), dropped
