"use client";

import { useCallback, useEffect, useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { AuraApiError, api } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";
import type { CloudRetentionStatus, CloudRetentionSummary } from "@/lib/types";

// GET /admin/cloud-retention and POST /admin/cloud-retention/run (aura_core/api/cloud_sessions.py,
// ADR-072 decision 4): Super Admin. The 30-day purge of cloud sessions ships doing nothing
// destructive: it deletes only when CLOUD_RETENTION_ENABLED is on and CLOUD_RETENTION_DRY_RUN is
// off. `dry_run: true` can only make a pass safer; `false` means "as the settings say".

function when(iso: string | null | undefined): string {
  return iso ? iso.slice(0, 16).replace("T", " ") : "—";
}

function Summary({ summary }: { summary: Partial<CloudRetentionSummary> }) {
  const { t } = useI18n();
  if (summary.mode === undefined) return null;
  return (
    <p className="text-[13px]" data-testid="retention-summary">
      <Badge tone={summary.mode === "enforce" ? "warn" : "neutral"}>
        {t(summary.mode === "enforce" ? "retention.modeEnforce" : "retention.modeDry")}
      </Badge>{" "}
      {t("retention.summary", {
        candidates: summary.candidates ?? 0,
        deleted: summary.deleted ?? 0,
        failed: summary.failed ?? 0,
        running: summary.skipped_running ?? 0,
      })}
      {summary.more ? ` ${t("retention.more")}` : ""}
    </p>
  );
}

export function CloudRetentionCard() {
  const { t, errorText } = useI18n();
  const [status, setStatus] = useState<CloudRetentionStatus | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [absent, setAbsent] = useState(false);
  const [lastRun, setLastRun] = useState<CloudRetentionSummary | null>(null);

  const load = useCallback(async () => {
    try {
      setStatus(await api<CloudRetentionStatus>("/admin/cloud-retention"));
      setError(null);
    } catch (err) {
      // An older gateway has no such route: say so rather than showing an error.
      if (err instanceof AuraApiError && err.status === 404) setAbsent(true);
      else setError(err);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function run(dryRun: boolean) {
    const summary = await api<CloudRetentionSummary>("/admin/cloud-retention/run", {
      method: "POST",
      body: JSON.stringify({ dry_run: dryRun }),
    });
    setLastRun(summary);
    await load();
  }

  return (
    <Card data-testid="cloud-retention">
      <CardHeader className="mb-3">
        <div>
          <CardTitle>{t("retention.title")}</CardTitle>
          <CardDescription>{t("retention.help")}</CardDescription>
        </div>
        {status ? (
          <div className="flex flex-wrap gap-1.5">
            <Button
              size="sm"
              onClick={() => {
                setError(null);
                run(true).catch((err: unknown) => setError(err));
              }}
            >
              {t("retention.dryRun")}
            </Button>
            {status.deletes ? (
              <ConfirmDialog
                danger
                title={t("retention.runTitle")}
                confirmText={t("retention.runWord")}
                body={<p className="text-[13px]">{t("retention.runBody", { days: status.retention_days })}</p>}
                onConfirm={() => run(false)}
              >
                {t("retention.run")}
              </ConfirmDialog>
            ) : null}
          </div>
        ) : null}
      </CardHeader>
      {error ? <Alert className="mb-3">{errorText(error)}</Alert> : null}
      {absent ? <p className="text-[13.5px] text-muted" data-testid="retention-absent">{t("retention.absent")}</p> : null}
      {!status && !error && !absent ? <Skeleton className="h-16 w-full" /> : null}
      {status ? (
        <div className="flex flex-col gap-2 text-[13.5px]">
          <p className="flex flex-wrap items-center gap-2">
            <Badge tone={status.deletes ? "warn" : "neutral"} dot data-testid="retention-mode">
              {status.deletes
                ? t("retention.stateDeletes")
                : status.enabled
                  ? t("retention.stateDryRun")
                  : t("retention.stateOff")}
            </Badge>
            <span className="text-muted">{t("retention.days", { days: status.retention_days })}</span>
          </p>
          {!status.deletes ? <p className="text-muted">{t("retention.safeNote")}</p> : null}
          <p className="text-muted">
            {t("retention.lastPass", { started: when(status.last_started_at), finished: when(status.last_finished_at) })}
          </p>
          <Summary summary={lastRun ?? status.last_summary} />
        </div>
      ) : null}
    </Card>
  );
}
