"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useId, useState } from "react";

import { useCompanies } from "@/components/company-context";
import { ConnectDialog } from "@/components/companies/connect-dialog";
import { NewCompanyDialog } from "@/components/companies/new-company-dialog";
import { NewSystemDialog } from "@/components/companies/new-system-dialog";
import { SystemSwitch } from "@/components/companies/system-switch";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import type { Company } from "@/lib/adaptation";
import { api } from "@/lib/api";
import type { MessageKey } from "@/lib/i18n";
import { useI18n } from "@/lib/i18n/context";
import { teamState } from "@/lib/teams";
import type { TeamRow, TeamsPage } from "@/lib/types";

const count = new Intl.NumberFormat("en");

/** Every company: a team, its plan and the system attached to it; then the systems that have no company. */
export default function CompaniesPage() {
  const { t, errorText } = useI18n();
  const router = useRouter();
  const { companies: systems, error: systemsError, reload: reloadSystems } = useCompanies();
  const [teams, setTeams] = useState<TeamRow[] | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [asked, setAsked] = useState("");
  const [search, setSearch] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const searchId = useId();

  const load = useCallback(async (wanted: string, after: string | null) => {
    setLoading(true);
    setError(null);
    const params = new URLSearchParams({ limit: "25" });
    if (wanted) params.set("search", wanted);
    if (after) params.set("after", after);
    try {
      const page = await api<TeamsPage>(`/admin/teams?${params}`);
      setTeams((current) => {
        const before = after ? (current ?? []) : [];
        const seen = new Set(before.map((row) => row.workspace_id));
        return [...before, ...page.teams.filter((row) => !seen.has(row.workspace_id))];
      });
      setNext(page.next);
    } catch (err) {
      setError(err);
      setTeams((current) => current ?? []);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load("", null);
  }, [load]);

  function find(event: React.FormEvent) {
    event.preventDefault();
    setAsked(search.trim());
    void load(search.trim(), null);
  }

  function changed(text: string) {
    setNotice(text);
    void reloadSystems();
    void load(asked, null);
  }

  // A system whose team was deleted keeps the team's id and has no name for it: nobody gets in until
  // it is given another company or goes back to its email list.
  const loose = (systems ?? []).filter((row) => !row.workspace_id || !row.team_name);

  return (
    <>
      <PageHeader
        title={t("companies.title")}
        actions={<NewCompanyDialog onCreated={(team) => router.push(`/companies/${encodeURIComponent(team.workspace_id)}`)} />}
      >
        {t("teams.sub")}
      </PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {notice ? (
        <p role="status" className="mb-4 text-[13.5px] text-ok" data-testid="factory-notice">
          {notice}
        </p>
      ) : null}

      <form className="mb-4 flex max-w-md items-end gap-2" role="search" onSubmit={find}>
        <label htmlFor={searchId} className="sr-only">
          {t("teams.search")}
        </label>
        <Input
          id={searchId}
          type="search"
          placeholder={t("teams.search")}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Button type="submit" disabled={loading}>
          {t("teams.find")}
        </Button>
      </form>

      <Table data-testid="companies">
        <TableHeader>
          <TableRow>
            <TableHead>{t("companies.colName")}</TableHead>
            <TableHead>{t("teams.colPlan")}</TableHead>
            <TableHead>{t("teams.colPeople")}</TableHead>
            <TableHead>{t("teams.colConnected")}</TableHead>
            <TableHead>{t("teams.colMessages")}</TableHead>
            <TableHead>{t("common.status")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {(teams ?? []).map((row) => {
            const state = teamState(row);
            return (
              <TableRow key={row.workspace_id}>
                <TableCell>
                  <Link
                    href={`/companies/${encodeURIComponent(row.workspace_id)}`}
                    className="font-medium text-accent underline-offset-4 hover:underline"
                  >
                    {row.name}
                  </Link>
                  <div className="text-[12.5px] text-muted">
                    {row.owner_email ? <span dir="ltr">{row.owner_email}</span> : t("teams.ownerUnknown")}
                  </div>
                </TableCell>
                <TableCell className="capitalize">{row.plan}</TableCell>
                <TableCell>{t("teams.seats", { used: row.members, seats: row.seat_limit })}</TableCell>
                <TableCell>{row.system ? row.system.name : <span className="text-muted">{t("teams.nothing")}</span>}</TableCell>
                <TableCell>
                  {row.messages_used === null ? (
                    <span className="text-muted">{t("teams.eachOwn")}</span>
                  ) : (
                    count.format(row.messages_used)
                  )}
                </TableCell>
                <TableCell>
                  <Badge tone={state.tone} dot>
                    {t(state.key)}
                  </Badge>
                </TableCell>
              </TableRow>
            );
          })}
          {!teams ? <TableSkeleton cols={6} /> : null}
          {teams && teams.length === 0 && !error ? (
            <TableEmpty colSpan={6}>{t(asked ? "teams.noMatch" : "teams.empty")}</TableEmpty>
          ) : null}
        </TableBody>
      </Table>
      {next ? (
        <Button className="mt-3" disabled={loading} onClick={() => void load(asked, next)}>
          {t("teams.more")}
        </Button>
      ) : null}

      <section className="mt-9" aria-labelledby="loose-systems">
        <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 id="loose-systems" className="text-[15px] font-semibold">
              {t("systems.title")}
            </h2>
            <p className="max-w-[70ch] text-[13px] text-muted">{t("systems.sub")}</p>
          </div>
          <NewSystemDialog onCreated={(made) => changed(t("systems.created", { name: made.name }))} />
        </div>
        {systemsError ? <Alert>{errorText(systemsError)}</Alert> : null}
        <Table data-testid="loose-systems">
          <TableHeader>
            <TableRow>
              <TableHead>{t("systems.colName")}</TableHead>
              <TableHead>{t("systems.colList")}</TableHead>
              <TableHead>{t("common.status")}</TableHead>
              <TableHead></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {loose.map((row) => (
              <LooseSystem key={row.slug} system={row} onChanged={changed} />
            ))}
            {!systems ? <TableSkeleton cols={4} /> : null}
            {systems && loose.length === 0 && !systemsError ? <TableEmpty colSpan={4}>{t("systems.empty")}</TableEmpty> : null}
          </TableBody>
        </Table>
      </section>
    </>
  );
}

function LooseSystem({
  system,
  onChanged,
}: {
  system: Company;
  onChanged: (notice: string) => void;
}) {
  const { t } = useI18n();
  const { slug, name, state } = system;
  const orphan = Boolean(system.workspace_id);
  const original = slug === "p0";
  const listed = system.email_list ?? 0;
  return (
    <TableRow>
      <TableCell>
        <div className="font-medium">{name}</div>
        <div className="text-[12.5px] text-muted" dir="ltr">
          {slug}
        </div>
      </TableCell>
      <TableCell className="text-muted">
        {orphan
          ? t("systems.teamGone")
          : listed === 0
            ? t("systems.noList")
            : t(listed === 1 ? "systems.listOne" : "systems.listMany", { count: listed })}
      </TableCell>
      <TableCell>
        <Badge tone={state === "disabled" ? "neutral" : state === "legacy" ? "brand" : "ok"} dot>
          {t(`company.state.${state}` as MessageKey)}
        </Badge>
      </TableCell>
      <TableCell>
        <div className="flex flex-wrap items-center justify-end gap-1.5">
          {original ? (
            <span className="text-[12.5px] text-muted">{t("systems.staysAsIs")}</span>
          ) : (
            <ConnectDialog
              trigger={t("systems.give")}
              label={t("systems.giveLabel", { name })}
              title={t("access.giveTitle", { name })}
              body={t("access.giveBody")}
              systems={[{ id: slug, name }]}
              teams="free"
              submit={t("access.connect")}
              onDone={() => onChanged(t("systems.given", { name }))}
            />
          )}
          {orphan ? (
            <ConnectDialog
              trigger={t("systems.backToList")}
              label={t("systems.backToListLabel", { name })}
              title={t("access.detachTitle", { name })}
              body={t("access.detachBody")}
              systems={[{ id: slug, name }]}
              submit={t("systems.backToList")}
              danger
              onDone={() => onChanged(t("systems.detached", { name }))}
            />
          ) : (
            <Link
              href={`/companies/lists/${encodeURIComponent(slug)}`}
              aria-label={t("systems.openListLabel", { name })}
              className={buttonVariants({ size: "sm" })}
            >
              {t("systems.openList")}
            </Link>
          )}
          <SystemSwitch slug={slug} name={name} state={state} onDone={onChanged} />
        </div>
      </TableCell>
    </TableRow>
  );
}
