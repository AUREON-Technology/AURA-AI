"use client";

import { useEffect, useId, useState, type FormEvent } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, fetchMe } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";
import type { OperatorRole, PlanSummary, UserLookup, UserPlans, UserWorkspacePlan } from "@/lib/types";

// A SuperAdmin's view of one person: their role, their own monthly token limit, and the plan of
// every workspace they belong to. Every route here is SuperAdmin-only (api/admin_platform.py,
// aura_core/api/admin_plans.py); nobody else is sent to them.
const ROLES: OperatorRole[] = ["User", "Developer", "Admin", "SuperAdmin"];

function tokens(value: number): string {
  return new Intl.NumberFormat().format(value);
}

function RoleAction({ person, onDone }: { person: UserLookup; onDone: (role: OperatorRole) => void }) {
  const { t } = useI18n();
  const [role, setRole] = useState<OperatorRole>(person.role);
  const selectId = useId();
  return (
    <ConfirmDialog
      title={t("users.roleTitle", { email: person.email })}
      confirmText={t("users.roleWord")}
      label={t("users.setRole")}
      body={
        <div className="flex flex-col gap-1.5">
          <label htmlFor={selectId} className="text-[12.5px] font-medium text-muted">
            {t("users.role")}
          </label>
          <select
            id={selectId}
            className="h-9 rounded-md border border-border bg-surface px-2 text-sm"
            value={role}
            onChange={(e) => setRole(e.target.value as OperatorRole)}
          >
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
          <p className="text-[12px] text-muted">{t("users.roleHelp")}</p>
        </div>
      }
      onConfirm={async () => {
        const result = await api<{ role: OperatorRole }>(`/admin/operators/${encodeURIComponent(person.email)}/role`, {
          method: "PATCH",
          body: JSON.stringify({ role }),
        });
        onDone(result.role);
      }}
    >
      {t("users.setRole")}
    </ConfirmDialog>
  );
}

function TokenLimitAction({ subject, onDone }: { subject: string; onDone: (plans: UserPlans) => void }) {
  const { t } = useI18n();
  const [value, setValue] = useState("");
  const inputId = useId();
  return (
    <ConfirmDialog
      title={t("users.limitTitle")}
      confirmText={t("users.limitWord")}
      label={t("users.setLimit")}
      body={
        <div className="flex flex-col gap-1.5">
          <label htmlFor={inputId} className="text-[12.5px] font-medium text-muted">
            {t("users.limitLabel")}
          </label>
          <Input id={inputId} inputMode="numeric" value={value} onChange={(e) => setValue(e.target.value)} />
          <p className="text-[12px] text-muted">{t("users.limitHelp")}</p>
        </div>
      }
      onConfirm={async () => {
        // No native number constraints: the check says it in the console's language instead.
        const cleaned = value.replace(/[\s,]/g, "");
        if (!/^\d+$/.test(cleaned) || Number(cleaned) > 1_000_000_000_000) {
          throw new Error(t("users.limitInvalid"));
        }
        onDone(
          await api<UserPlans>(`/admin/users/${encodeURIComponent(subject)}/token-limit`, {
            method: "PUT",
            body: JSON.stringify({ tokens_per_month: Number(cleaned) }),
          }),
        );
      }}
    >
      {t("users.setLimit")}
    </ConfirmDialog>
  );
}

function PlanAction({
  row,
  plans,
  onDone,
}: {
  row: UserWorkspacePlan;
  plans: PlanSummary[];
  onDone: () => void;
}) {
  const { t } = useI18n();
  const fitting = plans.filter((p) => p.workspace_kinds.includes(row.kind));
  const [planId, setPlanId] = useState(fitting.some((p) => p.id === row.plan) ? row.plan : (fitting[0]?.id ?? ""));
  const [seats, setSeats] = useState(String(row.seats));
  const planIdField = useId();
  const seatsField = useId();
  const chosen = fitting.find((p) => p.id === planId);
  return (
    <ConfirmDialog
      title={t("users.planTitle", { name: row.name })}
      confirmText={t("users.planWord")}
      label={t("users.changePlanFor", { name: row.name })}
      body={
        <div className="flex flex-col gap-1.5">
          <label htmlFor={planIdField} className="text-[12.5px] font-medium text-muted">
            {t("users.plan")}
          </label>
          <select
            id={planIdField}
            className="h-9 rounded-md border border-border bg-surface px-2 text-sm"
            value={planId}
            onChange={(e) => setPlanId(e.target.value)}
          >
            {fitting.map((p) => (
              <option key={p.id} value={p.id}>
                {p.id}
              </option>
            ))}
          </select>
          <label htmlFor={seatsField} className="mt-2 text-[12.5px] font-medium text-muted">
            {t("users.seats")}
          </label>
          <Input id={seatsField} inputMode="numeric" value={seats} onChange={(e) => setSeats(e.target.value)} />
          {chosen ? (
            <p className="text-[12px] text-muted">
              {t("users.planFacts", {
                min: chosen.min_seats,
                max: chosen.max_seats,
                tokens: chosen.tokens_per_user_per_month ? tokens(chosen.tokens_per_user_per_month) : t("users.noLimit"),
              })}
            </p>
          ) : null}
        </div>
      }
      onConfirm={async () => {
        const count = Number(seats);
        if (!chosen || !/^\d+$/.test(seats.trim()) || count < chosen.min_seats || count > chosen.max_seats) {
          throw new Error(t("users.seatsRange", { min: chosen?.min_seats ?? 1, max: chosen?.max_seats ?? 1 }));
        }
        await api(`/admin/workspaces/${encodeURIComponent(row.workspace_id)}/plan`, {
          method: "PUT",
          body: JSON.stringify({ plan: planId, seats: count }),
        });
        onDone();
      }}
    >
      {t("users.changePlan")}
    </ConfirmDialog>
  );
}

