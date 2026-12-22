"use client";

import { useState } from "react";

import { useCompanies } from "@/components/company-context";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogTitle } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { COMPANY_SLUG_PATTERN, type Company } from "@/lib/adaptation";
import { api } from "@/lib/api";
import { formatMoment } from "@/lib/dates";
import type { MessageKey } from "@/lib/i18n";
import { useI18n } from "@/lib/i18n/context";

function stateTone(state: Company["state"]) {
  if (state === "active") return "ok" as const;
  if (state === "legacy") return "brand" as const;
  return "neutral" as const;
}

/** Make a company: its address (slug) and its name. Only a Super Admin may; the gateway checks. */
function NewCompanyDialog({ onCreated }: { onCreated: (company: Company) => void }) {
  const { t, errorText } = useI18n();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ slug: "", name: "" });
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = await api<{ company: Company }>("/admin/companies", {
        method: "POST",
        body: JSON.stringify({ slug: form.slug.trim(), name: form.name.trim() }),
      });
      setForm({ slug: "", name: "" });
      setOpen(false);
      onCreated(body.company);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Button variant="primary" onClick={() => setOpen(true)}>
        {t("companies.new")}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogTitle>{t("companies.newTitle")}</DialogTitle>
          <DialogDescription>{t("companies.newBody")}</DialogDescription>
          <form className="flex flex-col gap-3" onSubmit={submit}>
            <Field>
              {t("companies.fieldSlug")}
              <Input
                required
                dir="ltr"
                value={form.slug}
                onChange={(e) => setForm({ ...form, slug: e.target.value })}
                pattern={COMPANY_SLUG_PATTERN}
                autoComplete="off"
                spellCheck={false}
              />
              <span className="text-[12px] font-normal text-faint">
                {t("companies.slugHint", { slug: form.slug.trim() || "address" })}
              </span>
            </Field>
            <Field>
              {t("companies.fieldName")}
              <Input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </Field>
            {error ? <Alert>{errorText(error)}</Alert> : null}
            <DialogFooter>
              <Button onClick={() => setOpen(false)}>{t("common.cancel")}</Button>
              <Button type="submit" variant="primary" disabled={busy}>
                {t("companies.create")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}

export default function ProjectFactoryCompanies() {
  const { t, errorText, lang } = useI18n();
  const { companies, company: current, error, choose, reload } = useCompanies();
  const [notice, setNotice] = useState<string | null>(null);

  // A refusal is thrown to the confirm dialog, which shows it.
  async function setState(c: Company, state: "active" | "disabled") {
    const body = await api<{ company: Company }>(`/admin/companies/${encodeURIComponent(c.slug)}`, {
      method: "PATCH",
      body: JSON.stringify({ state }),
    });
    setNotice(t(state === "disabled" ? "companies.disabledNote" : "companies.enabledNote", { name: body.company.name }));
    await reload();
  }

  return (
    <>
      <PageHeader
        title={t("companies.title")}
        actions={
          <NewCompanyDialog
            onCreated={(created) => {
              setNotice(t("companies.created", { name: created.name }));
              void reload();
            }}
          />
        }
      >
        {t("companies.sub")}
      </PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {notice ? (
        <p role="status" className="mb-4 text-[13.5px] text-ok" data-testid="factory-notice">
          {notice}
        </p>
      ) : null}

      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{t("companies.colName")}</TableHead>
            <TableHead>{t("common.status")}</TableHead>
            <TableHead>{t("companies.colCreated")}</TableHead>
            <TableHead></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {(companies ?? []).map((c) => (
            <TableRow key={c.slug}>
              <TableCell>
                <div className="font-medium">{c.name}</div>
                <div className="text-[12.5px] text-muted" dir="ltr">
                  {c.slug}
                </div>
              </TableCell>
              <TableCell>
                <Badge tone={stateTone(c.state)} dot>
                  {t(`company.state.${c.state}` as MessageKey)}
                </Badge>
              </TableCell>
              <TableCell className="text-muted">
                {c.created_at
                  ? t("companies.createdBy", { who: c.created_by ?? "—", when: formatMoment(c.created_at, lang) })
                  : "—"}
              </TableCell>
              <TableCell>
                <div className="flex flex-wrap justify-end gap-1.5">
                  {c.slug === current ? (
                    <Badge tone="brand">{t("companies.inUse")}</Badge>
                  ) : c.state !== "disabled" ? (
                    <Button size="sm" aria-label={t("companies.useLabel", { name: c.name })} onClick={() => choose(c.slug)}>
                      {t("companies.use")}
                    </Button>
                  ) : null}
                  {c.state === "disabled" ? (
                    <ConfirmDialog
                      label={t("companies.enableLabel", { name: c.name })}
                      title={t("companies.enableTitle", { name: c.name })}
                      confirmText={t("companies.enableWord")}
                      onConfirm={() => setState(c, "active")}
                    >
                      {t("companies.enable")}
                    </ConfirmDialog>
                  ) : (
                    <ConfirmDialog
                      danger
                      label={t("companies.disableLabel", { name: c.name })}
                      title={t("companies.disableTitle", { name: c.name })}
                      confirmText={t("companies.disableWord")}
                      onConfirm={() => setState(c, "disabled")}
                    >
                      {t("companies.disable")}
                    </ConfirmDialog>
                  )}
                </div>
              </TableCell>
            </TableRow>
          ))}
          {!companies ? <TableSkeleton cols={4} /> : null}
          {companies && companies.length === 0 ? <TableEmpty colSpan={4}>{t("companies.empty")}</TableEmpty> : null}
        </TableBody>
      </Table>
    </>
  );
}
