"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { useCompany } from "@/components/company-context";
import { companyBase, jobPercent, type AdaptationJob } from "@/lib/adaptation";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";

/** One running job: what it is doing, how far along, and a Cancel button. */
export function JobRow({ job, onCancelled }: { job: AdaptationJob; onCancelled: () => void }) {
  const { t, errorText } = useI18n();
  const company = useCompany();
  const [error, setError] = useState<unknown>(null);
  const percent = jobPercent(job);
  const step = job.progress.step ?? job.state;
  const what =
    step === "discover" && job.progress.connector
      ? t("factory.jobs.discovering", { connector: job.progress.connector })
      : t(`factory.jobs.step.${step === "discover" || step === "build_twin" || step === "impact" || step === "evaluate" ? step : "working"}`);
  return (
    <div className="flex flex-wrap items-center gap-3 py-2" data-testid="adaptation-job">
      <div className="min-w-56 flex-1">
        <div className="text-sm font-medium">{t(`factory.jobs.kind.${job.kind}`)}</div>
        <div className="text-[13px] text-muted">
          {what}
          {percent !== null ? ` · ${t("factory.jobs.count", { done: job.progress.done ?? 0, total: job.progress.total ?? 0 })}` : ""}
        </div>
      </div>
      <div
        role="progressbar"
        aria-label={t("factory.jobs.progressAria", { kind: t(`factory.jobs.kind.${job.kind}`) })}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent ?? undefined}
        className="h-2 min-w-48 flex-1 overflow-hidden rounded-full bg-surface-variant"
      >
        <div className="h-2 bg-linear-90 from-brand to-brand-2" style={{ width: `${percent ?? 15}%` }} />
      </div>
      <Button
        size="sm"
        disabled={job.cancel_requested}
        onClick={() =>
          api(`${companyBase(company)}/adaptation/jobs/${encodeURIComponent(job.id)}/cancel`, { method: "POST" })
            .then(onCancelled)
            .catch(setError)
        }
      >
        {job.cancel_requested ? t("factory.jobs.stopping") : t("factory.jobs.cancel")}
      </Button>
      {error ? <Alert>{errorText(error)}</Alert> : null}
    </div>
  );
}

