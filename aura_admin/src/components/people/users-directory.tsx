"use client";

import { useEffect, useId, useState, type FormEvent } from "react";
import Link from "next/link";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DiscountAction } from "@/components/discount-action";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { InviteToSignIn } from "@/components/invite-to-sign-in";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { api, AuraApiError, fetchMe } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";
import { paymentsHref } from "@/lib/payments";
import type { OperatorRole, PlanSummary, UserLookup, UserPlans, UsersPage, UserWorkspacePlan } from "@/lib/types";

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

/**
 * The people directory and one person's page (it was the Users page until 2026-12-13): role, token
 * limit, and each workspace's plan, discount and payments. Hosted by People and billing > People.
 */
export function UsersDirectory() {
  const { t, errorText } = useI18n();
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [email, setEmail] = useState("");
  const [person, setPerson] = useState<UserLookup | null>(null);
  const [plans, setPlans] = useState<UserPlans | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [missing, setMissing] = useState<string | null>(null);
  // The directory: everyone who has signed in, searchable, a page at a time.
  const [directory, setDirectory] = useState<UserLookup[]>([]);
  const [dirNext, setDirNext] = useState<string | null>(null);
  const [dirLoading, setDirLoading] = useState(false);
  const [query, setQuery] = useState("");
  const [dirError, setDirError] = useState<unknown>(null);
  const emailId = useId();
  const searchId = useId();

  function loadDirectory(q: string, after: string | null) {
    setDirLoading(true);
    setDirError(null);
    const params = new URLSearchParams({ limit: "25" });
    if (q.trim()) params.set("q", q.trim());
    if (after) params.set("after", after);
    api<UsersPage>(`/admin/users?${params}`)
      .then((body) => {
        // Appended by subject, so a repeated "Load more" can never show someone twice.
        setDirectory((current) => {
          const base = after ? current : [];
          const seen = new Set(base.map((row) => row.subject));
          return [...base, ...body.users.filter((row) => !seen.has(row.subject))];
        });
        setDirNext(body.next);
      })
      .catch((err: unknown) => setDirError(err))
      .finally(() => setDirLoading(false));
  }

  useEffect(() => {
    fetchMe()
      .then((me) => {
        setAllowed(me.is_super_admin);
        if (me.is_super_admin) loadDirectory("", null);
      })
      .catch((err: unknown) => setError(err));
  }, []);

  async function loadPlans(subject: string) {
    setPlans(await api<UserPlans>(`/admin/users/${encodeURIComponent(subject)}/plans`));
  }

  async function open(found: UserLookup) {
    setBusy(true);
    setError(null);
    setMissing(null);
    setPerson(found);
    setPlans(null);
    try {
      await loadPlans(found.subject);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function find(event: FormEvent) {
    event.preventDefault();
    const wanted = email.trim();
    if (!wanted) return;
    setBusy(true);
    setError(null);
    setMissing(null);
    setPerson(null);
    setPlans(null);
    try {
      const found = await api<UserLookup>(`/admin/users/lookup?email=${encodeURIComponent(wanted)}`);
      setPerson(found);
      await loadPlans(found.subject);
    } catch (err) {
      // No account: nothing to set up until they have signed in once, so offer to tell them.
      if (err instanceof AuraApiError && err.status === 404) setMissing(wanted);
      else setError(err);
    } finally {
      setBusy(false);
    }
  }

  const limit = plans?.token_limit ?? null;

  return (
    <>
      {allowed === false ? (
        <Alert>{t("users.superAdminOnly")}</Alert>
      ) : allowed === null ? (
        // Until we know who is signed in, a placeholder in the page's shape rather than a blank
        // page (UX-17: /users was the one console page with no loading state).
        error ? (
          <Alert>{errorText(error)}</Alert>
        ) : (
          <div data-testid="users-loading" role="status" aria-label={t("common.loading")} className="flex flex-col gap-3">
            <Skeleton className="h-5 w-40" />
            <Skeleton className="h-9 w-full max-w-md" />
            <Skeleton className="h-32 w-full" />
          </div>
        )
      ) : (
        <>
          <section aria-labelledby="user-directory" className="mb-6">
            <h2 id="user-directory" className="mb-2 text-[15px] font-semibold">
              {t("users.directory")}
            </h2>
            <form
              onSubmit={(event) => {
                event.preventDefault();
                loadDirectory(query, null);
              }}
              className="mb-3 flex flex-wrap items-end gap-2"
            >
              <div className="flex min-w-[260px] flex-1 flex-col gap-1.5">
                <label htmlFor={searchId} className="text-[12.5px] font-medium text-muted">
                  {t("users.search")}
                </label>
                <Input id={searchId} type="search" autoComplete="off" value={query} onChange={(e) => setQuery(e.target.value)} />
              </div>
              <Button type="submit" disabled={dirLoading}>
                {t("users.searchButton")}
              </Button>
            </form>
            {dirError ? <Alert>{errorText(dirError)}</Alert> : null}
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("users.colPerson")}</TableHead>
                  <TableHead>{t("users.colRole")}</TableHead>
                  <TableHead></TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {directory.map((row) => (
                  <TableRow key={row.subject}>
                    <TableCell>
                      <div className="font-medium">{row.display_name || row.email}</div>
                      <div className="text-[12px] text-muted">{row.email}</div>
                    </TableCell>
                    <TableCell>
                      <Badge tone={row.role === "User" ? "neutral" : "brand"}>{row.role}</Badge>
                    </TableCell>
                    <TableCell>
                      <div className="flex justify-end">
                        <Button aria-label={t("users.openFor", { email: row.email })} disabled={busy} onClick={() => void open(row)}>
                          {t("users.open")}
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
                {dirLoading && directory.length === 0 ? <TableSkeleton cols={3} /> : null}
                {!dirLoading && !dirError && directory.length === 0 ? <TableEmpty colSpan={3}>{t("users.dirEmpty")}</TableEmpty> : null}
              </TableBody>
            </Table>
            {dirNext ? (
              <div className="mt-3 flex justify-center">
                <Button disabled={dirLoading} onClick={() => loadDirectory(query, dirNext)}>
                  {t("users.loadMore")}
                </Button>
              </div>
            ) : null}
          </section>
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
          {missing ? <InviteToSignIn email={missing} /> : null}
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
                      <div className="flex flex-wrap items-center justify-end gap-2">
                        {/* WP-11: the workspace's payment history (People and billing > Payments). */}
                        <Link
                          href={paymentsHref(row.workspace_id)}
                          aria-label={t("customers.paymentsFor", { name: row.name })}
                          className="text-[13px] underline"
                        >
                          {t("customers.payments")}
                        </Link>
                        {/* WP-17: the workspace's negotiated discount, set here as on Pricing. */}
                        <DiscountAction
                          workspaceId={row.workspace_id}
                          name={row.name}
                          onDone={() => void loadPlans(person.subject).catch((err: unknown) => setError(err))}
                        />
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
