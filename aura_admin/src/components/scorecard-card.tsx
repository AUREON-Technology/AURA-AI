"use client";

import { useEffect, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { Metric, MetricGrid } from "@/components/ui/metric";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import type { Scorecard } from "@/lib/types";

// GET /admin/scorecard (aura_core/api/admin.py): Admin. Real turns from the telemetry sink over a
// trailing window, plus whatever eval suites have a saved baseline on the gateway.
const WINDOWS: { hours: number; label: MessageKey }[] = [
  { hours: 24, label: "scorecard.window.day" },
  { hours: 168, label: "scorecard.window.week" },
  { hours: 720, label: "scorecard.window.month" },
];

const DASH = "—";

function percent(value: number | null | undefined): string {
  return typeof value === "number" ? `${(value * 100).toFixed(1)}%` : DASH;
}

function millis(value: number | null | undefined): string {
  return typeof value === "number" ? `${Math.round(value)} ms` : DASH;
}

function dollars(value: number | null | undefined): string {
  return typeof value === "number" ? `$${value.toFixed(4)}` : DASH;
}

function metricText(value: unknown): string {
  if (typeof value === "number") return String(Math.round(value * 10_000) / 10_000);
  return typeof value === "string" ? value : JSON.stringify(value);
}

type Loaded = { hours: number; card?: Scorecard; error?: unknown };

export function ScorecardCard() {
  const { t, errorText } = useI18n();
  const [hours, setHours] = useState(24);
  const [loaded, setLoaded] = useState<Loaded | null>(null);

  useEffect(() => {
    let live = true;
    api<Scorecard>(`/admin/scorecard?hours=${hours}`)
      .then((card) => live && setLoaded({ hours, card }))
      .catch((error: unknown) => live && setLoaded({ hours, error }));
    return () => {
      live = false;
    };
  }, [hours]);

  const loading = !loaded || loaded.hours !== hours;
  const turns = loaded?.card?.turns;
  const tiles: { label: MessageKey; value: string }[] = turns
    ? [
        { label: "scorecard.turns", value: String(turns.turns) },
        { label: "scorecard.errorRate", value: percent(turns.error_rate) },
        { label: "scorecard.degradedRate", value: percent(turns.degraded_rate) },
        ...(turns.refusal_rate !== undefined ? [{ label: "scorecard.refusalRate" as const, value: percent(turns.refusal_rate) }] : []),
        { label: "scorecard.cacheHitRate", value: percent(turns.cache_hit_rate) },
        { label: "scorecard.p50", value: millis(turns.p50_latency_ms) },
        { label: "scorecard.p95", value: millis(turns.p95_latency_ms) },
        ...(turns.tool_success_rate !== undefined ? [{ label: "scorecard.toolSuccess" as const, value: percent(turns.tool_success_rate) }] : []),
        { label: "scorecard.groundedness", value: percent(turns.avg_groundedness) },
        { label: "scorecard.avgCost", value: dollars(turns.avg_cost_usd) },
      ]
    : [];
  const suites = Object.entries(loaded?.card?.retrieval ?? {});

  return (
    <Card className="mt-4" data-testid="scorecard">
      <CardHeader className="mb-3">
        <div>
          <CardTitle>{t("scorecard.title")}</CardTitle>
          <CardDescription>{t("scorecard.help")}</CardDescription>
        </div>
        <Select
          aria-label={t("scorecard.windowAria")}
          className="w-44"
          value={hours}
          onChange={(e) => setHours(Number(e.target.value))}
        >
          {WINDOWS.map((option) => (
            <option key={option.hours} value={option.hours}>
              {t(option.label)}
            </option>
          ))}
        </Select>
      </CardHeader>
      {loaded?.error ? <Alert className="mb-0">{errorText(loaded.error)}</Alert> : null}
      {loading && !loaded?.error ? <Skeleton className="h-24 w-full" /> : null}
      {!loading && turns ? (
        turns.turns === 0 ? (
          <p className="text-[13.5px] text-muted" data-testid="scorecard-empty">{t("scorecard.noTurns")}</p>
        ) : (
          <MetricGrid>
            {tiles.map((tile, index) => (
              <Metric key={tile.label} index={index} label={t(tile.label)} value={tile.value} />
            ))}
          </MetricGrid>
        )
      ) : null}
      {!loading && loaded?.card ? (
        <div className="mt-4 text-[13px]" data-testid="scorecard-retrieval">
          <h3 className="mb-1 font-semibold">{t("scorecard.retrieval")}</h3>
          {suites.length === 0 ? (
            <p className="text-muted">{t("scorecard.noBaselines")}</p>
          ) : (
            <ul className="grid gap-1">
              {suites.map(([suite, metrics]) => (
                <li key={suite}>
                  <strong>{suite}</strong>:{" "}
                  <span className="text-muted" dir="ltr">
                    {Object.entries(metrics).map(([key, value]) => `${key} ${metricText(value)}`).join(" · ") || DASH}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}
    </Card>
  );
}
