export type OperatorRole = "User" | "Developer" | "Admin" | "SuperAdmin";

export type Me = {
  uid: string;
  email: string;
  name?: string;
  role: OperatorRole;
  is_admin: boolean;
  is_super_admin: boolean;
};

export type ProviderRow = {
  provider: string;
  state: string;
  healthy: boolean;
  inflight: number;
  requests: number;
  failures: number;
  failure_rate: number;
  latency_ms: number | null;
  ttft_ms: number | null;
  circuit_opens: number;
};

export type PromptRow = {
  id: string;
  versions: string[];
  active: string;
  pinned: string | null;
  checksum: string;
  description?: string;
};

/** One registered tool as /admin/status lists it (ToolRegistry.describe). Newer fields are optional. */
export type ToolRow = {
  name: string;
  description?: string;
  category?: string;
  sensitivity?: string;
  side_effecting?: boolean;
  requires_confirmation?: boolean;
  required_capability?: string | null;
  timeout_s?: number;
  version?: string;
};

export type ToolGroup = {
  condition: string;
  registered: string[];
  unregistered: string[];
  enabled: boolean;
};

/** GET|PUT /admin/plans/tool-caps: a plan's per-person daily cap for one tool (WP-TL-08). */
export type PlanToolCapRow = {
  plan: string;
  tool: string;
  /** The figure in force; 0 means no cap on this plan; null means none set. */
  calls: number | null;
  source: "console" | "catalogue" | "none";
  catalogue_calls: number | null;
};

export type PlanToolCaps = {
  tools: string[];
  caps: PlanToolCapRow[];
  operator_default: Record<string, number>;
};

/** One switch on Generated media: off says why (GET /admin/generated-media, ADR-084). */
export type GeneratedMediaSwitch = { on: boolean; reason: string | null };

/** A plan's monthly allowance for made files; null means no limit. */
export type GeneratedMediaPlan = {
  files: number | null;
  images: number | null;
  videos: number | null;
  storage_bytes: number | null;
  /** Days a made file is kept; null keeps it until the person deletes it. */
  retention_days: number | null;
};

export type GeneratedMediaReport = {
  id: string;
  file_id: string | null;
  kind: "report" | "refusal";
  reason: string;
  created_at: string;
};

/** GET /api/v3/admin/generated-media (Super Admin), docs/plans/generated-media_plan.md. */
export type GeneratedMediaOverview = {
  switches: {
    files: GeneratedMediaSwitch;
    images: GeneratedMediaSwitch;
    code_files: GeneratedMediaSwitch;
    videos: GeneratedMediaSwitch;
    ai_video: "not_built";
  };
  plans: Record<string, GeneratedMediaPlan>;
  month: {
    period: string;
    files: number;
    images: number;
    videos: number;
    image_cost_usd: number;
    stored_bytes: number;
  };
  reports: GeneratedMediaReport[];
};

/** GET|PUT /admin/model-choices: one model people could pick, and why it is or is not on offer. */
export type ChoiceModelRow = {
  id: string;
  name: string;
  model: string;
  maker: string | null;
  hosted_by: string | null;
  /** USD per million tokens; null when the server has no price for it. */
  input_usd_per_m: number | null;
  output_usd_per_m: number | null;
  offered: boolean;
  reason: string | null;
  hidden: boolean;
  reads_documents: boolean;
  coding: boolean;
  account: string;
  pick_only: boolean;
};

export type ModelChoicesView = {
  max_input_usd_per_m: number;
  max_output_usd_per_m: number;
  max_input_source: "console" | "environment";
  max_output_source: "console" | "environment";
  default_input_usd_per_m: number;
  default_output_usd_per_m: number;
  models: ChoiceModelRow[];
  problems: { id: string; problem: string }[];
  spend: {
    account: string;
    daily_cap_usd: number;
    spent_today_usd: number;
    picks_cap_usd: number | null;
    picks_spent_today_usd: number | null;
  }[];
  spend_resets_at: string;
  updated_at: string | null;
  updated_by: string | null;
  cache_seconds: number;
};

