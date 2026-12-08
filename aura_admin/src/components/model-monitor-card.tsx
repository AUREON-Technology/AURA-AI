"use client";

import { useCallback, useEffect, useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Select } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";
import type { ModelMonitor } from "@/lib/types";

// GET /admin/model-monitor and POST /admin/model-monitor/rebaseline (aura_core/api/admin.py,
// ADR-052): Admin. The monitor measures production inference against each series' pinned baseline
// and starts nothing by itself; re-baselining is the deliberate step after an intended model change.

function changeText(change: number | "inf"): string {
  return change === "inf" ? "∞" : `${change > 0 ? "+" : ""}${change}`;
}

export function ModelMonitorCard() {
  const { t, errorText } = useI18n();
  const [monitor, setMonitor] = useState<ModelMonitor | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // "" is every model; otherwise one model's name (the route's optional `model` query).
  const [scope, setScope] = useState("");

  const load = useCallback(async () => {
    try {
      setMonitor(await api<ModelMonitor>("/admin/model-monitor"));
      setError(null);
    } catch (err) {
      setError(err);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const report = monitor?.report ?? null;
  const models = report?.models_observed ?? [];

  return (
    <Card className="mt-4" data-testid="model-monitor">
      <CardHeader className="mb-3">
        <div>
          <CardTitle>{t("monitor.title")}</CardTitle>
          <CardDescription>{t("monitor.help")}</CardDescription>
        </div>
        {monitor && (monitor.enabled || report) ? (
          <ConfirmDialog
            danger
            title={t("monitor.rebaselineTitle")}
            confirmText={t("monitor.rebaselineWord")}
            body={
              <div className="flex flex-col gap-2">
                <p className="text-[13px]">{t("monitor.rebaselineBody")}</p>
                <Field>
                  {t("monitor.scope")}
                  <Select value={scope} onChange={(e) => setScope(e.target.value)}>
                    <option value="">{t("monitor.scopeAll")}</option>
                    {models.map((model) => (
                      <option key={model} value={model}>
                        {model}
                      </option>
                    ))}
                  </Select>
                </Field>
              </div>
            }
            onConfirm={async () => {
              const query = scope ? `?model=${encodeURIComponent(scope)}` : "";
              const result = await api<{ rebaselined: string[] }>(`/admin/model-monitor/rebaseline${query}`, {
                method: "POST",
              });
              setNotice(t("monitor.rebaselined", { count: result.rebaselined.length }));
              await load();
            }}
          >
            {t("monitor.rebaseline")}
          </ConfirmDialog>
        ) : null}
      </CardHeader>
      {error ? <Alert className="mb-3">{errorText(error)}</Alert> : null}
      {!monitor && !error ? <Skeleton className="h-16 w-full" /> : null}
      {notice ? <p role="status" className="mb-3 text-[13px] text-ok" data-testid="monitor-notice">{notice}</p> : null}
      {monitor && !monitor.enabled ? (
        <p className="text-[13.5px] text-muted" data-testid="monitor-off">{t("monitor.off")}</p>
      ) : null}
      {monitor?.enabled && !report ? (
        <p className="text-[13.5px] text-muted" data-testid="monitor-never">{t("monitor.never")}</p>
      ) : null}
      {report ? (
        <div className="flex flex-col gap-3 text-[13.5px]">
          <p className="flex flex-wrap items-center gap-2">
            <Badge tone={report.drift.length > 0 ? "bad" : "ok"} dot data-testid="monitor-verdict">
              {report.drift.length > 0 ? t("monitor.drift", { count: report.drift.length }) : t("monitor.stable")}
            </Badge>
            <span className="text-muted">
              {t("monitor.summary", {
                at: report.generated_at.slice(0, 16).replace("T", " "),
                hours: report.window_hours,
                models: report.models_observed.length,
                observations: report.observations,
              })}
            </span>
          </p>
          {report.drift.length > 0 ? (
            <Table flush>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("monitor.colModel")}</TableHead>
                  <TableHead>{t("monitor.colMetric")}</TableHead>
                  <TableHead>{t("monitor.colBaseline")}</TableHead>
                  <TableHead>{t("monitor.colNow")}</TableHead>
                  <TableHead>{t("monitor.colChange")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {report.drift.map((finding) => (
                  <TableRow key={`${finding.model}:${finding.metric}`}>
                    <TableCell className="font-medium">{finding.model}</TableCell>
                    <TableCell><code className="text-xs">{finding.metric}</code></TableCell>
                    <TableCell>{finding.reference}</TableCell>
                    <TableCell>{finding.current}</TableCell>
                    <TableCell>{changeText(finding.change)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : null}
          {report.skipped.length > 0 ? (
            <p className="text-muted">{t("monitor.skipped", { count: report.skipped.length })}</p>
          ) : null}
          <p className="text-[12px] text-faint">{report.note}</p>
        </div>
      ) : null}
    </Card>
  );
}
