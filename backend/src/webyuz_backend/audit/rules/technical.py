"""TEC — technical rules that the Ads API can verify."""

from __future__ import annotations

from collections.abc import Iterator

from webyuz_backend.audit.context import AuditContext
from webyuz_backend.audit.model import Finding, rule


@rule("TEC-001", category="TEC", requires=["campaign_settings"])
def auto_tagging_off(ctx: AuditContext) -> Iterator[Finding]:
    if ctx.account.auto_tagging_enabled is False:
        yield Finding(
            "TEC-001",
            "account",
            ctx.account.id,
            ctx.account.descriptive_name or ctx.account.customer_id,
            "high",
            1.0,
            {},
        )
