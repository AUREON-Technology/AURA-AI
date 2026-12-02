"use client";

import { useCallback, useEffect, useState } from "react";

import { ListFilter } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { useI18n } from "@/lib/i18n/context";
import { api } from "@/lib/api";
import type { AuditEvent } from "@/lib/types";

export default function AuditPage() {
  const { t, errorText } = useI18n();
  const [rows, setRows] = useState<AuditEvent[]>([]);
  const [action, setAction] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [loaded, setLoaded] = useState(false);
  // Audit A5: the gateway pages back with `before`; null once the oldest page is shown.
  const [nextBefore, setNextBefore] = useState<string | null>(null);
  const [filter, setFilter] = useState("");

  // Stable across renders (state setters are), so the mount-time effect below can list it as its
  // one dependency instead of silencing react-hooks/exhaustive-deps (audit G-10 lint gate).
  const load = useCallback((next: string, before?: string) => {
    const params = new URLSearchParams();
    if (next) params.set("action", next);
    if (before) params.set("before", before);
    const query = params.size ? `?${params.toString()}` : "";
    api<{ events: AuditEvent[]; next_before?: string | null }>(`/admin/audit${query}`)
      .then((body) => {
        setRows((current) => (before ? [...current, ...body.events] : body.events));
        setNextBefore(body.next_before ?? null);
        setFilter(next);
        setError(null); // audit A8: a successful reload clears an earlier failure
      })
      .catch((err: unknown) => setError(err))
      .finally(() => setLoaded(true));
  }, []);

  useEffect(() => {
    load("");
  }, [load]);

  return (
    <>
      <PageHeader title={t("nav.audit")}>{t("audit.sub")}</PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      <form
        className="mb-4 flex flex-wrap items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          load(action);
        }}
      >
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
            <TableHead>{t("audit.colActor")}</TableHead>
            <TableHead>{t("audit.colAction")}</TableHead>
            <TableHead>{t("audit.colResource")}</TableHead>
            <TableHead>{t("audit.colOutcome")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row, index) => (
            <TableRow key={`${row.at}-${index}`}>
              <TableCell className="whitespace-nowrap text-muted">{row.at}</TableCell>
              <TableCell>
                {row.actor} <span className="text-muted">({row.actor_role})</span>
              </TableCell>
              <TableCell>
                <code className="text-xs">{row.action}</code>
              </TableCell>
              <TableCell>{row.resource}</TableCell>
              <TableCell>{row.outcome}</TableCell>
            </TableRow>
          ))}
          {!loaded ? <TableSkeleton cols={5} /> : null}
          {loaded && rows.length === 0 && !error ? <TableEmpty colSpan={5}>{t("audit.empty")}</TableEmpty> : null}
        </TableBody>
      </Table>
      {nextBefore ? (
        <div className="mt-4 flex justify-center">
          <Button onClick={() => load(filter, nextBefore)}>
            {t("customers.loadMore")}
          </Button>
        </div>
      ) : null}
    </>
  );
}
