"use client";

import { useCallback, useEffect, useState } from "react";
import { Check, Copy, KeyRound } from "lucide-react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatMoment } from "@/lib/dates";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import type { IssuedServiceKey, ServiceKey } from "@/lib/types";

// ADR-029 / AR-4: service keys are Super Admin only (aura_core/api/admin_service_keys.py); the
// Settings layout already keeps everyone else out. Issuing is not idempotency-keyed on the gateway
// (a stored replay would hold the token), and the token is in exactly one response.

/**
 * Every route a key may ever be granted: SERVICE_ROUTES in aura_core/domain/service_keys.py, a
 * closed set ("adding one is a deliberate code change"). The gateway still validates, and a route
 * outside it comes back as a 422 that the page shows as it is.
 */
const ROUTES: { route: string; label: MessageKey }[] = [
  { route: "POST /api/v3/chat", label: "serviceKeys.route.chat" },
  { route: "POST /api/v3/knowledge/documents", label: "serviceKeys.route.knowledge" },
];
/** The gateway's own default when a request names no routes (DEFAULT_SERVICE_ROUTES). */
const DEFAULT_ROUTES = ["POST /api/v3/chat"];
/** ServiceKey's name rule (aura_core/domain/service_keys.py): a lower-case slug, 2 to 48 characters. */
const NAME = /^[a-z][a-z0-9-]{1,47}$/;

