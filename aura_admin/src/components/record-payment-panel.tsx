"use client";

import { useId, useMemo, useState, type FormEvent } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { InviteToSignIn } from "@/components/invite-to-sign-in";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api, AuraApiError } from "@/lib/api";
import type { StepUp } from "@/lib/control";
import { useI18n } from "@/lib/i18n/context";
import {
  OFFLINE_METHODS,
  type OfflineMethod,
  type RecordedPayment,
  type SellablePlan,
  type UserLookup,
  type UserPlans,
} from "@/lib/types";

/** The workspace a payment is recorded for. */
export type PaymentTarget = { workspace_id: string; name: string; kind: string; plan: string; seats: number };

const MAX_BACKDATE_DAYS = 60;
const SELECT = "h-9 rounded-md border border-border bg-surface px-2 text-sm";

export function egp(piastres: number): string {
  return `EGP ${(piastres / 100).toFixed(2)}`;
}

/** "150" or "150.5" to piastres; null for anything else (no sign, at most two decimals, above zero). */
export function parseEgp(text: string): number | null {
  const trimmed = text.trim();
  if (!/^\d+(\.\d{1,2})?$/.test(trimmed)) return null;
  const piastres = Math.round(Number(trimmed) * 100);
  return piastres > 0 ? piastres : null;
}

function utcDay(offsetDays = 0): string {
  return new Date(Date.now() + offsetDays * 86_400_000).toISOString().slice(0, 10);
}

function listPrice(plan: SellablePlan | undefined, seats: number): number | null {
  if (!plan) return null;
  return plan.per_seat ? plan.price_piastres * Math.max(seats, 1) : plan.price_piastres;
}

function Field({ id, label, help, children }: { id: string; label: string; help?: string; children: React.ReactNode }) {
  return (
    <div className="flex min-w-[200px] flex-1 flex-col gap-1.5">
      <label htmlFor={id} className="text-[12.5px] font-medium text-muted">
        {label}
      </label>
      {children}
      {help ? <p className="text-[12px] text-muted">{help}</p> : null}
    </div>
  );
}

