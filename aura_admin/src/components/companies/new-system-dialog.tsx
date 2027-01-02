"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogTitle } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/input";
import { COMPANY_SLUG_PATTERN, type Company } from "@/lib/adaptation";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";

/** Make a connected system: its address (slug) and its name. Its sources are added on the Sources tab. */
export function NewSystemDialog({ onCreated }: { onCreated: (system: Company) => void }) {
  const { t, errorText } = useI18n();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ slug: "", name: "" });
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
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
      <Button size="sm" onClick={() => setOpen(true)}>
        {t("systems.new")}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogTitle>{t("systems.new")}</DialogTitle>
          <DialogDescription>{t("systems.newBody")}</DialogDescription>
          <form className="mt-4 flex flex-col gap-3" onSubmit={submit}>
            <Field>
              {t("systems.fieldSlug")}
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
                {t("systems.slugHint", { slug: form.slug.trim() || "address" })}
              </span>
            </Field>
            <Field>
              {t("teams.fieldName")}
              <Input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </Field>
            {error ? <Alert>{errorText(error)}</Alert> : null}
            <DialogFooter>
              <Button onClick={() => setOpen(false)}>{t("common.cancel")}</Button>
              <Button type="submit" variant="primary" disabled={busy}>
                {t("systems.create")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
