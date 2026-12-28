"""Fixed plan figures for tests of the plan *rules* (who is counted where, what refills when).

Small enough to run out in a few calls, and apart from ``DEFAULT_CATALOGUE`` so that changing what AURA
offers does not change what these tests prove. The figures AURA offers are pinned in
``tests/unit/test_plans_domain.py``.
"""

from __future__ import annotations

from dataclasses import replace
from types import MappingProxyType

from aura_core.domain.plans import DEFAULT_CATALOGUE

_PAID = {"messages_per_month": 1500, "tokens_per_user_per_month": 3_000_000, "messages_per_day": 80,
         "tokens_per_user_per_day": 200_000, "hour_share_percent": 30}

RULES_CATALOGUE = MappingProxyType({
    "free": replace(DEFAULT_CATALOGUE["free"], messages_per_month=150, tokens_per_user_per_month=600_000,
                    messages_per_day=10, tokens_per_user_per_day=40_000, hour_share_percent=40),
    "pro": replace(DEFAULT_CATALOGUE["pro"], **_PAID),
    "team": replace(DEFAULT_CATALOGUE["team"], **_PAID),
})