export default function UsersPage() {
  const { t, errorText } = useI18n();
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [email, setEmail] = useState("");
  const [person, setPerson] = useState<UserLookup | null>(null);
  const [plans, setPlans] = useState<UserPlans | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const emailId = useId();

  useEffect(() => {
    fetchMe()
      .then((me) => setAllowed(me.is_super_admin))
      .catch((err: unknown) => setError(err));
  }, []);

  async function loadPlans(subject: string) {
    setPlans(await api<UserPlans>(`/admin/users/${encodeURIComponent(subject)}/plans`));
  }

  async function find(event: FormEvent) {
    event.preventDefault();
    if (!email.trim()) return;
    setBusy(true);
    setError(null);
    setPerson(null);
    setPlans(null);
    try {
      const found = await api<UserLookup>(`/admin/users/lookup?email=${encodeURIComponent(email.trim())}`);
      setPerson(found);
      await loadPlans(found.subject);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  const limit = plans?.token_limit ?? null;

  return (
    <>
      <PageHeader title={t("nav.users")}>{t("users.sub")}</PageHeader>
      {allowed === false ? (
        <Alert>{t("users.superAdminOnly")}</Alert>
      ) : allowed === null ? (
        error ? <Alert>{errorText(error)}</Alert> : null
      ) : (
        <>
          <form onSubmit={find} className="mb-5 flex flex-wrap items-end gap-2">
            <div className="flex min-w-[260px] flex-1 flex-col gap-1.5">
              <label htmlFor={emailId} className="text-[12.5px] font-medium text-muted">
                {t("users.email")}
              </label>
              <Input
                id={emailId}
                type="email"
                autoComplete="off"
                placeholder="name@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>
            <Button type="submit" disabled={busy || !email.trim()}>
              {t("users.find")}
            </Button>
          </form>
          {error ? <Alert>{errorText(error)}</Alert> : null}
          {person ? (
            <Card className="mb-5 p-4" data-testid="user-card">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="text-[15px] font-semibold">{person.display_name || person.email}</div>
                  <div className="text-[12.5px] text-muted">
                    {person.email} · <code className="text-xs">{person.subject}</code>
                  </div>
                  <div className="mt-2 flex items-center gap-2">
                    <Badge tone={person.role === "User" ? "neutral" : "brand"}>{person.role}</Badge>
                    {person.granted_by ? (
                      <span className="text-[12px] text-muted">{t("users.grantedBy", { source: person.granted_by })}</span>
                    ) : null}
                  </div>
                </div>
                <RoleAction
                  key={person.role}
                  person={person}
                  onDone={(role) => setPerson({ ...person, role, granted_by: role === "User" ? null : "Access page" })}
                />
              </div>
              <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
                <div>
                  <div className="text-[13px] font-medium">{t("users.tokenLimit")}</div>
                  <div className="text-[12.5px] text-muted" data-testid="token-limit">
                    {limit === null
                      ? t("users.limitFromPlan")
                      : limit.tokens_per_month === 0
                        ? t("users.limitNone", { by: limit.updated_by })
                        : t("users.limitSet", { tokens: tokens(limit.tokens_per_month), by: limit.updated_by })}
                  </div>
                </div>
                <div className="flex gap-2">
                  <TokenLimitAction subject={person.subject} onDone={setPlans} />
                  {limit !== null ? (
                    <ConfirmDialog
                      title={t("users.limitClearTitle")}
                      confirmText={t("users.limitWord")}
                      label={t("users.limitClear")}
                      onConfirm={async () =>
                        setPlans(
                          await api<UserPlans>(`/admin/users/${encodeURIComponent(person.subject)}/token-limit`, {
                            method: "PUT",
                            body: JSON.stringify({ tokens_per_month: null }),
                          }),
                        )
                      }
                    >
                      {t("users.limitClear")}
                    </ConfirmDialog>
                  ) : null}
                </div>
              </div>
            </Card>
          ) : null}
          {person && plans ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("customers.colWorkspace")}</TableHead>
                  <TableHead>{t("users.plan")}</TableHead>
                  <TableHead>{t("users.tokensThisMonth")}</TableHead>
                  <TableHead></TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {plans.workspaces.map((row) => (
                  <TableRow key={row.workspace_id}>
                    <TableCell>
                      <div className="font-medium">{row.name}</div>
                      <div className="text-[12px] text-muted">
                        {row.kind} · {row.role}
                      </div>
                    </TableCell>
                    <TableCell>
                      <div>
                        {row.plan} × {row.seats}
                      </div>
                      <div className="text-[12px] text-muted">
                        {row.plan_source === "manual"
                          ? t("users.sourceManual")
                          : row.plan_source === "subscription"
                            ? t("users.sourceSubscription")
                            : t("users.sourceDefault")}
                      </div>
                    </TableCell>
                    <TableCell>
                      <div>
                        {row.tokens_allowed
                          ? t("users.usedOf", { used: tokens(row.tokens_used), allowed: tokens(row.tokens_allowed) })
                          : t("users.usedNoLimit", { used: tokens(row.tokens_used) })}
                      </div>
                      <div className="text-[12px] text-muted">
                        {row.tokens_allowed_source === "override" ? t("users.fromOverride") : t("users.fromPlan")}
                      </div>
                    </TableCell>
                    <TableCell>
                      <div className="flex justify-end">
                        <PlanAction
                          key={`${row.plan}-${row.seats}`}
                          row={row}
                          plans={plans.plans}
                          onDone={() => void loadPlans(person.subject).catch((err: unknown) => setError(err))}
                        />
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : null}
        </>
      )}
    </>
  );
}
