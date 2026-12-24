"use client";

import { useEffect, useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { api, fetchMe, runInBackground } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import type { HeldArticle, KnowledgeSource, Me, Retirement, SourceDocument } from "@/lib/types";

/** The latest triggered refresh, as `GET /admin/refresh/latest` returns it (shared across workers). */
type RefreshRun = {
  run_id: string;
  dry_run: boolean;
  status: "running" | "succeeded" | "failed";
  triggered_by: string;
  started_at: string;
  finished_at: string | null;
  error: string | null;
  report: {
    index_rebuild?: string;
    totals?: Record<string, number>;
    sources?: { id: string; fetched: number; ingested: number; error: string | null; held: string[]; would_apply: boolean | null; fetcher?: string | null }[];
  } | null;
};

const LICENCE_TONE = { approved: "ok", restricted: "bad", unknown: "warn", overridden: "warn" } as const;

/** The console's name for a source reader (aura_core/learning/source_router.py). */
const FETCHER_KEYS: Record<string, MessageKey> = {
  "api:europepmc": "knowledge.fetcher.api_europepmc",
  "api:arxiv": "knowledge.fetcher.api_arxiv",
  "api:pubmed": "knowledge.fetcher.api_pubmed",
  "api:wikipedia": "knowledge.fetcher.api_wikipedia",
  "api:openalex": "knowledge.fetcher.api_openalex",
  "api:github": "knowledge.fetcher.api_github",
  site: "knowledge.fetcher.site",
  "site:feed": "knowledge.fetcher.site_feed",
  "site:sitemap": "knowledge.fetcher.site_sitemap",
  "site:crawl": "knowledge.fetcher.site_crawl",
  "site:page": "knowledge.fetcher.site_page",
  page: "knowledge.fetcher.page",
};

function fetcherName(t: (key: MessageKey, vars?: Record<string, string | number>) => string, fetcher: string): string {
  const key = FETCHER_KEYS[fetcher];
  return key ? t(key) : fetcher;
}

/**
 * Super Admin only (ADR-078): skip the licence checks for this source, with a reason the gateway
 * records on the source and in the audit log. The gateway enforces both the role and the reason.
 */
function ForceFields({
  force, reason, onForce, onReason,
}: { force: boolean; reason: string; onForce: (v: boolean) => void; onReason: (v: string) => void }) {
  const { t } = useI18n();
  return (
    <>
      <label className="flex items-start gap-2 text-[13px]">
        <input
          type="checkbox"
          data-testid="force-licence"
          className="mt-0.5 size-4 accent-brand"
          checked={force}
          onChange={(e) => onForce(e.target.checked)}
        />
        <span>{t("knowledge.forceLabel")}</span>
      </label>
      {force ? (
        <Field>
          {t("knowledge.forceReason")}
          <Input value={reason} maxLength={500} onChange={(e) => onReason(e.target.value)} />
        </Field>
      ) : null}
    </>
  );
}

/** Domains as typed: comma or space separated, as the gateway stores them (lower-case, no blanks). */
function parseDomains(text: string): string[] {
  return text.split(/[,\s]+/).map((d) => d.trim().toLowerCase()).filter(Boolean);
}

/**
 * PUT /admin/sources/{id}/provenance (Super Admin): add or correct a source's provenance and
 * licence. Naming a licence on the allow-list approves it; one outside it is refused and nothing
 * changes (the gateway's answer, with the allowed list, is shown as it is). Only what the person
 * changed is sent: a field left out is left alone by the gateway.
 */
function ProvenanceAction({ source, onDone }: { source: KnowledgeSource; onDone: () => void }) {
  const { t } = useI18n();
  const [name, setName] = useState(source.name ?? "");
  const [publisher, setPublisher] = useState(source.publisher ?? "");
  const [domains, setDomains] = useState((source.domains ?? []).join(", "));
  const [language, setLanguage] = useState(source.language ?? "");
  const [licence, setLicence] = useState(source.license_spdx ?? "");
  const [attribution, setAttribution] = useState(source.attribution ?? "");
  const [restricted, setRestricted] = useState(source.license_status === "restricted");
  const [force, setForce] = useState(false);
  const [forceReason, setForceReason] = useState("");

  return (
    <ConfirmDialog
      contentClassName="max-h-[78vh] overflow-y-auto"
      title={t("knowledge.provenanceTitle", { id: source.id })}
      confirmText={t("knowledge.provenanceWord")}
      label={t("knowledge.provenanceFor", { id: source.id })}
      body={
        <div className="grid gap-2.5">
          <p className="text-[12.5px] text-muted">{t("knowledge.provenanceHelp")}</p>
          <Field>
            {t("knowledge.provName")}
            <Input value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field>
            {t("knowledge.provPublisher")}
            <Input value={publisher} maxLength={200} onChange={(e) => setPublisher(e.target.value)} />
          </Field>
          <Field>
            {t("knowledge.provDomains")}
            <Input dir="ltr" value={domains} onChange={(e) => setDomains(e.target.value)} />
          </Field>
          <Field>
            {t("knowledge.provLanguage")}
            <Input dir="ltr" value={language} maxLength={16} onChange={(e) => setLanguage(e.target.value)} />
          </Field>
          <Field>
            {t("knowledge.provLicence")}
            <Input dir="ltr" value={licence} maxLength={64} onChange={(e) => setLicence(e.target.value)} />
          </Field>
          <Field>
            {t("knowledge.provAttribution")}
            <Input value={attribution} maxLength={500} onChange={(e) => setAttribution(e.target.value)} />
          </Field>
          <label className="flex items-start gap-2 text-[13px]">
            <input
              type="checkbox"
              className="mt-0.5 size-4 accent-brand"
              checked={restricted}
              onChange={(e) => setRestricted(e.target.checked)}
            />
            <span>{t("knowledge.provRestricted")}</span>
          </label>
          <ForceFields force={force} reason={forceReason} onForce={setForce} onReason={setForceReason} />
        </div>
      }
      onConfirm={async () => {
        const body: Record<string, unknown> = {};
        if (name.trim() !== (source.name ?? "")) body.name = name.trim();
        if (publisher.trim() !== (source.publisher ?? "")) body.publisher = publisher.trim();
        const typed = parseDomains(domains);
        if (typed.join(",") !== (source.domains ?? []).join(",")) body.domains = typed;
        if (language.trim() !== (source.language ?? "")) body.language = language.trim();
        if (licence.trim() !== (source.license_spdx ?? "")) body.license_spdx = licence.trim();
        if (attribution.trim() !== (source.attribution ?? "")) body.attribution = attribution.trim();
        if (restricted !== (source.license_status === "restricted")) body.restricted = restricted;
        if (force) {
          body.force = true;
          body.force_reason = forceReason.trim();
        }
        if (Object.keys(body).length === 0) throw new Error(t("knowledge.provNothing"));
        await api(`/admin/sources/${encodeURIComponent(source.id)}/provenance`, {
          method: "PUT",
          body: JSON.stringify(body),
        });
        onDone();
      }}
    >
      {t("knowledge.provenance")}
    </ConfirmDialog>
  );
}

/**
 * PUT /admin/sources/{id}/topics (Super Admin): what a Wikipedia source reads, one topic per line.
 * An empty list puts the defaults back. Takes effect at the next refresh; stored articles stay.
 */
function TopicsAction({ source, onDone }: { source: KnowledgeSource; onDone: () => void }) {
  const { t } = useI18n();
  const [topics, setTopics] = useState((source.topics ?? []).join("\n"));
  return (
    <ConfirmDialog
      title={t("knowledge.topicsTitle", { id: source.id })}
      confirmText={t("knowledge.provenanceWord")}
      label={t("knowledge.topicsFor", { id: source.id })}
      body={
        <Field>
          {t("knowledge.topicsHelp")}
          <Textarea
            dir="auto"
            rows={8}
            value={topics}
            onChange={(e) => setTopics(e.target.value)}
          />
        </Field>
      }
      onConfirm={async () => {
        await api(`/admin/sources/${encodeURIComponent(source.id)}/topics`, {
          method: "PUT",
          body: JSON.stringify({ topics: topics.split("\n").map((topic) => topic.trim()).filter(Boolean) }),
        });
        onDone();
      }}
    >
      {t("knowledge.topicsEdit")}
    </ConfirmDialog>
  );
}

/**
 * GET /admin/knowledge/held-back (Admin): the public library's adult articles, hidden from every
 * search. A Super Admin can allow one the word list got wrong, take that back, or remove a stored one
 * for good. Loaded on its own, because the gateway reads the whole library to answer.
 */
function HeldBack({ canDecide }: { canDecide: boolean }) {
  const { t, errorText } = useI18n();
  const [lists, setLists] = useState<{ articles: HeldArticle[]; allowed: HeldArticle[] } | null>(null);
  const [error, setError] = useState<unknown>(null);

  async function load() {
    setLists(await api<{ articles: HeldArticle[]; allowed: HeldArticle[] }>("/admin/knowledge/held-back"));
  }

  useEffect(() => {
    load().catch((err: unknown) => setError(err));
  }, []);

  async function decide(article: HeldArticle, allowed: boolean) {
    setError(null);
    try {
      await api("/admin/knowledge/held-back/allow", {
        method: "POST",
        body: JSON.stringify({ source_id: article.source_id, document_id: article.document_id, allowed }),
      });
      await load();
    } catch (err) {
      setError(err);
    }
  }

  const rows = lists
    ? [...lists.articles.map((article) => ({ article, allowed: false })), ...lists.allowed.map((article) => ({ article, allowed: true }))]
    : [];
  return (
    <Card className="mt-4" data-testid="held-back">
      <CardHeader>
        <div>
          <CardTitle>{t("knowledge.held")}</CardTitle>
          <CardDescription>{t("knowledge.heldHelp")}</CardDescription>
        </div>
      </CardHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      <Table flush>
        <TableHeader>
          <TableRow>
            <TableHead>{t("knowledge.heldArticle")}</TableHead>
            <TableHead>{t("knowledge.cagSource")}</TableHead>
            <TableHead>{t("knowledge.heldState")}</TableHead>
            <TableHead></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map(({ article, allowed }) => (
            <TableRow key={article.document_id}>
              <TableCell className="font-medium" dir="auto">{article.title || article.document_id}</TableCell>
              <TableCell className="text-muted">{article.source_id || "—"}</TableCell>
              <TableCell>
                <Badge tone={allowed ? "ok" : "warn"} dot>
                  {t(allowed ? "knowledge.heldAllowed" : article.stored ? "knowledge.heldHidden" : "knowledge.heldNotStored")}
                </Badge>
              </TableCell>
              <TableCell>
                {canDecide ? (
                  <div className="flex flex-wrap justify-end gap-1.5">
                    {article.can_allow ? (
                      <Button
                        size="sm"
                        aria-label={t(allowed ? "knowledge.heldHoldFor" : "knowledge.heldAllowFor", { title: article.title })}
                        onClick={() => void decide(article, !allowed)}
                      >
                        {t(allowed ? "knowledge.heldHold" : "knowledge.heldAllow")}
                      </Button>
                    ) : null}
                    {article.stored && !allowed ? (
                      <ConfirmDialog
                        danger
                        title={t("knowledge.heldRemoveTitle", { title: article.title })}
                        confirmText={t("knowledge.heldRemoveWord")}
                        label={t("knowledge.heldRemoveFor", { title: article.title })}
                        body={<p className="text-[13px]">{t("knowledge.heldRemoveBody")}</p>}
                        onConfirm={async () => {
                          await api("/admin/knowledge/held-back/remove", {
                            method: "POST",
                            body: JSON.stringify({ document_id: article.document_id }),
                          });
                          await load();
                        }}
                      >
                        {t("knowledge.heldRemove")}
                      </ConfirmDialog>
                    ) : null}
                  </div>
                ) : null}
              </TableCell>
            </TableRow>
          ))}
          {!lists && !error ? <TableSkeleton cols={4} rows={2} /> : null}
          {lists && rows.length === 0 ? <TableEmpty colSpan={4}>{t("knowledge.heldEmpty")}</TableEmpty> : null}
        </TableBody>
      </Table>
    </Card>
  );
}

