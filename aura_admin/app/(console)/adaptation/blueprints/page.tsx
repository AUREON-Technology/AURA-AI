"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { JobRow } from "@/components/adaptation-job";
import { useCompany, useCompanyName } from "@/components/company-context";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { FirstTools } from "@/components/first-tools";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import {
  ACTIVE_JOB,
  companyBase,
  startJob,
  useJob,
  type ActivePointer,
  type AdaptationJob,
  type BlueprintDetail,
  type BlueprintSummary,
  type EvaluationSummary,
  type Overview,
} from "@/lib/adaptation";
import { api } from "@/lib/api";
import type { MessageKey } from "@/lib/i18n";
import { useI18n } from "@/lib/i18n/context";
import type { Approval } from "@/lib/types";

const STATES = ["proposed", "evaluated", "approved", "active", "superseded", "rejected"] as const;

function stateTone(state: string) {
  if (state === "active") return "ok" as const;
  if (state === "approved" || state === "evaluated") return "brand" as const;
  if (state === "proposed") return "warn" as const;
  if (state === "rejected") return "bad" as const;
  return "neutral" as const;
}

type RoleBinding = { aura_role: string; role: string };
type DetailRecord = BlueprintDetail["record"] & { blueprint?: { security?: { role_bindings?: RoleBinding[] } } };

