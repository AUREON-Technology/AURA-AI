"use client";

import Link from "next/link";
import { useState } from "react";

import { JobRow } from "@/components/adaptation-job";
import { useCompany, useCompanyName } from "@/components/company-context";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import {
  ACTIVE_JOB,
  companyBase,
  startJob,
  type AdaptationJob,
  type BlueprintSummary,
  type Overview,
} from "@/lib/adaptation";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import { cn } from "@/lib/utils";

const STEPS = ["read", "build", "check", "approve", "live"] as const;

/** Whether the latest snapshot still has no version built from it, so the next step is to build one. */
export function needsBuild(overview: Overview, newest: BlueprintSummary | null): boolean {
  if (!overview.latest_twin) return false;
  return !newest || newest.state === "rejected" || newest.twin_version < overview.latest_twin.version;
}

/** Which of the five steps a system with nothing live is at: an index into `STEPS`. */
function stepOf(overview: Overview, newest: BlueprintSummary | null): number {
  if (!overview.latest_twin) return 0;
  if (!newest || needsBuild(overview, newest)) return 1;
  if (newest.state === "approved") return 4;
  return newest.state === "evaluated" ? 3 : 2;
}

/**
 * The way from a system's first snapshot to its first live tools (docs/plans/one-company_plan.md). It
 * shows only while nothing is live: building a version was possible only from a version that already
 * existed, so a new company's system stopped after its snapshot.
 */
export function FirstTools({
  overview,
  newest,
  job,
  track,
  onBuilt,
}: {
  overview: Overview;
  newest: BlueprintSummary | null;
  job: AdaptationJob | null;
  track: (job: AdaptationJob) => void;
  onBuilt: (made: BlueprintSummary) => void;
}) {
  const { t, errorText } = useI18n();
  const company = useCompany();
  const name = useCompanyName();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const twin = overview.latest_twin;
  const at = stepOf(overview, newest);
  const running = job && ACTIVE_JOB.has(job.state) ? job : null;
  // The last run for this version, when it stopped before it could give a result.
  const last = overview.jobs.find((j) => j.kind === "evaluate" && j.params.version === newest?.version);
  const stopped = !running && !newest?.evaluation && last && ["interrupted", "failed", "cancelled"].includes(last.state);

  async function act(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  // No choices yet, so every personal column starts hidden; the review below can allow some.
  const build = () =>
    act(async () => {
      const made = await api<{ summary: BlueprintSummary }>(
        `${companyBase(company)}/twin/versions/${twin?.version}/compile`,
        { method: "POST", body: JSON.stringify({}) },
      );
      onBuilt(made.summary);
    });

  const check = () =>
    act(async () => {
      track((await startJob(company, "evaluate", { version: newest?.version })).job);
    });

  const notes: Partial<Record<(typeof STEPS)[number], string>> = {};
  if (twin) notes.read = t("factory.first.readDone", { version: twin.version, when: twin.created_at.slice(0, 10) });
  if (newest && at > 1) notes.build = t("factory.first.buildDone", { version: newest.version, tools: newest.tools });
  if (at > 2) notes.check = t("factory.bp.checksPassed");

  let current: React.ReactNode = null;
  if (at === 0) {
    current = (
      <Link href="/adaptation" className="text-[13px] text-accent underline-offset-4 hover:underline">
        {t("factory.first.readGo")}
      </Link>
    );
  } else if (at === 1) {
    current = (
      <Button size="sm" variant="primary" disabled={busy} onClick={build}>
        {t(busy ? "factory.first.building" : "factory.first.buildGo")}
      </Button>
    );
  } else if (running) {
    current = (
      <>
        <JobRow job={running} onCancelled={() => track({ ...running, cancel_requested: true })} />
        <p className="text-[13px] text-muted">{t("factory.first.leave")}</p>
      </>
    );
  } else if (at === 2 && newest?.evaluation) {
    current = <p className="text-[13px] text-warn-text">{t("factory.first.checkFailed", { version: newest.version })}</p>;
  } else if (at === 2) {
    current = (
      <>
        <p className="mb-2 text-[13px] text-muted">{t(stopped ? "factory.first.checkStopped" : "factory.first.checkFirst")}</p>
        <Button size="sm" variant="primary" disabled={busy} onClick={check}>
          {t("factory.first.checkGo")}
        </Button>
      </>
    );
  } else if (newest) {
    current = (
      <p className="text-[13px] text-muted">
        {t(at === 3 ? "factory.first.approveHow" : "factory.first.liveHow", { version: newest.version })}
      </p>
    );
  }

  return (
    <Card className="mb-4" data-testid="first-tools">
      <CardTitle>{t("factory.first.title", { name })}</CardTitle>
      <ol className="mt-3">
        {STEPS.map((step, i) => (
          <li
            key={step}
            aria-current={i === at ? "step" : undefined}
            className="grid grid-cols-[26px_minmax(0,1fr)] gap-x-3 border-t border-line py-3 first:border-t-0"
          >
            <span
              aria-hidden="true"
              className={cn(
                "grid size-6.5 place-items-center rounded-full border text-xs font-semibold",
                i < at ? "border-transparent bg-ok-soft text-ok-text" : i === at ? "border-brand text-fg" : "border-line text-muted",
              )}
            >
              {i < at ? "✓" : i + 1}
            </span>
            <div className="min-w-0 pt-0.5">
              <div className={cn("text-[14px] font-medium", i > at && "text-muted")}>
                {t(`factory.first.step.${step}` as MessageKey)}
                {i < at ? <span className="sr-only"> {t("factory.first.done")}</span> : null}
              </div>
              {notes[step] ? <div className="text-[13px] text-muted">{notes[step]}</div> : null}
              {i === at && current ? <div className="mt-2">{current}</div> : null}
            </div>
          </li>
        ))}
      </ol>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      <p className="mt-1 text-[13px] text-muted">{t("factory.first.safe")}</p>
    </Card>
  );
}