/** The figures of a plan's limits (2026-12-20). 0 means no limit for that window. */
export type PlanLimitFigures = {
  messages_per_day: number;
  hour_share_percent: number;
  tokens_per_user_per_day: number;
  messages_per_month: number;
  tokens_per_user_per_month: number;
  /** Engineer tokens a month, apart from chat (2026-12-28). 0: no limit; null: coding uses the chat tokens. */
  coding_tokens_per_user_per_month: number | null;
};

/** GET|PUT|DELETE /admin/plans/limits: one plan's daily, hourly and monthly limits. */
export type PlanLimitRow = {
  plan: string;
  messages_pooled_per_seat: boolean;
  limits: PlanLimitFigures;
  catalogue: PlanLimitFigures;
  source: "console" | "catalogue";
  updated_at: string | null;
  updated_by: string | null;
};

export type PlanLimitsView = {
  plans: PlanLimitRow[];
  /** The zone days refill in (AURA_LIMITS_DAY_TZ). */
  day_tz: string;
};

/** An installed app's platform (2026-12-21, aura_core/api/client_updates.py). The web app is never held back. */
export type ClientPlatform = "android" | "windows" | "linux" | "macos" | "ios";

export type ClientMinBuildRow = {
  platform: ClientPlatform;
  /** The minimum build in force; null means no minimum. */
  min_build: number | null;
  /** console: set on the App versions page; environment: AURA_CLIENT_MIN_BUILD_<PLATFORM>; none. */
  source: "console" | "environment" | "none";
  console_min_build: number | null;
  environment_min_build: number | null;
  updated_at: string | null;
  updated_by: string | null;
};

/** GET/PUT /admin/client/update-policy. */
export type ClientUpdatePolicyView = {
  platforms: ClientMinBuildRow[];
  /** How long another gateway worker may keep the old figures. */
  cache_seconds: number;
};

export type AdminStatus = {
  health: { healthy: boolean; environment?: string; index?: string | null };
  providers: ProviderRow[];
  prompts: PromptRow[];
  tools: ToolRow[];
  /** Opt-in tool groups: which are registered here and why the rest are not (names only, no values). */
  tool_groups?: ToolGroup[];
  settings: Record<string, unknown>;
  learning: Record<string, unknown>;
  refresh: Record<string, unknown> | null;
  /** "worker": provider and breaker state is this gateway worker's, not the deployment's. */
  providers_scope?: string;
  worker_pid?: number;
};

/** POST /admin/providers/{name}/reset-circuit. The scope fields are optional (older gateways). */
export type ResetCircuitResult = {
  reset: string;
  scope?: string;
  worker_pid?: number;
  note?: string;
};

/** POST /admin/prompts/{id}/pin. `shared`/`propagation_s` are optional (older gateways). */
export type PinResult = {
  pinned: string;
  shared?: boolean;
  propagation_s?: number;
};

export type KnowledgeSource = {
  id: string;
  type: string;
  uri: string;
  enabled: boolean;
  trust_tier: number;
  last_success_at: string | null;
  // Provenance (aura_core/api/admin.py _source_payload). Optional: older gateways omit it.
  /** The owning user of a per-user source; null/absent for a global one. */
  owner?: string | null;
  name?: string;
  publisher?: string;
  domains?: string[];
  language?: string | null;
  license_spdx?: string | null;
  license_status?: "approved" | "restricted" | "unknown" | "overridden";
  attribution?: string;
  /** False: the nightly refresh skips it (a global source needs an approved licence). */
  ingestible?: boolean;
  /** Which reader the refresh uses: "api:arxiv", "site" (feed, sitemap or links), "page"... */
  fetcher?: string;
  /** What a Wikipedia source reads, its own topics or the defaults; absent for every other source. */
  topics?: string[];
  /** Set while a Super Admin's forced add is what lets the source in (ADR-078). */
  license_override?: {
    by: string;
    by_user_id: string;
    at: string;
    reason: string;
    skipped_checks: string[];
    license_spdx: string | null;
  } | null;
};

/** An adult article of the public library (aura_core/knowledge/content_policy.py). */
export type HeldArticle = {
  document_id: string;
  title: string;
  uri: string | null;
  source_id: string;
  /** True: stored, hidden from every search. False: the last refresh did not store it. */
  stored: boolean;
  can_allow: boolean;
};

