"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { SeverityBadge } from "@/components/care/severity-badge";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogTitle } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { api, withIdempotency } from "@/lib/api";
import { formatMoment } from "@/lib/dates";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import type { CareFault, CareMap, CareNote } from "@/lib/types";
import { cn } from "@/lib/utils";

// What system care found. The words of a fault come from AURA's own code only: the gateway removes names, numbers
// and anything a person typed before it stores a line, and they are shown here as plain text. A fault AURA knows has
// a name and a meaning in both languages (aura_core/care/known.py); its own line is then under Details.

const STATES: { state: CareFault["state"]; label: MessageKey; empty: MessageKey }[] = [
  { state: "open", label: "care.stateOpen", empty: "care.emptyOpen" },
  { state: "set_aside", label: "care.stateAside", empty: "care.emptyAside" },
  { state: "gone", label: "care.stateGone", empty: "care.emptyGone" },
];
const KIND: Record<CareFault["kind"], MessageKey> = {
  log: "care.kindLog",
  request: "care.kindRequest",
  check: "care.kindCheck",
  health: "care.kindHealth",
};

export default function CareFaultsPage() {
  const { t, lang, errorText } = useI18n();
  const [state, setState] = useState<CareFault["state"]>("open");
  const [faults, setFaults] = useState<CareFault[] | null>(null);
  const [parts, setParts] = useState<Record<string, string>>({});
  const [notes, setNotes] = useState<{ rows: CareNote[]; at: string | null }>({ rows: [], at: null });
  const [showNotes, setShowNotes] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [aside, setAside] = useState<CareFault | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const latest = useRef(state);

  const load = useCallback(async (wanted: CareFault["state"]) => {
    latest.current = wanted;
    try {
      const body = await api<{ faults: CareFault[]; notes?: CareNote[]; notes_at?: string | null }>(
        `/admin/care/faults?state=${wanted}`);
      // A slow answer for the tab before must not land in this one.
      if (latest.current !== wanted) return;
      setFaults(body.faults);
      setNotes({ rows: body.notes ?? [], at: body.notes_at ?? null });
      setError(null);
    } catch (err) {
      if (latest.current === wanted) setError(err);
    }
  }, []);

  useEffect(() => { void load(state); }, [load, state]);
  useEffect(() => {
    // Only for the names of the parts; without them a fault shows no part.
    api<CareMap>("/admin/care/map")
      .then((map) => setParts(Object.fromEntries(
        map.modules.flatMap((m) => m.parts.map((p) => [p.key, `${m.name[lang]} / ${p.name[lang]}`])))))
      .catch(() => undefined);
  }, [lang]);

  async function decide(send: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await withIdempotency(crypto.randomUUID(), send);
      setAside(null);
      setReason("");
      await load(state);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  const leave = (fault: CareFault) => decide(() => api(`/admin/care/faults/${encodeURIComponent(fault.id)}/set-aside`, {
    method: "POST", body: JSON.stringify({ reason: reason.trim() || null }),
  }));
  const reopen = (fault: CareFault) => decide(() => api(`/admin/care/faults/${encodeURIComponent(fault.id)}/reopen`, {
    method: "POST",
  }));

  if (showNotes) return <Notes notes={notes.rows} at={notes.at} onBack={() => setShowNotes(false)} />;

  return (
    <div className="flex flex-col gap-3">
      <div role="group" aria-label={t("care.statesAria")} className="flex flex-wrap gap-2">
        {STATES.map((s) => (
          <Button key={s.state} size="sm" variant={s.state === state ? "default" : "outline"} aria-pressed={s.state === state}
            onClick={() => { if (s.state !== state) { setFaults(null); setState(s.state); } }}>
            {t(s.label)}
          </Button>
        ))}
      </div>
      {error && !aside ? <Alert className="mb-0">{errorText(error)}</Alert> : null}
      {faults === null && !error ? <Skeleton className="h-24 w-full" /> : null}
      {faults?.length === 0 ? (
        <Card><p className="text-[13.5px] text-muted">{t(STATES.find((s) => s.state === state)!.empty)}</p></Card>
      ) : null}
      {faults?.map((fault) => (
        <Card key={fault.id} className="p-4" data-testid="care-fault">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <SeverityBadge severity={fault.severity} />
                {fault.came_back ? <Badge tone="warn">{t("care.cameBack")}</Badge> : null}
                <span className="text-[12.5px] text-muted">{t(KIND[fault.kind])}</span>
              </div>
              {fault.name ? (
                <p className="mt-2 font-medium [overflow-wrap:anywhere]">{fault.name[lang]}</p>
              ) : (
                <p dir="ltr" className="mt-2 text-start font-medium [overflow-wrap:anywhere]">{fault.title}</p>
              )}
              {fault.meaning ? <p className="mt-1 text-[13.5px]">{fault.meaning[lang]}</p> : null}
              <p className="mt-1 text-[12.5px] text-muted">
                {fault.ran_at
                  ? t("care.checkRan", { when: formatMoment(fault.ran_at, lang) })
                  : t("care.seen", { count: fault.count, service: fault.service, when: formatMoment(fault.last_seen_at, lang) })}
                {fault.part && parts[fault.part] ? ` ${parts[fault.part]}` : ""}
              </p>
              {fault.state === "set_aside" && fault.reason ? (
                <p className="mt-1 text-[13px]">{t("care.reasonGiven", { reason: fault.reason })}</p>
              ) : null}
            </div>
            {fault.state === "open" ? (
              <Button size="sm" variant="outline" disabled={busy} onClick={() => { setError(null); setReason(""); setAside(fault); }}>
                {t("care.setAside")}
              </Button>
            ) : null}
            {fault.state === "set_aside" ? (
              <Button size="sm" variant="outline" disabled={busy} onClick={() => void reopen(fault)}>{t("care.reopen")}</Button>
            ) : null}
          </div>
          <details className="mt-2 text-[13px]">
            <summary className="w-fit cursor-pointer text-muted hover:text-fg">{t("care.details")}</summary>
            <p className="mt-2 text-muted">{t("care.firstSeen", { when: formatMoment(fault.first_seen_at, lang) })}</p>
            <Days days={fault.days} />
            {fault.samples.map((sample) => (
              <code key={sample} dir="ltr" className="mt-1.5 block rounded-sm bg-surface-variant px-2.5 py-1.5 text-start text-xs [overflow-wrap:anywhere]">
                {sample}
              </code>
            ))}
            {fault.samples.length === 0 && !fault.ran_at ? <p className="text-muted">{t("care.noSamples")}</p> : null}
          </details>
        </Card>
      ))}

      {state === "open" && notes.rows.length > 0 ? (
        <Card className="p-4" data-testid="care-notes-line">
          <p className="text-[13.5px]">
            {t("care.notesKinds", { kinds: new Set(notes.rows.map((n) => n.key)).size })}{" "}
            {t("care.notesTimes", { count: notes.rows.reduce((sum, n) => sum + n.count, 0) })}
          </p>
          <Button size="sm" variant="outline" className="mt-2" onClick={() => setShowNotes(true)}>{t("care.notesSee")}</Button>
        </Card>
      ) : null}

      <Dialog open={aside !== null} onOpenChange={(open) => { if (!open) setAside(null); }}>
        <DialogContent>
          <form onSubmit={(event) => { event.preventDefault(); if (aside) void leave(aside); }}>
            <DialogTitle>{t("care.asideTitle")}</DialogTitle>
            <DialogDescription>{t("care.asideSub")}</DialogDescription>
            <Field className="mt-4">
              {t("care.asideReason")}
              <Input maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />
            </Field>
            {error ? <Alert className="mt-3 mb-0">{errorText(error)}</Alert> : null}
            <DialogFooter>
              <Button variant="ghost" onClick={() => setAside(null)}>{t("common.cancel")}</Button>
              <Button type="submit" variant="primary" disabled={busy}>{t("care.setAside")}</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}

/** The harmless lines of the last look, one row for each kind, with why it is harmless. */
function Notes({ notes, at, onBack }: { notes: CareNote[]; at: string | null; onBack: () => void }) {
  const { t, lang } = useI18n();
  const kinds = new Map<string, { note: CareNote; count: number; services: string[] }>();
  for (const note of notes) {
    const held = kinds.get(note.key) ?? { note, count: 0, services: [] };
    kinds.set(note.key, { note, count: held.count + note.count, services: [...held.services, note.service] });
  }
  const rows = [...kinds.values()].sort((a, b) => b.count - a.count);
  return (
    <div className="flex flex-col gap-3">
      <div>
        <Button autoFocus size="sm" variant="outline" onClick={onBack}>{t("care.notesBack")}</Button>
        <h2 className="mt-3 text-[17px] font-semibold">{t("care.notesTitle")}</h2>
        {at ? <p className="mt-1 text-[13px] text-muted">{t("care.notesSub", { when: formatMoment(at, lang) })}</p> : null}
      </div>
      <ul className="flex flex-col gap-2">
        {rows.map(({ note, count, services }) => (
          <li key={note.key}>
            <Card className="flex items-start justify-between gap-3 p-4" data-testid="care-note">
              <div className="min-w-0">
                <p className="font-medium">{note.name[lang]}</p>
                <p className="mt-1 text-[13.5px]">{note.reason[lang]}</p>
                <p className="mt-1 text-[12.5px] text-muted" dir="ltr">
                  <span className="[overflow-wrap:anywhere]">{services.join(", ")}</span>
                </p>
              </div>
              <Badge>{count}</Badge>
            </Card>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** How often it was seen on each of its last days: a bar and its number, so the number never depends on the bar. */
function Days({ days }: { days: Record<string, number> }) {
  const { t } = useI18n();
  const rows = Object.entries(days).sort(([a], [b]) => a.localeCompare(b));
  const most = Math.max(1, ...rows.map(([, n]) => n));
  if (rows.length === 0) return null;
  return (
    <ul aria-label={t("care.daysSeen")} className="my-2 flex flex-col gap-1">
      {rows.map(([day, n]) => (
        <li key={day} className="grid grid-cols-[86px_minmax(0,1fr)_auto] items-center gap-2 text-xs text-muted" dir="ltr">
          <span className="tabular-nums">{day}</span>
          <span className="h-1.5 rounded-full bg-surface-variant">
            <span className={cn("block h-1.5 rounded-full bg-brand")} style={{ width: `${Math.max(2, (n / most) * 100)}%` }} />
          </span>
          <span className="tabular-nums text-fg">{n}</span>
        </li>
      ))}
    </ul>
  );
}
