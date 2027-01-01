"use client";

import { useEffect, useRef, useState } from "react";
import { Plus, X } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogTitle } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/input";
import { api, withIdempotency } from "@/lib/api";
import {
  draftFrom, MAX_TIMES, ruleFrom, runMoment, weekdayName, type CareDraft, type CareKind,
} from "@/lib/care-schedule";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import type { CareSchedule } from "@/lib/types";
import { cn } from "@/lib/utils";

const KINDS: { kind: CareKind; label: MessageKey }[] = [
  { kind: "hour", label: "care.kindHour" },
  { kind: "day", label: "care.kindDay" },
  { kind: "week", label: "care.kindWeek" },
  { kind: "custom", label: "care.kindCustom" },
];
const DAYS = [6, 0, 1, 2, 3, 4, 5]; // the week starts on Sunday

/** A pressed-or-not button, for the kind of schedule and the days. */
function Choice({ on, onClick, label, children }: { on: boolean; onClick: () => void; label?: string; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      aria-label={label}
      onClick={onClick}
      className={cn(
        "h-9 min-w-11 rounded-sm border px-3 text-[13px] font-medium transition-colors",
        on ? "border-brand bg-brand-soft text-fg" : "border-line-strong bg-surface text-muted hover:text-fg",
      )}
    >
      {children}
    </button>
  );
}

function Times({ times, onChange }: { times: string[]; onChange: (times: string[]) => void }) {
  const { t } = useI18n();
  return (
    <div className="flex flex-wrap items-center gap-2">
      {times.map((time, i) => (
        <span key={i} className="inline-flex items-center gap-1">
          <Input
            type="time"
            dir="ltr"
            className="w-32"
            aria-label={t("care.timeLabel", { n: i + 1 })}
            value={time}
            onChange={(e) => onChange(times.map((old, j) => (j === i ? e.target.value : old)))}
          />
          {times.length > 1 ? (
            <Button variant="ghost" size="icon" aria-label={t("care.removeTime", { n: i + 1 })}
              onClick={() => onChange(times.filter((_, j) => j !== i))}>
              <X aria-hidden="true" />
            </Button>
          ) : null}
        </span>
      ))}
      {times.length < MAX_TIMES ? (
        <Button variant="outline" size="sm" onClick={() => onChange([...times, "12:00"])}>
          <Plus aria-hidden="true" />
          {t("care.addTime")}
        </Button>
      ) : null}
    </div>
  );
}

/** When Analysis & Fix runs: by the hour, day, week or a custom rule, with the next runs as the gateway works them out. */
export function ScheduleEditor({
  schedule, open, onClose, onSaved,
}: {
  schedule: CareSchedule;
  open: boolean;
  onClose: () => void;
  onSaved: (schedule: CareSchedule) => void;
}) {
  return (
    <Dialog open={open} onOpenChange={(next) => (next ? undefined : onClose())}>
      <DialogContent className="top-[8vh] max-h-[84vh] w-[min(560px,calc(100vw-32px))] overflow-y-auto">
        {/* Mounted on each opening, so it always starts from the schedule as it stands. */}
        <Editor schedule={schedule} onClose={onClose} onSaved={onSaved} />
      </DialogContent>
    </Dialog>
  );
}

