"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { JobRow } from "@/components/adaptation-job";
import { useCompany, useCompanyName } from "@/components/company-context";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { needsBuild } from "@/components/first-tools";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogTitle } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/input";
import { Metric, MetricGrid } from "@/components/ui/metric";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import {
  ACTIVE_JOB,
  companyBase,
  startJob,
  useJob,
  type AdaptationJob,
  type BlueprintSummary,
  type Connector,
  type ConnectorHealth,
  type Overview,
} from "@/lib/adaptation";
import { api } from "@/lib/api";
import type { Approval } from "@/lib/types";
import { useI18n } from "@/lib/i18n/context";

function stateTone(state: string) {
  if (state === "active") return "ok" as const;
  if (state === "pending_approval") return "warn" as const;
  if (state === "disabled") return "neutral" as const;
  return "bad" as const;
}

function hours(seconds: number): string {
  return Number.isInteger(seconds / 3600) ? String(seconds / 3600) : (seconds / 3600).toFixed(1);
}

/** Register a source: the gateway stores the secret in its vault and opens an approval. */
function AddSourceDialog({ onAdded }: { onAdded: () => void }) {
  const { t, errorText } = useI18n();
  const base = companyBase(useCompany());
  const name = useCompanyName();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ id: "", kind: "postgres", display_name: "", endpoint: "", user: "", secret: "" });
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm({ ...form, [key]: e.target.value });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body: Record<string, unknown> = {
        id: form.id.trim(),
        kind: form.kind,
        display_name: form.display_name.trim(),
        endpoint: form.endpoint.trim(),
        options: form.kind === "postgres" ? { user: form.user.trim(), sslmode: "require" } : {},
      };
      if (form.secret) body.secret = form.secret;
      await api(`${base}/connectors`, { method: "POST", body: JSON.stringify(body) });
      setForm({ id: "", kind: "postgres", display_name: "", endpoint: "", user: "", secret: "" });
      setOpen(false);
      onAdded();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Button variant="primary" onClick={() => setOpen(true)}>
        {t("factory.sources.add")}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogTitle>{t("factory.sources.addTitle", { name })}</DialogTitle>
          <DialogDescription>{t("factory.sources.addBody")}</DialogDescription>
          <form className="flex flex-col gap-3" onSubmit={submit}>
            <Field>
              {t("factory.sources.fieldId")}
              <Input required value={form.id} onChange={set("id")} pattern="[a-z][a-z0-9_\-]{0,63}" />
            </Field>
            <Field>
              {t("factory.sources.fieldKind")}
              <Select value={form.kind} onChange={set("kind")}>
                <option value="postgres">PostgreSQL</option>
                <option value="openapi">OpenAPI</option>
                <option value="files">{t("factory.sources.kindFiles")}</option>
                <option value="git">Git</option>
              </Select>
            </Field>
            <Field>
              {t("factory.sources.fieldName")}
              <Input required value={form.display_name} onChange={set("display_name")} />
            </Field>
            <Field>
              {t("factory.sources.fieldEndpoint")}
              <Input required value={form.endpoint} onChange={set("endpoint")} autoComplete="off" />
            </Field>
            {form.kind === "postgres" ? (
              <Field>
                {t("factory.sources.fieldUser")}
                <Input required value={form.user} onChange={set("user")} autoComplete="off" />
              </Field>
            ) : null}
            <Field>
              {t("factory.sources.fieldSecret")}
              <Input type="password" value={form.secret} onChange={set("secret")} autoComplete="new-password" />
            </Field>
            {error ? <Alert>{errorText(error)}</Alert> : null}
            <DialogFooter>
              <Button onClick={() => setOpen(false)}>{t("common.cancel")}</Button>
              <Button type="submit" variant="primary" disabled={busy}>
                {t("factory.sources.addSubmit")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}