/**
 * POST /admin/sources/force-all (Super Admin, ADR-078): force every global source the licence
 * checks keep out, in one action. The gateway forces each one as a single forced provenance edit
 * would, approves one whose licence is already allowed, and leaves taken-down and per-user sources
 * alone. The count shown is what this page sees; the gateway's answer is what happened.
 */
function ForceAllAction({
  sources, onDone,
}: { sources: KnowledgeSource[]; onDone: (result: { forced: string[]; approved: string[]; left: { id: string; why: string }[] }) => void }) {
  const { t } = useI18n();
  const [reason, setReason] = useState("");
  const blocked = sources.filter(
    (s) => !s.owner && s.license_status !== "restricted" && s.ingestible === false,
  ).length;
  return (
    <ConfirmDialog
      danger
      size="md"
      title={t("knowledge.forceAllTitle")}
      confirmText={t("knowledge.forceAllWord")}
      label={t("knowledge.forceAllFor")}
      body={
        <div className="grid gap-2">
          <p className="text-[13px]">{t("knowledge.forceAllBody", { count: blocked })}</p>
          <Field>
            {t("knowledge.forceAllReason")}
            <Input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
          </Field>
        </div>
      }
      onConfirm={async () => {
        if (reason.trim().length < 3) throw new Error(t("knowledge.forceAllReasonNeeded"));
        const result = await api<{ forced: string[]; approved: string[]; left: { id: string; why: string }[] }>(
          "/admin/sources/force-all",
          { method: "POST", body: JSON.stringify({ force_reason: reason.trim() }) },
        );
        setReason("");
        onDone(result);
      }}
    >
      {t("knowledge.forceAll")}
    </ConfirmDialog>
  );
}