function PaymentForm({
  target,
  plans,
  stepUp,
  receiptEmail,
  onRecorded,
}: {
  target: PaymentTarget;
  plans: SellablePlan[];
  stepUp: StepUp;
  receiptEmail: string;
  onRecorded: (result: RecordedPayment) => void;
}) {
  const { t } = useI18n();
  const ids = { plan: useId(), seats: useId(), amount: useId(), method: useId(), ref: useId(), date: useId(), note: useId(), email: useId() };
  const fitting = useMemo(() => plans.filter((p) => p.workspace_kinds.includes(target.kind)), [plans, target.kind]);
  const initialPlan = fitting.find((p) => p.id === target.plan) ?? fitting[0];
  const [planId, setPlanId] = useState(initialPlan?.id ?? "");
  const plan = fitting.find((p) => p.id === planId);
  const [seats, setSeats] = useState(String(initialPlan && initialPlan.id === target.plan ? target.seats : (initialPlan?.min_seats ?? 1)));
  const seatCount = /^\d+$/.test(seats.trim()) ? Number(seats) : NaN;
  const seatsOk = plan !== undefined && seatCount >= plan.min_seats && seatCount <= plan.max_seats;
  const suggested = seatsOk ? listPrice(plan, seatCount) : null;
  const [amount, setAmount] = useState(initialPlan ? String(((listPrice(initialPlan, Number(seats) || 1) ?? 0) / 100).toFixed(2)) : "");
  const [amountTouched, setAmountTouched] = useState(false);
  const [method, setMethod] = useState<OfflineMethod>("cash");
  const [reference, setReference] = useState("");
  const [paidOn, setPaidOn] = useState(utcDay());
  const [note, setNote] = useState("");
  const [email, setEmail] = useState(receiptEmail);

  const piastres = parseEgp(amount);
  const dateOk = paidOn >= utcDay(-MAX_BACKDATE_DAYS) && paidOn <= utcDay();
  const referenceOk = reference.trim().length > 0 && reference.trim().length <= 200;
  const emailOk = email.trim() === "" || /^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$/.test(email.trim());
  const valid = plan !== undefined && seatsOk && piastres !== null && dateOk && referenceOk && emailOk;

  function pickPlan(next: string) {
    setPlanId(next);
    const chosen = fitting.find((p) => p.id === next);
    const nextSeats = chosen && seatCount >= chosen.min_seats && seatCount <= chosen.max_seats ? seatCount : (chosen?.min_seats ?? 1);
    setSeats(String(nextSeats));
    if (!amountTouched) setAmount(((listPrice(chosen, nextSeats) ?? 0) / 100).toFixed(2));
  }

  function pickSeats(next: string) {
    setSeats(next);
    const n = /^\d+$/.test(next.trim()) ? Number(next) : NaN;
    if (!amountTouched && plan && n >= plan.min_seats && n <= plan.max_seats) {
      setAmount(((listPrice(plan, n) ?? 0) / 100).toFixed(2));
    }
  }

  const methodLabel = t(`customers.rec.method.${method}` as const);

  return (
    <form onSubmit={(event: FormEvent) => event.preventDefault()} className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-3">
        <Field id={ids.plan} label={t("customers.rec.plan")}>
          <select id={ids.plan} className={SELECT} value={planId} onChange={(e) => pickPlan(e.target.value)}>
            {fitting.map((p) => (
              <option key={p.id} value={p.id}>
                {p.id}
              </option>
            ))}
          </select>
        </Field>
        <Field
          id={ids.seats}
          label={t("customers.rec.seats")}
          help={plan && !seatsOk ? t("customers.rec.seatsInvalid", { min: plan.min_seats, max: plan.max_seats }) : undefined}
        >
          <Input id={ids.seats} inputMode="numeric" value={seats} onChange={(e) => pickSeats(e.target.value)} />
        </Field>
        <Field
          id={ids.amount}
          label={t("customers.rec.amount")}
          help={
            piastres === null && amount !== ""
              ? t("customers.rec.amountInvalid")
              : suggested !== null
                ? t("customers.rec.amountHelp", { price: egp(suggested) })
                : undefined
          }
        >
          <Input
            id={ids.amount}
            inputMode="decimal"
            value={amount}
            onChange={(e) => {
              setAmountTouched(true);
              setAmount(e.target.value);
            }}
          />
        </Field>
      </div>
      <div className="flex flex-wrap gap-3">
        <Field id={ids.method} label={t("customers.rec.method")}>
          <select id={ids.method} className={SELECT} value={method} onChange={(e) => setMethod(e.target.value as OfflineMethod)}>
            {OFFLINE_METHODS.map((m) => (
              <option key={m} value={m}>
                {t(`customers.rec.method.${m}` as const)}
              </option>
            ))}
          </select>
        </Field>
        <Field
          id={ids.ref}
          label={t("customers.rec.reference")}
          help={reference !== "" && !referenceOk ? t("customers.rec.referenceNeeded") : undefined}
        >
          <Input id={ids.ref} autoComplete="off" value={reference} onChange={(e) => setReference(e.target.value)} />
        </Field>
        <Field id={ids.date} label={t("customers.rec.paidOn")} help={dateOk ? t("customers.rec.paidOnHelp") : t("customers.rec.dateInvalid")}>
          <Input id={ids.date} type="date" min={utcDay(-MAX_BACKDATE_DAYS)} max={utcDay()} value={paidOn} onChange={(e) => setPaidOn(e.target.value)} />
        </Field>
      </div>
      <div className="flex flex-wrap gap-3">
        <Field id={ids.email} label={t("customers.rec.receiptEmail")} help={t("customers.rec.receiptHelp")}>
          <Input id={ids.email} type="email" autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field id={ids.note} label={t("customers.rec.note")}>
          <Input id={ids.note} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
      </div>
      <div>
        <ConfirmDialog
          title={t("customers.rec.confirmTitle", { name: target.name })}
          confirmText={t("customers.rec.confirmWord")}
          disabled={!valid}
          body={
            <p className="text-[13.5px]" data-testid="record-summary">
              {t("customers.rec.confirmLine", {
                plan: plan?.id ?? "",
                seats: seatCount,
                amount: piastres === null ? "" : egp(piastres),
                method: methodLabel,
                date: paidOn,
              })}
            </p>
          }
          onConfirm={async () => {
            if (!valid || piastres === null || !plan) return;
            const result = await stepUp.write<RecordedPayment>(
              `/admin/customers/${encodeURIComponent(target.workspace_id)}/record-payment`,
              {
                plan: plan.id,
                seats: seatCount,
                amount_piastres: piastres,
                method,
                reference: reference.trim(),
                paid_on: paidOn,
                note: note.trim(),
                email: email.trim() || null,
              },
            );
            onRecorded(result);
          }}
        >
          {t("customers.rec.submit")}
        </ConfirmDialog>
      </div>
    </form>
  );
}

