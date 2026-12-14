"use client";

import { Suspense, useCallback, useEffect, useId, useState, type ReactNode } from "react";
import { useSearchParams } from "next/navigation";

import { ListFilter } from "lucide-react";

import { useMe } from "@/components/me-context";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { api } from "@/lib/api";
import { CHANGE_TONE, changeText } from "@/lib/changes";
import type { ChangeRow } from "@/lib/control";
import { formatMoment } from "@/lib/dates";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import type { AuditEvent } from "@/lib/types";

// History (2026-12-13): the audit log (GET /admin/audit, Admin) and the control center's change
// journal (GET /admin/control/changes, Super Admin; it was Settings > Changes) in one list, newest
// first, with a source filter. Each source keeps its own reads: the audit log pages back with
// `before` (audit A5) and filters by action prefix on the gateway; the journal is its last 100
// changes, filtered by the same prefix here.

type Source = "all" | "audit" | "changes";

const SOURCES: { value: Source; label: MessageKey }[] = [
  { value: "all", label: "history.source.all" },
  { value: "audit", label: "history.source.audit" },
  { value: "changes", label: "history.source.changes" },
];

function parseSource(value: string | null): Source {
  return value === "audit" || value === "changes" ? value : "all";
}

type Entry = {
  key: string;
  source: "audit" | "changes";
  at: number;
  /** An audit event may carry no time; it then sorts last. */
  iso: string | null;
  who: ReactNode;
  what: ReactNode;
  result: ReactNode;
};

function time(iso: string | null): number {
  if (!iso) return 0;
  const value = Date.parse(iso);
  return Number.isNaN(value) ? 0 : value;
}

