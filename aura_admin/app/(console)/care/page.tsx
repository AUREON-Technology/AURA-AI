"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { LoaderCircle, Search } from "lucide-react";

import { ScheduleEditor } from "@/components/care/schedule-editor";
import { SEVERITIES, SEVERITY_LABEL } from "@/components/care/severity-badge";
import { Alert } from "@/components/ui/alert";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, withIdempotency } from "@/lib/api";
import { clockTime, draftFrom, runMoment, weekdayName } from "@/lib/care-schedule";
import { formatMoment } from "@/lib/dates";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import type { CareOverview, CareRun, CareSchedule } from "@/lib/types";

// System care's first page: start a look, edit its schedule, and read what the earlier ones did.
// A look only reads. Plans and fixes are a later stage (docs/plans/system-care_plan.md).

const RUNNER_NOTE: Record<Exclude<CareOverview["runner"]["state"], "ok">, MessageKey> = {
  off: "care.runnerOff",
  never: "care.runnerNever",
  quiet: "care.runnerQuiet",
};
const RUN_STATE: Record<CareRun["state"], { label: MessageKey; tone: BadgeProps["tone"] }> = {
  queued: { label: "care.queued", tone: "brand" },
  running: { label: "care.running", tone: "brand" },
  succeeded: { label: "care.done", tone: "ok" },
  failed: { label: "care.failed", tone: "bad" },
};
const REASON: Record<string, MessageKey> = {
  no_source: "care.reasonNoSource",
  interrupted: "care.reasonInterrupted",
  too_long: "care.reasonTooLong",
};
const SOURCE: Record<string, MessageKey> = {
  logs: "care.sourceLogs",
  requests: "care.sourceRequests",
  checks: "care.sourceChecks",
  health: "care.sourceHealth",
};