/**
 * POST /admin/sources/{id}/takedown (Super Admin): withdraw a global source. It stops being
 * fetched and everything it contributed leaves the corpus; the source stays registered as
 * restricted so the decision and its reason stay visible. Confirmed by typing the source id, and
 * the gateway wants a reason of 3 to 500 characters (it goes to the audit log).
 */
function TakedownAction({ source, onDone }: { source: KnowledgeSource; onDone: (retirement: Retirement) => void }) {
  const { t } = useI18n();
  const [reason, setReason] = useState("");
  return (
    <ConfirmDialog
      danger
      title={t("knowledge.takedownTitle", { id: source.id })}
      confirmText={source.id}
      label={t("knowledge.takedownFor", { id: source.id })}
      body={
        <div className="grid gap-2">
          <p className="text-[13px]">{t("knowledge.takedownBody")}</p>
          <Field>
            {t("knowledge.takedownReason")}
            <Input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
          </Field>
        </div>
      }
      onConfirm={async () => {
        if (reason.trim().length < 3) throw new Error(t("knowledge.takedownReasonNeeded"));
        const result = await api<{ retirement: Retirement }>(
          `/admin/sources/${encodeURIComponent(source.id)}/takedown`,
          { method: "POST", body: JSON.stringify({ reason: reason.trim() }) },
        );
        setReason("");
        onDone(result.retirement);
      }}
    >
      {t("knowledge.takedown")}
    </ConfirmDialog>
  );
}