function HistoryList() {
  const { t, lang, errorText } = useI18n();
  const me = useMe();
  const superAdmin = Boolean(me?.is_super_admin);
  const requested = parseSource(useSearchParams().get("source"));
  const [source, setSource] = useState<Source>(requested);
  // Only a Super Admin can read the change journal; anyone else sees the audit log alone.
  const shown: Source = superAdmin ? source : "audit";
  const sourceId = useId();

  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [action, setAction] = useState("");
  const [filter, setFilter] = useState("");
  const [auditError, setAuditError] = useState<unknown>(null);
  const [auditLoaded, setAuditLoaded] = useState(false);
  // Audit A5: the gateway pages back with `before`; null once the oldest page is shown.
  const [nextBefore, setNextBefore] = useState<string | null>(null);

  const [changes, setChanges] = useState<ChangeRow[] | null>(null);
  const [changesError, setChangesError] = useState<unknown>(null);

  // A link to /history?source=... while History is already open changes the source too.
  useEffect(() => {
    setSource(requested);
  }, [requested]);

  // Stable across renders (state setters are), so the mount-time effect lists it as its one
  // dependency instead of silencing react-hooks/exhaustive-deps (audit G-10 lint gate).
  const loadAudit = useCallback((next: string, before?: string) => {
    const params = new URLSearchParams();
    if (next) params.set("action", next);
    if (before) params.set("before", before);
    const query = params.size ? `?${params.toString()}` : "";
    api<{ events: AuditEvent[]; next_before?: string | null }>(`/admin/audit${query}`)
      .then((body) => {
        setEvents((current) => (before ? [...current, ...body.events] : body.events));
        setNextBefore(body.next_before ?? null);
        setFilter(next);
        setAuditError(null); // audit A8: a successful reload clears an earlier failure
      })
      .catch((err: unknown) => setAuditError(err))
      .finally(() => setAuditLoaded(true));
  }, []);

  useEffect(() => {
    loadAudit("");
  }, [loadAudit]);

  useEffect(() => {
    if (!superAdmin) return;
    api<{ changes: ChangeRow[] }>("/admin/control/changes?limit=100")
      .then((body) => setChanges(body.changes))
      .catch((err: unknown) => setChangesError(err));
  }, [superAdmin]);

  const entries: Entry[] = [];
  if (shown !== "changes") {
    events.forEach((row, index) =>
      entries.push({
        key: `audit-${row.at}-${index}`,
        source: "audit",
        at: time(row.at),
        iso: row.at,
        who: (
          <>
            {row.actor} <span className="text-muted">({row.actor_role})</span>
          </>
        ),
        what: (
          <>
            <code className="text-xs">{row.action}</code> <span className="text-muted">{row.resource}</span>
          </>
        ),
        result: row.outcome,
      }),
    );
  }
  if (shown !== "audit") {
    (changes ?? [])
      .filter((row) => !filter || row.action.startsWith(filter))
      .forEach((row) =>
        entries.push({
          key: `change-${row.change_id}`,
          source: "changes",
          at: time(row.created_at),
          iso: row.created_at,
          who: <span className="break-all">{row.actor}</span>,
          what: (
            <>
              <div>{changeText(row, t)}</div>
              {row.reason ? <div className="text-[12px] text-muted">{row.reason}</div> : null}
            </>
          ),
          result: <Badge tone={CHANGE_TONE[row.status]}>{t(`settings.changes.status.${row.status}` as MessageKey)}</Badge>,
        }),
      );
  }
  // Newest first; the sort is stable, so each source keeps its own order between equal times.
  entries.sort((a, b) => b.at - a.at);

  const loading =
    (shown !== "changes" && !auditLoaded) || (shown !== "audit" && changes === null && !changesError);
  const empty =
    shown === "audit" ? t("audit.empty") : shown === "changes" ? t("settings.changes.empty") : t("history.empty");
  const cols = superAdmin ? 5 : 4;
  const auditFailed = Boolean(auditError) && shown !== "changes";
  const changesFailed = Boolean(changesError) && shown !== "audit";

  return (
    <>
      <PageHeader title={t("nav.history")}>{t("history.sub")}</PageHeader>
      {auditFailed ? <Alert>{errorText(auditError)}</Alert> : null}
      {changesFailed ? <Alert>{errorText(changesError)}</Alert> : null}
      <form
        className="mb-4 flex flex-wrap items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          loadAudit(action);
        }}
      >
        {superAdmin ? (
          <>
            <label htmlFor={sourceId} className="text-[13px] text-muted">
              {t("history.source")}
            </label>
            <Select
              id={sourceId}
              className="w-auto"
              value={source}
              onChange={(event) => setSource(parseSource(event.target.value))}
            >
              {SOURCES.map((option) => (
                <option key={option.value} value={option.value}>
                  {t(option.label)}
                </option>
              ))}
            </Select>
          </>
        ) : null}
        <Input
          className="w-full max-w-xs"
          value={action}
          onChange={(e) => setAction(e.target.value)}
          placeholder={t("audit.actionPlaceholder")}
          aria-label={t("audit.actionPlaceholder")}
        />
        <Button type="submit">
          <ListFilter aria-hidden="true" />
          {t("audit.filter")}
        </Button>
      </form>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{t("audit.colWhen")}</TableHead>
            {superAdmin ? <TableHead>{t("history.colSource")}</TableHead> : null}
            <TableHead>{t("audit.colActor")}</TableHead>
            <TableHead>{t("settings.changes.what")}</TableHead>
            <TableHead>{t("audit.colOutcome")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {entries.map((entry) => (
            <TableRow key={entry.key} data-testid={entry.source === "changes" ? "change-row" : "audit-row"}>
              <TableCell className="whitespace-nowrap text-muted" title={entry.iso ?? undefined}>
                {formatMoment(entry.iso, lang)}
              </TableCell>
              {superAdmin ? (
                <TableCell>
                  <Badge tone={entry.source === "changes" ? "brand" : "neutral"}>
                    {t(entry.source === "changes" ? "history.source.changes" : "history.source.audit")}
                  </Badge>
                </TableCell>
              ) : null}
              <TableCell>{entry.who}</TableCell>
              <TableCell>{entry.what}</TableCell>
              <TableCell>{entry.result}</TableCell>
            </TableRow>
          ))}
          {loading ? <TableSkeleton cols={cols} /> : null}
          {!loading && entries.length === 0 && !auditFailed && !changesFailed ? (
            <TableEmpty colSpan={cols}>{empty}</TableEmpty>
          ) : null}
        </TableBody>
      </Table>
      {nextBefore && shown !== "changes" ? (
        <div className="mt-4 flex justify-center">
          <Button onClick={() => loadAudit(filter, nextBefore)}>{t("customers.loadMore")}</Button>
        </div>
      ) : null}
    </>
  );
}

export default function HistoryPage() {
  return (
    <Suspense>
      <HistoryList />
    </Suspense>
  );
}