/**
 * Record a payment received outside the system (SaaS P1-G). With a `target` it goes straight to the
 * form; without one it first finds the customer by email, then their workspace -- or, for someone
 * who has never signed in, offers to email them an invitation, since an account is made by signing
 * in. The write needs a step-up grant (src/lib/control.ts) and a typed confirmation.
 */
export function RecordPaymentPanel({
  plans,
  stepUp,
  target,
  onClose,
  onRecorded,
}: {
  plans: SellablePlan[];
  stepUp: StepUp;
  target: PaymentTarget | null;
  onClose: () => void;
  onRecorded: () => void;
}) {
  const { t, errorText } = useI18n();
  const emailId = useId();
  const workspaceId = useId();
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [missing, setMissing] = useState<string | null>(null);
  const [person, setPerson] = useState<UserLookup | null>(null);
  const [workspaces, setWorkspaces] = useState<UserPlans["workspaces"]>([]);
  const [chosen, setChosen] = useState("");
  const [done, setDone] = useState<RecordedPayment | null>(null);

  const picked = target ?? workspaces.find((w) => w.workspace_id === chosen) ?? null;

  async function find(event: FormEvent) {
    event.preventDefault();
    const wanted = email.trim();
    if (!wanted) return;
    setBusy(true);
    setError(null);
    setMissing(null);
    setPerson(null);
    setWorkspaces([]);
    setChosen("");
    try {
      const found = await api<UserLookup>(`/admin/users/lookup?email=${encodeURIComponent(wanted)}`);
      const owned = await api<UserPlans>(`/admin/users/${encodeURIComponent(found.subject)}/plans`);
      const own = owned.workspaces.filter((w) => w.role === "owner");
      setPerson(found);
      setWorkspaces(own);
      setChosen(own.find((w) => w.kind === "personal")?.workspace_id ?? own[0]?.workspace_id ?? "");
    } catch (err) {
      if (err instanceof AuraApiError && err.status === 404) setMissing(wanted);
      else setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="mb-5 p-4" data-testid="record-panel">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="text-[15px] font-semibold">{t("customers.rec.title")}</div>
          <p className="text-[12.5px] text-muted">{t("customers.rec.sub")}</p>
        </div>
        <Button variant="ghost" onClick={onClose}>
          {t("customers.rec.close")}
        </Button>
      </div>
      {done ? (
        <div role="status" className="flex flex-col gap-2 text-[13.5px]" data-testid="record-done">
          <div>{t("customers.rec.done", { plan: done.plan, date: done.period_end.slice(0, 10) })}</div>
          <div className="text-muted">{t(`customers.rec.receipt.${done.receipt}` as const)}</div>
          <div>
            <Button onClick={onClose}>{t("customers.rec.close")}</Button>
          </div>
        </div>
      ) : (
        <>
          {target === null ? (
            <form onSubmit={find} className="mb-4 flex flex-wrap items-end gap-2">
              <div className="flex min-w-[260px] flex-1 flex-col gap-1.5">
                <label htmlFor={emailId} className="text-[12.5px] font-medium text-muted">
                  {t("customers.rec.email")}
                </label>
                <Input id={emailId} type="email" autoComplete="off" placeholder="name@example.com" value={email} onChange={(e) => setEmail(e.target.value)} />
              </div>
              <Button type="submit" disabled={busy || !email.trim()}>
                {t("customers.rec.find")}
              </Button>
            </form>
          ) : null}
          {error ? <Alert>{errorText(error)}</Alert> : null}
          {missing ? <InviteToSignIn email={missing} /> : null}
          {target === null && person && workspaces.length > 1 ? (
            <div className="mb-4 flex max-w-md flex-col gap-1.5">
              <label htmlFor={workspaceId} className="text-[12.5px] font-medium text-muted">
                {t("customers.rec.workspace")}
              </label>
              <select id={workspaceId} className={SELECT} value={chosen} onChange={(e) => setChosen(e.target.value)}>
                {workspaces.map((w) => (
                  <option key={w.workspace_id} value={w.workspace_id}>
                    {t("customers.rec.workspaceOption", { name: w.name, kind: w.kind, plan: w.plan })}
                  </option>
                ))}
              </select>
            </div>
          ) : null}
          {picked ? (
            <PaymentForm
              key={picked.workspace_id}
              target={picked}
              plans={plans}
              stepUp={stepUp}
              receiptEmail={person?.email ?? ""}
              onRecorded={(result) => {
                setDone(result);
                onRecorded();
              }}
            />
          ) : null}
        </>
      )}
    </Card>
  );
}
