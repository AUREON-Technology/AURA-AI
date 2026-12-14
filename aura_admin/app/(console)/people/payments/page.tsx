"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { egp } from "@/components/record-payment-panel";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { api, fetchMe } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import { formatMoment } from "@/lib/dates";
import { methodText, paymentTone } from "@/lib/payments";
import type { PaymentHistory, PaymentRow } from "@/lib/types";

// WP-11 (FR-052): one workspace's payment history, newest first. Read-only; the route
// (GET /admin/customers/{workspace_id}/payments, aura_core/api/billing.py) is SuperAdmin-only.
const PAGE_SIZE = 50;

function PricingCell({ payment }: { payment: PaymentRow }) {
  const { t } = useI18n();
  const p = payment.pricing;
  if (!p) return <span className="text-[12px] text-muted">{t("customers.pay.noPricing")}</span>;
  return (
    <div className="text-[12px] text-muted">
      <div>
        {t("customers.pay.pricingLine", {
          net: egp(p.net_piastres),
          vat: egp(p.vat_piastres),
          rate: (p.vat_rate_bp / 100).toString(),
        })}
      </div>
      {p.discount_percent > 0 ? (
        <div>{t("customers.pay.discountLine", { percent: p.discount_percent, list: egp(p.list_net_piastres) })}</div>
      ) : null}
      {p.proration_piastres ? (
        <div>{t("customers.pay.prorationLine", { amount: egp(p.proration_piastres) })}</div>
      ) : null}
    </div>
  );
}

/** With no workspace in the address, the tab asks for one instead of showing an empty table. */
function WorkspacePicker() {
  const { t } = useI18n();
  const router = useRouter();
  const [value, setValue] = useState("");
  return (
    <form
      className="mt-4 flex max-w-md flex-wrap items-end gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        const id = value.trim();
        if (id) router.push(`/people/payments?workspace=${encodeURIComponent(id)}`);
      }}
    >
      <Field className="flex-1">
        {t("people.payments.workspace")}
        <Input value={value} onChange={(event) => setValue(event.target.value)} autoComplete="off" />
      </Field>
      <Button type="submit" disabled={!value.trim()}>
        {t("people.payments.open")}
      </Button>
    </form>
  );
}

function History() {
  const { t, errorText, lang } = useI18n();
  const workspaceId = useSearchParams().get("workspace") ?? "";
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [rows, setRows] = useState<PaymentRow[]>([]);
  const [name, setName] = useState<string | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);

  function load(before: string | null) {
    setLoading(true);
    setError(null);
    const query = `?limit=${PAGE_SIZE}${before ? `&before=${encodeURIComponent(before)}` : ""}`;
    api<PaymentHistory>(`/admin/customers/${encodeURIComponent(workspaceId)}/payments${query}`)
      .then((body) => {
        setName(body.workspace_name);
        // Appended by id, so a repeated "Load more" can never show a payment twice.
        setRows((current) => {
          const seen = new Set(current.map((row) => row.id));
          return [...current, ...body.payments.filter((row) => !seen.has(row.id))];
        });
        setNext(body.next);
      })
      .catch((err: unknown) => setError(err))
      .finally(() => setLoading(false));
  }

  function start() {
    setError(null);
    setRows([]);
    setNext(null);
    fetchMe()
      .then((who) => {
        setAllowed(who.is_super_admin);
        if (who.is_super_admin && workspaceId) load(null);
      })
      .catch((err: unknown) => {
        setAllowed(null);
        setError(err);
      });
  }

  // Runs again only when the workspace in the address changes.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(start, [workspaceId]);

  return (
    <>
      <PageHeader
        title={t("customers.pay.title", { name: name || workspaceId || "—" })}
        actions={
          <Link href="/people/workspaces" className="text-[13px] text-muted underline">
            {t("customers.pay.back")}
          </Link>
        }
      >
        {t("customers.pay.sub")}
      </PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {allowed === false ? (
        <Alert>{t("customers.superAdminOnly")}</Alert>
      ) : !workspaceId ? (
        <>
          <Alert>{t("customers.pay.noWorkspace")}</Alert>
          <WorkspacePicker />
        </>
      ) : (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("customers.pay.colCreated")}</TableHead>
                <TableHead>{t("customers.pay.colAmount")}</TableHead>
                <TableHead>{t("common.status")}</TableHead>
                <TableHead>{t("customers.pay.colMethod")}</TableHead>
                <TableHead>{t("customers.pay.colPurpose")}</TableHead>
                <TableHead>{t("customers.pay.colReference")}</TableHead>
                <TableHead>{t("customers.pay.colDates")}</TableHead>
                <TableHead>{t("customers.pay.colPricing")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => (
                <TableRow key={row.id} data-testid="payment-row">
                  <TableCell>
                    <div>{formatMoment(row.created_at, lang)}</div>
                    <code className="text-[11px] text-muted">{row.id}</code>
                  </TableCell>
                  <TableCell>
                    <div>{egp(row.amount_piastres)}</div>
                    <div className="text-[12px] text-muted">
                      {row.plan} × {row.seats}
                    </div>
                  </TableCell>
                  <TableCell>
                    <div className="flex flex-wrap gap-1">
                      <Badge tone={paymentTone(row)} dot>
                        {row.status}
                      </Badge>
                      {row.held ? <Badge tone="bad">{t("customers.pay.held")}</Badge> : null}
                    </div>
                  </TableCell>
                  <TableCell className="text-muted">{methodText(row.method, t)}</TableCell>
                  <TableCell className="text-muted">
                    {row.purpose === "initial" || row.purpose === "renewal"
                      ? t(`customers.pay.purpose.${row.purpose}` as MessageKey)
                      : row.purpose}
                  </TableCell>
                  <TableCell>
                    <code className="text-xs">{row.reference ?? "—"}</code>
                  </TableCell>
                  <TableCell className="text-[12px] text-muted">
                    {row.paid_at ? <div>{t("customers.pay.paidOn", { date: formatMoment(row.paid_at, lang) })}</div> : null}
                    {row.expires_at ? <div>{t("customers.pay.expiresOn", { date: formatMoment(row.expires_at, lang) })}</div> : null}
                    {!row.paid_at && !row.expires_at ? "—" : null}
                  </TableCell>
                  <TableCell>
                    <PricingCell payment={row} />
                  </TableCell>
                </TableRow>
              ))}
              {(allowed === null && !error) || (loading && rows.length === 0) ? <TableSkeleton cols={8} /> : null}
              {allowed && !loading && rows.length === 0 && !error ? (
                <TableEmpty colSpan={8}>{t("customers.pay.empty")}</TableEmpty>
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

export default function CustomerPaymentsPage() {
  // useSearchParams needs a Suspense boundary for the page to build.
  return (
    <Suspense fallback={null}>
      <History />
    </Suspense>
  );
}
