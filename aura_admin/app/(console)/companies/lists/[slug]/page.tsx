"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { useCompanies } from "@/components/company-context";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import type { CompanyMember } from "@/lib/adaptation";
import { api } from "@/lib/api";
import { formatMoment } from "@/lib/dates";
import { useI18n } from "@/lib/i18n/context";

/**
 * The email list of a connected system that belongs to no company: the people who may use its agents and
 * tools, matched by verified Google email. A Super Admin needs no entry. Once the system has a company
 * its people decide (ADR-094), and this page says so in place of the form.
 */
export default function EmailListPage() {
  const { t, errorText, lang } = useI18n();
  const { companies: systems, reload } = useCompanies();
  const slug = decodeURIComponent(useParams<{ slug: string }>().slug);
  const system = systems?.find((row) => row.slug === slug);
  const name = system?.name ?? slug;
  const attached = system?.workspace_id ?? null;
  const [members, setMembers] = useState<CompanyMember[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(() => {
    api<{ members: CompanyMember[] }>(`/admin/companies/${encodeURIComponent(slug)}/members`)
      .then((body) => {
        setMembers(body.members);
        setError(null);
      })
      .catch(setError)
      .finally(() => setLoaded(true));
  }, [slug]);

  useEffect(() => {
    load();
  }, [load]);

  async function add(event: React.FormEvent) {
    event.preventDefault();
    // Members are matched case-insensitively; the gateway stores them lower-cased.
    const address = email.trim().toLowerCase();
    setBusy(true);
    setError(null);
    try {
      await api(`/admin/companies/${encodeURIComponent(slug)}/members/${encodeURIComponent(address)}`, { method: "PUT" });
      setEmail("");
      setNotice(t("members.added", { email: address }));
      load();
      void reload();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function remove(address: string) {
    await api(`/admin/companies/${encodeURIComponent(slug)}/members/${encodeURIComponent(address)}`, { method: "DELETE" });
    setNotice(t("members.removed", { email: address }));
    load();
    void reload();
  }

  return (
    <>
      <Link href="/companies" className="mb-3 inline-block text-[13px] text-accent underline-offset-4 hover:underline">
        {t("teams.back")}
      </Link>
      <PageHeader title={t("members.title", { name })}>{t("members.sub", { name })}</PageHeader>
      {attached ? (
        <p className="mb-5 rounded-sm border border-line bg-surface-variant px-3.5 py-2.5 text-[13.5px]" data-testid="list-unused">
          {system?.team_name ? t("members.unused", { company: system.team_name }) : t("systems.teamGone")}{" "}
          {system?.team_name ? (
            <Link href={`/companies/${encodeURIComponent(attached)}`} className="text-accent underline-offset-4 hover:underline">
              {t("members.openCompany")}
            </Link>
          ) : null}
        </p>
      ) : null}
      {attached ? null : (
      <form className="mb-5 flex flex-wrap items-end gap-2" onSubmit={add}>
        <label className="flex min-w-64 flex-1 flex-col gap-1.5 text-[12.5px] font-medium text-muted">
          {t("members.fieldEmail")}
          <Input
            required
            type="email"
            dir="ltr"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="off"
            spellCheck={false}
          />
        </label>
        <Button type="submit" variant="primary" disabled={busy}>
          {t("members.addSubmit")}
        </Button>
      </form>
      )}
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {notice ? (
        <p role="status" className="mb-4 text-[13.5px] text-ok" data-testid="factory-notice">
          {notice}
        </p>
      ) : null}

      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{t("members.colEmail")}</TableHead>
            <TableHead>{t("members.colAddedBy")}</TableHead>
            <TableHead>{t("members.colAdded")}</TableHead>
            <TableHead></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {members.map((m) => (
            <TableRow key={m.email}>
              <TableCell>
                <span dir="ltr" className="font-medium">
                  {m.email}
                </span>
              </TableCell>
              <TableCell className="text-muted">{m.added_by ?? "—"}</TableCell>
              <TableCell className="text-muted">{formatMoment(m.added_at, lang)}</TableCell>
              <TableCell>
                <div className="flex justify-end">
                  <ConfirmDialog
                    danger
                    label={t("members.removeLabel", { email: m.email })}
                    title={t("members.removeTitle", { email: m.email, name })}
                    confirmText={t("members.removeWord")}
                    onConfirm={() => remove(m.email)}
                  >
                    {t("members.remove")}
                  </ConfirmDialog>
                </div>
              </TableCell>
            </TableRow>
          ))}
          {!loaded ? <TableSkeleton cols={4} /> : null}
          {loaded && members.length === 0 && !error ? <TableEmpty colSpan={4}>{t("members.empty")}</TableEmpty> : null}
        </TableBody>
      </Table>
    </>
  );
}
