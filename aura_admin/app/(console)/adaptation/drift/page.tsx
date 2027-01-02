"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { JobRow } from "@/components/adaptation-job";
import { useCompany, useCompanyName } from "@/components/company-context";
import { ConfirmDialog } from "@/components/confirm-dialog";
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
  type AdaptationJob,
  type DriftChange,
  type DriftFinding,
  type DriftSummary,
  type Overview,
} from "@/lib/adaptation";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";

function when(iso: string | null): string {
  return iso ? iso.slice(0, 16).replace("T", " ") : "";
}

function stateTone(state: string) {
  if (state === "open") return "warn" as const;
  if (state === "compiled") return "brand" as const;
  if (state === "resolved") return "ok" as const;
  return "neutral" as const;
}

/** One change line: "employees · column added", or a rename with its new name. */
function ChangeLine({ change }: { change: DriftChange }) {
  const { t } = useI18n();
  const kind = (["added", "removed", "renamed", "changed"] as const).find((k) => k === change.change) ?? "changed";
  return (
    <li className="text-[13.5px]">
      <span className="font-medium">{change.name}</span>
      <span className="text-muted">
        {" · "}
        {t(`factory.drift.change.${kind}`, {
          kind: change.kind,
          name: change.new_name ?? "",
          fields: (change.fields ?? []).join(", "),
        })}
      </span>
    </li>
  );
}

/** An open finding in full, with its two decisions. */
function OpenFinding({ id, onDecided }: { id: string; onDecided: (message: string) => void }) {
  const { t, errorText } = useI18n();
  const base = companyBase(useCompany());
  const [finding, setFinding] = useState<DriftFinding | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    api<{ finding: DriftFinding }>(`${base}/adaptation/drift/${encodeURIComponent(id)}`)
      .then((body) => setFinding(body.finding))
      .catch(setError);
  }, [base, id]);

  if (!finding) return error ? <Alert>{errorText(error)}</Alert> : <TableSkeleton cols={1} />;

  const paused = finding.affected_tools.filter((tool) => tool.effect === "paused");
  const review = finding.affected_tools.filter((tool) => tool.effect === "review");
  const nextVersion = t("factory.drift.fromTwin", { twin: finding.to_twin });

  return (
    <Card data-testid="drift-finding">
      <CardHeader>
        <CardTitle>
          {t("factory.drift.findingTitle", { count: finding.change_list.length, version: finding.active_version })}
        </CardTitle>
        <CardDescription>
          {t("factory.drift.found", { when: when(finding.found_at), from: finding.from_twin, to: finding.to_twin })}
        </CardDescription>
      </CardHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      <div className="grid gap-4 desk:grid-cols-2">
        <section>
          <h3 className="mb-1.5 text-sm font-semibold">{t("factory.drift.whatChanged")}</h3>
          <ul className="flex flex-col gap-1">
            {finding.change_list.map((change, i) => (
              <ChangeLine key={`${change.element}-${i}`} change={change} />
            ))}
          </ul>
          {finding.document_list.length > 0 ? (
            <>
              <h3 className="mt-3 mb-1.5 text-sm font-semibold">{t("factory.drift.documents")}</h3>
              <p className="mb-1 text-[13px] text-muted">{t("factory.drift.documentsSub")}</p>
              <ul className="flex flex-col gap-1 text-[13.5px]">
                {finding.document_list.map((doc) => (
                  <li key={doc.element}>{doc.name}</li>
                ))}
              </ul>
            </>
          ) : null}
        </section>
        <section>
          <h3 className="mb-1.5 text-sm font-semibold">{t("factory.drift.toolsTitle")}</h3>
          {paused.length === 0 && review.length === 0 ? (
            <p className="text-[13.5px] text-muted">{t("factory.drift.noTools")}</p>
          ) : null}
          <ul className="flex flex-col gap-1.5">
            {paused.map((tool) => (
              <li key={tool.tool} className="flex flex-wrap items-center gap-2 text-[13.5px]">
                <Badge tone="bad">{t("factory.drift.paused")}</Badge>
                {tool.capability}
              </li>
            ))}
            {review.map((tool) => (
              <li key={tool.tool} className="flex flex-wrap items-center gap-2 text-[13.5px]">
                <Badge tone="warn">{t("factory.drift.review")}</Badge>
                {tool.capability}
              </li>
            ))}
          </ul>
          {paused.length > 0 ? <p className="mt-2 text-[13px] text-muted">{t("factory.drift.pausedSub")}</p> : null}
        </section>
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <ConfirmDialog
          title={t("factory.drift.compileTitle", { twin: finding.to_twin })}
          confirmText={t("factory.drift.compileWord")}
          onConfirm={async () => {
            const body = await api<{ summary: { version: number } }>(
              `${base}/adaptation/drift/${encodeURIComponent(finding.id)}/compile`,
              { method: "POST" },
            );
            onDecided(t("factory.drift.compiled", { version: body.summary.version }));
          }}
        >
          {t("factory.drift.compile")}
        </ConfirmDialog>
        <ConfirmDialog
          title={t("factory.drift.dismissTitle")}
          confirmText={t("factory.drift.dismissWord")}
          onConfirm={async () => {
            await api(`${base}/adaptation/drift/${encodeURIComponent(finding.id)}/dismiss`, { method: "POST" });
            onDecided(t("factory.drift.dismissed"));
          }}
        >
          {t("factory.drift.dismiss")}
        </ConfirmDialog>
        <span className="self-center text-[12.5px] text-muted">{nextVersion}</span>
      </div>
    </Card>
  );
}

