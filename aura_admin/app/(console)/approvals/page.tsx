"use client";

import { useCallback, useEffect, useState } from "react";

import { useCompanies } from "@/components/company-context";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Field, Select, Textarea } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { api, fetchMe } from "@/lib/api";
import type { MessageKey } from "@/lib/i18n";
import { useI18n } from "@/lib/i18n/context";
import type { Approval, Me } from "@/lib/types";

// Track AP's gates are a Super Admin's decision (ADR-021, ADR-024); the gateway refuses anyone
// else with 403 (aura_core/api/admin.py, audit INT-006), so the console does not offer them.
const SUPER_ADMIN_KINDS = new Set(["connector_registration", "blueprint_deployment"]);

function statusTone(status: string) {
  if (status === "approved") return "ok" as const;
  if (status === "rejected" || status === "expired") return "bad" as const;
  if (status === "pending") return "warn" as const;
  return "neutral" as const;
}

const KIND_NAMES: Record<string, MessageKey> = {
  connector_registration: "approvals.kind.connector",
  blueprint_deployment: "approvals.kind.blueprint",
};

/**
 * Which connected system a source or a set of tools belongs to. The summary only says "Deploy blueprint
 * v1", and two systems each have one. An Admin has no list of systems, so they see its short address.
 */
function SystemLine({ row }: { row: Approval }) {
  const { t } = useI18n();
  const { companies } = useCompanies();
  const slug = row.payload?.project_id;
  if (!SUPER_ADMIN_KINDS.has(row.kind) || typeof slug !== "string" || !slug) return null;
  return (
    <div className="text-[13px] font-normal text-muted" data-testid="approval-system">
      {t("approvals.forSystem", { name: companies?.find((c) => c.slug === slug)?.name ?? slug })}
    </div>
  );
}

/** The kind in words where there are some, with the gateway's own name for it. */
function Kind({ kind }: { kind: string }) {
  const { t } = useI18n();
  const key = KIND_NAMES[kind];
  return key ? (
    <>
      {t(key)} <span className="text-[12px] break-all text-faint">{kind}</span>
    </>
  ) : (
    kind
  );
}

/** The start of a digest, enough to tell two apart at a glance; the whole one is in the title. */
function shortDigest(digest: string): string {
  return digest.length > 19 ? `${digest.slice(0, 19)}…` : digest;
}

/**
 * Approve or Reject one approval (ADM-1). The dialog names what is being decided (summary, kind,
 * short digest) and takes an optional reason, which the gateway stores with the decision
 * (aura_core/api/admin.py ApprovalDecideRequest.note) and writes to the audit log.
 */
function DecideDialog({ row, approve, onDecided }: { row: Approval; approve: boolean; onDecided: () => void }) {
  const { t } = useI18n();
  const [note, setNote] = useState("");
  return (
    <ConfirmDialog
      danger={!approve}
      label={t(approve ? "approvals.approveLabel" : "approvals.rejectLabel", { id: row.id })}
      title={t(approve ? "approvals.approveTitle" : "approvals.rejectTitle", { summary: row.summary })}
      confirmText={t(approve ? "approvals.approveWord" : "approvals.rejectWord")}
      body={
        <div className="flex flex-col gap-4">
          <dl
            data-testid="approval-item"
            className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4 gap-y-1.5 rounded-sm border border-line bg-surface-variant px-3.5 py-3 text-[13px]"
          >
            <dt className="text-muted">{t("approvals.colSummary")}</dt>
            <dd className="font-medium break-words">
              {row.summary}
              <SystemLine row={row} />
            </dd>
            <dt className="text-muted">{t("approvals.colKind")}</dt>
            <dd className="break-words">
              <Kind kind={row.kind} />
            </dd>
            <dt className="text-muted">{t("common.digest")}</dt>
            <dd>
              <code className="text-xs break-all" title={row.artefact_digest}>
                {shortDigest(row.artefact_digest)}
              </code>
            </dd>
          </dl>
          <Field>
            {t("approvals.noteLabel")}
            <Textarea
              value={note}
              maxLength={500}
              placeholder={t(approve ? "approvals.notePlaceholderApprove" : "approvals.notePlaceholderReject")}
              onChange={(e) => setNote(e.target.value)}
            />
          </Field>
        </div>
      }
      onConfirm={async () => {
        const reason = note.trim();
        await api(`/admin/approvals/${encodeURIComponent(row.id)}/decide`, {
          method: "POST",
          body: JSON.stringify(reason ? { approved: approve, note: reason } : { approved: approve }),
        });
        setNote("");
        onDecided();
      }}
    >
      {t(approve ? "approvals.approve" : "approvals.reject")}
    </ConfirmDialog>
  );
}

