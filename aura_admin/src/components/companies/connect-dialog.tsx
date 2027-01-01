"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogTitle } from "@/components/ui/dialog";
import { Field, Select } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import type { TeamAccess } from "@/lib/adaptation";
import { api, AuraApiError, withIdempotency } from "@/lib/api";
import type { MessageKey } from "@/lib/i18n";
import { useI18n } from "@/lib/i18n/context";
import type { AccessChange, AccessPerson, TeamsPage } from "@/lib/types";

type Choice = { id: string; name: string };

function People({ title, people, empty }: { title: string; people: AccessPerson[]; empty: string }) {
  const { t } = useI18n();
  return (
    <div className="min-w-0 rounded-sm border border-line p-2.5">
      <h3 className="text-[12px] font-semibold text-muted">
        {title} ({people.length})
      </h3>
      {people.length === 0 ? <p className="mt-1 text-[12.5px] text-faint">{empty}</p> : null}
      <ul className="mt-1 max-h-32 overflow-y-auto text-[12.5px]">
        {people.map((person, index) => (
          <li key={`${person.email ?? ""}-${index}`} className="py-0.5 break-words">
            {person.email ? <span dir="ltr">{person.email}</span> : t("access.noEmail")}
            {person.role ? <span className="text-muted"> · {t(`teams.role.${person.role}` as MessageKey)}</span> : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

/**
 * Attach a connected system to a team, change who in the team may use it, or detach it (ADR-094). Nobody
 * gains or loses it unseen: the three lists come from the gateway first, and the change sends their
 * `seen` value back. When someone joined or left meanwhile the gateway refuses, and the new lists show.
 *
 * `systems` and `teams` are the choices, and one of each means there is nothing to choose. `teams="free"`
 * offers every team that has no system yet, read when the dialog opens. Without `teams` it detaches.
 */
export function ConnectDialog({
  trigger,
  label,
  title,
  body,
  systems,
  teams,
  access: startAccess = "admins",
  submit,
  danger = false,
  onDone,
}: {
  trigger: string;
  /** Accessible name for the button when its text repeats on every row. */
  label?: string;
  title: string;
  body: string;
  systems: Choice[];
  teams?: Choice[] | "free";
  access?: TeamAccess;
  submit: string;
  danger?: boolean;
  onDone: () => void;
}) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button
        size="sm"
        variant={danger ? "danger" : "default"}
        aria-label={label}
        disabled={systems.length === 0}
        onClick={() => setOpen(true)}
      >
        {trigger}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="top-[6vh] max-h-[88vh] w-[min(560px,calc(100vw-32px))] overflow-y-auto">
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{body}</DialogDescription>
          {/* Mounted only while open, so every opening reads the lists afresh. */}
          {open ? (
            <WithTeams teams={teams}>
              {(choices) => (
                <ConnectForm
                  systems={systems}
                  teams={choices}
                  startAccess={startAccess}
                  submit={submit}
                  danger={danger}
                  cancel={<Button onClick={() => setOpen(false)}>{t("common.cancel")}</Button>}
                  onDone={() => {
                    setOpen(false);
                    onDone();
                  }}
                />
              )}
            </WithTeams>
          ) : null}
        </DialogContent>
      </Dialog>
    </>
  );
}

/** The teams to choose from: as given, or every team with no system yet, newest first. */
function WithTeams({
  teams,
  children,
}: {
  teams?: Choice[] | "free";
  children: (teams: Choice[] | undefined) => React.ReactNode;
}) {
  const { t, errorText } = useI18n();
  const [free, setFree] = useState<Choice[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    if (teams !== "free") return;
    api<TeamsPage>("/admin/teams?limit=100")
      .then((page) =>
        setFree(page.teams.filter((row) => !row.system).map((row) => ({ id: row.workspace_id, name: row.name }))),
      )
      .catch(setError);
  }, [teams]);
  if (teams !== "free") return <>{children(teams)}</>;
  if (error) return <Alert className="mt-4 mb-0">{errorText(error)}</Alert>;
  if (!free) return <Skeleton className="mt-4 h-24 w-full" />;
  if (free.length === 0) return <p className="mt-4 text-[13.5px]">{t("access.noCompany")}</p>;
  return <>{children(free)}</>;
}

function ConnectForm({
  systems,
  teams,
  startAccess,
  submit,
  danger,
  cancel,
  onDone,
}: {
  systems: Choice[];
  teams?: Choice[];
  startAccess: TeamAccess;
  submit: string;
  danger: boolean;
  cancel: React.ReactNode;
  onDone: () => void;
}) {
  const { t, errorText } = useI18n();
  const [system, setSystem] = useState(systems[0]?.id ?? "");
  const [team, setTeam] = useState(teams?.[0]?.id ?? "");
  const [access, setAccess] = useState<TeamAccess>(startAccess);
  const [change, setChange] = useState<AccessChange | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [moved, setMoved] = useState(false);
  const [busy, setBusy] = useState(false);
  // One key per list shown: pressing again after a lost answer repeats the same change, not a new one.
  const key = useRef("");
  const attaching = teams !== undefined;
  const slug = encodeURIComponent(system);

  const look = useCallback(async () => {
    const query = attaching ? `?${new URLSearchParams({ workspace_id: team, access })}` : "";
    const next = await api<AccessChange>(`/admin/companies/${slug}/team/preview${query}`);
    key.current = crypto.randomUUID();
    return next;
  }, [slug, attaching, team, access]);

  useEffect(() => {
    // An answer for an earlier choice must not land on the current one.
    let current = true;
    setChange(null);
    setError(null);
    setMoved(false);
    look()
      .then((next) => current && setChange(next))
      .catch((err: unknown) => current && setError(err));
    return () => {
      current = false;
    };
  }, [look]);

  async function send() {
    if (!change) return;
    setBusy(true);
    setError(null);
    setMoved(false);
    try {
      await withIdempotency(key.current, () =>
        attaching
          ? api(`/admin/companies/${slug}/team`, {
              method: "PUT",
              body: JSON.stringify({ workspace_id: team, access, seen: change.seen }),
            })
          : api(`/admin/companies/${slug}/team?${new URLSearchParams({ seen: change.seen })}`, { method: "DELETE" }),
      );
      onDone();
    } catch (err) {
      if (err instanceof AuraApiError && err.details.reason === "people_changed") {
        setChange(null);
        setMoved(true);
        await look().then(setChange).catch(setError);
      } else {
        setError(err);
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-4 flex flex-col gap-3">
      {systems.length > 1 ? (
        <Field>
          {t("access.fieldSystem")}
          <Select value={system} onChange={(e) => setSystem(e.target.value)}>
            {systems.map((row) => (
              <option key={row.id} value={row.id}>
                {row.name}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}
      {teams && teams.length > 1 ? (
        <Field>
          {t("access.fieldCompany")}
          <Select value={team} onChange={(e) => setTeam(e.target.value)}>
            {teams.map((row) => (
              <option key={row.id} value={row.id}>
                {row.name}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}
      {attaching ? (
        <fieldset className="flex flex-col gap-1.5">
          <legend className="mb-1 text-[12.5px] font-medium text-muted">{t("access.who")}</legend>
          {(["admins", "everyone"] as const).map((value) => (
            <label key={value} className="flex items-start gap-2 text-[13.5px]">
              <input
                type="radio"
                name="access"
                className="mt-1"
                checked={access === value}
                onChange={() => setAccess(value)}
              />
              <span>
                {t(`access.${value}` as MessageKey)}
                <span className="block text-[12px] text-muted">{t(`access.${value}Hint` as MessageKey)}</span>
              </span>
            </label>
          ))}
        </fieldset>
      ) : null}

      <div aria-live="polite">
        {moved ? <p className="mb-2 text-[13px] text-warn-text">{t("access.moved")}</p> : null}
        {!change && !error ? <Skeleton className="h-24 w-full" /> : null}
        {change ? (
          <>
            <h3 className="mb-1.5 text-[12.5px] font-medium text-muted">{t("access.changes")}</h3>
            <div className="grid gap-2 sm:grid-cols-3" data-testid="access-change">
              <People title={t("access.keeps")} people={change.keeps} empty={t("access.nobody")} />
              <People title={t("access.loses")} people={change.loses} empty={t("access.nobody")} />
              <People title={t("access.gains")} people={change.gains} empty={t("access.nobody")} />
            </div>
            {change.you_before && !change.you_after ? (
              <p className="mt-2 text-[13px] text-warn-text">{t("access.youLose")}</p>
            ) : null}
            {!change.you_before && change.you_after ? (
              <p className="mt-2 text-[13px] text-muted">{t("access.youGain")}</p>
            ) : null}
          </>
        ) : null}
      </div>
      {error ? <Alert className="mb-0">{errorText(error)}</Alert> : null}
      <DialogFooter className="mt-1">
        {cancel}
        <Button variant={danger ? "danger" : "primary"} disabled={busy || !change} onClick={() => void send()}>
          {submit}
        </Button>
      </DialogFooter>
    </div>
  );
}