export default function ProjectFactoryDrift() {
  const { t, errorText } = useI18n();
  const company = useCompany();
  const name = useCompanyName();
  const base = companyBase(company);
  const [live, setLive] = useState(true);
  const [findings, setFindings] = useState<DriftSummary[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(() => {
    api<{ findings: DriftSummary[] }>(`${base}/adaptation/drift?limit=100`)
      .then((body) => {
        setFindings(body.findings);
        setError(null);
      })
      .catch(setError)
      .finally(() => setLoaded(true));
    // Only for the empty inbox's words: with nothing live there is nothing that could match.
    api<Overview>(`${base}/adaptation/overview`)
      .then((body) => setLive(body.active !== null))
      .catch(() => undefined);
  }, [base]);

  const { job, track } = useJob(
    company,
    useCallback(
      (finished: AdaptationJob) => {
        const state = finished.result?.state;
        setNotice(
          finished.state !== "succeeded"
            ? t("factory.jobs.ended", { state: t(`factory.jobs.state.${finished.state}`), error: finished.error ?? "" })
            : state === "clean"
              ? t("factory.drift.checkClean")
              : state === "no_live_blueprint"
                ? t("factory.drift.checkNoLive")
                : t("factory.drift.checkFound"),
        );
        load();
      },
      [load, t],
    ),
  );

  useEffect(() => {
    load();
  }, [load]);

  const running = job && ACTIVE_JOB.has(job.state) ? job : null;
  const open = findings.filter((f) => f.state === "open");
  const history = findings.filter((f) => f.state !== "open");

  return (
    <>
      <PageHeader
        title={t("factory.drift.title", { name })}
        actions={
          <Button
            disabled={Boolean(running)}
            onClick={() =>
              startJob(company, "drift_check")
                .then(({ job: started }) => {
                  setNotice(null);
                  track(started);
                })
                .catch(setError)
            }
          >
            {t("factory.drift.checkNow")}
          </Button>
        }
      >
        {t("factory.drift.sub")}
      </PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {notice ? (
        <p role="status" className="mb-4 text-[13.5px] text-ok" data-testid="factory-notice">
          {notice}
        </p>
      ) : null}
      {running ? (
        <Card className="mb-4">
          <JobRow job={running} onCancelled={() => track({ ...running, cancel_requested: true })} />
        </Card>
      ) : null}

      <div className="flex flex-col gap-4">
        {open.map((finding) => (
          <OpenFinding
            key={finding.id}
            id={finding.id}
            onDecided={(message) => {
              setNotice(message);
              load();
            }}
          />
        ))}
        {loaded && open.length === 0 && !error ? (
          <p className="text-[13.5px] text-muted" data-testid="drift-empty">
            {t(live ? "factory.drift.empty" : "factory.drift.checkNoLive")}
          </p>
        ) : null}
      </div>

      <h2 className="mt-6 mb-2 text-base font-semibold">{t("factory.drift.historyTitle")}</h2>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{t("factory.drift.colFound")}</TableHead>
            <TableHead>{t("factory.drift.colChanges")}</TableHead>
            <TableHead>{t("common.status")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {history.map((finding) => (
            <TableRow key={finding.id}>
              <TableCell className="tabular-nums">{when(finding.found_at)}</TableCell>
              <TableCell>
                {t("factory.drift.historyChanges", {
                  count: Object.values(finding.changes).reduce((a, b) => a + b, 0),
                  version: finding.active_version,
                })}
              </TableCell>
              <TableCell>
                <Badge tone={stateTone(finding.state)}>{t(`factory.drift.state.${finding.state}`)}</Badge>
                {finding.compiled_version ? (
                  <Link
                    href="/adaptation/blueprints"
                    className="ms-2 text-[13px] text-accent underline-offset-4 hover:underline"
                  >
                    {t("factory.version", { version: finding.compiled_version })}
                  </Link>
                ) : null}
              </TableCell>
            </TableRow>
          ))}
          {!loaded ? <TableSkeleton cols={3} /> : null}
          {loaded && history.length === 0 && !error ? (
            <TableEmpty colSpan={3}>{t("factory.drift.historyEmpty")}</TableEmpty>
          ) : null}
        </TableBody>
      </Table>
    </>
  );
}
