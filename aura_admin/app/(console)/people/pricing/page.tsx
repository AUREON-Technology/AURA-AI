"use client";

import { useEffect, useId, useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DiscountAction } from "@/components/discount-action";
import { egp, parseEgp } from "@/components/record-payment-panel";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { api, fetchMe } from "@/lib/api";
import { formatDay, formatMoment, localZoneLabel } from "@/lib/dates";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import type { PricingPlan, PricingSale, PricingView } from "@/lib/types";

// WP-17 (owner decisions D-BILL-18..25): prices are net per month (per seat for Team); customers pay
// net + VAT, rounded to the piastre. An increase reaches existing subscribers only after 30 days, and
// they are told now. Sales and workspace discounts (1-90%, the larger wins) reduce web and desktop
// payments only: App Store and Google Play prices are set in the stores' own consoles.
// Every route is Super Admin only (aura_core/api/admin_pricing.py).

function percentOf(bp: number): string {
  return `${(bp / 100).toFixed(bp % 100 === 0 ? 0 : 2)}%`;
}

/** net + VAT, half up to the piastre: the gateway's gross_of (D-BILL-23). */
function gross(net: number, bp: number): number {
  return Math.floor((net * (10_000 + bp) + 5_000) / 10_000);
}

function PriceAction({ plan, onDone }: { plan: PricingPlan; onDone: (view: PricingView) => void }) {
  const { t } = useI18n();
  const [amount, setAmount] = useState(plan.net_piastres ? (plan.net_piastres / 100).toFixed(2) : "");
  const amountId = useId();
  return (
    <ConfirmDialog
      title={t("pricing.editTitle", { plan: plan.plan })}
      confirmText={t("pricing.editWord")}
      label={t("pricing.editFor", { plan: plan.plan })}
      body={
        <div className="flex flex-col gap-1.5">
          <label htmlFor={amountId} className="text-[12.5px] font-medium text-muted">
            {plan.per_seat ? t("pricing.netPerSeatLabel") : t("pricing.netLabel")}
          </label>
          <Input id={amountId} inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
          <p className="text-[12px] text-muted">{t("pricing.netHelp")}</p>
        </div>
      }
      onConfirm={async () => {
        const piastres = parseEgp(amount);
        if (piastres === null) throw new Error(t("pricing.amountInvalid"));
        onDone(
          await api<PricingView>(`/admin/pricing/plans/${encodeURIComponent(plan.plan)}`, {
            method: "PUT",
            body: JSON.stringify({ net_piastres: piastres }),
          }),
        );
      }}
    >
      {t("pricing.edit")}
    </ConfirmDialog>
  );
}

function VatAction({ rateBp, onDone }: { rateBp: number; onDone: (view: PricingView) => void }) {
  const { t } = useI18n();
  const [rate, setRate] = useState((rateBp / 100).toString());
  const rateId = useId();
  return (
    <ConfirmDialog
      title={t("pricing.vatTitle")}
      confirmText={t("pricing.editWord")}
      body={
        <div className="flex flex-col gap-1.5">
          <label htmlFor={rateId} className="text-[12.5px] font-medium text-muted">
            {t("pricing.vatLabel")}
          </label>
          <Input id={rateId} inputMode="decimal" value={rate} onChange={(e) => setRate(e.target.value)} />
          <p className="text-[12px] text-muted">{t("pricing.vatHelp")}</p>
        </div>
      }
      onConfirm={async () => {
        const trimmed = rate.trim();
        if (!/^\d+(\.\d{1,2})?$/.test(trimmed) || Number(trimmed) > 100) throw new Error(t("pricing.vatInvalid"));
        onDone(
          await api<PricingView>("/admin/pricing/vat", {
            method: "PUT",
            body: JSON.stringify({ rate_bp: Math.round(Number(trimmed) * 100) }),
          }),
        );
      }}
    >
      {t("pricing.vatEdit")}
    </ConfirmDialog>
  );
}

