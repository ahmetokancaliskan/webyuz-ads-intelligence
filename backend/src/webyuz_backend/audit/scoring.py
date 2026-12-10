"""Health score (0–100) from findings. Separate from Google's optimization score."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from webyuz_backend.audit.model import CATEGORY_WEIGHTS, Finding

SEVERITY_WEIGHT = {"critical": 25.0, "high": 10.0, "medium": 4.0, "low": 1.5, "info": 0.0}
CRITICAL_CAP = 40
MIN_COVERAGE = 0.6


@dataclass(frozen=True, slots=True)
class Score:
    overall: int | None  # None: not enough categories could be scored
    coverage: float  # share of the total weight that was scored
    categories: dict[str, int | None]  # None: category not scored (no data / no rules)


def score(findings: Iterable[Finding], scored_categories: set[str]) -> Score:
    """Each rule costs severity × confidence × (1 + log2(count)): many hits of one rule
    weigh more than one, but cannot zero a category on their own."""
    per_rule: dict[tuple[str, str], list[Finding]] = defaultdict(list)
    for f in findings:
        per_rule[(f.category, f.rule_id)].append(f)
    penalty: dict[str, float] = defaultdict(float)
    critical: set[str] = set()
    for (cat, _rule_id), items in per_rule.items():
        worst = max(SEVERITY_WEIGHT[f.severity] for f in items)
        conf = sum(f.confidence for f in items) / len(items)
        penalty[cat] += worst * conf * (1 + math.log2(len(items)))
        if any(f.severity == "critical" for f in items):
            critical.add(cat)
    categories: dict[str, int | None] = {}
    for cat in CATEGORY_WEIGHTS:
        if cat not in scored_categories:
            categories[cat] = None
            continue
        s = max(0.0, 100.0 - penalty[cat])
        if cat in critical:
            s = min(s, CRITICAL_CAP)
        categories[cat] = round(s)
    scored_weight = sum(CATEGORY_WEIGHTS[c] for c, v in categories.items() if v is not None)
    coverage = scored_weight / sum(CATEGORY_WEIGHTS.values())
    if coverage < MIN_COVERAGE or scored_weight == 0:
        return Score(None, round(coverage, 2), categories)
    overall = (
        sum(CATEGORY_WEIGHTS[c] * v for c, v in categories.items() if v is not None) / scored_weight
    )
    return Score(round(overall), round(coverage, 2), categories)
