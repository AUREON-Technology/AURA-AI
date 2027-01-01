// Connected systems (adaptation upgrade, tier 3): types for the adaptation, connectors, twin,
// blueprints and approvals routes (aura_backend/aura_core/api/admin_adaptation.py), and the
// one polling helper the three pages share. Since the companies plan (2026-12-22,
// docs/plans/blueprint-companies_plan.md) every one of those routes is served per company, under
// /admin/blueprint/{company}/...; `companyBase` builds that prefix. The /admin/companies routes
// (the list, and each company's members) are not per company: they are the companies themselves. Names inside these payloads (tables, columns, connector
// ids) are the connected system's own text: render them as text, never as markup.
import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";

/** `legacy` is the company that existed before companies did (`p0`): live, and named like any other. */
export type CompanyState = "active" | "disabled" | "legacy";

/**
 * One connected system: a blueprint project with its own data, connectors and blueprints. It belongs to
 * a team (ADR-094), whose people may then use it, or to none, and then its own email list decides.
 */
export type Company = {
  slug: string;
  name: string;
  state: CompanyState;
  id?: string;
  tag?: string;
  created_by?: string;
  created_at?: string;
  /** The team it belongs to, or null while it keeps its own email list. */
  workspace_id?: string | null;
  team_access?: TeamAccess | null;
  /** The team's name; null beside a `workspace_id` means that the team was deleted. */
  team_name?: string | null;
  /** How many addresses its own list holds. */
  email_list?: number | null;
};

/** Who in the team may use its connected system. */
export type TeamAccess = "admins" | "everyone";

/** One person who may use a company's agents and tools, matched by verified Google email. */
export type CompanyMember = {
  email: string;
  added_by?: string;
  added_at?: string;
};

/** The slug rule the gateway enforces (`PROJECT_ID_PATTERN`): a letter first, then up to 31 more. */
export const COMPANY_SLUG_PATTERN = "[a-z][a-z0-9_\\-]{0,31}";

/** `/admin/blueprint/{company}`: the prefix of every adaptation route for one company. */
export function companyBase(company: string): string {
  return `/admin/blueprint/${encodeURIComponent(company)}`;
}

export type JobKind = "snapshot" | "evaluate" | "drift_check";
export type JobState = "queued" | "running" | "succeeded" | "failed" | "cancelled" | "interrupted";

export type AdaptationJob = {
  id: string;
  kind: JobKind;
  state: JobState;
  requested_by: string;
  created_at: string;
  updated_at: string;
  finished_at: string | null;
  params: Record<string, unknown>;
  progress: { step?: string; done?: number; total?: number; connector?: string };
  result: Record<string, unknown> | null;
  error: string | null;
  cancel_requested: boolean;
};

export type ActivePointer = {
  project_id: string;
  version: number;
  digest: string;
  activated_at: string;
  activated_by: string;
  previous_version: number | null;
};

export type Overview = {
  active: ActivePointer | null;
  latest_twin: { version: number; created_at: string; counts: Record<string, number> } | null;
  drift: { interval_s: number; open: number; paused_tools: number };
  jobs: AdaptationJob[];
};

export type Connector = {
  id: string;
  kind: string;
  display_name: string;
  endpoint: string;
  state: string;
  identity_mode: string;
  has_credential: boolean;
  registered_at: string;
  activated_at: string | null;
  approval_id: string | null;
};

export type ConnectorHealth = { status: string; reason?: string | null; write_capable?: boolean | null };

export type BlueprintSummary = {
  version: number;
  state: string;
  digest: string;
  twin_version: number;
  tools: number;
  agents: number;
  gate?: string | null;
  approval_id?: string | null;
  activated_at?: string | null;
  dropped?: number;
  evaluation?: { passed: boolean; mode: string; blocking: string[]; ran_at?: string } | null;
};

/** `GET /admin/blueprints/{version}`: the summary, who compiled it, and what it reads. */
export type BlueprintDetail = {
  summary: BlueprintSummary;
  record: { created_by: string; created_at: string; dropped: { kind: string; key: string; reason: string }[] };
  data_access: DataAccessRow[];
};

export type DataAccessRow = {
  connector: string;
  schema: string;
  table: string;
  entity: string | null;
  shown: string[];
  secret: string[];
  personal: string[];
  /** Personal columns this version shows because its compile allowed them for this table. */
  personal_shown: string[];
};

export type SuiteSummary = { ok: boolean; gating: boolean; ran: number; passed: number; total: number; [key: string]: unknown };
export type EvaluationSummary = { passed: boolean; mode: string; blocking?: string[]; suites: Record<string, SuiteSummary> };

export type DriftSummary = {
  id: string;
  state: "open" | "compiled" | "dismissed" | "resolved";
  found_at: string;
  from_twin: number;
  to_twin: number;
  active_version: number;
  changes: Record<string, number>;
  paused_tools: number;
  review_tools: number;
  documents: number;
  compiled_version: number | null;
};

export type DriftChange = { element: string; kind: string; name: string; change: string; new_name?: string; fields?: string[] };
export type DriftFinding = DriftSummary & {
  change_list: DriftChange[];
  affected_tools: { tool: string; capability: string; effect: "paused" | "review" }[];
  document_list: { element: string; name: string }[];
  decided_by: string | null;
  decided_at: string | null;
};

export const ACTIVE_JOB: ReadonlySet<JobState> = new Set(["queued", "running"]);

export function startJob(
  company: string,
  kind: JobKind,
  body: Record<string, unknown> = {},
): Promise<{ job: AdaptationJob }> {
  return api<{ job: AdaptationJob }>(`${companyBase(company)}/adaptation/jobs`, {
    method: "POST",
    body: JSON.stringify({ kind, ...body }),
  });
}

/** 0-100 for a job's progress bar, or null when the job gives no count. */
export function jobPercent(job: AdaptationJob): number | null {
  const { done, total } = job.progress;
  if (typeof done !== "number" || typeof total !== "number" || total <= 0) return null;
  return Math.max(0, Math.min(100, Math.round((done / total) * 100)));
}

/**
 * Follow one background job until it finishes: polls every `everyMs` while it is queued or
 * running, and calls `onDone` once with its final record. `track(job)` starts following.
 */
export function useJob(company: string, onDone: (job: AdaptationJob) => void, everyMs = 1500) {
  const [job, setJob] = useState<AdaptationJob | null>(null);
  const done = useRef(onDone);
  useEffect(() => {
    done.current = onDone;
  }, [onDone]);

  useEffect(() => {
    if (!job || !ACTIVE_JOB.has(job.state)) return;
    const timer = window.setTimeout(() => {
      api<{ job: AdaptationJob }>(`${companyBase(company)}/adaptation/jobs/${encodeURIComponent(job.id)}`)
        .then(({ job: next }) => {
          setJob(next);
          if (!ACTIVE_JOB.has(next.state)) done.current(next);
        })
        .catch(() => setJob({ ...job })); // retry on the next tick
    }, everyMs);
    return () => window.clearTimeout(timer);
  }, [job, everyMs, company]);

  const track = useCallback((next: AdaptationJob) => setJob(next), []);
  return { job, track };
}