function SaleAction({ plans, onDone }: { plans: PricingPlan[]; onDone: (view: PricingView) => void }) {
  const { t, lang } = useI18n();
  const [plan, setPlan] = useState("");
  const [percent, setPercent] = useState("");
  const [starts, setStarts] = useState("");
  const [ends, setEnds] = useState("");
  const ids = { plan: useId(), percent: useId(), starts: useId(), ends: useId() };
  // A datetime-local value has no zone: the browser reads it in its own, and toISOString() below
  // sends UTC as before (ADM-4). The labels say which zone, at the moment entered (summer time).
  const zoneAt = (value: string) => {
    const at = new Date(value);
    return localZoneLabel(lang, Number.isNaN(at.getTime()) ? new Date() : at);
  };
  return (
    <ConfirmDialog
      title={t("pricing.saleTitle")}
      confirmText={t("pricing.saleWord")}
      body={
        <div className="flex flex-col gap-1.5">
          <label htmlFor={ids.plan} className="text-[12.5px] font-medium text-muted">
            {t("pricing.colPlan")}
          </label>
          <select
            id={ids.plan}
            className="h-9 rounded-md border border-border bg-surface px-2 text-[13px]"
            value={plan}
            onChange={(e) => setPlan(e.target.value)}
          >
            <option value="">{t("pricing.allPlans")}</option>
            {plans.map((p) => (
              <option key={p.plan} value={p.plan}>
                {p.plan}
              </option>
            ))}
          </select>
          <label htmlFor={ids.percent} className="text-[12.5px] font-medium text-muted">
            {t("pricing.percent")}
          </label>
          <Input id={ids.percent} inputMode="numeric" value={percent} onChange={(e) => setPercent(e.target.value)} />
          <label htmlFor={ids.starts} className="text-[12.5px] font-medium text-muted">
            {t("pricing.startsIn", { zone: zoneAt(starts) })}
          </label>
          <Input id={ids.starts} type="datetime-local" value={starts} onChange={(e) => setStarts(e.target.value)} />
          <label htmlFor={ids.ends} className="text-[12.5px] font-medium text-muted">
            {t("pricing.endsIn", { zone: zoneAt(ends) })}
          </label>
          <Input id={ids.ends} type="datetime-local" value={ends} onChange={(e) => setEnds(e.target.value)} />
          <p className="text-[12px] text-muted">{t("pricing.saleStoreWarning")}</p>
        </div>
      }
      onConfirm={async () => {
        const value = Number(percent);
        if (!/^\d+$/.test(percent.trim()) || value < 1 || value > 90) throw new Error(t("pricing.percentInvalid"));
        const start = new Date(starts);
        const end = new Date(ends);
        if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime()) || end <= start) {
          throw new Error(t("pricing.windowInvalid"));
        }
        onDone(
          await api<PricingView>("/admin/pricing/sales", {
            method: "POST",
            body: JSON.stringify({ plan: plan || null, percent: value, starts_at: start.toISOString(), ends_at: end.toISOString() }),
          }),
        );
      }}
    >
      {t("pricing.newSale")}
    </ConfirmDialog>
  );
}

function CancelSaleAction({ sale, onDone }: { sale: PricingSale; onDone: (view: PricingView) => void }) {
  const { t } = useI18n();
  return (
    <ConfirmDialog
      danger
      title={t("pricing.cancelTitle", { percent: sale.percent })}
      confirmText={t("pricing.cancelWord")}
      body={<p className="text-[13px]">{t("pricing.cancelBody")}</p>}
      onConfirm={async () => {
        onDone(await api<PricingView>(`/admin/pricing/sales/${encodeURIComponent(sale.id)}/cancel`, { method: "POST" }));
      }}
    >
      {t("pricing.cancelSale")}
    </ConfirmDialog>
  );
}

function RemoveDiscountAction({ workspaceId, onDone }: { workspaceId: string; onDone: (view: PricingView) => void }) {
  const { t } = useI18n();
  return (
    <ConfirmDialog
      danger
      title={t("pricing.removeTitle", { name: workspaceId })}
      confirmText={t("pricing.removeWord")}
      body={<p className="text-[13px]">{t("pricing.removeBody")}</p>}
      onConfirm={async () => {
        onDone(
          await api<PricingView>(`/admin/workspaces/${encodeURIComponent(workspaceId)}/discount`, { method: "DELETE" }),
        );
      }}
    >
      {t("pricing.removeDiscount")}
    </ConfirmDialog>
  );
}

