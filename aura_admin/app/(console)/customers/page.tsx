"use client";

import Link from "next/link";
import { useEffect, useId, useMemo, useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DiscountAction } from "@/components/discount-action";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { RecordPaymentPanel, egp, type PaymentTarget } from "@/components/record-payment-panel";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { api, fetchMe } from "@/lib/api";
import { StepUp } from "@/lib/control";
import { formatDay, formatMoment } from "@/lib/dates";
import { paymentsHref } from "@/lib/payments";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import type { BillingCycleResult, Customer, CustomersPage, Me, SellablePlan } from "@/lib/types";

// SaaS P1-F3 (spec §5.4 "Owner tooling"): customers, one audited write (extend grace), and (P1-G)
// recording a payment received outside the system. Every route is SuperAdmin-only
// (aura_core/api/billing.py), so nobody else is sent to them. Recording needs a step-up grant.
const PAGE_SIZE = 50;
// BillingService.extend_grace refuses anything else with 409; a store owns its own subscriptions.
const GRACE_PROVIDERS = new Set(["fawry", "manual"]);
const BEHIND = new Set(["past_due", "grace", "expired"]);

function statusTone(status: string) {
  if (status === "active") return "ok" as const;
  if (status === "past_due" || status === "grace") return "warn" as const;
  if (status === "expired" || status === "canceled") return "bad" as const;
  return "neutral" as const;
}

function GraceAction({ row, onDone }: { row: Customer; onDone: (graceUntil: string) => void }) {
  const { t } = useI18n();
  const [days, setDays] = useState("7");
  const daysId = useId();
  const name = row.workspace_name || row.workspace_id;
  return (
    <ConfirmDialog
      title={t("customers.extendTitle", { name })}
      confirmText={t("customers.extendWord")}
      label={t("customers.extendFor", { name })}
      body={
        <div className="flex flex-col gap-1.5">
          <label htmlFor={daysId} className="text-[12.5px] font-medium text-muted">
            {t("customers.days")}
          </label>
          <Input
            id={daysId}
            // No native min/max/step: the browser would block the submit with its own untranslated
            // bubble; the range check in onConfirm says it in the console's language instead.
            type="number"
            inputMode="numeric"
            value={days}
            onChange={(e) => setDays(e.target.value)}
          />
          <p className="text-[12px] text-muted">{t("customers.daysHelp")}</p>
        </div>
      }
      onConfirm={async () => {
        const value = Number(days);
        if (!/^\d+$/.test(days.trim()) || value < 1 || value > 30) {
          throw new Error(t("customers.daysRange"));
        }
        const result = await api<{ status: string; grace_until: string }>(
          `/admin/customers/${encodeURIComponent(row.workspace_id)}/extend-grace`,
          { method: "POST", body: JSON.stringify({ days: value }) },
        );
        onDone(result.grace_until);
      }}
    >
      {t("customers.extend")}
    </ConfirmDialog>
  );
}

function VoidAction({ row, stepUp, onDone }: { row: Customer; stepUp: StepUp; onDone: () => void }) {
  const { t } = useI18n();
  const [reason, setReason] = useState("");
  const reasonId = useId();
  const name = row.workspace_name || row.workspace_id;
  return (
    <ConfirmDialog
      title={t("customers.voidTitle", { name })}
      confirmText={t("customers.voidWord")}
      label={t("customers.voidFor", { name })}
      body={
        <div className="flex flex-col gap-1.5">
          <p className="text-[13px]">{t("customers.voidBody")}</p>
          <label htmlFor={reasonId} className="text-[12.5px] font-medium text-muted">
            {t("customers.voidReason")}
          </label>
          <Input id={reasonId} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
        </div>
      }
      onConfirm={async () => {
        if (!reason.trim()) throw new Error(t("customers.voidReasonNeeded"));
        await stepUp.write(`/admin/customers/${encodeURIComponent(row.workspace_id)}/void-payment`, {
          payment_id: row.last_payment?.id,
          reason: reason.trim(),
        });
        setReason("");
        onDone();
      }}
    >
      {t("customers.void")}
    </ConfirmDialog>
  );
}

