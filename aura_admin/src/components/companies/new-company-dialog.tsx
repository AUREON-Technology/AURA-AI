"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogTitle } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/input";
import { api, AuraApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";

export type CreatedTeam = { workspace_id: string; name: string; owner_email: string };

/**
 * Make a company: a team, owned by someone who already has an AURA account (POST /admin/teams). The
 * address is looked up when the operator leaves the field, so "no account" is said before they press.
 */
export function NewCompanyDialog({ onCreated }: { onCreated: (team: CreatedTeam) => void }) {
  const { t, errorText } = useI18n();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [found, setFound] = useState<boolean | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  function change(next: boolean) {
    setOpen(next);
    if (!next) {
      setName("");
      setEmail("");
      setFound(null);
      setError(null);
    }
  }

  async function look() {
    const wanted = email.trim();
    if (!wanted.includes("@")) return;
    try {
      await api(`/admin/users/lookup?email=${encodeURIComponent(wanted)}`);
      setFound(true);
    } catch (err) {
      // Only "no such account" is an answer; an outage is said when they press Create.
      setFound(err instanceof AuraApiError && err.status === 404 ? false : null);
    }
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const team = await api<CreatedTeam>("/admin/teams", {
        method: "POST",
        body: JSON.stringify({ name: name.trim(), owner_email: email.trim() }),
      });
      change(false);
      onCreated(team);
    } catch (err) {
      if (err instanceof AuraApiError && err.status === 404) setFound(false);
      else setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Button variant="primary" onClick={() => setOpen(true)}>
        {t("teams.new")}
      </Button>
      <Dialog open={open} onOpenChange={change}>
        <DialogContent>
          <DialogTitle>{t("teams.new")}</DialogTitle>
          <DialogDescription>{t("teams.newBody")}</DialogDescription>
          <form className="mt-4 flex flex-col gap-3" onSubmit={submit}>
            <Field>
              {t("teams.fieldName")}
              <Input required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" />
            </Field>
            <Field>
              {t("teams.fieldOwner")}
              <Input
                required
                type="email"
                dir="ltr"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  setFound(null);
                }}
                onBlur={() => void look()}
                autoComplete="off"
                spellCheck={false}
              />
            </Field>
            <p role="status" className="min-h-5 text-[12.5px]" data-testid="owner-lookup">
              {found === true ? <span className="text-ok-text">{t("teams.ownerFound")}</span> : null}
              {found === false ? <span className="text-bad-text">{t("teams.ownerMissing")}</span> : null}
            </p>
            {error ? <Alert>{errorText(error)}</Alert> : null}
            <DialogFooter className="mt-1">
              <Button onClick={() => change(false)}>{t("common.cancel")}</Button>
              <Button type="submit" variant="primary" disabled={busy || found === false}>
                {t("teams.create")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