export default function ProjectFactorySources() {
  const { t, errorText } = useI18n();
  const company = useCompany();
  const name = useCompanyName();
  const base = companyBase(company);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [newest, setNewest] = useState<BlueprintSummary | null>(null);
  const [connectors, setConnectors] = useState<Connector[]>([]);
  const [health, setHealth] = useState<Record<string, ConnectorHealth>>({});
  const [granted, setGranted] = useState<Approval[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(() => {
    Promise.all([
      api<Overview>(`${base}/adaptation/overview`),
      api<{ connectors: Connector[] }>(`${base}/connectors`),
      api<{ approvals: Approval[] }>(`${base}/approvals?status=approved&kind=connector_registration`).catch(() => ({
        approvals: [] as Approval[],
      })),
      api<{ blueprints: BlueprintSummary[] }>(`${base}/blueprints?limit=1`).catch(() => ({ blueprints: [] })),
    ])
      .then(([o, c, a, b]) => {
        setOverview(o);
        setNewest(b.blueprints[0] ?? null);
        setConnectors(c.connectors);
        setGranted(a.approvals ?? []);
        setError(null);
      })
      .catch(setError)
      .finally(() => setLoaded(true));
  }, [base]);

  const { job, track } = useJob(
    company,
    useCallback(
      (finished: AdaptationJob) => {
        setNotice(
          finished.state === "succeeded"
            ? finished.result?.created
              ? t("factory.sources.snapshotNew", { version: String(finished.result?.version ?? "") })
              : t("factory.sources.snapshotSame")
            : t("factory.jobs.ended", { state: t(`factory.jobs.state.${finished.state}`), error: finished.error ?? "" }),
        );
        load();
      },
      [load, t],
    ),
  );

  useEffect(() => {
    load();
  }, [load]);

  // A job someone started earlier (or in another tab) is followed too.
  useEffect(() => {
    const running = overview?.jobs.find((j) => ACTIVE_JOB.has(j.state));
    if (running && (!job || job.id !== running.id)) track(running);
  }, [overview, job, track]);

  const running = job && ACTIVE_JOB.has(job.state) ? job : null;
  // The newest granted registration approval for this connector, if someone decided it.
  const grantFor = (id: string) => granted.find((a) => a.payload?.connector_id === id && a.status === "approved");

  return (
    <>
      <PageHeader
        title={t("factory.sources.title", { name })}
        actions={
          <div className="flex flex-wrap gap-2">
            <Button
              disabled={Boolean(running)}
              onClick={() =>
                startJob(company, "snapshot")
                  .then(({ job: started }) => {
                    setNotice(null);
                    track(started);
                  })
                  .catch(setError)
              }
            >
              {t("factory.sources.snapshot")}
            </Button>
            <AddSourceDialog onAdded={load} />
          </div>
        }
      >
        {t("factory.sources.sub")}
      </PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {notice ? (
        <p role="status" className="mb-4 text-[13.5px] text-ok" data-testid="factory-notice">
          {notice}
        </p>
      ) : null}

      {/* Nothing is live yet: the snapshot is only the first step, so say where the next one is. */}
      {overview && !overview.active && overview.latest_twin && !running ? (
        <Card className="mb-4 flex flex-wrap items-center justify-between gap-3" data-testid="first-tools-next">
          <span className="text-[14px] font-medium">
            {t("factory.first.saved", { version: overview.latest_twin.version })}
          </span>
          <Link href="/adaptation/blueprints" className={buttonVariants({ size: "sm", variant: "primary" })}>
            {t(needsBuild(overview, newest) ? "factory.first.next" : "factory.first.continue")}
          </Link>
        </Card>
      ) : null}

      <MetricGrid>
        <Metric
          index={0}
          loading={!loaded}
          label={t("factory.sources.liveBlueprint")}
          value={overview?.active ? t("factory.version", { version: overview.active.version }) : t("factory.sources.noneLive")}
        />
        <Metric
          index={1}
          loading={!loaded}
          label={t("factory.sources.latestTwin")}
          value={overview?.latest_twin ? t("factory.version", { version: overview.latest_twin.version }) : t("factory.sources.noTwin")}
        />
        <Metric
          index={2}
          loading={!loaded}
          label={t("factory.sources.driftWatch")}
          value={
            overview && overview.drift.interval_s > 0
              ? t("factory.sources.everyHours", { hours: hours(overview.drift.interval_s) })
              : t("factory.sources.driftOff")
          }
        />
        <Metric
          index={3}
          loading={!loaded}
          label={t("factory.sources.needsYou")}
          value={
            overview && overview.drift.open > 0 ? (
              <Link href="/adaptation/drift" className="text-warn-text underline-offset-4 hover:underline">
                {t("factory.sources.changes", { count: overview.drift.open })}
              </Link>
            ) : (
              t("factory.sources.nothing")
            )
          }
        />
      </MetricGrid>

      {running ? (
        <Card className="mt-4">
          <CardHeader>
            <CardTitle>{t("factory.jobs.title")}</CardTitle>
            <CardDescription>{t("factory.jobs.sub")}</CardDescription>
          </CardHeader>
          <JobRow job={running} onCancelled={() => track({ ...running, cancel_requested: true })} />
        </Card>
      ) : null}

      <h2 className="mt-6 mb-2 text-base font-semibold">{t("factory.sources.listTitle")}</h2>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{t("factory.sources.colName")}</TableHead>
            <TableHead>{t("factory.sources.colKind")}</TableHead>
            <TableHead>{t("common.status")}</TableHead>
            <TableHead>{t("factory.sources.colHealth")}</TableHead>
            <TableHead></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {connectors.map((c) => {
            const checked = health[c.id];
            return (
              <TableRow key={c.id}>
                <TableCell>
                  <div className="font-medium">{c.display_name}</div>
                  <div className="text-[12.5px] text-muted">{c.id}</div>
                </TableCell>
                <TableCell className="text-muted">{c.kind}</TableCell>
                <TableCell>
                  <Badge tone={stateTone(c.state)} dot>
                    {t(`factory.sources.state.${c.state === "active" || c.state === "pending_approval" || c.state === "disabled" ? c.state : "other"}`)}
                  </Badge>
                </TableCell>
                <TableCell>
                  {checked ? (
                    <Badge tone={checked.status === "healthy" ? "ok" : checked.status === "degraded" ? "warn" : "bad"}>
                      {checked.status}
                      {checked.reason ? ` · ${checked.reason}` : ""}
                    </Badge>
                  ) : (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() =>
                        api<{ health: ConnectorHealth }>(`${base}/connectors/${encodeURIComponent(c.id)}/health`, { method: "POST" })
                          .then((body) => setHealth({ ...health, [c.id]: body.health }))
                          .catch(setError)
                      }
                    >
                      {t("factory.sources.check")}
                    </Button>
                  )}
                </TableCell>
                <TableCell>
                  <div className="flex flex-wrap justify-end gap-1.5">
                    {c.state === "disabled" ? (
                      <Button
                        size="sm"
                        onClick={() =>
                          api(`${base}/connectors/${encodeURIComponent(c.id)}/request-approval`, { method: "POST" })
                            .then(() => {
                              setNotice(t("factory.sources.approvalRequested", { name: c.display_name }));
                              load();
                            })
                            .catch(setError)
                        }
                      >
                        {t("factory.sources.requestApproval")}
                      </Button>
                    ) : null}
                    {c.state === "active" ? (
                      <ConfirmDialog
                        danger
                        label={t("factory.sources.turnOffLabel", { name: c.display_name })}
                        title={t("factory.sources.turnOffTitle", { name: c.display_name })}
                        confirmText={t("factory.sources.turnOffWord")}
                        onConfirm={async () => {
                          await api(`${base}/connectors/${encodeURIComponent(c.id)}/disable`, { method: "POST" });
                          load();
                        }}
                      >
                        {t("factory.sources.turnOff")}
                      </ConfirmDialog>
                    ) : null}
                    {c.state === "pending_approval" && grantFor(c.id) ? (
                      <ConfirmDialog
                        label={t("factory.sources.activateLabel", { name: c.display_name })}
                        title={t("factory.sources.activateTitle", { name: c.display_name })}
                        confirmText={t("factory.sources.activateWord")}
                        onConfirm={async () => {
                          await api(`${base}/connectors/${encodeURIComponent(c.id)}/activate`, {
                            method: "POST",
                            body: JSON.stringify({ approval_id: grantFor(c.id)?.id }),
                          });
                          load();
                        }}
                      >
                        {t("factory.sources.activate")}
                      </ConfirmDialog>
                    ) : null}
                    {c.state === "pending_approval" && !grantFor(c.id) ? (
                      <Link href="/approvals" className="text-[13px] text-accent underline-offset-4 hover:underline">
                        {t("factory.sources.openApprovals")}
                      </Link>
                    ) : null}
                  </div>
                </TableCell>
              </TableRow>
            );
          })}
          {!loaded ? <TableSkeleton cols={5} /> : null}
          {loaded && connectors.length === 0 && !error ? <TableEmpty colSpan={5}>{t("factory.sources.empty")}</TableEmpty> : null}
        </TableBody>
      </Table>
    </>
  );
}