export default function CustomersPage() {
  const { t, errorText, lang } = useI18n();
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [rows, setRows] = useState<Customer[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const [me, setMe] = useState<Me | null>(null);
  const [plans, setPlans] = useState<SellablePlan[]>([]);
  // null: closed; {target: null}: add a customer (find them first); {target}: this workspace.
  const [panel, setPanel] = useState<{ target: PaymentTarget | null } | null>(null);
  const [cycle, setCycle] = useState<BillingCycleResult | null>(null);
  const stepUp = useMemo(() => (me ? new StepUp(me.email) : null), [me]);

  function load(after: string | null) {
    setLoading(true);
    setError(null);
    const query = `?limit=${PAGE_SIZE}${after ? `&after=${encodeURIComponent(after)}` : ""}`;
    api<CustomersPage>(`/admin/customers${query}`)
      .then((body) => {
        // Appended by id, so a repeated "Load more" can never show a row twice.
        setRows((current) => {
          const seen = new Set(current.map((row) => row.workspace_id));
          return [...current, ...body.customers.filter((row) => !seen.has(row.workspace_id))];
        });
        setNext(body.next);
        if (body.plans) setPlans(body.plans);
      })
      .catch((err: unknown) => setError(err))
      .finally(() => setLoading(false));
  }

  function start() {
    setError(null);
    fetchMe()
      .then((who) => {
        setMe(who);
        setAllowed(who.is_super_admin);
        if (who.is_super_admin) load(null);
      })
      .catch((err: unknown) => {
        setAllowed(null);
        setError(err);
      });
  }

  useEffect(start, []);

  function reload() {
    setRows([]);
    setNext(null);
    load(null);
  }

  function paymentVoided(workspaceId: string) {
    setRows((current) =>
      current.map((row) =>
        row.workspace_id === workspaceId
          ? { ...row, status: "expired", last_payment: row.last_payment && { ...row.last_payment, status: "refunded" } }
          : row,
      ),
    );
  }

  function graceExtended(workspaceId: string, graceUntil: string) {
    setRows((current) =>
      current.map((row) =>
        row.workspace_id === workspaceId ? { ...row, status: "grace", grace_until: graceUntil } : row,
      ),
    );
  }

  return (
    <>
      <PageHeader
        title={t("nav.customers")}
        actions={
          allowed ? (
            <>
              {/* WP-11: payments held for a person, across workspaces (GET /admin/billing/held). */}
              <Link href="/customers/held" className="self-center text-[13px] underline">
                {t("customers.heldLink")}
              </Link>
              {/* POST /admin/billing/run-cycle: the scheduled renewal pass, on demand. Super Admin;
                  the gateway answers 503 when billing is off on this deployment, shown in the dialog. */}
              <ConfirmDialog
                danger
                title={t("customers.cycleTitle")}
                confirmText={t("customers.cycleWord")}
                body={<p className="text-[13px]">{t("customers.cycleBody")}</p>}
                onConfirm={async () => {
                  const result = await api<BillingCycleResult>("/admin/billing/run-cycle", { method: "POST" });
                  setCycle(result);
                  reload();
                }}
              >
                {t("customers.cycle")}
              </ConfirmDialog>
              {stepUp ? <Button variant="primary" onClick={() => setPanel({ target: null })}>{t("customers.addCustomer")}</Button> : null}
            </>
          ) : null
        }
      >
        {t("customers.sub")}
      </PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {cycle ? (
        <p role="status" className="mb-4 text-[13.5px] text-muted" data-testid="cycle-result">
          {cycle.skipped
            ? t("customers.cycleSkipped")
            : t("customers.cycleDone", {
                renewals: cycle.renewals,
                advanced: cycle.advanced,
                expired: cycle.expired,
                reconciled: cycle.reconciled,
                errors: cycle.errors,
              })}
        </p>
      ) : null}
      {panel && stepUp ? (
        <RecordPaymentPanel
          key={panel.target?.workspace_id ?? "new"}
          plans={plans}
          stepUp={stepUp}
          target={panel.target}
          onClose={() => setPanel(null)}
          onRecorded={reload}
        />
      ) : null}
      {allowed === false ? (
        <Alert>{t("customers.superAdminOnly")}</Alert>
      ) : (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("customers.colWorkspace")}</TableHead>
                <TableHead>{t("customers.colPlan")}</TableHead>
                <TableHead>{t("common.status")}</TableHead>
                <TableHead>{t("customers.colProvider")}</TableHead>
                <TableHead>{t("customers.colUntil")}</TableHead>
                <TableHead>{t("customers.colLastPayment")}</TableHead>
                <TableHead></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => (
                <TableRow key={row.workspace_id}>
                  <TableCell>
                    <div className="font-medium">{row.workspace_name || row.workspace_id}</div>
                    <div className="text-[12px] text-muted">
                      {row.kind ?? "—"} · <code className="text-xs">{row.workspace_id}</code>
                    </div>
                  </TableCell>
                  <TableCell>
                    {row.plan} × {row.seats}
                  </TableCell>
                  <TableCell>
                    <Badge tone={statusTone(row.status)} dot>
                      {row.status}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-muted">
                    {row.provider === "manual" ? t("customers.providerManual") : row.provider}
                  </TableCell>
                  <TableCell>
                    <div>{formatDay(row.period_end, lang)}</div>
                    {row.grace_until ? (
                      <div className="text-[12px] text-muted">
                        {t("customers.graceUntil", { date: formatDay(row.grace_until, lang) })}
                      </div>
                    ) : null}
                  </TableCell>
                  <TableCell>
                    {row.last_payment ? (
                      <>
                        <div>{egp(row.last_payment.amount_piastres)}</div>
                        <div className="text-[12px] text-muted">
                          {row.last_payment.status} · {formatMoment(row.last_payment.at, lang)}
                        </div>
                        {row.last_payment.method?.startsWith("OFFLINE:") ? (
                          <div className="text-[12px] text-muted">
                            {t("customers.viaOffline", {
                              method: t(`customers.rec.method.${row.last_payment.method.slice(8)}` as MessageKey),
                              reference: row.last_payment.reference ?? "—",
                            })}
                          </div>
                        ) : null}
                      </>
                    ) : (
                      "—"
                    )}
                  </TableCell>
                  <TableCell>
                    <div className="flex items-center justify-end gap-2">
                      {/* WP-11: this workspace's payment history. A link, not a button: it changes nothing. */}
                      <Link
                        href={paymentsHref(row.workspace_id)}
                        aria-label={t("customers.paymentsFor", { name: row.workspace_name || row.workspace_id })}
                        className="text-[13px] underline"
                      >
                        {t("customers.payments")}
                      </Link>
                      {GRACE_PROVIDERS.has(row.provider) && BEHIND.has(row.status) ? (
                        <GraceAction row={row} onDone={(until) => graceExtended(row.workspace_id, until)} />
                      ) : null}
                      {stepUp &&
                      row.provider === "manual" &&
                      row.last_payment?.id &&
                      row.last_payment.status === "paid" &&
                      row.last_payment.method.startsWith("OFFLINE:") ? (
                        <VoidAction row={row} stepUp={stepUp} onDone={() => paymentVoided(row.workspace_id)} />
                      ) : null}
                      {row.provider !== "apple" && row.provider !== "google" ? (
                        // WP-17: a store prices its own subscriptions; a discount reduces Fawry payments only.
                        <DiscountAction
                          workspaceId={row.workspace_id}
                          name={row.workspace_name || row.workspace_id}
                          onDone={() => undefined}
                        />
                      ) : null}
                      {stepUp && row.provider !== "apple" && row.provider !== "google" ? (
                        <Button
                          aria-label={t("customers.recordPaymentFor", { name: row.workspace_name || row.workspace_id })}
                          onClick={() =>
                            setPanel({
                              target: {
                                workspace_id: row.workspace_id,
                                name: row.workspace_name || row.workspace_id,
                                kind: row.kind ?? "personal",
                                plan: row.plan,
                                seats: row.seats,
                              },
                            })
                          }
                        >
                          {t("customers.recordPayment")}
                        </Button>
                      ) : null}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
              {(allowed === null && !error) || (loading && rows.length === 0) ? <TableSkeleton cols={7} /> : null}
              {allowed && !loading && rows.length === 0 && !error ? (
                <TableEmpty colSpan={7}>{t("customers.empty")}</TableEmpty>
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