/** What a takedown or a source delete retired (aura_core/knowledge/source_retirement.py). */
export type Retirement = {
  source_id: string;
  matched: number;
  retired: number;
  chunks_removed: number;
  failed: string[];
  complete: boolean;
};

/** One document GET /admin/sources/{id}/documents lists (the first 20 of `count`). */
export type SourceDocument = { id: string; title: string; version: number | string };

/** One key of GET /admin/service-keys (aura_core/api/admin_service_keys.py). No token, no digest. */
export type ServiceKey = {
  key_id: string;
  name: string;
  /** `service:<name>`: the identity the key acts as. */
  principal: string;
  routes: string[];
  /** The one company whose own apps ask with this key (ADR-097); null for every other key. */
  company?: string | null;
  rate_per_minute: number;
  created_at: string;
  created_by: string;
  revoked_at: string | null;
  revoked_by: string | null;
};

/** The answer to POST /admin/service-keys: the only time the token is ever returned. */
export type IssuedServiceKey = { key: ServiceKey; token: string; note: string };

/** GET /admin/companies/{slug}/ask: today's questions from a company's own apps, and its working keys. */
export type CompanyAskUse = {
  used: number;
  allowed: number;
  per_person: number;
  resets_at: string;
  keys: { key_id: string; name: string; created_at: string; created_by: string }[];
};

/** GET /admin/scorecard: real turn telemetry over a trailing window plus saved eval baselines. */
export type Scorecard = {
  generated_at: string;
  window_hours: number;
  turns: {
    turns: number;
    error_rate: number | null;
    degraded_rate: number | null;
    refusal_rate?: number | null;
    cache_hit_rate: number | null;
    p50_latency_ms: number | null;
    p95_latency_ms: number | null;
    avg_prompt_tokens: number | null;
    avg_completion_tokens: number | null;
    avg_cost_usd: number | null;
    tool_success_rate?: number | null;
    avg_groundedness: number | null;
  };
  retrieval: Record<string, Record<string, unknown>>;
};

/** One drift finding of the model monitor (aura_core/learning/model_monitor.py). */
export type ModelMonitorFinding = {
  model: string;
  metric: string;
  turns: number;
  status: "baseline" | "stable" | "drift";
  reference: number;
  current: number;
  change: number | "inf";
  drift: boolean;
};

/** GET /admin/model-monitor. `report` is null until the monitor job has run once. */
export type ModelMonitor = {
  enabled: boolean;
  report: {
    generated_at: string;
    window_hours: number;
    min_turns: number;
    models_observed: string[];
    observations: number;
    drift: ModelMonitorFinding[];
    findings: ModelMonitorFinding[];
    skipped: { model: string; metric: string; reason: string }[];
    action_required: string | null;
    note: string;
  } | null;
};

/** GET /admin/cloud-retention (aura_core/tools/cloud_retention.py status()). */
export type CloudRetentionStatus = {
  enabled: boolean;
  dry_run: boolean;
  /** `enabled` and not `dry_run`: only then can a pass delete anything. */
  deletes: boolean;
  retention_days: number;
  last_started_at: string | null;
  last_finished_at: string | null;
  last_summary: Partial<CloudRetentionSummary>;
};

/** One retention pass, as POST /admin/cloud-retention/run and `last_summary` give it. */
export type CloudRetentionSummary = {
  mode: "enforce" | "dry_run";
  cutoff: string;
  candidates: number;
  more: boolean;
  deleted: number;
  failed: number;
  skipped_running: number;
  workspace_failed: number;
};

/** POST /admin/billing/run-cycle (aura_core/billing/service.py run_cycle). */
export type BillingCycleResult = {
  renewals: number;
  advanced: number;
  expired: number;
  reconciled: number;
  errors: number;
  /** True: another worker holds the cycle lock, so nothing ran. */
  skipped?: boolean;
};

export type Approval = {
  id: string;
  kind: string;
  summary: string;
  status: string;
  artefact_digest: string;
  expires_at: string | null;
  decided_by: string | null;
  /** The decider's reason (admin.py ApprovalDecideRequest.note); "" when none was given. */
  note?: string;
  payload?: Record<string, unknown>;
};

export type ModelVersion = {
  model_id: string;
  version: string;
  stage: string;
  dataset_digest: string;
  artefact_uri?: string;
  canary_percent: number;
  approval_id: string | null;
};