/**
 * POST/DELETE /admin/knowledge/documents/{id}/cag-pin (Admin): pin a global document into every
 * user's CAG handbook, or take it out. The gateway lists only a source's first 20 documents and
 * does not say which are pinned, so each row offers both actions and shows what the last answer
 * said. A document that may not be pinned (trust tier below VERIFIED, CAG off on this install)
 * comes back as the gateway's own refusal, shown in the dialog.
 */
function CagPins({ sources }: { sources: KnowledgeSource[] }) {
  const { t, errorText } = useI18n();
  const globals = sources.filter((source) => !source.owner);
  const [sourceId, setSourceId] = useState("");
  const [listing, setListing] = useState<{ sourceId: string; count: number; documents: SourceDocument[] } | null>(null);
  const [pinned, setPinned] = useState<Record<string, boolean>>({});
  const [error, setError] = useState<unknown>(null);
  const chosen = sourceId || globals[0]?.id || "";

  async function loadDocuments() {
    setError(null);
    try {
      const body = await api<{ count: number; documents?: SourceDocument[] }>(
        `/admin/sources/${encodeURIComponent(chosen)}/documents`,
      );
      setListing({ sourceId: chosen, count: body.count, documents: body.documents ?? [] });
    } catch (err) {
      setError(err);
    }
  }

  async function setPin(documentId: string, on: boolean) {
    const result = await api<{ cag_pinned: boolean }>(
      `/admin/knowledge/documents/${encodeURIComponent(documentId)}/cag-pin`,
      { method: on ? "POST" : "DELETE" },
    );
    setPinned((current) => ({ ...current, [documentId]: result.cag_pinned }));
  }

  return (
    <Card className="mt-4" data-testid="cag-pins">
      <CardHeader>
        <div>
          <CardTitle>{t("knowledge.cag")}</CardTitle>
          <CardDescription>{t("knowledge.cagHelp")}</CardDescription>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <Field>
            {t("knowledge.cagSource")}
            <Select value={chosen} onChange={(e) => setSourceId(e.target.value)} disabled={globals.length === 0}>
              {globals.map((source) => (
                <option key={source.id} value={source.id}>
                  {source.id}
                </option>
              ))}
            </Select>
          </Field>
          <Button size="md" disabled={!chosen} onClick={() => void loadDocuments()}>
            {t("knowledge.cagLoad")}
          </Button>
        </div>
      </CardHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {listing ? (
        <>
          <Table flush>
            <TableHeader>
              <TableRow>
                <TableHead>{t("knowledge.cagDocument")}</TableHead>
                <TableHead>{t("knowledge.cagVersion")}</TableHead>
                <TableHead>{t("knowledge.cagState")}</TableHead>
                <TableHead></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {listing.documents.map((doc) => (
                <TableRow key={doc.id}>
                  <TableCell>
                    <div className="font-medium">{doc.title || doc.id}</div>
                    <code className="text-[12px] text-muted">{doc.id}</code>
                  </TableCell>
                  <TableCell>{doc.version}</TableCell>
                  <TableCell>
                    {pinned[doc.id] === undefined ? (
                      "—"
                    ) : (
                      <Badge tone={pinned[doc.id] ? "ok" : "neutral"} dot>
                        {pinned[doc.id] ? t("knowledge.cagPinned") : t("knowledge.cagUnpinned")}
                      </Badge>
                    )}
                  </TableCell>
                  <TableCell>
                    <div className="flex justify-end gap-1.5">
                      <ConfirmDialog
                        title={t("knowledge.cagPinTitle", { title: doc.title || doc.id })}
                        confirmText={t("knowledge.cagPinWord")}
                        label={t("knowledge.cagPinFor", { id: doc.id })}
                        body={<p className="text-[13px]">{t("knowledge.cagPinBody")}</p>}
                        onConfirm={() => setPin(doc.id, true)}
                      >
                        {t("knowledge.cagPin")}
                      </ConfirmDialog>
                      <ConfirmDialog
                        title={t("knowledge.cagUnpinTitle", { title: doc.title || doc.id })}
                        confirmText={t("knowledge.cagUnpinWord")}
                        label={t("knowledge.cagUnpinFor", { id: doc.id })}
                        onConfirm={() => setPin(doc.id, false)}
                      >
                        {t("knowledge.cagUnpin")}
                      </ConfirmDialog>
                    </div>
                  </TableCell>
                </TableRow>
              ))}
              {listing.documents.length === 0 ? <TableEmpty colSpan={4}>{t("knowledge.cagEmpty")}</TableEmpty> : null}
            </TableBody>
          </Table>
          {listing.count > listing.documents.length ? (
            <p className="mt-3 text-[12.5px] text-muted">
              {t("knowledge.cagTruncated", { shown: listing.documents.length, count: listing.count })}
            </p>
          ) : null}
        </>
      ) : null}
    </Card>
  );
}