export default function PricingPage() {
  const { t, errorText, lang } = useI18n();
  const day = (iso: string | null | undefined) => formatDay(iso, lang);
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [view, setView] = useState<PricingView | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [workspace, setWorkspace] = useState("");
  const workspaceId = useId();

  function load() {
    setError(null);
    api<PricingView>("/admin/pricing")
      .then(setView)
      .catch((err: unknown) => setError(err));
  }

  function start() {
    setError(null);
    fetchMe()
      .then((who) => {
        setAllowed(who.is_super_admin);
        if (who.is_super_admin) load();
      })
      .catch((err: unknown) => setError(err));
  }

  useEffect(start, []);

  const vat = view?.vat.rate_bp ?? 0;
  const runningSale = view?.sales.some((s) => s.state === "running");

  return (
    <>
      <PageHeader
        title={t("nav.pricing")}
        actions={allowed && view ? <SaleAction plans={view.plans} onDone={setView} /> : null}
      >
        {t("pricing.sub")}
      </PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {allowed === false ? <Alert>{t("pricing.superAdminOnly")}</Alert> : null}
      {view?.change ? (
        <p role="status" className="mb-4 text-[13.5px] text-muted" data-testid="pricing-change">
          {view.change.subscribers_told > 0
            ? t("pricing.told", { count: view.change.subscribers_told, date: day(view.change.existing_from) })
            : t("pricing.saved")}
        </p>
      ) : null}
      {view ? (
        <Alert className="mb-4" data-testid="store-reminder">
          {runningSale ? t("pricing.saleStoreWarning") : t("pricing.storeReminder")}
        </Alert>
      ) : null}
      {allowed !== false ? (
        <>
          <section className="mb-6 flex items-center gap-3" aria-label={t("pricing.vat")}>
            <span className="text-[14px] font-medium">{t("pricing.vat")}</span>
            <span data-testid="vat-rate">{percentOf(vat)}</span>
            {view && view.vat.existing_rate_bp !== view.vat.rate_bp ? (
              <span className="text-[12.5px] text-muted">
                {t("pricing.vatExisting", { rate: percentOf(view.vat.existing_rate_bp), date: day(view.vat.existing_from) })}
              </span>
            ) : null}
            {view ? <VatAction rateBp={vat} onDone={setView} /> : null}
          </section>

          <h2 className="mb-2 text-[15px] font-semibold">{t("pricing.plans")}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("pricing.colPlan")}</TableHead>
                <TableHead>{t("pricing.colNet")}</TableHead>
                <TableHead>{t("pricing.colGross")}</TableHead>
                <TableHead>{t("pricing.colExisting")}</TableHead>
                <TableHead></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {view?.plans.map((plan) => (
                <TableRow key={plan.plan}>
                  <TableCell>
                    <div className="font-medium">{plan.plan}</div>
                    <div className="text-[12px] text-muted">
                      {plan.per_seat ? t("pricing.perSeat") : t("pricing.perWorkspace")}
                      {plan.source === "setting" ? ` · ${t("pricing.fromSetting")}` : ""}
                    </div>
                  </TableCell>
                  <TableCell>{plan.net_piastres ? egp(plan.net_piastres) : "—"}</TableCell>
                  <TableCell data-testid={`gross-${plan.plan}`}>{plan.net_piastres ? egp(gross(plan.net_piastres, vat)) : "—"}</TableCell>
                  <TableCell>
                    {plan.existing_net_piastres ? egp(plan.existing_net_piastres) : "—"}
                    {plan.existing_from ? (
                      <div className="text-[12px] text-muted">{t("pricing.pendingFrom", { date: day(plan.existing_from) })}</div>
                    ) : null}
                  </TableCell>
                  <TableCell>
                    <div className="flex justify-end">
                      <PriceAction plan={plan} onDone={setView} />
                    </div>
                  </TableCell>
                </TableRow>
              ))}
              {allowed === null || (allowed && !view && !error) ? <TableSkeleton cols={5} /> : null}
            </TableBody>
          </Table>

          <h2 className="mt-8 mb-2 text-[15px] font-semibold">{t("pricing.sales")}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("pricing.colPlan")}</TableHead>
                <TableHead>{t("pricing.colPercent")}</TableHead>
                <TableHead>{t("pricing.colWindow")}</TableHead>
                <TableHead>{t("common.status")}</TableHead>
                <TableHead></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {view?.sales.map((sale) => (
                <TableRow key={sale.id}>
                  <TableCell>{sale.plan ?? t("pricing.allPlans")}</TableCell>
                  <TableCell>{sale.percent}%</TableCell>
                  <TableCell>
                    {formatMoment(sale.starts_at, lang)} → {formatMoment(sale.ends_at, lang)}
                  </TableCell>
                  <TableCell>
                    <Badge tone={sale.state === "running" ? "ok" : sale.state === "scheduled" ? "warn" : "neutral"} dot>
                      {t(`pricing.state.${sale.state}` as MessageKey)}
                    </Badge>
                  </TableCell>
                  <TableCell>
                    <div className="flex justify-end">
                      {sale.state === "running" || sale.state === "scheduled" ? (
                        <CancelSaleAction sale={sale} onDone={setView} />
                      ) : null}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
              {view && view.sales.length === 0 ? <TableEmpty colSpan={5}>{t("pricing.noSales")}</TableEmpty> : null}
            </TableBody>
          </Table>

          <h2 className="mt-8 mb-2 text-[15px] font-semibold">{t("pricing.discounts")}</h2>
          {view ? (
            <div className="mb-3 flex items-end gap-2">
              <div className="flex flex-col gap-1.5">
                <label htmlFor={workspaceId} className="text-[12.5px] font-medium text-muted">
                  {t("pricing.colWorkspace")}
                </label>
                <Input id={workspaceId} value={workspace} onChange={(e) => setWorkspace(e.target.value)} />
              </div>
              {workspace.trim() ? (
                <DiscountAction workspaceId={workspace.trim()} name={workspace.trim()} onDone={setView} />
              ) : null}
            </div>
          ) : null}
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("pricing.colWorkspace")}</TableHead>
                <TableHead>{t("pricing.colPercent")}</TableHead>
                <TableHead>{t("pricing.colNote")}</TableHead>
                <TableHead></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {view?.discounts.map((d) => (
                <TableRow key={d.workspace_id}>
                  <TableCell>
                    <code className="text-xs">{d.workspace_id}</code>
                  </TableCell>
                  <TableCell>{d.percent}%</TableCell>
                  <TableCell className="text-muted">{d.note || "—"}</TableCell>
                  <TableCell>
                    <div className="flex justify-end gap-2">
                      <DiscountAction workspaceId={d.workspace_id} name={d.workspace_id} current={d.percent} onDone={setView} />
                      <RemoveDiscountAction workspaceId={d.workspace_id} onDone={setView} />
                    </div>
                  </TableCell>
                </TableRow>
              ))}
              {view && view.discounts.length === 0 ? <TableEmpty colSpan={4}>{t("pricing.noDiscounts")}</TableEmpty> : null}
            </TableBody>
          </Table>

          <h2 className="mt-8 mb-2 text-[15px] font-semibold">{t("pricing.history")}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("pricing.colWhen")}</TableHead>
                <TableHead>{t("pricing.colChange")}</TableHead>
                <TableHead>{t("pricing.colExistingFrom")}</TableHead>
                <TableHead>{t("pricing.colBy")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {view?.history.map((v, i) => (
                <TableRow key={`${v.created_at}-${i}`}>
                  <TableCell>{day(v.created_at)}</TableCell>
                  <TableCell>
                    {v.kind === "vat" ? `${t("pricing.vat")} ${percentOf(v.value)}` : `${v.plan} ${egp(v.value)}`}
                  </TableCell>
                  <TableCell>{day(v.existing_from)}</TableCell>
                  <TableCell className="text-muted">{v.created_by}</TableCell>
                </TableRow>
              ))}
              {view && view.history.length === 0 ? <TableEmpty colSpan={4}>{t("pricing.noHistory")}</TableEmpty> : null}
            </TableBody>
          </Table>
          {error && !view ? (
            <div className="mt-4 flex justify-center">
              <Button onClick={() => (allowed ? load() : start())}>{t("common.refresh")}</Button>
            </div>
          ) : null}
        </>
      ) : null}
    </>
  );
}
