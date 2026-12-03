"""Grafana Cloud from the control center (ADR-037, stage 5): set up and status.

Engine layer: Grafana is reached only through the ``ObservabilityStack`` port. ``docs/deployment/
observability.md`` lists what used to be done by hand; this is what each becomes:

* **Alert rules** -- "Apply setup" loads every group of ``deploy/monitoring/alerts/aura.yml``
  (one source of truth, packaged with the gateway) into the stack's ruler, namespace ``aura``.
  Each group is reported on its own, so a partial failure says which group.
* **The scrape job** -- Grafana has no API for Metrics Endpoint jobs with this token (UI or
  Terraform only). The page gives its exact values once (job ``aura-gateway``, which the alert
  rules select, the gateway's ``/metrics`` URL, bearer = ``AURA_METRICS_TOKEN``, 60 s) and then
  reads whether it works: ``up`` for that job name, which Grafana Cloud puts in ``scrape_job``.
* **Uptime checks** -- Synthetic Monitoring needs its own token, so the two checks are given as
  exact values too, and their pass rate is read from the probe metrics they write.
* **Firing alerts** -- ``ALERTS{alertstate="firing"}``, which the ruler writes.

A query that cannot run (a token without ``metrics:read``) is reported as such, not as "all
clear".
"""

from __future__ import annotations

import math
import re
from typing import Any, Callable, Mapping, Sequence

from ..domain.control import ChangeStatus, Platform
from ..domain.errors import AuraError, NotFoundError
from ..ports.control_plane import ControlStore, ObservabilityStack
from .railway import change_json
from .service import ControlService, _confirm

__all__ = ["MonitoringService", "RULES_NAMESPACE", "SCRAPE_JOB", "same_rules"]

RULES_NAMESPACE = "aura"
#: The scrape job's name, as entered in Grafana Cloud and selected by ``AuraGatewayDown``.
SCRAPE_JOB = "aura-gateway"
#: Grafana Cloud's Metrics Endpoint carries that name in ``scrape_job``; Prometheus in ``job``.
_UP_QUERY = f'up{{scrape_job="{SCRAPE_JOB}"}} or up{{job="{SCRAPE_JOB}"}}'
_UPTIME_QUERY = (
    "sum by (job, instance) (rate(probe_all_success_sum[15m]))"
    " / sum by (job, instance) (rate(probe_all_success_count[15m]))"
)


def _number(value: Any) -> float | None:
    return None if not isinstance(value, (int, float)) or math.isnan(value) else float(value)


_DURATION = re.compile(r"(\d+)(ms|[ywdhms])")
_UNIT_S = {"y": 31536000, "w": 604800, "d": 86400, "h": 3600, "m": 60, "s": 1, "ms": 0.001}


def _seconds(duration: Any) -> float:
    return sum(int(n) * _UNIT_S[unit] for n, unit in _DURATION.findall(str(duration or "")))


def _shape(rule: Mapping[str, Any]) -> tuple[Any, ...]:
    return (rule.get("alert") or rule.get("record"), " ".join(str(rule.get("expr") or "").split()),
            _seconds(rule.get("for")), dict(rule.get("labels") or {}))


def same_rules(local: Mapping[str, Any], remote: Mapping[str, Any]) -> bool:
    """Whether two rule groups alert on the same things. The ruler may reformat what it stored
    (``36h`` as ``1d12h``, whitespace in an expression), which is not a difference."""
    return ([_shape(r) for r in local.get("rules") or []]
            == [_shape(r) for r in remote.get("rules") or []])