export default function KnowledgePage() {
  const { t, errorText } = useI18n();
  const [me, setMe] = useState<Me | null>(null);
  const [run, setRun] = useState<RefreshRun | null>(null);
  const [sources, setSources] = useState<KnowledgeSource[]>([]);
  const [indexes, setIndexes] = useState<{ physical_name: string; active: boolean }[]>([]);
  const [id, setId] = useState("");
  const [uri, setUri] = useState("https://");
  const [forceAdd, setForceAdd] = useState(false);
  const [forceReason, setForceReason] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [loaded, setLoaded] = useState(false);
  const [notice, setNotice] = useState<{ tone: "ok" | "warn"; text: string } | null>(null);
  // What a source's delete does to its live documents, chosen in the dialog (audit A3).
  const [docChoice, setDocChoice] = useState<Record<string, "retire" | "keep">>({});

  async function load() {
    const [meRow, sourceBody, indexBody, refreshBody] = await Promise.all([
      fetchMe(),
      api<{ sources: KnowledgeSource[] }>("/admin/sources"),
      api<{ indexes: { physical_name: string; active: boolean }[] }>("/admin/indexes"),
      api<{ run: RefreshRun | null }>("/admin/refresh/latest"),
    ]);
    setMe(meRow);
    setSources(sourceBody.sources);
    setIndexes(indexBody.indexes);
    setRun(refreshBody.run);
  }

  async function startRefresh(dryRun: boolean) {
    setError(null);
    try {
      await api("/admin/refresh", { method: "POST", body: JSON.stringify({ dry_run: dryRun }) });
      setRun((await api<{ run: RefreshRun | null }>("/admin/refresh/latest")).run);
    } catch (err) {
      setError(err);
    }
  }

  useEffect(() => {
    load()
      .catch((err: unknown) => setError(err))
      .finally(() => setLoaded(true));
  }, []);

  // While a refresh runs it is a background task on the gateway: follow it until it ends, then
  // reload so the sources and indexes show what it changed.
  useEffect(() => {
    if (run?.status !== "running") return;
    const timer = setInterval(() => {
      load().catch(() => undefined);
    }, 3000);
    return () => clearInterval(timer);
  }, [run?.status]);

  return (
    <>
      <PageHeader title={t("nav.knowledge")}>{t("knowledge.sub")}</PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {notice ? (
        <p
          role="status"
          data-testid="knowledge-notice"
          className={notice.tone === "warn" ? "mb-4 text-[13.5px] text-warn-text" : "mb-4 text-[13.5px] text-ok"}
        >
          {notice.text}
        </p>
      ) : null}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>{t("knowledge.refresh")}</CardTitle>
            <CardDescription>{t("knowledge.refreshHelp")}</CardDescription>
          </div>
          <div className="flex flex-wrap gap-1.5">
            <Button size="sm" disabled={run?.status === "running"} onClick={() => startRefresh(true)}>
              {t("knowledge.refreshDry")}
            </Button>
            {me?.is_super_admin ? (
              <ConfirmDialog
                danger
                title={t("knowledge.refreshTitle")}
                confirmText={t("knowledge.refreshWord")}
                disabled={run?.status === "running"}
                onConfirm={async () => {
                  await startRefresh(false);
                }}
              >
                {t("knowledge.refreshNow")}
              </ConfirmDialog>
            ) : null}
          </div>
        </CardHeader>
        <div className="space-y-1 px-5 pb-4 text-sm">
          {run === null ? (
            <p>{t("knowledge.refreshNever")}</p>
          ) : (
            <>
              <p>
                <Badge tone={run.status === "failed" ? "bad" : run.status === "running" ? "neutral" : "ok"} dot>
                  {t(`knowledge.refreshStatus.${run.status}`)}
                </Badge>{" "}
                {t(run.dry_run ? "knowledge.refreshModeDry" : "knowledge.refreshModeReal")} ·{" "}
                {run.triggered_by} · {run.started_at}
              </p>
              {run.error ? <p>{run.error}</p> : null}
              {run.report?.totals ? (
                <p>
                  {t("knowledge.refreshTotals", {
                    ingested: run.report.totals.ingested ?? 0,
                    skipped: run.report.totals.skipped ?? 0,
                    failed: run.report.totals.failed ?? 0,
                    held: run.report.totals.held ?? 0,
                  })}
                </p>
              ) : null}
              {(run.report?.sources ?? []).map((s) => (
                <p key={s.id}>
                  <strong>{s.id}</strong>:{" "}
                  {s.error
                    ? s.error
                    : s.held.length > 0
                      ? `${t("knowledge.refreshHeld")} (${s.held.join(", ")})`
                      : t("knowledge.refreshSourceOk", { fetched: s.fetched, ingested: s.ingested })}
                  {s.fetcher ? <span className="text-muted"> · {fetcherName(t, s.fetcher)}</span> : null}
                </p>
              ))}
            </>
          )}
        </div>
      </Card>
      <Card>
        <CardHeader>
          <div>
            <CardTitle>{t("knowledge.sources")}</CardTitle>
            <CardDescription>{t("knowledge.sourcesHelp")}</CardDescription>
          </div>
          {me?.is_super_admin ? (
            <ForceAllAction
              sources={sources}
              onDone={(result) => {
                setNotice({
                  tone: "ok",
                  text: t("knowledge.forceAllDone", {
                    forced: result.forced.length,
                    approved: result.approved.length,
                    left: result.left.length,
                  }),
                });
                load().catch((err: unknown) => setError(err));
              }}
            />
          ) : null}
        </CardHeader>
        <Table flush>
          <TableHeader>
            <TableRow>
              <TableHead>{t("knowledge.colId")}</TableHead>
              <TableHead>{t("knowledge.colUri")}</TableHead>
              <TableHead>{t("knowledge.colLicence")}</TableHead>
              <TableHead>{t("knowledge.colEnabled")}</TableHead>
              <TableHead></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {sources.map((source) => (
              <TableRow key={source.id}>
                <TableCell className="font-medium">
                  {source.id}
                  {source.name ? <div className="text-[12px] font-normal text-muted">{source.name}</div> : null}
                </TableCell>
                <TableCell className="max-w-[360px] break-all text-muted">
                  {source.uri}
                  {source.fetcher ? (
                    <div className="text-[12px]">
                      {t("knowledge.fetcherLabel", { fetcher: fetcherName(t, source.fetcher) })}
                    </div>
                  ) : null}
                  {source.topics ? (
                    <div className="text-[12px]" dir="auto" data-testid="source-topics">
                      {t("knowledge.topics", { topics: source.topics.join(" · ") })}
                    </div>
                  ) : null}
                </TableCell>
                <TableCell>
                  {source.license_status ? (
                    <>
                      <Badge tone={LICENCE_TONE[source.license_status] ?? "neutral"} dot>
                        {t(`knowledge.licence.${source.license_status}`)}
                      </Badge>
                      {source.license_spdx ? (
                        <div className="mt-1 text-[12px] text-muted" dir="ltr">{source.license_spdx}</div>
                      ) : null}
                      {source.license_override ? (
                        <div className="mt-1 max-w-[260px] text-[12px] text-muted" data-testid="licence-override">
                          {t("knowledge.forcedBy", {
                            by: source.license_override.by,
                            at: source.license_override.at.slice(0, 10),
                            reason: source.license_override.reason,
                          })}
                        </div>
                      ) : null}
                      {source.ingestible === false && source.license_status !== "restricted" ? (
                        <div className="mt-1 text-[12px] text-muted">{t("knowledge.notIngestible")}</div>
                      ) : null}
                    </>
                  ) : (
                    "—"
                  )}
                </TableCell>
                <TableCell>
                  <Badge tone={source.enabled ? "ok" : "neutral"} dot>
                    {source.enabled ? t("common.yes") : t("common.no")}
                  </Badge>
                </TableCell>
                <TableCell>
                  <div className="flex flex-wrap justify-end gap-1.5">
                    <Button
                      size="sm"
                      onClick={async () => {
                        // Not an unhandled rejection: a failed toggle says why (audit INT-032).
                        setError(null);
                        try {
                          await api(`/admin/sources/${encodeURIComponent(source.id)}`, {
                            method: "PATCH",
                            body: JSON.stringify({ enabled: !source.enabled }),
                          });
                          await load();
                        } catch (err) {
                          setError(
                            t("knowledge.toggleFailed", {
                              action: source.enabled ? t("knowledge.disable") : t("knowledge.enable"),
                              id: source.id,
                              reason: errorText(err),
                            }),
                          );
                        }
                      }}
                    >
                      {source.enabled ? t("knowledge.disable") : t("knowledge.enable")}
                    </Button>
                    {me?.is_super_admin && !source.owner ? (
                      <ProvenanceAction
                        // Remounted whenever the saved provenance changes, so its fields never compare
                        // against a stale copy (a takedown flips the status to restricted).
                        key={JSON.stringify([
                          source.id, source.name, source.publisher, source.domains, source.language,
                          source.license_spdx, source.license_status, source.attribution,
                        ])}
                        source={source}
                        onDone={() => load().catch((err: unknown) => setError(err))}
                      />
                    ) : null}
                    {me?.is_super_admin && source.topics ? (
                      <TopicsAction
                        key={source.topics.join("\n")}
                        source={source}
                        onDone={() => load().catch((err: unknown) => setError(err))}
                      />
                    ) : null}
                    {me?.is_super_admin && !source.owner ? (
                      <TakedownAction
                        source={source}
                        onDone={(retirement) => {
                          setNotice(
                            retirement.complete
                              ? {
                                  tone: "ok",
                                  text: t("knowledge.takedownDone", {
                                    id: source.id,
                                    retired: retirement.retired,
                                    chunks: retirement.chunks_removed,
                                  }),
                                }
                              : {
                                  tone: "warn",
                                  text: t("knowledge.takedownPartial", {
                                    id: source.id,
                                    retired: retirement.retired,
                                    matched: retirement.matched,
                                    failed: retirement.failed.length,
                                  }),
                                },
                          );
                          load().catch((err: unknown) => setError(err));
                        }}
                      />
                    ) : null}
                    {me?.is_super_admin ? (
                      <ConfirmDialog
                        danger
                        title={t("common.deleteTitle", { name: source.id })}
                        confirmText={source.id}
                        label={t("knowledge.deleteSourceLabel", { id: source.id })}
                        body={
                          <fieldset className="mb-3 grid gap-1.5 text-[13.5px]">
                            <legend className="mb-1 text-muted">{t("knowledge.retireDocsLegend")}</legend>
                            {(["retire", "keep"] as const).map((option) => (
                              <label key={option} className="flex items-center gap-2">
                                <input
                                  type="radio"
                                  name={`docs-${source.id}`}
                                  className="size-4 accent-brand"
                                  checked={docChoice[source.id] === option}
                                  onChange={() => setDocChoice((c) => ({ ...c, [source.id]: option }))}
                                />
                                {option === "retire" ? t("knowledge.retireDocsRetire") : t("knowledge.retireDocsKeep")}
                              </label>
                            ))}
                          </fieldset>
                        }
                        onConfirm={async () => {
                          const path = `/admin/sources/${encodeURIComponent(source.id)}`;
                          // A global source's documents stay live in the corpus unless they are
                          // retired with it, and the gateway will not decide that silently: it
                          // answers 409 until a choice is made. The choice is made in this dialog;
                          // closing it deletes nothing (it used to be a native confirm whose Cancel
                          // still deleted the source, keeping its documents -- audit A3).
                          const { count } = await api<{ count: number }>(`${path}/documents`);
                          let choice = "";
                          if (count > 0) {
                            const picked = docChoice[source.id];
                            if (!picked) throw new Error(t("knowledge.retireDocsChoose", { count }));
                            choice = `?documents=${picked}`;
                          }
                          await api(`${path}${choice}`, { method: "DELETE" });
                          await load();
                        }}
                      >
                        {t("common.delete")}
                      </ConfirmDialog>
                    ) : null}
                  </div>
                </TableCell>
              </TableRow>
            ))}
            {!loaded ? <TableSkeleton cols={5} /> : null}
            {loaded && sources.length === 0 && !error ? <TableEmpty colSpan={5}>{t("knowledge.emptySources")}</TableEmpty> : null}
          </TableBody>
        </Table>
        {me?.is_super_admin ? (
          <div className="mt-4 flex flex-wrap items-end gap-2">
            <Field>
              {t("knowledge.colId")}
              {/* Same rule as the gateway's SourceCreateRequest: the id is a URL path segment. */}
              <Input
                value={id}
                onChange={(e) => setId(e.target.value)}
                pattern="[A-Za-z0-9][A-Za-z0-9._:\-]*"
                maxLength={128}
                title={t("knowledge.idHint")}
              />
            </Field>
            <Field className="min-w-[240px] flex-1">
              {t("knowledge.fieldUri")}
              <Input value={uri} onChange={(e) => setUri(e.target.value)} />
            </Field>
            <ConfirmDialog
              size="md"
              title={t("knowledge.registerTitle")}
              confirmText={id || t("knowledge.registerWord")}
              body={
                <div className="grid gap-2.5">
                  <ForceFields force={forceAdd} reason={forceReason} onForce={setForceAdd} onReason={setForceReason} />
                </div>
              }
              onConfirm={async () => {
                await api("/admin/sources", {
                  method: "POST",
                  body: JSON.stringify(
                    forceAdd
                      ? { id, type: "web", uri, force: true, force_reason: forceReason.trim() }
                      : { id, type: "web", uri },
                  ),
                });
                setId("");
                setForceAdd(false);
                setForceReason("");
                await load();
              }}
            >
              {t("knowledge.register")}
            </ConfirmDialog>
          </div>
        ) : null}
      </Card>
      {/* Remounted when a refresh ends, so the list is the new run's. */}
      {loaded ? <HeldBack key={run?.finished_at ?? "none"} canDecide={me?.is_super_admin === true} /> : null}
      <CagPins sources={sources} />
      <Card className="mt-4">
        <CardHeader>
          <div>
            <CardTitle>{t("knowledge.indexes")}</CardTitle>
            <CardDescription>{t("knowledge.indexesHelp")}</CardDescription>
          </div>
          <ConfirmDialog
            title={t("knowledge.rebuildTitle")}
            confirmText={t("knowledge.rebuildWord")}
            onConfirm={async () => {
              // Audit A6: a large corpus outlasts a proxy's timeout; run it in the background.
              await runInBackground("/admin/index/rebuild", { method: "POST" });
              await load();
            }}
          >
            {t("knowledge.rebuild")}
          </ConfirmDialog>
        </CardHeader>
        <Table flush>
          <TableHeader>
            <TableRow>
              <TableHead>{t("knowledge.colPhysicalName")}</TableHead>
              <TableHead>{t("common.active")}</TableHead>
              <TableHead></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {indexes.map((row) => (
              <TableRow key={row.physical_name}>
                <TableCell>
                  <code className="text-xs">{row.physical_name}</code>
                </TableCell>
                <TableCell>
                  {row.active ? (
                    <Badge tone="ok" dot pulse>
                      {t("common.yes")}
                    </Badge>
                  ) : (
                    ""
                  )}
                </TableCell>
                <TableCell className="text-end">
                  {row.active ? null : (
                    <ConfirmDialog
                      title={t("knowledge.rollbackAliasTitle")}
                      confirmText={t("common.rollbackWord")}
                      onConfirm={async () => {
                        await api("/admin/index/rollback", {
                          method: "POST",
                          body: JSON.stringify({ physical_name: row.physical_name }),
                        });
                        await load();
                      }}
                    >
                      {t("common.rollback")}
                    </ConfirmDialog>
                  )}
                </TableCell>
              </TableRow>
            ))}
            {!loaded ? <TableSkeleton cols={3} rows={2} /> : null}
            {loaded && indexes.length === 0 && !error ? <TableEmpty colSpan={3}>{t("knowledge.emptyIndexes")}</TableEmpty> : null}
          </TableBody>
        </Table>
      </Card>
    </>
  );
}
