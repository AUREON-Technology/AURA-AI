"use client";

import { useCallback, useEffect, useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Select } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { api, fetchMe } from "@/lib/api";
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
                <TableCell className="font-medium">{row.summary}</TableCell>
                <TableCell className="text-muted">{row.kind}</TableCell>
                <TableCell>
                  <code className="text-xs">{row.artefact_digest}</code>
                </TableCell>
                <TableCell>
                  <Badge tone={statusTone(row.status)} dot>
                    {row.status}
                  </Badge>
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
                      <ConfirmDialog
                        label={t("approvals.approveLabel", { id: row.id })}
                        title={t("approvals.approve")}
                        confirmText={t("approvals.approveWord")}
                        onConfirm={async () => {
                          await api(`/admin/approvals/${encodeURIComponent(row.id)}/decide`, {
                            method: "POST",
                            body: JSON.stringify({ approved: true }),
                          });
                          load(status);
                        }}
                      >
                        {t("approvals.approve")}
                      </ConfirmDialog>
                      <ConfirmDialog
                        danger
                        label={t("approvals.rejectLabel", { id: row.id })}
                        title={t("approvals.reject")}
                        confirmText={t("approvals.rejectWord")}
                        onConfirm={async () => {
                          await api(`/admin/approvals/${encodeURIComponent(row.id)}/decide`, {
                            method: "POST",
                            body: JSON.stringify({ approved: false }),
                          });
                          load(status);
                        }}
                      >
                        {t("approvals.reject")}
                      </ConfirmDialog>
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