/** The one-time token, kept in this component's memory only: never storage, a URL or a log. */
export function TokenPanel({
  issued,
  onDismiss,
  body,
}: {
  issued: IssuedServiceKey;
  onDismiss: () => void;
  /** Where this token goes, when the page knows. */
  body?: string;
}) {
  const { t } = useI18n();
  const [copy, setCopy] = useState<"idle" | "done" | "failed">("idle");

  async function copyToken() {
    try {
      await navigator.clipboard.writeText(issued.token);
      setCopy("done");
    } catch {
      setCopy("failed");
    }
  }

  return (
    <Card className="border-warn/50" data-testid="service-key-token-panel" role="region" aria-label={t("serviceKeys.tokenAria")}>
      <CardHeader className="mb-3">
        <div>
          <CardTitle>
            <KeyRound aria-hidden="true" className="size-4" />
            {t("serviceKeys.tokenTitle", { name: issued.key.name })}
          </CardTitle>
          <CardDescription>{body ?? t("serviceKeys.tokenBody", { principal: issued.key.principal })}</CardDescription>
        </div>
      </CardHeader>
      <code
        dir="ltr"
        data-testid="service-key-token"
        className="block rounded-sm border border-line-strong bg-bg px-3 py-2 text-[13px] break-all select-all"
      >
        {issued.token}
      </code>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button onClick={() => void copyToken()}>
          {copy === "done" ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
          {t("serviceKeys.copy")}
        </Button>
        <Button variant="primary" onClick={onDismiss}>
          {t("serviceKeys.tokenDone")}
        </Button>
        {copy === "done" ? <span role="status" className="text-[13px] text-ok">{t("serviceKeys.copied")}</span> : null}
        {copy === "failed" ? <span role="status" className="text-[13px] text-warn-text">{t("serviceKeys.copyFailed")}</span> : null}
      </div>
    </Card>
  );
}

/** The service keys (ADR-029): list, issue, revoke. Hosted by Platform > Keys. */
export function ServiceKeysPanel() {
  const { t, errorText, lang } = useI18n();
  const [keys, setKeys] = useState<ServiceKey[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [issued, setIssued] = useState<IssuedServiceKey | null>(null);
  const [name, setName] = useState("");
  const [routes, setRoutes] = useState<string[]>(DEFAULT_ROUTES);
  const [rate, setRate] = useState("10");

  const load = useCallback(async () => {
    try {
      const body = await api<{ keys: ServiceKey[] }>("/admin/service-keys");
      setKeys(body.keys);
      setError(null);
    } catch (err) {
      setError(err);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  function toggleRoute(route: string, on: boolean) {
    setRoutes((current) => (on ? [...current, route] : current.filter((entry) => entry !== route)));
  }

  async function issue() {
    // The gateway checks all of this too; saying it here keeps the refusal in the console's language.
    if (!NAME.test(name)) throw new Error(t("serviceKeys.nameInvalid"));
    if (routes.length === 0) throw new Error(t("serviceKeys.routesNeeded"));
    const perMinute = Number(rate);
    if (!/^\d+$/.test(rate.trim()) || perMinute < 1 || perMinute > 600) throw new Error(t("serviceKeys.rateInvalid"));
    const result = await api<IssuedServiceKey>("/admin/service-keys", {
      method: "POST",
      body: JSON.stringify({ name, routes, rate_per_minute: perMinute }),
    });
    setIssued(result);
    setName("");
    await load();
  }

  if (error && !keys) return <Alert>{errorText(error)}</Alert>;
  if (!keys) return <Skeleton className="h-40 w-full" />;

  return (
    <div className="flex flex-col gap-4" data-testid="service-keys-panel">
      <p className="text-[13px] text-muted">{t("serviceKeys.note")}</p>
      {error ? <Alert className="mb-0">{errorText(error)}</Alert> : null}
      {issued ? <TokenPanel issued={issued} onDismiss={() => setIssued(null)} /> : null}

      <Card>
        <CardHeader className="mb-3">
          <div>
            <CardTitle>{t("serviceKeys.issueHeading")}</CardTitle>
            <CardDescription>{t("serviceKeys.issueHelp")}</CardDescription>
          </div>
        </CardHeader>
        <div className="flex flex-wrap items-end gap-3">
          <Field className="w-[240px]">
            {t("serviceKeys.name")}
            <Input
              dir="ltr"
              value={name}
              maxLength={48}
              autoComplete="off"
              spellCheck={false}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <Field className="w-[160px]">
            {t("serviceKeys.rate")}
            <Input
              dir="ltr"
              type="number"
              inputMode="numeric"
              value={rate}
              onChange={(e) => setRate(e.target.value)}
            />
          </Field>
          <fieldset className="grid gap-1.5 text-[13.5px]">
            <legend className="mb-1 text-[12.5px] font-medium text-muted">{t("serviceKeys.routes")}</legend>
            {ROUTES.map(({ route, label }) => (
              <label key={route} className="flex items-center gap-2">
                <input
                  type="checkbox"
                  className="size-4 accent-brand"
                  checked={routes.includes(route)}
                  onChange={(e) => toggleRoute(route, e.target.checked)}
                />
                <span>{t(label)}</span>
                <code dir="ltr" className="text-[12px] text-muted">{route}</code>
              </label>
            ))}
          </fieldset>
          <ConfirmDialog
            size="md"
            title={t("serviceKeys.issueTitle", { name: name || "…" })}
            confirmText={t("serviceKeys.issueWord")}
            onConfirm={issue}
            body={
              <p className="text-[13px] text-muted">
                {t("serviceKeys.issueBody", { routes: routes.length, rate: rate || "0" })}
              </p>
            }
          >
            {t("serviceKeys.issue")}
          </ConfirmDialog>
        </div>
        <p className="mt-2 text-[12px] text-faint">{t("serviceKeys.nameHelp")}</p>
      </Card>

      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{t("serviceKeys.colName")}</TableHead>
            <TableHead>{t("serviceKeys.colRoutes")}</TableHead>
            <TableHead>{t("serviceKeys.colRate")}</TableHead>
            <TableHead>{t("serviceKeys.colCreated")}</TableHead>
            <TableHead>{t("common.status")}</TableHead>
            <TableHead>
              <span className="sr-only">{t("settings.railway.actions")}</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {keys.length === 0 ? <TableEmpty colSpan={6}>{t("serviceKeys.empty")}</TableEmpty> : null}
          {keys.map((key) => (
            <TableRow key={key.key_id} data-testid={`service-key-${key.name}`}>
              <TableCell className="align-top">
                <div className="font-semibold">{key.name}</div>
                <code dir="ltr" className="text-[12px] text-muted">{key.principal}</code>
              </TableCell>
              <TableCell className="align-top">
                <div className="flex flex-col gap-0.5">
                  {key.routes.map((route) => (
                    <code key={route} dir="ltr" className="text-[12px]">{route}</code>
                  ))}
                </div>
              </TableCell>
              <TableCell className="align-top">{t("serviceKeys.perMinute", { n: key.rate_per_minute })}</TableCell>
              <TableCell className="align-top">
                <div>{formatMoment(key.created_at, lang)}</div>
                <div className="text-[12px] text-muted">{key.created_by}</div>
              </TableCell>
              <TableCell className="align-top">
                {key.revoked_at ? (
                  <>
                    <Badge tone="bad" dot>{t("serviceKeys.revoked")}</Badge>
                    <div className="mt-1 text-[12px] text-muted">
                      {t("serviceKeys.revokedOn", { date: formatMoment(key.revoked_at, lang), by: key.revoked_by ?? "—" })}
                    </div>
                  </>
                ) : (
                  <Badge tone="ok" dot>{t("serviceKeys.active")}</Badge>
                )}
              </TableCell>
              <TableCell className="align-top">
                <div className="flex justify-end">
                  {key.revoked_at ? null : (
                    <ConfirmDialog
                      danger
                      title={t("serviceKeys.revokeTitle", { name: key.name })}
                      confirmText={key.name}
                      label={t("serviceKeys.revokeFor", { name: key.name })}
                      body={<p className="text-[13px]">{t("serviceKeys.revokeBody")}</p>}
                      onConfirm={async () => {
                        await api(`/admin/service-keys/${encodeURIComponent(key.key_id)}/revoke`, { method: "POST" });
                        await load();
                      }}
                    >
                      {t("serviceKeys.revoke")}
                    </ConfirmDialog>
                  )}
                </div>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
