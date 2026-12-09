"use client";

import { useCallback, useEffect, useState } from "react";

import { Activity, AlertTriangle, Clock, Laptop, Users } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Metric, MetricGrid } from "@/components/ui/metric";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { useI18n } from "@/lib/i18n/context";
import { en, type MessageKey } from "@/lib/i18n/en";
import { api } from "@/lib/api";
import type { EngineerActivity } from "@/lib/types";

// ENG-A01: the operator's view of Engineer activity. Read-only and metadata only -- the gateway
// never sends a goal, command output, diff or file path, so this page cannot show one.

const WINDOWS: { hours: number; label: MessageKey }[] = [
  { hours: 24, label: "engineer.window24h" },
  { hours: 24 * 7, label: "engineer.window7d" },
  { hours: 24 * 30, label: "engineer.window30d" },
];

const RUN_TONE: Record<string, "ok" | "bad" | "warn" | "neutral"> = {
  succeeded: "ok",
  failed: "bad",
  pending: "warn",
};

const WORKSPACE_TONE: Record<string, "ok" | "neutral"> = { hot: "ok", warm: "neutral", cold: "neutral" };

/** A known status reads as words; a status the gateway adds later shows as itself. */
function known(t: (key: MessageKey) => string, prefix: string, value: string): string {
  const key = `${prefix}.${value}`;
  return key in en ? t(key as MessageKey) : value;
}