export default function CareRunsPage() {
  const { t, lang, errorText } = useI18n();
  const [view, setView] = useState<CareOverview | null>(null);
  const [runs, setRuns] = useState<CareRun[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  // Kept until the start is known to have arrived: pressing again after a lost answer repeats the same request.
  const startKey = useRef<string>(crypto.randomUUID());

  const load = useCallback(async () => {
    try {
      const [overview, history] = await Promise.all([
        api<CareOverview>("/admin/care"), api<{ runs: CareRun[] }>("/admin/care/runs?limit=20"),
      ]);
      setView(overview);
      setRuns(history.runs);
      setError(null);
    } catch (err) {
      setError(err);
    }
  }, []);

  const waiting = Boolean(view?.current);
  // The two answers can come from either side of a run's end, so the history counts too.
  const following = waiting || Boolean(runs?.some((r) => r.state === "queued" || r.state === "running"));
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    const timer = setInterval(() => void load(), following ? 5_000 : 60_000);
    return () => clearInterval(timer);
  }, [load, following]);

  async function act(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      await load();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  const start = () => act(async () => {
    await withIdempotency(startKey.current, () => api("/admin/care/runs", { method: "POST", body: "{}" }));
    startKey.current = crypto.randomUUID();
  });
  const put = (path: string, body: object) => act(() => withIdempotency(crypto.randomUUID(), () =>
    api(path, { method: "PUT", body: JSON.stringify(body) })));

  const names = (sources: string[] | undefined) =>
    (sources ?? []).map((s) => (SOURCE[s] ? t(SOURCE[s]) : s)).join(lang === "ar" ? "، " : ", ");

  function ruleText(s: CareSchedule): string {
    const draft = draftFrom(s);
    const times = s.times.map((time) => clockTime(time, lang)).join(lang === "ar" ? "، " : ", ");
    if (draft.kind === "hour") return t("care.ruleHour");
    if (draft.kind === "day") return t("care.ruleDay", { times });
    if (s.interval_minutes !== null) return t(draft.unit === "days" ? "care.ruleEveryDays" : "care.ruleEveryHours", { n: draft.every });
    return t("care.ruleDays", { days: s.weekdays.map((d) => weekdayName(d, lang)).join(lang === "ar" ? "، " : ", "), times });
  }

  function outcome(run: CareRun): string {
    if (run.state === "failed") return run.reason && REASON[run.reason] ? t(REASON[run.reason]) : t("care.reasonError");
    if (run.state !== "succeeded") return t("care.outcomeWaiting");
    const found = t("care.outcome", { opened: run.summary.opened ?? 0, back: run.summary.came_back ?? 0 });
    const unread = run.summary.unread?.length ? ` ${t("care.unread", { sources: names(run.summary.unread) })}` : "";
    const partial = run.summary.partial?.length ? ` ${t("care.partial", { sources: names(run.summary.partial) })}` : "";
    return found + unread + partial;
  }

  const schedule = view?.schedule;
  const runner = view?.runner;
  const openCount = view ? SEVERITIES.reduce((sum, s) => sum + view.open[s], 0) : 0;

  return (
    <div className="flex flex-col gap-4">
      {error ? <Alert className="mb-0">{errorText(error)}</Alert> : null}
      {runner && runner.state !== "ok" ? (
        <div role="status" className="rounded-sm border border-line bg-surface px-3.5 py-2.5 text-[13.5px]" data-testid="care-runner">
          {t(RUNNER_NOTE[runner.state], { when: formatMoment(runner.last_seen_at, lang) })}
        </div>
      ) : null}

      <div className="grid gap-4 desk:grid-cols-2">
        <Card data-testid="care-analysis">
          <CardHeader>
            <div>
              <CardTitle>{t("care.analysis")}</CardTitle>
              <CardDescription>{t("care.analysisSub")}</CardDescription>
            </div>
            {schedule?.paused ? <Badge tone="warn">{t("care.paused")}</Badge> : null}
          </CardHeader>
          {view === null && !error ? <Skeleton className="h-28 w-full" /> : null}
          {view && schedule ? (
            <>
              <Button variant="primary" size="lg" className="w-full" onClick={() => void start()}
                disabled={busy || runner?.state !== "ok" || waiting}>
                {waiting ? <LoaderCircle aria-hidden="true" className="motion-safe:animate-spin" /> : <Search aria-hidden="true" />}
                {waiting ? t(view.current?.state === "running" ? "care.nowRunning" : "care.nowQueued") : t("care.start")}
              </Button>
              <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-[13.5px]">
                <dt className="text-muted">{t("care.schedule")}</dt>
                <dd data-testid="care-rule">{ruleText(schedule)}</dd>
                <dt className="text-muted">{t("care.nextRun")}</dt>
                <dd>{schedule.paused ? t("care.pausedNext") : schedule.next_runs[0] ? runMoment(schedule.next_runs[0], lang, schedule.timezone) : "—"}</dd>
                <dt className="text-muted">{t("care.lastRun")}</dt>
                <dd>{view.last ? `${formatMoment(view.last.finished_at, lang)}. ${outcome(view.last)}` : t("care.noRun")}</dd>
                {runner && runner.sources.length > 0 ? (
                  <>
                    <dt className="text-muted">{t("care.reads")}</dt>
                    <dd>{names(runner.sources)}</dd>
                  </>
                ) : null}
              </dl>
              <div className="mt-4 flex flex-wrap gap-2">
                <Button size="sm" onClick={() => setEditing(true)}>{t("care.edit")}</Button>
                <Button size="sm" variant="outline" disabled={busy}
                  onClick={() => void put("/admin/care/paused", { paused: !schedule.paused })}>
                  {t(schedule.paused ? "care.resume" : "care.pause")}
                </Button>
              </div>
              <ScheduleEditor schedule={schedule} open={editing} onClose={() => setEditing(false)}
                onSaved={() => { setEditing(false); void load(); }} />
            </>
          ) : null}
        </Card>

        <Card data-testid="care-upgrade">
          <CardHeader>
            <div>
              <CardTitle>{t("care.upgrade")}</CardTitle>
              <CardDescription>{t("care.upgradeSub")}</CardDescription>
            </div>
            <Badge>{t("care.later")}</Badge>
          </CardHeader>
          <p className="text-[13.5px] text-muted">{t("care.upgradeLater")}</p>
        </Card>
      </div>

      {view ? (
        <Card>
          <CardHeader className="mb-2">
            <div>
              <CardTitle>{openCount === 0 ? t("care.noOpen") : t("care.openTitle", { count: openCount })}</CardTitle>
              <CardDescription>
                {SEVERITIES.map((s) => `${t(SEVERITY_LABEL[s])}: ${view.open[s]}`).join(lang === "ar" ? "، " : ", ")}
              </CardDescription>
            </div>
            <Link href="/care/faults" className="text-[13px] font-medium text-accent hover:underline">{t("care.seeFaults")}</Link>
          </CardHeader>
          <label className="flex items-start gap-2.5 text-[13.5px]">
            <input type="checkbox" className="mt-0.5 size-4 accent-[var(--brand)]" checked={view.alerts_on} disabled={busy}
              onChange={(e) => void put("/admin/care/alerts", { on: e.target.checked })} />
            <span>
              {t("care.alerts")}
              <span className="block text-[12.5px] text-muted">{t("care.alertsHelp")}</span>
            </span>
          </label>
        </Card>
      ) : null}

      <Card>
        <CardHeader><CardTitle>{t("care.history")}</CardTitle></CardHeader>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("care.colWhen")}</TableHead>
              <TableHead>{t("care.colBy")}</TableHead>
              <TableHead>{t("care.colState")}</TableHead>
              <TableHead>{t("care.colResult")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {runs?.length === 0 ? <TableEmpty colSpan={4}>{t("care.noRun")}</TableEmpty> : null}
            {runs?.map((run) => (
              <TableRow key={run.id} data-testid="care-run">
                <TableCell>{formatMoment(run.requested_at, lang)}</TableCell>
                <TableCell>{t(run.trigger === "button" ? "care.byButton" : "care.bySchedule")}</TableCell>
                <TableCell><Badge tone={RUN_STATE[run.state].tone}>{t(RUN_STATE[run.state].label)}</Badge></TableCell>
                <TableCell>{outcome(run)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </div>
  );
}
