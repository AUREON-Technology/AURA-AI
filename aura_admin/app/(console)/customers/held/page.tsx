"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { egp } from "@/components/record-payment-panel";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { api, fetchMe } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import { formatMoment } from "@/lib/dates";
import { methodText, paymentTone, paymentsHref } from "@/lib/payments";
import type { HeldPayment, HeldPayments } from "@/lib/types";

// WP-11 (FR-052): the payments a person must look at, across workspaces -- an amount that did not
// match, money held instead of applied, a late payment turned into extra days. Read-only; the
// route (GET /admin/billing/held, aura_core/api/billing.py) is SuperAdmin-only and pages back by time.
const PAGE_SIZE = 50;

const KIND_TONE = { mismatch: "bad", needs_review: "warn", credited: "neutral" } as const;

function rowKey(row: HeldPayment): string {
  return `${row.kind}:${row.at}:${row.payment_id}`;
}

function Why({ row }: { row: HeldPayment }) {
  const { t } = useI18n();
  const d = row.detail;
  const lines: string[] = [];
  if (d.expected !== undefined && d.paid !== undefined) {
    lines.push(t("customers.held.expectedPaid", { expected: egp(d.expected), paid: egp(d.paid) }));
  }
  if (row.kind === "credited" && d.days !== undefined) {
    lines.push(t("customers.held.creditedDays", { days: d.days, plan: d.plan ?? "—" }));
  }
  // The service's own reason, in English: it names the case exactly, as the audit log keeps it.
  if (d.reason) lines.push(d.reason);
  return (
    <div className="text-[12.5px]">{lines.length ? lines.map((line) => <div key={line}>{line}</div>) : "—"}</div>
  );
}

export default function HeldPaymentsPage() {
  const { t, errorText, lang } = useI18n();
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [rows, setRows] = useState<HeldPayment[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);

  function load(before: string | null) {
    setLoading(true);
    setError(null);
    const query = `?limit=${PAGE_SIZE}${before ? `&before=${encodeURIComponent(before)}` : ""}`;
    api<HeldPayments>(`/admin/billing/held${query}`)
      .then((body) => {
        setRows((current) => {
          const seen = new Set(current.map(rowKey));
          return [...current, ...body.held.filter((row) => !seen.has(rowKey(row)))];
        });
        setNext(body.next);
      })
      .catch((err: unknown) => setError(err))
      .finally(() => setLoading(false));
  }

  function start() {
    setError(null);
    fetchMe()
      .then((who) => {
        setAllowed(who.is_super_admin);
        if (who.is_super_admin) load(null);
      })
      .catch((err: unknown) => {
        setAllowed(null);
        setError(err);
      });
  }

  useEffect(start, []);

  return (
    <>
      <PageHeader
        title={t("customers.held.title")}
        actions={
          <Link href="/customers" className="text-[13px] text-muted underline">
            {t("customers.pay.back")}
          </Link>
        }
      >
        {t("customers.held.sub")}
      </PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {allowed === false ? (
        <Alert>{t("customers.superAdminOnly")}</Alert>
      ) : (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("customers.held.colWhen")}</TableHead>
                <TableHead>{t("customers.held.colKind")}</TableHead>
                <TableHead>{t("customers.colWorkspace")}</TableHead>
                <TableHead>{t("customers.held.colPayment")}</TableHead>
                <TableHead>{t("customers.held.colWhy")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => (
                <TableRow key={rowKey(row)} data-testid="held-row">
                  <TableCell>{formatMoment(row.at, lang)}</TableCell>
                  <TableCell>
                    <Badge tone={KIND_TONE[row.kind] ?? "neutral"} dot>
                      {t(`customers.held.kind.${row.kind}` as MessageKey)}
                    </Badge>
                  </TableCell>
                  <TableCell>
                    {row.workspace_id ? (
                      <Link
                        href={paymentsHref(row.workspace_id)}
                        aria-label={t("customers.paymentsFor", { name: row.workspace_name || row.workspace_id })}
                        className="font-medium underline"
                      >
                        {row.workspace_name || row.workspace_id}
                      </Link>
                    ) : (
                      <span className="text-muted">{t("customers.held.erased")}</span>
                    )}
                  </TableCell>
                  <TableCell>
                    {row.payment ? (
                      <>
                        <div>{egp(row.payment.amount_piastres)}</div>
                        <div className="flex flex-wrap items-center gap-1 text-[12px] text-muted">
                          <Badge tone={paymentTone(row.payment)}>{row.payment.status}</Badge>
                          <span>{methodText(row.payment.method, t)}</span>
                          {row.payment.reference ? <code className="text-xs">{row.payment.reference}</code> : null}
                        </div>
                      </>
                    ) : (
                      <code className="text-xs text-muted">{row.payment_id ?? "—"}</code>
                    )}
                  </TableCell>
                  <TableCell>
                    <Why row={row} />
                  </TableCell>
                </TableRow>
              ))}
              {(allowed === null && !error) || (loading && rows.length === 0) ? <TableSkeleton cols={5} /> : null}
              {allowed && !loading && rows.length === 0 && !error ? (
                <TableEmpty colSpan={5}>{t("customers.held.empty")}</TableEmpty>
              ) : null}
            </TableBody>
          </Table>
          {error && !loading && rows.length === 0 ? (
            <div className="mt-4 flex justify-center">
              <Button onClick={() => (allowed ? load(null) : start())}>{t("common.refresh")}</Button>
            </div>
          ) : null}
          {next ? (
            <div className="mt-4 flex justify-center">
              <Button disabled={loading} onClick={() => load(next)}>
                {t("customers.loadMore")}
              </Button>
            </div>
          ) : null}
        </>
      )}
    </>
  );
}