export default function ApprovalsPage() {
  const { t, errorText } = useI18n();
  const [me, setMe] = useState<Me | null>(null);
  const [rows, setRows] = useState<Approval[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [loaded, setLoaded] = useState(false);
  // Audit A5: the list holds every approval ever made; narrow it by status.
  const [status, setStatus] = useState("");

  // Stable (it only uses state setters), so the mount-time effect can list it as a dependency.
  const load = useCallback((wanted: string) => {
    const query = wanted ? `?status=${encodeURIComponent(wanted)}` : "";
    api<{ approvals: Approval[] }>(`/admin/approvals${query}`)
      .then((body) => {
        setRows(body.approvals);
        setError(null); // audit A8: a successful reload clears an earlier failure
      })
      .catch((err: unknown) => setError(err))
      .finally(() => setLoaded(true));
  }, []);

  useEffect(() => {
    load("");
    fetchMe()
      .then(setMe)
      .catch((err: unknown) => setError(err));
  }, [load]);

  return (
    <>
      <PageHeader title={t("nav.approvals")}>{t("approvals.sub")}</PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      <div className="mb-4 flex items-center gap-2">
        <Select
          className="w-48"
          aria-label={t("approvals.statusFilter")}
          value={status}
          onChange={(e) => {
            setStatus(e.target.value);
            load(e.target.value);
          }}
        >
          <option value="">{t("approvals.statusAll")}</option>
          {["pending", "approved", "rejected", "expired"].map((value) => (
            <option key={value} value={value}>
              {value}
            </option>
          ))}
        </Select>
      </div>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{t("approvals.colSummary")}</TableHead>
            <TableHead>{t("approvals.colKind")}</TableHead>
            <TableHead>{t("common.digest")}</TableHead>
            <TableHead>{t("common.status")}</TableHead>
            <TableHead>{t("approvals.colReasons")}</TableHead>
            <TableHead></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => {
            const reasons = Array.isArray(row.payload?.reasons)
              ? (row.payload?.reasons as string[])
              : [];
            return (
              <TableRow key={row.id}>
                <TableCell className="font-medium">
                  {row.summary}
                  <SystemLine row={row} />
                </TableCell>
                <TableCell className="text-muted">
                  <Kind kind={row.kind} />
                </TableCell>
                <TableCell>
                  <code className="text-xs">{row.artefact_digest}</code>
                </TableCell>
                <TableCell>
                  <Badge tone={statusTone(row.status)} dot>
                    {row.status}
                  </Badge>
                  {row.note ? (
                    <p className="mt-1 max-w-56 text-[12.5px] break-words text-muted" data-testid="approval-note">
                      {row.note}
                    </p>
                  ) : null}
                </TableCell>
                <TableCell>
                  {reasons.length ? (
                    <ul className="list-disc space-y-0.5 ps-4 text-[13px] text-muted">
                      {reasons.slice(0, 3).map((reason) => (
                        <li key={reason}>{reason}</li>
                      ))}
                    </ul>
                  ) : (
                    "—"
                  )}
                </TableCell>
                <TableCell>
                  {row.status === "pending" && SUPER_ADMIN_KINDS.has(row.kind) && !me?.is_super_admin ? (
                    <span className="text-[13px] text-muted">{t("approvals.superAdminDecides")}</span>
                  ) : row.status === "pending" ? (
                    <div className="flex flex-wrap justify-end gap-1.5">
                      <DecideDialog row={row} approve onDecided={() => load(status)} />
                      <DecideDialog row={row} approve={false} onDecided={() => load(status)} />
                    </div>
                  ) : null}
                </TableCell>
              </TableRow>
            );
          })}
          {!loaded ? <TableSkeleton cols={6} /> : null}
          {loaded && rows.length === 0 && !error ? <TableEmpty colSpan={6}>{t("approvals.empty")}</TableEmpty> : null}
        </TableBody>
      </Table>
    </>
  );
}