/** The review panel for one version: what it reads, how its checks went, and the next step. */
function Review({
  version,
  active,
  onChanged,
  onLive,
  track,
  busyJob,
}: {
  version: number;
  active: ActivePointer | null;
  onChanged: (next?: number) => void;
  /** This version was just made live. */
  onLive: () => void;
  track: (job: AdaptationJob) => void;
  busyJob: boolean;
}) {
  const { t, errorText } = useI18n();
  const company = useCompany();
  const name = useCompanyName();
  const base = companyBase(company);
  const [detail, setDetail] = useState<BlueprintDetail | null>(null);
  const [evaluation, setEvaluation] = useState<EvaluationSummary | null>(null);
  const [granted, setGranted] = useState<Approval | null>(null);
  const [allow, setAllow] = useState<Set<string>>(new Set());
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(() => {
    setError(null);
    Promise.all([
      api<BlueprintDetail>(`${base}/blueprints/${version}`),
      api<{ summary: EvaluationSummary }>(`${base}/blueprints/${version}/evaluation`).catch(() => null),
      api<{ approvals: Approval[] }>(`${base}/approvals?status=approved&kind=blueprint_deployment`).catch(() => ({
        approvals: [] as Approval[],
      })),
    ])
      .then(([d, e, a]) => {
        setDetail(d);
        setEvaluation(e?.summary ?? null);
        setGranted((a.approvals ?? []).find((x) => x.artefact_digest === d.summary.digest) ?? null);
        // Tables this version already shows personal columns for start ticked.
        setAllow(new Set(d.data_access.filter((r) => r.entity && r.personal_shown.length > 0).map((r) => r.entity as string)));
      })
      .catch(setError);
  }, [base, version]);

  useEffect(() => {
    setDetail(null);
    setNotice(null);
    load();
  }, [load]);

  if (!detail) return error ? <Alert>{errorText(error)}</Alert> : <TableSkeleton cols={1} />;

  const summary = detail.summary;
  const record = detail.record as DetailRecord;
  const allowable = detail.data_access.filter((r) => r.entity && (r.personal.length > 0 || r.personal_shown.length > 0));
  const originallyAllowed = new Set(
    detail.data_access.filter((r) => r.entity && r.personal_shown.length > 0).map((r) => r.entity as string),
  );
  const allowChanged =
    allow.size !== originallyAllowed.size || [...allow].some((entity) => !originallyAllowed.has(entity));

  async function recompile() {
    const bindings: Record<string, string[]> = {};
    for (const b of record.blueprint?.security?.role_bindings ?? []) (bindings[b.aura_role] ??= []).push(b.role);
    const body: Record<string, unknown> = { allow_personal: [...allow] };
    if (Object.keys(bindings).length > 0) body.role_bindings = bindings;
    const made = await api<{ summary: BlueprintSummary }>(`${base}/twin/versions/${summary.twin_version}/compile`, {
      method: "POST",
      body: JSON.stringify(body),
    });
    onChanged(made.summary.version);
  }

  async function post(path: string, body?: unknown): Promise<boolean> {
    setError(null);
    try {
      await api(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
      onChanged(version);
      load();
      return true;
    } catch (err) {
      setError(err);
      return false;
    }
  }

  const evaluate = () =>
    startJob(company, "evaluate", { version })
      .then(({ job }) => track(job))
      .catch(setError);

  return (
    <div className="flex flex-col gap-4" data-testid="blueprint-review">
      <Card>
        <CardHeader>
          <CardTitle>
            {t("factory.version", { version: summary.version })}{" "}
            <Badge tone={stateTone(summary.state)}>{t(`factory.bp.state.${summary.state}` as MessageKey)}</Badge>
          </CardTitle>
          <CardDescription>
            {t("factory.bp.compiledBy", { who: record.created_by, when: record.created_at.slice(0, 16).replace("T", " ") })}
            {" · "}
            {t("factory.bp.counts", { tools: summary.tools, agents: summary.agents, twin: summary.twin_version })}
          </CardDescription>
        </CardHeader>
        {error ? <Alert>{errorText(error)}</Alert> : null}
        {notice ? (
          <p role="status" className="mb-3 text-[13.5px] text-ok">
            {notice}
          </p>
        ) : null}
        <div className="flex flex-wrap gap-2">
          {/* The gateway checks a version only while it is "proposed"; once it passed, asking again is a 409. */}
          {summary.state === "proposed" ? (
            <Button disabled={busyJob} onClick={evaluate}>
              {summary.evaluation ? t("factory.bp.runAgain") : t("factory.bp.runChecks")}
            </Button>
          ) : null}
          {summary.state === "evaluated" && !granted ? (
            <Button
              variant="primary"
              onClick={() =>
                post(`${base}/blueprints/${version}/request-approval`).then((ok) => {
                  if (ok) setNotice(t("factory.bp.approvalAsked"));
                })
              }
            >
              {t("factory.bp.requestApproval")}
            </Button>
          ) : null}
          {summary.state === "evaluated" && granted ? (
            <ConfirmDialog
              title={t("factory.bp.approveTitle", { version })}
              confirmText={t("factory.bp.approveWord")}
              onConfirm={async () => {
                await post(`${base}/blueprints/${version}/approve`, { approval_id: granted.id });
              }}
            >
              {t("factory.bp.approve")}
            </ConfirmDialog>
          ) : null}
          {summary.state === "approved" ? (
            <ConfirmDialog
              title={t(active ? "factory.bp.deployTitle" : "factory.bp.deployFirstTitle", { version, name })}
              confirmText={t("factory.bp.deployWord")}
              onConfirm={async () => {
                if (await post(`${base}/blueprints/${version}/deploy`)) onLive();
              }}
            >
              {t("factory.bp.deploy")}
            </ConfirmDialog>
          ) : null}
          {summary.state === "superseded" && active ? (
            <ConfirmDialog
              danger
              title={t("factory.bp.rollbackTitle", { version, live: active.version })}
              confirmText={t("factory.bp.rollbackWord")}
              onConfirm={async () => {
                await post(`${base}/blueprints/rollback`, { version, expected_active_version: active.version });
              }}
            >
              {t("factory.bp.rollback")}
            </ConfirmDialog>
          ) : null}
          {summary.state === "evaluated" && !granted ? (
            <Link href="/approvals" className="self-center text-[13px] text-accent underline-offset-4 hover:underline">
              {t("factory.sources.openApprovals")}
            </Link>
          ) : null}
        </div>
      </Card>

      <section>
        <h2 className="mb-2 text-base font-semibold">{t("factory.bp.dataTitle")}</h2>
        <p className="mb-2 text-[13px] text-muted">{t("factory.bp.dataSub")}</p>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("factory.bp.colTable")}</TableHead>
              <TableHead>{t("factory.bp.colShown")}</TableHead>
              <TableHead>{t("factory.bp.colSecret")}</TableHead>
              <TableHead>{t("factory.bp.colPersonal")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {detail.data_access.map((row) => (
              <TableRow key={`${row.connector}.${row.schema}.${row.table}`}>
                <TableCell>
                  <div className="font-medium">{row.table}</div>
                  <div className="text-[12.5px] text-muted">
                    {row.connector} · {row.schema}
                  </div>
                </TableCell>
                <TableCell className="text-[13px]">{row.shown.join(", ") || "—"}</TableCell>
                <TableCell className="text-[13px] text-bad-text">
                  {row.secret.length ? t("factory.bp.secretHidden", { columns: row.secret.join(", ") }) : "—"}
                </TableCell>
                <TableCell className="text-[13px]">
                  {row.personal.length ? (
                    <div className="text-warn-text">{t("factory.bp.personalHidden", { columns: row.personal.join(", ") })}</div>
                  ) : null}
                  {row.personal_shown.length ? (
                    <div>{t("factory.bp.personalShown", { columns: row.personal_shown.join(", ") })}</div>
                  ) : null}
                  {!row.personal.length && !row.personal_shown.length ? "—" : null}
                </TableCell>
              </TableRow>
            ))}
            {detail.data_access.length === 0 ? <TableEmpty colSpan={4}>{t("factory.bp.dataEmpty")}</TableEmpty> : null}
          </TableBody>
        </Table>
        {allowable.length > 0 ? (
          <Card className="mt-3">
            <CardHeader>
              <CardTitle>{t("factory.bp.allowTitle")}</CardTitle>
              <CardDescription>{t("factory.bp.allowSub")}</CardDescription>
            </CardHeader>
            <div className="flex flex-col gap-2">
              {allowable.map((row) => {
                const entity = row.entity as string;
                return (
                  <label key={entity} className="flex items-center gap-2 text-[13.5px]">
                    <input
                      type="checkbox"
                      checked={allow.has(entity)}
                      onChange={(e) => {
                        const next = new Set(allow);
                        if (e.target.checked) next.add(entity);
                        else next.delete(entity);
                        setAllow(next);
                      }}
                    />
                    {t("factory.bp.allowRow", {
                      table: row.table,
                      columns: [...row.personal, ...row.personal_shown].join(", "),
                    })}
                  </label>
                );
              })}
            </div>
            <div className="mt-3">
              <ConfirmDialog
                disabled={!allowChanged}
                title={t("factory.bp.recompileTitle", { twin: summary.twin_version })}
                confirmText={t("factory.bp.recompileWord")}
                onConfirm={recompile}
              >
                {t("factory.bp.recompile")}
              </ConfirmDialog>
            </div>
          </Card>
        ) : null}
      </section>

      <section>
        <h2 className="mb-2 text-base font-semibold">{t("factory.bp.checksTitle")}</h2>
        {evaluation ? (
          <>
            <p className="mb-2 text-[13.5px]">
              <Badge tone={evaluation.passed ? "ok" : "bad"}>
                {evaluation.passed ? t("factory.bp.passed") : t("factory.bp.failed")}
              </Badge>{" "}
              <span className="text-muted">{t(`factory.bp.mode.${evaluation.mode === "enforce" ? "enforce" : "advisory"}`)}</span>
            </p>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("factory.bp.colSuite")}</TableHead>
                  <TableHead>{t("factory.bp.colResult")}</TableHead>
                  <TableHead>{t("common.status")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {Object.entries(evaluation.suites).map(([name, suite]) => (
                  <TableRow key={name}>
                    <TableCell>
                      {name}
                      {suite.gating ? <span className="text-[12px] text-muted"> · {t("factory.bp.gating")}</span> : null}
                    </TableCell>
                    <TableCell className="tabular-nums">
                      {t("factory.jobs.count", { done: suite.passed, total: suite.total })}
                    </TableCell>
                    <TableCell>
                      <Badge tone={suite.ok ? "ok" : suite.gating ? "bad" : "warn"}>
                        {suite.ok ? t("factory.bp.passed") : t("factory.bp.failed")}
                      </Badge>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </>
        ) : (
          <p className="text-[13.5px] text-muted">{t("factory.bp.notChecked")}</p>
        )}
      </section>
    </div>
  );
}

export default function ProjectFactoryBlueprints() {
  const { t, errorText } = useI18n();
  const company = useCompany();
  const name = useCompanyName();
  const base = companyBase(company);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [rows, setRows] = useState<BlueprintSummary[]>([]);
  const [active, setActive] = useState<ActivePointer | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reviewKey, setReviewKey] = useState(0);

  const load = useCallback((pick?: number) => {
    Promise.all([
      api<{ blueprints: BlueprintSummary[] }>(`${base}/blueprints`),
      api<{ active: ActivePointer | null }>(`${base}/blueprints/active`).catch(() => ({ active: null })),
      // Without it the page still lists its versions; only the first-tools steps stay away.
      api<Overview>(`${base}/adaptation/overview`).catch(() => null),
    ])
      .then(([b, a, o]) => {
        setOverview(o);
        setRows(b.blueprints);
        setActive(a.active);
        setSelected((current) => pick ?? current ?? b.blueprints[0]?.version ?? null);
        setError(null);
      })
      .catch(setError)
      .finally(() => setLoaded(true));
  }, [base]);

  const { job, track } = useJob(
    company,
    useCallback(
      (finished: AdaptationJob) => {
        const evaluation = finished.result?.evaluation as { passed?: boolean } | null | undefined;
        setNotice(
          finished.state === "succeeded"
            ? evaluation?.passed
              ? t("factory.bp.checksPassed")
              : t("factory.bp.checksFailed")
            : t("factory.jobs.ended", { state: t(`factory.jobs.state.${finished.state}`), error: finished.error ?? "" }),
        );
        load();
        setReviewKey((k) => k + 1);
      },
      [load, t],
    ),
  );

  useEffect(() => {
    load();
  }, [load]);

  // The checks take about half an hour, so they are found again after someone left the page.
  useEffect(() => {
    const going = overview?.jobs.find((j) => j.kind === "evaluate" && ACTIVE_JOB.has(j.state));
    if (going && (!job || job.id !== going.id)) track(going);
  }, [overview, job, track]);

  const running = job && ACTIVE_JOB.has(job.state) ? job : null;
  const first = overview !== null && overview.active === null;

  return (
    <>
      <PageHeader title={t("factory.bp.title", { name })}>{t("factory.bp.sub")}</PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {notice ? (
        <p role="status" className="mb-4 text-[13.5px] text-ok" data-testid="factory-notice">
          {notice}
        </p>
      ) : null}
      {first && loaded ? (
        <FirstTools
          overview={overview}
          newest={rows[0] ?? null}
          job={job}
          track={track}
          onBuilt={(made) => {
            setNotice(t("factory.first.built", { version: made.version, tools: made.tools }));
            load(made.version);
          }}
        />
      ) : null}
      {running && !first ? (
        <Card className="mb-4">
          <JobRow job={running} onCancelled={() => track({ ...running, cancel_requested: true })} />
        </Card>
      ) : null}
      <div className="grid gap-4 desk:grid-cols-[minmax(260px,1fr)_2.2fr]">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("factory.bp.colVersion")}</TableHead>
              <TableHead>{t("common.status")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row) => (
              <TableRow key={row.version} className={row.version === selected ? "bg-surface-variant" : undefined}>
                <TableCell>
                  <button
                    type="button"
                    className="text-start font-medium underline-offset-4 hover:underline"
                    aria-pressed={row.version === selected}
                    onClick={() => setSelected(row.version)}
                  >
                    {t("factory.version", { version: row.version })}
                  </button>
                  <div className="text-[12.5px] text-muted">
                    {t("factory.bp.counts", { tools: row.tools, agents: row.agents, twin: row.twin_version })}
                  </div>
                </TableCell>
                <TableCell>
                  <Badge tone={stateTone(row.state)} dot={row.state === "active"}>
                    {t(`factory.bp.state.${(STATES as readonly string[]).includes(row.state) ? row.state : "proposed"}` as MessageKey)}
                  </Badge>
                </TableCell>
              </TableRow>
            ))}
            {!loaded ? <TableSkeleton cols={2} /> : null}
            {loaded && rows.length === 0 && !error ? <TableEmpty colSpan={2}>{t("factory.bp.empty")}</TableEmpty> : null}
          </TableBody>
        </Table>
        {selected !== null ? (
          <Review
            key={`${selected}-${reviewKey}`}
            version={selected}
            active={active}
            busyJob={Boolean(running)}
            track={track}
            onChanged={(next) => load(next)}
            onLive={() => setNotice(t("factory.bp.wentLive", { version: selected, name }))}
          />
        ) : null}
      </div>
    </>
  );
}
