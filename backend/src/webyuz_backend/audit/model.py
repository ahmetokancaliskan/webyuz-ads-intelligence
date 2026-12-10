"""Rule contract, findings and the rule registry."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from webyuz_backend.audit.context import AuditContext

Severity = Literal["critical", "high", "medium", "low", "info"]
Category = Literal["CNV", "KW", "ST", "CMP", "BUD", "AD", "LOC", "TEC"]
DataStream = Literal[
    "campaign_daily",
    "keywords",
    "search_terms",
    "ads",
    "conversion_actions",
    # sync data version 2
    "campaign_settings",
    "impression_share",
    "segments",
    "locations",
]

# Health score weights (AUDIT_RULES.md). Device/time (DT) rules score under BUD.
CATEGORY_WEIGHTS: dict[str, int] = {
    "CNV": 20,
    "KW": 15,
    "ST": 15,
    "CMP": 15,
    "BUD": 15,
    "AD": 10,
    "LOC": 5,
    "TEC": 5,
}
SEVERITY_ORDER: dict[str, int] = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


Evidence = dict[str, str | int | float | bool | None]


@dataclass(slots=True)
class Finding:
    """One problem or opportunity on one entity. Text is rendered by the UI from
    ``rule_id`` + ``evidence``; the backend stores values, not sentences."""

    rule_id: str
    # account / campaign / ad_group / keyword / search_term / ad / conversion_action
    entity_type: str
    entity_id: str
    entity_label: str
    severity: Severity
    confidence: float
    evidence: Evidence = field(default_factory=dict)
    # Estimated monthly effect in account-currency micros; always an "estimate" range.
    impact_low_micros: int | None = None
    impact_high_micros: int | None = None
    # Filled by the engine.
    rule_version: int = 0
    category: str = ""

    @property
    def fingerprint(self) -> str:
        return f"{self.rule_id}|{self.entity_type}|{self.entity_id}"


RuleFn = Callable[["AuditContext"], Iterable[Finding]]


@dataclass(frozen=True, slots=True)
class Rule:
    rule_id: str
    version: int
    category: Category
    required: frozenset[DataStream]
    fn: RuleFn


REGISTRY: dict[str, Rule] = {}


def rule(
    rule_id: str, *, category: Category, requires: Iterable[DataStream], version: int = 1
) -> Callable[[RuleFn], RuleFn]:
    def deco(fn: RuleFn) -> RuleFn:
        if rule_id in REGISTRY:
            raise ValueError(f"duplicate rule {rule_id}")
        REGISTRY[rule_id] = Rule(rule_id, version, category, frozenset(requires), fn)
        return fn

    return deco


def sample_confidence(n: float, full_at: float) -> float:
    """0.5 at the minimum sample, rising to 1.0 at ``full_at`` observations."""
    if full_at <= 0:
        return 1.0
    return round(min(1.0, 0.5 + 0.5 * min(1.0, n / full_at)), 2)
