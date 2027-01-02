"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { useCompanies } from "@/components/company-context";
import { AskKeys } from "@/components/companies/ask-keys";
import { ConnectDialog } from "@/components/companies/connect-dialog";
import { SystemSwitch } from "@/components/companies/system-switch";
import { PlanAction } from "@/components/people/plan-action";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatDay } from "@/lib/dates";
import type { MessageKey } from "@/lib/i18n";
import { useI18n } from "@/lib/i18n/context";
import { paymentsHref } from "@/lib/payments";
import { fileSize, teamState } from "@/lib/teams";
import type { TeamDetail } from "@/lib/types";

const count = new Intl.NumberFormat("en");

function Facts({ rows }: { rows: [string, React.ReactNode][] }) {
  return (
    <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-5 gap-y-2 text-[13.5px]">
      {rows.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-muted">{label}</dt>
          <dd className="min-w-0 break-words">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** One company: what is connected, its plan and usage, and who is in it. Counts only, never content. */
export default function CompanyPage() {
  const { t, errorText, lang } = useI18n();
  const router = useRouter();
  const id = decodeURIComponent(useParams<{ id: string }>().id);
  const { companies: systems, choose, reload: reloadSystems } = useCompanies();
  const [detail, setDetail] = useState<TeamDetail | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setDetail(await api<TeamDetail>(`/admin/teams/${encodeURIComponent(id)}`));
      setError(null);
    } catch (err) {
      setError(err);
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  // The Sources, Blueprints and Drift tabs follow the company that was opened last, whichever way
  // someone goes to them: the tab, the menu or "Open sources".
  const opened = detail?.team.system?.slug;
  useEffect(() => {
    if (opened) choose(opened);
  }, [opened, choose]);

  function changed(text: string) {
    setNotice(text);
    void reloadSystems();
    void load();
  }

  const back = (
    <Link href="/companies" className="mb-3 inline-block text-[13px] text-accent underline-offset-4 hover:underline">
      {t("teams.back")}
    </Link>
  );
  if (!detail) {
    return (
      <>
        {back}
        {error ? <Alert>{errorText(error)}</Alert> : <Skeleton className="h-64 w-full" />}
      </>
    );
  }

  const { team, members } = detail;
  const system = team.system;
  const state = teamState(team);
  const own = [{ id: team.workspace_id, name: team.name }];
  // Systems with no company, or whose company was deleted. The original project cannot have one.
  const free = (systems ?? [])
    .filter((row) => row.slug !== "p0" && (!row.workspace_id || !row.team_name))
    .map((row) => ({ id: row.slug, name: row.name }));
  const plan = team.plan.charAt(0).toUpperCase() + team.plan.slice(1);

  return (
    <>
      {back}
      <PageHeader
        title={team.name}
        actions={
          <Badge tone={state.tone} dot>
            {t(state.key)}
          </Badge>
        }
      >
        {t("teams.ownerLine", { date: formatDay(team.created_at, lang) })}{" "}
        {team.owner_email ? <span dir="ltr">{team.owner_email}</span> : t("teams.ownerUnknown")}
      </PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {notice ? (
        <p role="status" className="mb-4 text-[13.5px] text-ok" data-testid="factory-notice">
          {notice}
        </p>
      ) : null}

      <div className="mb-7 grid gap-4 desk:grid-cols-2">
        <Card data-testid="company-system">
          <CardTitle>{t("teams.systemTitle")}</CardTitle>
          {system ? (
            <>
              <Facts
                rows={[
                  [t("teams.system"), system.name],
                  [
                    t("common.status"),
                    <Badge key="state" tone={system.state === "disabled" ? "neutral" : "ok"} dot>
                      {t(system.state === "disabled" ? "teams.off" : "teams.on")}
                    </Badge>,
                  ],
                  [t("teams.whoUses"), t(`access.${system.access}` as MessageKey)],
                  [t("teams.memory"), t("teams.memoryNever")],
                ]}
              />
              <div className="mt-5 flex flex-wrap gap-2">
                <ConnectDialog
                  trigger={t("teams.changeWho")}
                  title={t("access.changeTitle", { name: system.name })}
                  body={t("access.changeBody")}
                  systems={[{ id: system.slug, name: system.name }]}
                  teams={own}
                  access={system.access}
                  submit={t("access.save")}
                  onDone={() => changed(t("teams.whoChanged", { name: system.name }))}
                />
                <Button
                  size="sm"
                  onClick={() => {
                    choose(system.slug);
                    router.push("/adaptation");
                  }}
                >
                  {t("teams.openSources")}
                </Button>
                <SystemSwitch slug={system.slug} name={system.name} state={system.state} onDone={changed} />
                <ConnectDialog
                  trigger={t("teams.disconnect")}
                  title={t("access.detachTitle", { name: system.name })}
                  body={t("access.detachBody")}
                  systems={[{ id: system.slug, name: system.name }]}
                  submit={t("teams.disconnect")}
                  danger
                  onDone={() => changed(t("systems.detached", { name: system.name }))}
                />
              </div>
            </>
          ) : (
            <>
              <p className="mt-3 text-[13.5px] text-muted">{t(free.length ? "teams.noSystem" : "teams.noSystemFree")}</p>
              {free.length ? (
                <div className="mt-5">
                  <ConnectDialog
                    trigger={t("teams.connect")}
                    title={t("access.connectTitle", { name: team.name })}
                    body={t("access.giveBody")}
                    systems={free}
                    teams={own}
                    submit={t("access.connect")}
                    onDone={() => changed(t("teams.connected", { name: team.name }))}
                  />
                </div>
              ) : null}
            </>
          )}
        </Card>

        <Card data-testid="company-plan">
          <CardTitle>{t("teams.planTitle")}</CardTitle>
          <Facts
            rows={[
              [t("teams.colPlan"), t("teams.planSeats", { plan, seats: team.seat_limit })],
              [
                t("teams.colMessages"),
                team.messages_used === null
                  ? t("teams.eachOwn")
                  : t("teams.usedOf", { used: count.format(team.messages_used), allowed: count.format(team.messages_allowed ?? 0) }),
              ],
              [
                t("teams.files"),
                <span key="files" dir="ltr">
                  {fileSize(detail.storage_used)} / {fileSize(detail.storage_allowed)}
                </span>,
              ],
              [t("teams.seatsUsed"), t("teams.seats", { used: team.members, seats: team.seat_limit })],
            ]}
          />
          {team.messages_used === null ? <p className="mt-3 text-[12.5px] text-muted">{t("teams.freeNote")}</p> : null}
          <div className="mt-5 flex flex-wrap gap-2">
            <PlanAction
              // Seats and plan are read once by the dialog, so a changed plan mounts a new one.
              key={`${team.plan}-${detail.seats}`}
              row={{ workspace_id: team.workspace_id, name: team.name, kind: "team", plan: team.plan, seats: detail.seats }}
              plans={detail.plans}
              onDone={() => changed(t("teams.planChanged"))}
            />
            <Link href={paymentsHref(team.workspace_id)} className={buttonVariants({ size: "sm" })}>
              {t("nav.payments")}
            </Link>
          </div>
        </Card>
      </div>

      {system ? <AskKeys key={system.slug} slug={system.slug} name={system.name} /> : null}

      <h2 className="text-[15px] font-semibold">{t("teams.people")}</h2>
      <p className="mb-3 text-[13px] text-muted">{t("teams.peopleSub")}</p>
      <Table data-testid="company-people">
        <TableHeader>
          <TableRow>
            <TableHead>{t("teams.colPerson")}</TableHead>
            <TableHead>{t("teams.colRole")}</TableHead>
            {system ? <TableHead>{t("teams.colMayUse", { name: system.name })}</TableHead> : null}
            <TableHead>{t("teams.colJoined")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {members.map((person) => (
            <TableRow key={person.user_id}>
              <TableCell>{person.email ? <span dir="ltr">{person.email}</span> : t("access.noEmail")}</TableCell>
              <TableCell>{t(`teams.role.${person.role}` as MessageKey)}</TableCell>
              {system ? <TableCell>{t(person.may_use_system ? "teams.yes" : "teams.no")}</TableCell> : null}
              <TableCell className="text-muted">{formatDay(person.joined_at, lang)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </>
  );
}