export type AuditEvent = {
  action: string;
  actor: string;
  actor_role: string;
  resource: string;
  outcome: string;
  correlation_id: string;
  at: string | null;
};

/** `GET /admin/engineer/activity` (ENG-A01): metadata only, never the user's work. */
export type EngineerRunRow = {
  id: string;
  user_id: string;
  persona: string;
  tool: string;
  status: string;
  created_at: string;
};

export type EngineerWorkspaceRow = {
  id: string;
  user_id: string;
  repo: string;
  status: string;
  provider: string;
  last_active_at: string;
};

export type EngineerActivity = {
  generated_at: string;
  window_hours: number;
  runs: {
    available: boolean;
    reason: string | null;
    total: number;
    truncated: boolean;
    people: number;
    by_status: Record<string, number>;
    by_tool: Record<string, number>;
    recent: EngineerRunRow[];
  };
  workspaces: {
    enabled: boolean;
    available: boolean;
    by_status: Record<string, number>;
    items: EngineerWorkspaceRow[];
  };
  daemons: { available: boolean; scope: "this_worker"; people: number; computers: number };
};

export type Operator = {
  email: string;
  auth_subject: string;
  display_name: string;
  role: OperatorRole;
  /** "Access page", an env list (e.g. "ADMIN_EMAILS"), or "roles.json". */
  granted_by?: string | null;
};

/** POST /admin/users/{subject}/forget (api/admin_platform.py, erase_account). */
export type ForgetResult = {
  /** False when any store failed; the users row is then kept. */
  forgotten: boolean;
  counts: Record<string, number>;
  /** Stores that could not be erased. */
  failed?: string[];
  /** What erasure does not reach yet, reported with every result. */
  not_erased?: string[];
};

/** One row of GET /admin/customers (aura_core/billing/service.py BillingService.customers). */
export type Customer = {
  workspace_id: string;
  workspace_name: string | null;
  kind: string | null;
  plan: string;
  seats: number;
  status: string;
  provider: string;
  period_end: string;
  grace_until: string | null;
  last_payment: {
    /** The payment's id, which "Void payment" names. */
    id: string;
    status: string;
    amount_piastres: number;
    /** `PAYATFAWRY`, `CARD`, or `OFFLINE:<kind>` for a payment an operator recorded. */
    method: string;
    /** The receipt or transfer number of a recorded payment; null for Fawry's. */
    reference: string | null;
    at: string;
  } | null;
};

/** A plan an operator can record a payment for (GET /admin/customers, `plans`). */
export type SellablePlan = {
  id: string;
  workspace_kinds: string[];
  min_seats: number;
  max_seats: number;
  price_piastres: number;
  per_seat: boolean;
};

export type CustomersPage = { customers: Customer[]; next: string | null; plans: SellablePlan[] };

/** How a payment's amount was made (WP-17 PriceQuote.as_dict, plus the proration of a mid-period change). */
export type PaymentPricing = {
  plan: string;
  seats: number;
  list_net_piastres: number;
  discount_percent: number;
  /** `sale:<id>`, `workspace` or empty. */
  discount_source: string;
  net_piastres: number;
  vat_rate_bp: number;
  vat_piastres: number;
  gross_piastres: number;
  proration_piastres?: number | null;
};

/** One payment (aura_core/billing/service.py BillingService._payment_view). */
export type PaymentRow = {
  id: string;
  workspace_id: string | null;
  plan: string;
  seats: number;
  amount_piastres: number;
  /** `PAYATFAWRY`, `CARD`, a store, or `OFFLINE:<kind>` for a payment recorded by hand. */
  method: string;
  /** `initial` or `renewal`. */
  purpose: string;
  status: string;
  /** Status `mismatch`: the money is held, activating nothing, until a person acts. */
  held: boolean;
  /** Fawry's reference code, or the receipt / transfer number of an offline payment. */
  reference: string | null;
  created_at: string;
  expires_at: string | null;
  paid_at: string | null;
  pricing: PaymentPricing | null;
};

/** GET /admin/customers/{workspace_id}/payments (WP-11): newest first; `next` is the `before` cursor. */
export type PaymentHistory = {
  workspace_id: string;
  workspace_name: string | null;
  payments: PaymentRow[];
  next: string | null;
};