function Editor({ schedule, onClose, onSaved }: {
  schedule: CareSchedule; onClose: () => void; onSaved: (schedule: CareSchedule) => void;
}) {
  const { t, lang, errorText } = useI18n();
  const [draft, setDraft] = useState<CareDraft>(() => draftFrom(schedule));
  const [next, setNext] = useState<string[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const key = useRef<string>(crypto.randomUUID());
  const zone = schedule.timezone;
  const rule = ruleFrom(draft);
  const body = rule ? JSON.stringify({ ...rule, timezone: zone }) : null;
  const change = (part: Partial<CareDraft>) => setDraft((d) => ({ ...d, ...part }));

  useEffect(() => {
    if (body === null) return;
    let live = true;
    const timer = setTimeout(() => {
      api<{ next_runs: string[] }>("/admin/care/schedule/preview", { method: "POST", body })
        .then((answer) => { if (live) { setNext(answer.next_runs); setError(null); } })
        .catch((err: unknown) => { if (live) { setNext(null); setError(err); } });
    }, 250);
    return () => { live = false; clearTimeout(timer); };
  }, [body]);

  async function save() {
    if (!rule) return;
    setBusy(true);
    setError(null);
    try {
      const saved = await withIdempotency(key.current, () => api<CareSchedule>("/admin/care/schedule", {
        method: "PUT",
        body: JSON.stringify({ job: schedule.job, ...rule, timezone: zone, expected_updated_at: schedule.updated_at }),
      }));
      onSaved(saved);
    } catch (err) {
      setError(err);
      key.current = crypto.randomUUID();
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={(event) => { event.preventDefault(); void save(); }} data-testid="care-schedule-editor">
      <DialogTitle>{t("care.editTitle")}</DialogTitle>
      <DialogDescription>{t("care.editSub", { zone })}</DialogDescription>
      <div role="group" aria-label={t("care.kindAria")} className="mt-4 flex flex-wrap gap-2">
        {KINDS.map(({ kind, label }) => (
          <Choice key={kind} on={draft.kind === kind} onClick={() => change({ kind })}>{t(label)}</Choice>
        ))}
      </div>

      <div className="mt-4 flex flex-col gap-3">
        {draft.kind === "hour" ? <p className="text-[13px] text-muted">{t("care.hourHelp")}</p> : null}
        {draft.kind === "day" ? <Times times={draft.times} onChange={(times) => change({ times })} /> : null}
        {draft.kind === "week" ? (
          <div className="flex flex-wrap gap-3">
            <Field className="w-44">
              {t("care.weekday")}
              <Select value={draft.weekday} onChange={(e) => change({ weekday: Number(e.target.value) })}>
                {DAYS.map((day) => <option key={day} value={day}>{weekdayName(day, lang)}</option>)}
              </Select>
            </Field>
            <Field className="w-36">
              {t("care.time")}
              <Input type="time" dir="ltr" value={draft.weekTime} onChange={(e) => change({ weekTime: e.target.value })} />
            </Field>
          </div>
        ) : null}
        {draft.kind === "custom" ? (
          <>
            <Field className="w-64">
              {t("care.customHow")}
              <Select value={draft.customMode} onChange={(e) => change({ customMode: e.target.value as CareDraft["customMode"] })}>
                <option value="days">{t("care.customDays")}</option>
                <option value="every">{t("care.customEvery")}</option>
              </Select>
            </Field>
            {draft.customMode === "days" ? (
              <>
                <div role="group" aria-label={t("care.daysAria")} className="flex flex-wrap gap-1.5">
                  {DAYS.map((day) => (
                    <Choice
                      key={day}
                      on={draft.weekdays.includes(day)}
                      label={weekdayName(day, lang)}
                      onClick={() => change({
                        weekdays: draft.weekdays.includes(day) ? draft.weekdays.filter((d) => d !== day) : [...draft.weekdays, day],
                      })}
                    >
                      {weekdayName(day, lang, "short")}
                    </Choice>
                  ))}
                </div>
                <Times times={draft.times} onChange={(times) => change({ times })} />
              </>
            ) : (
              <div className="flex flex-wrap gap-3">
                <Field className="w-28">
                  {t("care.every")}
                  <Input dir="ltr" inputMode="numeric" value={draft.every} onChange={(e) => change({ every: e.target.value.trim() })} />
                </Field>
                <Field className="w-36">
                  {t("care.unit")}
                  <Select value={draft.unit} onChange={(e) => change({ unit: e.target.value as CareDraft["unit"] })}>
                    <option value="hours">{t("care.hours")}</option>
                    <option value="days">{t("care.days")}</option>
                  </Select>
                </Field>
              </div>
            )}
          </>
        ) : null}
      </div>

      <div className="mt-4 rounded-sm bg-surface-variant px-3.5 py-2.5 text-[13px]" data-testid="care-next-runs" aria-live="polite">
        {rule === null ? t("care.notYet") : (
          <>
            <span className="font-medium">{t("care.nextRuns")}</span>{" "}
            <span className="text-muted">{next ? next.map((iso) => runMoment(iso, lang, zone)).join(lang === "ar" ? "، " : ", ") : "…"}</span>
          </>
        )}
      </div>
      {error ? <Alert className="mt-3 mb-0">{errorText(error)}</Alert> : null}
      <DialogFooter>
        <Button variant="ghost" onClick={onClose}>{t("common.cancel")}</Button>
        <Button type="submit" variant="primary" disabled={busy || rule === null}>{t("care.save")}</Button>
      </DialogFooter>
    </form>
  );
}