class MonitoringService:
    def __init__(
        self,
        *,
        control: ControlService,
        store: ControlStore,
        api: ObservabilityStack,
        rules: Callable[[], Sequence[Mapping[str, Any]]],
        metrics_token_set: Callable[[], bool],
    ) -> None:
        self._control = control
        self._store = store
        self._api = api
        self._rules = rules
        self._metrics_token_set = metrics_token_set

    async def _require(self) -> None:
        if await self._store.get_credential(Platform.GRAFANA) is None:
            raise NotFoundError("Grafana Cloud is not connected; connect it in Settings")

    async def _query(self, promql: str, errors: list[str]) -> Sequence[Mapping[str, Any]]:
        try:
            return await self._api.query(promql)
        except AuraError as exc:
            errors.append(exc.message)
            return []

    async def overview(self, *, public_url: str) -> dict[str, Any]:
        await self._require()
        stack = await self._api.stack()
        errors: list[str] = []
        remote: Mapping[str, Mapping[str, Any]] = {}
        readable = True
        try:
            remote = await self._api.rule_groups(RULES_NAMESPACE)
        except AuraError as exc:
            readable = False
            errors.append(exc.message)
        groups = []
        for group in self._rules():
            name = str(group["name"])
            if not readable:
                state = "unknown"
            elif name not in remote:
                state = "missing"
            else:
                state = "current" if same_rules(group, remote[name]) else "outdated"
            groups.append({"name": name, "rules": len(group.get("rules") or []),
                           "loaded": state in ("current", "outdated"), "state": state})
        before = len(errors)
        up = await self._query(_UP_QUERY, errors)
        values = [_number(row.get("value")) for row in up]
        if len(errors) > before:
            scrape_state = "unknown"
        else:
            scrape_state = "missing" if not up else ("up" if any(v == 1 for v in values) else "down")
        firing = await self._query('ALERTS{alertstate="firing"}', errors)
        probes = await self._query(_UPTIME_QUERY, errors)
        base = public_url.rstrip("/")
        return {
            "stack": {"slug": stack.slug, "grafana_url": stack.grafana_url},
            "rules": {"namespace": RULES_NAMESPACE, "groups": groups,
                      "all_loaded": all(g["state"] == "current" for g in groups),
                      # Listed, never deleted: removing a group in Grafana is the operator's call.
                      "extra": sorted(set(remote) - {g["name"] for g in groups})},
            "scrape": {
                "state": scrape_state,
                "job": SCRAPE_JOB,
                "url": f"{base}/metrics",
                "interval_s": 60,
                "auth": "Bearer: the value of AURA_METRICS_TOKEN on the gateway",
                "metrics_token_set": self._metrics_token_set(),
            },
            "uptime": {
                "checks": [
                    {"name": "AURA liveness", "url": f"{base}/health/live", "frequency_s": 60,
                     "success": "status 200"},
                    {"name": "AURA readiness", "url": f"{base}/health/ready", "frequency_s": 300,
                     "success": 'status 200 and body matches "healthy":\\s*true'},
                ],
                "observed": [
                    {"job": str(row.get("metric", {}).get("job") or ""),
                     "instance": str(row.get("metric", {}).get("instance") or ""),
                     "success_ratio": _number(row.get("value"))}
                    for row in probes
                ],
            },
            "firing": [
                {"alertname": str(row.get("metric", {}).get("alertname") or ""),
                 "severity": str(row.get("metric", {}).get("severity") or "")}
                for row in firing
            ],
            "errors": errors,
        }

    async def apply(self, *, actor: str, confirm: str | None) -> dict[str, Any]:
        """Load every rule group; each one's result is reported, and a partial apply is FAILED."""
        await self._require()
        _confirm(Platform.GRAFANA.value, confirm)
        await self._control.check_write_cap(actor)
        results = []
        for group in self._rules():
            try:
                await self._api.load_rule_group(RULES_NAMESPACE, group)
                results.append({"group": str(group["name"]), "ok": True, "error": ""})
            except AuraError as exc:
                results.append({"group": str(group["name"]), "ok": False,
                                "error": exc.message})
        failed = [r["group"] for r in results if not r["ok"]]
        record = await self._control.journal(
            actor=actor, platform=Platform.GRAFANA, target=RULES_NAMESPACE, action="grafana_apply",
            detail={"service": "Grafana Cloud", "results": results},
            status=ChangeStatus.FAILED if failed else ChangeStatus.RECORDED,
            reason=f"not loaded: {', '.join(failed)}" if failed else "",
        )
        return {"results": results, "change": change_json(record)}