/** One entry of GET /admin/billing/held (WP-11), from the audit event that held or credited it. */
export type HeldPayment = {
  kind: "mismatch" | "needs_review" | "credited";
  at: string;
  workspace_id: string | null;
  workspace_name: string | null;
  payment_id: string | null;
  detail: {
    reason?: string;
    expected?: number;
    paid?: number;
    amount_piastres?: number;
    days?: number;
    bought_plan?: string;
    bought_seats?: number;
    plan?: string;
    seats?: number;
    period_end?: string;
  };
  payment: PaymentRow | null;
};

export type HeldPayments = { held: HeldPayment[]; next: string | null };

// WP-17 (owner decisions D-BILL-18..25): GET /admin/pricing and every pricing write answer this.
export type PricingPlan = {
  plan: string;
  per_seat: boolean;
  /** Net (before VAT) per month that new checkouts pay, per seat for per-seat plans. */
  net_piastres: number | null;
  /** What existing subscribers pay now: an increase reaches them only after 30 days. */
  existing_net_piastres: number | null;
  existing_from: string | null;
  source: "console" | "setting";
};
export type PricingSale = {
  id: string;
  plan: string | null;
  percent: number;
  starts_at: string;
  ends_at: string;
  state: "scheduled" | "running" | "ended" | "canceled";
  created_by: string;
  canceled_at: string | null;
};
export type PricingDiscount = { workspace_id: string; percent: number; set_at: string; set_by: string; note: string };
export type PricingVersion = {
  kind: "plan" | "vat";
  plan: string | null;
  value: number;
  created_at: string;
  created_by: string;
  existing_from: string;
};
export type PricingView = {
  plans: PricingPlan[];
  vat: { rate_bp: number; existing_rate_bp: number; existing_from: string | null };
  sales: PricingSale[];
  discounts: PricingDiscount[];
  history: PricingVersion[];
  store_reminder: string;
  change?: { existing_from: string; subscribers_told: number } | null;
};

export const OFFLINE_METHODS =["cash", "bank_transfer", "instapay", "vodafone_cash", "other"] as const;
export type OfflineMethod = (typeof OFFLINE_METHODS)[number];

/** POST /admin/customers/{workspace_id}/record-payment */
export type RecordedPayment = {
  payment_id: string;
  status: string;
  provider: string;
  plan: string;
  seats: number;
  period_end: string;
  /** `sent`, `no_address` (nobody to email) or `email_off` (email is not configured). */
  receipt: "sent" | "no_address" | "email_off";
};

/** GET /admin/users: one page of everyone who has signed in. */
export type UsersPage = { users: UserLookup[]; next: string | null };

/** GET /admin/users/lookup?email= (api/admin_platform.py): one person, found by email. */
export type UserLookup = {
  email: string;
  /** The account subject the plan routes take. */
  subject: string;
  display_name: string | null;
  role: OperatorRole;
  granted_by?: string | null;
};

/** One plan in the catalogue, as GET /admin/users/{id}/plans lists them (aura_core/api/admin_plans.py). */
export type PlanSummary = {
  id: string;
  workspace_kinds: string[];
  min_seats: number;
  max_seats: number;
  engineer: boolean;
  messages_per_month: number;
  /** 0: the plan sets no token limit. */
  tokens_per_user_per_month: number;
  tool_daily_calls?: Record<string, number>;
};

export type UserWorkspacePlan = {
  workspace_id: string;
  name: string;
  kind: string;
  /** The person's role in the workspace: owner, admin or member. */
  role: string;
  plan: string;
  seats: number;
  /** "manual" (set here), "subscription" (billing) or "default" (never set: Free). */
  plan_source: string;
  tokens_used: number;
  /** 0: no limit. */
  tokens_allowed: number;
  /** "override" (this person's own limit) or "plan". */
  tokens_allowed_source: string;
};

/** One row of GET /admin/teams (aura_core/api/admin_teams.py, ADR-094): counts and states, never content. */
export type TeamRow = {
  workspace_id: string;
  name: string;
  created_at: string;
  owner_email: string | null;
  plan: string;
  members: number;
  seat_limit: number;
  over_seats: boolean;
  /** Null on a plan that does not pool messages over the team (Free): each person's own allowance pays. */
  messages_used: number | null;
  messages_allowed: number | null;
  subscription: string | null;
  system: { slug: string; name: string; state: "active" | "disabled" | "legacy"; access: "admins" | "everyone" } | null;
};