export default function EngineerPage() {
  const { t, lang, errorText } = useI18n();
  const [hours, setHours] = useState(24);
  const [data, setData] = useState<EngineerActivity | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback((window: number) => {
    setLoading(true);
    api<EngineerActivity>(`/admin/engineer/activity?hours=${window}`)
      .then((body) => {
        setData(body);
        setError(null);
      })
      .catch((err: unknown) => setError(err))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load(hours);
  }, [hours, load]);

  const when = (iso: string) => new Date(iso).toLocaleString(lang === "ar" ? "ar" : "en");
  const count = (value: number | undefined) => (value ?? 0).toLocaleString("en");
  const runs = data?.runs;
  const workspaces = data?.workspaces;
  const daemons = data?.daemons;
  const first = loading && !data;

  return (
    <>
      <PageHeader title={t("nav.engineer")}>{t("engineer.sub")}</PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}

      <div role="group" aria-label={t("engineer.window")} className="mb-4 flex flex-wrap items-center gap-2">
        <span className="text-sm text-muted">{t("engineer.window")}</span>
        {WINDOWS.map((option) => (
          <Button
            key={option.hours}
            variant={option.hours === hours ? "primary" : "default"}
            aria-pressed={option.hours === hours}
            onClick={() => setHours(option.hours)}
          >
            {t(option.label)}
          </Button>
        ))}
      </div>

      <MetricGrid>
        <Metric index={0} icon={Activity} label={t("engineer.runs")} loading={first} value={count(runs?.total)} />
        <Metric index={1} icon={Users} label={t("engineer.people")} loading={first} value={count(runs?.people)} />
        <Metric index={2} icon={AlertTriangle} label={t("engineer.failed")} loading={first} value={count(runs?.by_status.failed)} />
        <Metric index={3} icon={Clock} label={t("engineer.waiting")} loading={first} value={count(runs?.by_status.pending)} />
        <Metric
          index={4}
          icon={Laptop}
          compact
          label={t("engineer.daemons")}
          loading={first}
          value={t("engineer.daemonsValue", { people: count(daemons?.people), computers: count(daemons?.computers) })}
        />
      </MetricGrid>
      <p className="mt-2 text-xs text-muted">{t("engineer.daemonsScope")}</p>

      {runs && !runs.available ? (
        <Alert className="mt-4">{t("engineer.runsUnavailable", { reason: runs.reason ?? "—" })}</Alert>
      ) : null}
      {runs?.truncated ? <p className="mt-4 text-sm text-muted">{t("engineer.truncated", { count: count(runs.total) })}</p> : null}

      <div className="mt-6 grid gap-4 desk:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card>
          <CardHeader>
            <CardTitle>{t("engineer.recent")}</CardTitle>
          </CardHeader>
          <Table flush aria-label={t("engineer.recent")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("engineer.colWhen")}</TableHead>
                <TableHead>{t("engineer.colUser")}</TableHead>
                <TableHead>{t("engineer.colTool")}</TableHead>
                <TableHead>{t("engineer.colStatus")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(runs?.recent ?? []).map((row) => (
                <TableRow key={row.id}>
                  <TableCell className="whitespace-nowrap text-muted">{when(row.created_at)}</TableCell>
                  <TableCell>
                    <bdi dir="ltr" className="font-mono text-xs">{row.user_id}</bdi>
                  </TableCell>
                  <TableCell>
                    <code className="text-xs">{row.tool}</code>
                  </TableCell>
                  <TableCell>
                    <Badge tone={RUN_TONE[row.status] ?? "neutral"}>{known(t, "engineer.status", row.status)}</Badge>
                  </TableCell>
                </TableRow>
              ))}
              {first ? <TableSkeleton cols={4} /> : null}
              {data && runs?.available && runs.recent.length === 0 ? <TableEmpty colSpan={4}>{t("engineer.noRuns")}</TableEmpty> : null}
            </TableBody>
          </Table>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>{t("engineer.byTool")}</CardTitle>
          </CardHeader>
          <ul className="space-y-2 text-sm" aria-label={t("engineer.byTool")}>
            {Object.entries(runs?.by_tool ?? {}).map(([tool, n]) => (
              <li key={tool} className="flex items-center justify-between gap-3">
                <code className="text-xs">{tool}</code>
                <span className="text-muted tabular-nums">{count(n)}</span>
              </li>
            ))}
            {data && Object.keys(runs?.by_tool ?? {}).length === 0 ? <li className="text-muted">{t("engineer.noRuns")}</li> : null}
          </ul>
        </Card>
      </div>

      <Card className="mt-6">
        <CardHeader>
          <div>
            <CardTitle>{t("engineer.workspaces")}</CardTitle>
            {workspaces && !workspaces.enabled ? <CardDescription>{t("engineer.workspacesOff")}</CardDescription> : null}
          </div>
          <div className="flex flex-wrap gap-2">
            {Object.entries(workspaces?.by_status ?? {}).map(([state, n]) => (
              <Badge key={state} tone={WORKSPACE_TONE[state] ?? "neutral"}>
                {known(t, "engineer.state", state)}: {count(n)}
              </Badge>
            ))}
          </div>
        </CardHeader>
        {workspaces && !workspaces.available ? <Alert>{t("engineer.workspacesUnavailable")}</Alert> : null}
        <Table flush aria-label={t("engineer.workspaces")}>
          <TableHeader>
            <TableRow>
              <TableHead>{t("engineer.colRepo")}</TableHead>
              <TableHead>{t("engineer.colUser")}</TableHead>
              <TableHead>{t("engineer.colState")}</TableHead>
              <TableHead>{t("engineer.colProvider")}</TableHead>
              <TableHead>{t("engineer.colLastUsed")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {(workspaces?.items ?? []).map((row) => (
              <TableRow key={row.id}>
                <TableCell>
                  <bdi dir="ltr">{row.repo}</bdi>
                </TableCell>
                <TableCell>
                  <bdi dir="ltr" className="font-mono text-xs">{row.user_id}</bdi>
                </TableCell>
                <TableCell>
                  <Badge tone={WORKSPACE_TONE[row.status] ?? "neutral"}>{known(t, "engineer.state", row.status)}</Badge>
                </TableCell>
                <TableCell>{row.provider}</TableCell>
                <TableCell className="whitespace-nowrap text-muted">{when(row.last_active_at)}</TableCell>
              </TableRow>
            ))}
            {first ? <TableSkeleton cols={5} /> : null}
            {data && workspaces?.available && workspaces.items.length === 0 ? (
              <TableEmpty colSpan={5}>{t("engineer.noWorkspaces")}</TableEmpty>
            ) : null}
          </TableBody>
        </Table>
      </Card>
    </>
  );
}