export type TeamsPage = { teams: TeamRow[]; next: string | null };

/** GET /admin/teams/{id}. */
export type TeamDetail = {
  team: TeamRow;
  members: {
    user_id: string;
    email: string | null;
    role: string;
    joined_at: string;
    /** Null while the team has no connected system. */
    may_use_system: boolean | null;
  }[];
  seats: number;
  storage_used: number;
  storage_allowed: number;
  plans: Pick<PlanSummary, "id" | "workspace_kinds" | "min_seats" | "max_seats" | "tokens_per_user_per_month">[];
};

export type AccessPerson = { email: string | null; role: string | null };

/** GET /admin/companies/{slug}/team/preview: who a change would let in and shut out. */
export type AccessChange = {
  company: string;
  workspace_id: string | null;
  access: "admins" | "everyone";
  keeps: AccessPerson[];
  loses: AccessPerson[];
  gains: AccessPerson[];
  /** Whether the operator asking may use the system now, and after the change. */
  you_before: boolean;
  you_after: boolean;
  /** Sent back with the change, so a list that moved meanwhile is refused. */
  seen: string;
};

/** GET /admin/users/{id}/plans and PUT /admin/users/{id}/token-limit. */
export type UserPlans = {
  user_id: string;
  token_limit: { tokens_per_month: number; updated_at: string; updated_by: string } | null;
  workspaces: UserWorkspacePlan[];
  plans: PlanSummary[];
};

// System care (aura_core/api/admin_care.py, ADR-093): Super Admin only.

export type CareSeverity = "critical" | "high" | "medium" | "low";

export type CareSchedule = {
  job: string;
  /** Minutes between runs, or null when it runs at `times` on `weekdays`. */
  interval_minutes: number | null;
  times: string[];
  /** 0 is Monday. */
  weekdays: number[];
  timezone: string;
  paused: boolean;
  next_runs: string[];
  updated_at: string;
  updated_by: string | null;
};

export type CareRun = {
  id: string;
  job: string;
  trigger: "schedule" | "button";
  state: "queued" | "running" | "succeeded" | "failed";
  requested_at: string;
  requested_by: string | null;
  started_at: string | null;
  finished_at: string | null;
  summary: {
    read?: string[];
    unread?: string[];
    partial?: string[];
    opened?: number;
    came_back?: number;
    gone?: number;
    open?: Record<CareSeverity, number>;
  };
  reason: string | null;
};

export type CareOverview = {
  runner: { state: "off" | "never" | "quiet" | "ok"; last_seen_at: string | null; sources: string[] };
  schedule: CareSchedule;
  current: CareRun | null;
  last: CareRun | null;
  open: Record<CareSeverity, number>;
  alerts_on: boolean;
};

export type CareWords = { en: string; ar: string };

/** A line that looks like a problem and is none: counted in the last look, never listed as a fault. */
export type CareNote = { key: string; service: string; count: number; name: CareWords; reason: CareWords };

export type CareFault = {
  id: string;
  kind: "log" | "request" | "check" | "health";
  service: string;
  /** What the line itself said, cleaned. */
  title: string;
  /** In plain words, for a fault AURA knows. */
  name?: CareWords | null;
  meaning?: CareWords | null;
  /** For a check on GitHub: when it last ran. */
  ran_at?: string | null;
  severity: CareSeverity;
  state: "open" | "set_aside" | "gone";
  count: number;
  first_seen_at: string;
  last_seen_at: string;
  samples: string[];
  part: string | null;
  days: Record<string, number>;
  came_back: boolean;
  reason: string | null;
  decided_by: string | null;
  decided_at: string | null;
};

export type CareMap = {
  commit: string | null;
  read_at: string | null;
  unplaced: string[];
  unplaced_count: number;
  modules: {
    key: string;
    name: { en: string; ar: string };
    parts: {
      key: string;
      name: { en: string; ar: string };
      files: number | null;
      changed_at: string | null;
      checked_at: string | null;
      open_faults: number;
    }[];
  }[];
};
