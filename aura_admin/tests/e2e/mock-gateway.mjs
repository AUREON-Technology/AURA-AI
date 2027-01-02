import http from "node:http";

const PORT = Number(process.env.MOCK_GATEWAY_PORT || 8010);

// Stands in for the real gateway in e2e. It enforces what the real handlers enforce (audit
// INT-035), so a console change that only works against a permissive mock fails here too:
//   - roles: aura_core/api/admin.py (require_admin / require_super_admin) and
//     api/admin_platform.py (require_role), including SuperAdmin-only approval kinds (INT-006);
//   - error shapes: an AuraError-style envelope from aura_core routes ({error, message,
//     retryable, details} at the top level and again under `detail`), a plain string `detail`
//     from the platform routes, FastAPI's list `detail` for a 422, and {"detail": "Not Found"}
//     for an unknown route;
//   - /admin/me returns exactly what api/admin_platform.py's whoami returns (no tokens).

const principals = {
  mock_token: {
    uid: "a1",
    email: "ops@aura.ai",
    name: "Ops",
    role: "Admin",
    token: "admin-access",
  },
  mock_token_super: {
    uid: "s1",
    email: "root@aura.ai",
    name: "Root",
    role: "SuperAdmin",
    token: "super-access",
  },
  mock_token_dev: {
    uid: "d1",
    email: "dev@aura.ai",
    name: "Dev",
    role: "Developer",
    token: "dev-access",
  },
};

const RANK = { User: 0, Developer: 3, Admin: 4, SuperAdmin: 5 };

const tokens = {
  "admin-access": principals.mock_token,
  "super-access": principals.mock_token_super,
  "dev-access": principals.mock_token_dev,
};

// Refresh tokens are single use, as on the real gateway (jwt_auth._refresh_store_take): the
// first /auth/refresh deletes the token, and any replay of it is refused with 401.
const refreshTokens = {};
const refreshReplays = {};
const revokedRefresh = [];
// Refresh tokens whose refresh answers with an outage status instead (INT-104): the token is
// neither spent nor refused, as when the gateway fails before it reaches the refresh store.
const refreshOutages = {};
let issued = 0;

function issuePair(principal) {
  issued += 1;
  const access = `${principal.token}-${issued}`;
  const refresh = `${principal.token}-refresh-${issued}`;
  tokens[access] = principal;
  refreshTokens[refresh] = principal;
  return { token_type: "bearer", access_token: access, refresh_token: refresh, expires_in: 900 };
}

// SUPERADMIN_EMAILS / ADMIN_EMAILS stand-ins: a role an env list grants is a floor the Access
// page cannot lower (api/admin_platform.py assign_role, 409).
const ENV_GRANTS = { "root@aura.ai": ["SuperAdmin", "SUPERADMIN_EMAILS"] };

const CONTROL_PLATFORMS = ["railway", "hf_space", "grafana", "qdrant", "cloudflare"];

// A slice of what /admin/control/settings returns (aura_core/control/catalog.py): one plain
// setting, one with bounds, a protected one and two secrets (no value is ever present).
const CONTROL_CATALOG = [
  {
    section: "knowledge",
    settings: [
      { section: "knowledge", field: "retrieval_top_k", variable: "AURA_KNOWLEDGE_TOP_K", type: "int", default: 2,
        description: "How many chunks a turn retrieves.", secret: false, protected: false, set: true, value: 4,
        minimum: 1, maximum: 50, requires_redeploy: true },
    ],
  },
  {
    section: "infrastructure",
    settings: [
      { section: "infrastructure", field: "database_url", variable: "AURA_DATABASE_URL", type: "str", default: "",
        description: "Postgres.", secret: true, protected: true, set: true, value: null, minimum: null, maximum: null,
        requires_redeploy: true },
    ],
  },
  {
    section: "email",
    settings: [
      { section: "email", field: "smtp_password", variable: "AURA_SMTP_PASSWORD", type: "secret", default: null,
        description: "", secret: true, protected: false, set: false, value: null, minimum: null, maximum: null,
        requires_redeploy: true },
    ],
  },
];

// Railway as the control center sees it (aura_core/control/railway.py + InMemoryRailway): the
// same refusals, and secret values that never leave the mock.
const RAILWAY_SECRET = "rw-secret-value-never-shown";
const SECRET_NAME = /(KEY|KEYS|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIALS?|PRIVATE|DSN)$/;
const PROTECTED = new Set(["AURA_SECRETS_ENCRYPTION_KEY", "AURA_DATA_ENCRYPTION_KEYS", "AURA_DATABASE_URL"]);

function freshRailway() {
  const at = (minutes) => new Date(Date.now() - minutes * 60_000).toISOString();
  return {
    seq: 3,
    services: {
      "svc-gw": {
        name: "gateway", healthcheck: "/health/live",
        vars: {
          AURA_ENVIRONMENT: "production", AURA_KNOWLEDGE_TOP_K: "4", AURA_JWT_SECRET: RAILWAY_SECRET,
          AURA_DATABASE_URL: "${{Postgres.DATABASE_URL}}", RAILWAY_SERVICE_NAME: "gateway",
          AURA_PROVIDER_HFSPACE_API_KEY: "hf-old-key-never-shown", AURA_CF_KEY: "cf-old-key-never-shown",
          AURA_GROQ_KEY: "groq-old-key-never-shown",
        },
        deployments: [
          { deployment_id: "dep-2", status: "SUCCESS", created_at: at(30), can_rollback: true, can_redeploy: true, commit: "85258222c84c", message: "fix(control): accept Google re-sign-ins" },
          { deployment_id: "dep-1", status: "REMOVED", created_at: at(90), can_rollback: true, can_redeploy: true, commit: "30b2b251be7c", message: "control center stage 1" },
        ],
      },
      "svc-console": {
        name: "console", healthcheck: "",
        vars: { NEXT_PUBLIC_BASE_PATH: "/console" },
        deployments: [
          { deployment_id: "dep-3", status: "SUCCESS", created_at: at(20), can_rollback: true, can_redeploy: true, commit: "85258222c84c", message: "console" },
        ],
      },
    },
    logs: {
      "deploy:dep-2": [
        { timestamp: "2026-11-21T21:50:01Z", severity: "info", message: "uvicorn running" },
        { timestamp: "2026-11-21T21:50:02Z", severity: "info", message: `jwt loaded ${RAILWAY_SECRET}` },
      ],
      "build:dep-2": [{ timestamp: "2026-11-21T21:48:00Z", severity: "info", message: "image built" }],
    },
    restarts: [],
    applied: [],
  };
}

// The inference Space (aura_core/control/space.py + InMemorySpace).
const SPACE_SECRET = "hf-space-secret-never-shown";
const SPACE_HARDWARE = ["cpu-basic", "cpu-upgrade", "t4-small", "l4x1", "a10g-large", "a100-large"];
const SLEEP_CHOICES = [-1, 300, 900, 1800, 3600, 10800, 36000, 86400, 172800];

function freshSpace() {
  return {
    stage: "RUNNING", hardware: "l4x1", sleep_time: 3600,
    vars: { MODEL_ID: "Qwen/Qwen2.5-7B-Instruct-AWQ", MAX_MODEL_LEN: "8192" },
    secrets: {
      HF_TOKEN: { value: SPACE_SECRET, updated_at: "2026-11-20T10:00:00Z" },
      VLLM_API_KEY: { value: "hf-old-key-never-shown", updated_at: "2026-11-20T10:00:00Z" },
    },
    events: [],
    logs: { run: ["INFO vLLM engine started", "INFO Uvicorn running on 0.0.0.0:7860"], build: ["Step 1/9 : FROM vllm"] },
  };
}

// Provider keys (aura_core/control/keys.py): slots read their key from a gateway variable.
const KEY_SLOTS = [
  { name: "hfspace", kind: "openai_compatible", host: "org-aura-inference.hf.space", env: "AURA_PROVIDER_HFSPACE_API_KEY", remote: true },
  { name: "workersai", kind: "openai_compatible", host: "workers-ai", env: "AURA_CF_KEY", account: "acct-123" },
  { name: "groq", kind: "openai_compatible", host: "groq", env: "AURA_GROQ_KEY" },
];

function freshCloudflare() {
  return {
    seq: 1,
    // Keys a person pasted into Add or Replace, so a test can prove they reached the gateway.
    pasted: [],
    tokens: [{ token_id: "cf-1", name: "aura-workersai-old", status: "active", issued_on: "2026-11-01T09:00:00Z", value: "cf-old-key-never-shown" }],
  };
}

// -- The Cloudflare tab's models and providers (C2; aura_core/control/cloudflare.py and
// domain/cloudflare_provider.py). A provider is a set of gateway variables, so the overview is read
// from them and the three writes edit them; no key value is ever returned.
const CF_API_ROOT = "https://cloudflare.mock/client/v4";
const cfPrice = (input, output) => [
  { unit: "per M input tokens", price: input, currency: "USD" },
  { unit: "per M output tokens", price: output, currency: "USD" },
];
const CF_MODELS = [
  { model: "@cf/openai/gpt-oss-20b", task: "Text Generation", description: "An open-weight 20B reasoning model.",
    context_window: 128000, vision: false, function_calling: true, reasoning: true, paid_only: false, price: cfPrice(0.2, 0.3) },
  { model: "@cf/meta/llama-3.2-11b-vision-instruct", task: "Text Generation", description: "A vision model that reads images and text.",
    context_window: 131072, vision: true, function_calling: false, reasoning: false, paid_only: false, price: cfPrice(0.049, 0.68) },
  { model: "@cf/meta/llama-4-scout-17b-16e-instruct", task: "Text Generation", description: "A mixture-of-experts model on the paid plan.",
    context_window: 131000, vision: false, function_calling: true, reasoning: false, paid_only: true, price: cfPrice(0.27, 0.85) },
  { model: "@cf/cloudflare/clairic", task: "Text Generation", description: "A closed extraction model: not open weight.",
    context_window: 32000, vision: false, function_calling: false, reasoning: false, paid_only: false, price: [] },
  { model: "@cf/baai/bge-m3", task: "Text Embeddings", description: "Multilingual embeddings.",
    context_window: 8192, vision: false, function_calling: false, reasoning: false, paid_only: false, price: cfPrice(0.012, 0) },
  // Enough usable models for a second page at 20 a page.
  ...Array.from({ length: 22 }, (_, i) => ({
    model: `@cf/qwen/qwen-filler-${String(i + 1).padStart(2, "0")}`, task: "Text Generation",
    description: `A filler model so the list has a second page (${i + 1}).`, context_window: 32768,
    vision: false, function_calling: false, reasoning: false, paid_only: false, price: [],
  })),
];
// Mirrors OPEN_WEIGHT_MODEL_PATTERNS and the closed-tier rule in config/external_inference.py.
const CF_OPEN_WEIGHT = [
  /^(?:(openai\/)?gpt-oss-)/, /^(?:(google\/)?gemma-)/, /^(?:(meta-llama\/|meta\/)?(meta-)?llama-)/, /^(?:(qwen\/)?(qwen|qwq))/,
  /^(?:(deepseek-ai\/|deepseek\/)?deepseek-)/, /^(?:nvidia\/[\w.-]*nemotron)/,
  /^(?:(mistralai\/|mistral\/)?(mistral-small|mistral-nemo|mistral-7b|mixtral|ministral))/,
  /^(?:(microsoft\/)?phi-)/, /^(?:(moonshotai\/)?kimi-k2)/, /^(?:(zai-org\/|z-ai\/|thudm\/)?glm-)/,
];
function cfOpenWeight(model) {
  let name = String(model || "").trim().toLowerCase();
  for (const prefix of ["@cf/", "@hf/"]) if (name.startsWith(prefix)) name = name.slice(prefix.length);
  name = name.split(":")[0];
  if (!name || /(?:^|[-/._])(?:max|plus|turbo)(?:[-._]|$)/.test(name)) return false;
  return CF_OPEN_WEIGHT.some((re) => re.test(name));
}
const cfPrefix = (name) => "AURA_PROVIDER_" + name.toUpperCase().replace(/-/g, "_");
const CF_OPTIONAL_TAILS = ["RPM", "RPD", "TPM", "TPD", "TOKENS_PER_SECOND"];
const CF_TRUE = new Set(["1", "true", "yes", "on"]);
const cfList = (vars) => (vars.AURA_LLM_PROVIDERS ?? "hfspace,local").split(",").map((s) => s.trim()).filter(Boolean);
const cfIsCloudflare = (vars, name) => {
  const base = vars[`${cfPrefix(name)}_BASE_URL`] || "";
  return base.startsWith(`${CF_API_ROOT}/accounts/`);
};

function cfRow(vars, name) {
  const p = cfPrefix(name);
  const keyEnv = vars[`${p}_API_KEY_ENV`] || `${p}_API_KEY`;
  const whole = (v) => (v === undefined || v === "" ? null : Number.parseInt(v, 10));
  return {
    name, model: vars[`${p}_MODEL`] || "", account_id: (vars[`${p}_BASE_URL`] || "").split("/accounts/")[1]?.split("/")[0] || "",
    enabled: !["0", "false", "no", "off"].includes((vars[`${p}_ENABLED`] || "true").toLowerCase()),
    key_env: keyEnv, key_set: Boolean(vars[keyEnv]), health_probe: (vars[`${p}_HEALTH_PROBE`] || "active").toLowerCase(),
    quality_tier: whole(vars[`${p}_QUALITY_TIER`]), context_window: whole(vars[`${p}_CONTEXT_WINDOW`]),
    max_output_tokens: whole(vars[`${p}_MAX_OUTPUT_TOKENS`]),
    rpm: whole(vars[`${p}_RPM`]) || 0, rpd: whole(vars[`${p}_RPD`]) || 0, tpm: whole(vars[`${p}_TPM`]) || 0, tpd: whole(vars[`${p}_TPD`]) || 0,
    tokens_per_second: Number.parseFloat(vars[`${p}_TOKENS_PER_SECOND`] || "0") || 0,
    json_mode: CF_TRUE.has((vars[`${p}_SUPPORTS_JSON_MODE`] || "").toLowerCase()),
    vision: (vars[`${p}_MODALITIES`] || "").toLowerCase().split(",").includes("image"),
    healthy: true, state: "closed",
  };
}

function cfOverview(control) {
  const credential = control.platforms.cloudflare;
  const gateway = Boolean(control.platforms.railway);
  const vars = control.railway.services["svc-gw"].vars;
  return {
    connected: Boolean(credential), account_id: credential?.target || "", api_root: CF_API_ROOT, gateway_ready: gateway,
    hosted_inference_allowed: gateway ? CF_TRUE.has((vars.AURA_ALLOW_HOSTED_INFERENCE || "").toLowerCase()) : null,
    providers: gateway ? cfList(vars).filter((name) => cfIsCloudflare(vars, name)).map((name) => cfRow(vars, name)) : [],
  };
}

// The provider routes. Returns true when the request was one of them. The refusals and the strict
// body rules are those of CloudflareProviderRequest (api/admin_control.py) and
// CloudflareProviderSpec; the order of the engine's checks is kept.
async function cfProviderRoute({ method, path, request, response, control, who, now, requireGrant }) {
  const root = "/api/v3/admin/control/cloudflare";
  const refuse = (message, reason, extra = {}) =>
    auraError(response, 422, "validation_error", message, false, { reason, ...extra });
  const credential = control.platforms.cloudflare;
  const svc = control.railway.services["svc-gw"];
  const vars = svc.vars;

  if (method === "GET" && path === `${root}/models`) {
    if (!credential) return refuse("connect Cloudflare first, in Settings", "cloudflare_not_connected"), true;
    if (!credential.target) return refuse("Cloudflare is connected without an account id: reconnect it with the account id", "no_account"), true;
    const q = new URL(request.url, "http://mock").searchParams;
    const task = q.get("task") ?? "Text Generation";
    const search = (q.get("search") || "").trim().toLowerCase();
    const page = Math.max(Number.parseInt(q.get("page") || "1", 10) || 1, 1);
    const perPage = Math.min(Math.max(Number.parseInt(q.get("per_page") || "100", 10) || 100, 1), 100);
    const matching = CF_MODELS.filter((m) => (!task || m.task === task)
      && (!search || m.model.toLowerCase().includes(search) || m.description.toLowerCase().includes(search)));
    const models = matching.slice((page - 1) * perPage, page * perPage).map((m) => {
      const chat = m.task === "Text Generation";
      const open = cfOpenWeight(m.model);
      return { ...m, chat, open_weight: open, can_add: chat && open, refusal: chat && open ? "" : (!chat ? "not_chat" : "not_open_weight") };
    });
    json(response, 200, { account_id: credential.target, models, page, per_page: perPage, total: matching.length });
    return true;
  }

  const validate = method === "POST" && path === `${root}/providers/validate`;
  const add = method === "POST" && path === `${root}/providers`;
  const target = method === "POST" ? path.match(/^\/api\/v3\/admin\/control\/cloudflare\/providers\/([^/]+)\/(replace|remove)$/) : null;
  if (!validate && !add && !target) return false;
  if (!validate && !requireGrant()) return true;
  const body = await readBody(request);

  // FastAPI's own 422 for a strict body: a wrong type or an unknown field, as a list.
  const allowed = new Set(["model", "context_window", "quality_tier", "max_output_tokens", "enabled", "rpm", "rpd", "tpm", "tpd",
    "tokens_per_second", "json_mode", "vision", "key", "key_value", "enable_consent", "confirm"]);
  if (add || validate) allowed.add("name");
  if (validate) allowed.add("operation");
  if (target?.[2] === "remove") for (const k of [...allowed]) if (k !== "confirm") allowed.delete(k);
  const isInt = (v) => typeof v === "number" && Number.isInteger(v);
  const kinds = {
    model: (v) => v === null || typeof v === "string", context_window: (v) => v === null || isInt(v), quality_tier: isInt,
    max_output_tokens: isInt, enabled: (v) => typeof v === "boolean", rpm: isInt, rpd: isInt, tpm: isInt, tpd: isInt,
    tokens_per_second: (v) => typeof v === "number", json_mode: (v) => typeof v === "boolean", vision: (v) => typeof v === "boolean",
    key: (v) => v === null || typeof v === "string", key_value: (v) => v === null || typeof v === "string",
    enable_consent: (v) => typeof v === "boolean", confirm: (v) => typeof v === "string", name: (v) => typeof v === "string",
    operation: (v) => ["add", "replace", "remove"].includes(v),
  };
  const problems = [];
  for (const [field, value] of Object.entries(body)) {
    if (!allowed.has(field)) problems.push({ loc: ["body", field], msg: "Extra inputs are not permitted", type: "extra_forbidden" });
    else if (!kinds[field](value)) problems.push({ loc: ["body", field], msg: "Input should be a valid value of the right type (strict)", type: "strict_type" });
  }
  if (problems.length) return json(response, 422, { detail: problems }), true;

  const name = add || validate ? String(body.name || "") : decodeURIComponent(target[1]);
  const operation = validate ? body.operation : add ? "add" : target[2];

  // A spec the real CloudflareProviderSpec would refuse: answers and returns true.
  const specRefused = () => {
    const bad = (message, field) => (auraError(response, 422, "validation_error", message, false, { field }), true);
    if (!/^[a-z](?:[a-z0-9-]{0,30}[a-z0-9])?$/.test(name) || ["local", "echo"].includes(name)) {
      return bad("a provider name is 1 to 32 lower-case letters, digits or '-', starts with a letter, does not end with '-', and is not 'local' or 'echo'", "name");
    }
    if (typeof body.model !== "string" || !/^@cf\/[A-Za-z0-9][A-Za-z0-9._/-]{0,150}$/.test(body.model)) {
      return bad("the model must be a Workers AI model id such as @cf/openai/gpt-oss-20b", "model");
    }
    const tier = body.quality_tier ?? 2, context = body.context_window, output = body.max_output_tokens ?? 2048;
    if (!(tier >= 1 && tier <= 3)) return bad("quality_tier must be a whole number from 1 to 3", "quality_tier");
    if (!isInt(context) || context < 512 || context > 4_000_000) return bad("context_window must be a whole number from 512 to 4000000", "context_window");
    if (output < 16 || output > 262_144) return bad("max_output_tokens must be a whole number from 16 to 262144", "max_output_tokens");
    if (output > context) return bad("max_output_tokens cannot exceed the context window", "max_output_tokens");
    for (const f of ["rpm", "rpd", "tpm", "tpd"]) {
      if ((body[f] ?? 0) < 0 || (body[f] ?? 0) > 2_000_000_000) return bad(`${f} must be a whole number from 0 to 2000000000`, f);
    }
    const speed = body.tokens_per_second ?? 0;
    if (!(speed >= 0 && speed <= 5000)) return bad("tokens_per_second must be a number from 0 to 5000", "tokens_per_second");
    return false;
  };
  const spec = () => ({
    name, model: body.model, context_window: body.context_window, quality_tier: body.quality_tier ?? 2,
    max_output_tokens: body.max_output_tokens ?? 2048, enabled: body.enabled ?? true,
    rpm: body.rpm ?? 0, rpd: body.rpd ?? 0, tpm: body.tpm ?? 0, tpd: body.tpd ?? 0,
    tokens_per_second: body.tokens_per_second ?? 0, json_mode: body.json_mode ?? false, vision: body.vision ?? false,
  });
  const variables = (s, account, keyEnv) => {
    const p = cfPrefix(s.name);
    const env = {
      [`${p}_KIND`]: "openai_compatible", [`${p}_BASE_URL`]: `${CF_API_ROOT}/accounts/${account}/ai/v1`, [`${p}_MODEL`]: s.model,
      [`${p}_API_KEY_ENV`]: keyEnv, [`${p}_QUALITY_TIER`]: String(s.quality_tier), [`${p}_CONTEXT_WINDOW`]: String(s.context_window),
      [`${p}_MAX_OUTPUT_TOKENS`]: String(s.max_output_tokens), [`${p}_ENABLED`]: s.enabled ? "true" : "false",
      [`${p}_HEALTH_PROBE`]: "passive", [`${p}_SUPPORTS_JSON_MODE`]: s.json_mode ? "true" : "false",
      [`${p}_MODALITIES`]: s.vision ? "text,image" : "text",
    };
    for (const tail of ["rpm", "rpd", "tpm", "tpd"]) if (s[tail]) env[`${p}_${tail.toUpperCase()}`] = String(s[tail]);
    if (s.tokens_per_second) env[`${p}_TOKENS_PER_SECOND`] = String(s.tokens_per_second);
    return env;
  };
  const redacted = (changes) => Object.keys(changes).sort().map((n) => ({
    name: n, secret: isSecret(n, changes[n]), deleted: changes[n] === null, added: !(n in vars),
  }));
  // The typed confirmation is supplied by the dry run itself (nothing is changed), as in the route.
  const confirmRefused = () => {
    if (validate || (body.confirm || "").trim() === name) return false;
    refuse(`type '${name}' to confirm`, "confirmation_required", { expected: name });
    return true;
  };
  const keyMode = (given, modes) => {
    if (!modes.includes(given)) return refuse(`the key is one of: ${modes.join(", ")}`, "bad_key_mode", { allowed: modes }), null;
    if (given === "paste" && !String(body.key_value || "").trim() && !validate) return refuse("paste the key", "value_required"), null;
    return given;
  };
  const gatewayRefused = () => {
    if (control.platforms.railway) return false;
    refuse("connect Railway first: a provider lives in the gateway's Railway variables", "railway_not_connected");
    return true;
  };
  const busy = () => control.changes.some((c) => c.target === "svc-gw" && c.status === "watching");
  const busyRefused = () => {
    if (!busy()) return false;
    refuse("a change to gateway is still being watched; wait for it to finish", "change_in_progress");
    return true;
  };
  const record = (action, detail, changes) => {
    const deploymentId = `dep-${++control.railway.seq}`;
    svc.deployments.unshift({ deployment_id: deploymentId, status: "DEPLOYING", created_at: new Date(now).toISOString(),
      can_rollback: true, can_redeploy: true, commit: "85258222c84c", message: action });
    const change = {
      change_id: `chg_${control.changes.length + 1}`, actor: who.email, platform: "railway", target: "svc-gw", action,
      status: "watching", detail: { service: svc.name, ...detail, variables: redacted(changes) },
      deployment_id: deploymentId, previous_deployment_id: null, reason: "",
      created_at: new Date(now).toISOString(), updated_at: new Date(now).toISOString(),
    };
    control.railway.applied.push(Object.keys(changes));
    control.changes.unshift(change);
    json(response, 200, change);
  };
  const apply = (changes) => {
    for (const [n, value] of Object.entries(changes)) {
      if (value === null) delete vars[n];
      else vars[n] = value;
    }
  };
  const dryRun = (changes, extra = {}) => json(response, 200, { ok: true, settings_checked: true, variables: redacted(changes), ...extra });
  const missingRefused = () => {
    if (!cfList(vars).includes(name)) return auraError(response, 404, "not_found", `the gateway has no provider named ${name}`), true;
    if (!cfIsCloudflare(vars, name)) {
      return refuse(`${name} is not a Cloudflare provider, so it cannot be changed from this tab`, "not_a_cloudflare_provider", { provider: name }), true;
    }
    return false;
  };
  const newToken = (suffix) => {
    const id = `cf-${++control.cf.seq}`;
    const value = `cf-new-${control.cf.seq}`;
    control.cf.tokens.push({ token_id: id, name: `aura-${name}-${suffix}`, status: "active", issued_on: new Date(now).toISOString(), value });
    return [id, value];
  };

  if (operation === "remove") {
    if (confirmRefused() || gatewayRefused() || missingRefused()) return true;
    const names = cfList(vars);
    const remaining = names.filter((n) => n !== name);
    if (!remaining.length) return refuse("the gateway needs at least one provider", "last_provider", { provider: name }), true;
    const mine = `${cfPrefix(name)}_`;
    const longer = remaining.filter((o) => cfPrefix(o).length > cfPrefix(name).length).map((o) => `${cfPrefix(o)}_`);
    const keyEnv = vars[`${cfPrefix(name)}_API_KEY_ENV`] || `${cfPrefix(name)}_API_KEY`;
    const owned = Object.keys(vars).filter((v) => v.startsWith(mine) && !longer.some((l) => v.startsWith(l)));
    if (!keyEnv.startsWith(mine) && keyEnv in vars && !remaining.some((o) => vars[`${cfPrefix(o)}_API_KEY_ENV`] === keyEnv)) owned.push(keyEnv);
    const changes = { AURA_LLM_PROVIDERS: remaining.join(",") };
    for (const v of new Set(owned)) changes[v] = null;
    const value = vars[keyEnv] || "";
    const shared = remaining.some((o) => vars[vars[`${cfPrefix(o)}_API_KEY_ENV`] || `${cfPrefix(o)}_API_KEY`] === value);
    const revoke = value && !shared ? (control.cf.tokens.find((tok) => tok.value === value)?.token_id ?? null) : null;
    if (validate) return dryRun(changes, { revoke_token_id: revoke }), true;
    if (busyRefused()) return true;
    const model = vars[`${cfPrefix(name)}_MODEL`];
    apply(changes);
    record("remove_cloudflare_provider", { provider: name, model, revoke_token_id: revoke }, changes);
    return true;
  }

  if (specRefused()) return true;
  const s = spec();
  if (confirmRefused()) return true;

  if (operation === "add") {
    const mode = keyMode(body.key ?? "create", ["create", "paste"]);
    if (!mode || gatewayRefused()) return true;
    if (!credential) return refuse("connect Cloudflare first, in Settings", "cloudflare_not_connected"), true;
    if (!credential.target) return refuse("Cloudflare is connected without an account id: reconnect it with the account id", "no_account"), true;
    if (!cfOpenWeight(s.model)) {
      return refuse(`${s.model} is not a recognised open-weight model; a hosted provider may only serve open-weight models (ADR-030)`, "not_open_weight", { model: s.model }), true;
    }
    const names = cfList(vars);
    if (names.includes(name)) return refuse(`${name} is already a provider on the gateway`, "provider_exists", { provider: name }), true;
    if (names.some((n) => cfPrefix(n) === cfPrefix(name))) {
      return refuse(`${name} would share its settings with an existing provider`, "provider_name_collision", { provider: name }), true;
    }
    const consented = CF_TRUE.has((vars.AURA_ALLOW_HOSTED_INFERENCE || "").toLowerCase());
    if (!consented && !body.enable_consent) {
      return refuse(`hosted inference is not enabled: a third party would read prompts sent to ${name}. Confirm the consent to add it`, "hosted_inference_not_consented"), true;
    }
    const keyVar = `${cfPrefix(name)}_API_KEY`;
    const changes = { ...variables(s, credential.target, keyVar) };
    const list = [...names];
    list.splice(list.includes("local") ? list.indexOf("local") : list.length, 0, name);
    changes.AURA_LLM_PROVIDERS = list.join(",");
    if (!consented) changes.AURA_ALLOW_HOSTED_INFERENCE = "true";
    if (validate) return dryRun({ ...changes, [keyVar]: "dry-run" }, { creates_key: mode === "create", enables_consent: !consented }), true;
    if (busyRefused()) return true;
    let tokenId = null;
    if (mode === "create") {
      [tokenId, changes[keyVar]] = newToken("20261123-1200");
    } else {
      control.cf.pasted.push(String(body.key_value).trim());
      changes[keyVar] = String(body.key_value).trim();
    }
    apply(changes);
    record("add_cloudflare_provider", {
      provider: name, model: s.model, key: tokenId ? "created" : "pasted", consent_enabled: !consented,
      ...(tokenId ? { cloudflare_token_id: tokenId } : {}),
    }, changes);
    return true;
  }

  // replace
  const mode = keyMode(body.key ?? "keep", ["create", "paste", "keep"]);
  if (!mode || gatewayRefused() || missingRefused()) return true;
  const row = cfRow(vars, name);
  if (!cfOpenWeight(s.model)) {
    return refuse(`${s.model} is not a recognised open-weight model; a hosted provider may only serve open-weight models (ADR-030)`, "not_open_weight", { model: s.model }), true;
  }
  if (mode === "create" && !credential) return refuse("connect Cloudflare first, in Settings", "cloudflare_not_connected"), true;
  const changes = { ...variables(s, row.account_id, row.key_env) };
  const p = cfPrefix(name);
  for (const tail of CF_OPTIONAL_TAILS) if (`${p}_${tail}` in vars && !(`${p}_${tail}` in changes)) changes[`${p}_${tail}`] = null;
  if (validate) {
    if (mode !== "keep") changes[row.key_env] = "dry-run";
    return dryRun(changes, { creates_key: mode === "create" }), true;
  }
  if (busyRefused()) return true;
  let tokenId = null;
  if (mode === "create") {
    [tokenId, changes[row.key_env]] = newToken("20261123-1201");
  } else if (mode === "paste") {
    control.cf.pasted.push(String(body.key_value).trim());
    changes[row.key_env] = String(body.key_value).trim();
  }
  apply(changes);
  record("replace_cloudflare_provider", {
    provider: name, model: s.model, key: { keep: "kept", create: "created", paste: "pasted" }[mode],
    ...(tokenId ? { cloudflare_token_id: tokenId } : {}),
  }, changes);
  return true;
}

// The Cloudflare usage and R2 views' simulated states (C3), created on first use so that
// /__test/reset-control, which replaces state.control, resets them. usage: ok | no_neurons |
// near_limit | no_permission | unavailable. r2: not_enabled | ok | empty | no_permission | unavailable.
function cfViews(control) {
  control.cfViews ??= { usage: "ok", r2: "not_enabled" };
  return control.cfViews;
}

// Grafana Cloud and Qdrant Cloud (aura_core/control/monitoring.py and vector.py).
const RULE_GROUPS = [
  ["aura-availability", 4], ["aura-security", 7], ["aura-quality", 6],
  ["aura-performance", 9], ["aura-infrastructure", 8], ["aura-billing", 3],
];

function freshGrafana() {
  return { loaded: [], failGroup: null, outdated: [], extra: [], unreadable: false };
}

// The state monitoring.py reports for one rule group.
function ruleState(grafana, name) {
  if (grafana.unreadable) return "unknown";
  if (!grafana.loaded.includes(name)) return "missing";
  return grafana.outdated.includes(name) ? "outdated" : "current";
}

function freshQdrant() {
  return { seq: 0, points: { "aura-knowledge": 1200 }, snaps: { "aura-knowledge": [] } };
}

function isSecret(name, value) {
  return (!name.endsWith("_ENV") && SECRET_NAME.test(name)) || /^[a-z][a-z0-9+.-]*:\/\/[^/@\s]+@/i.test(value || "");
}


// A global source with provenance and an approved licence, as the gateway lists one.
function sourceWithProvenance(id) {
  return {
    id, type: "web", uri: `https://example.com/${id}`, enabled: true, trust_tier: 2, last_success_at: null,
    owner: null, name: `${id} name`, publisher: "Example Press", domains: ["example.com"], language: "en",
    license_spdx: "CC-BY-4.0", license_status: "approved", attribution: "Example Press", ingestible: true,
  };
}

// DEFAULT_TOPICS in aura_core/learning/open_apis.py, shortened.
const DEFAULT_WIKI_TOPICS = ["العلوم", "التاريخ"];

// A global source with no licence stated: the licence checks keep it out until it is forced
// (ADR-078). Only tests/e2e/knowledge-ops.spec.ts's Force all test changes it.
function opsSource(id) {
  if (id === "arabic-wiki") {
    return { ...sourceWithProvenance(id), uri: "https://ar.wikipedia.org/", language: "ar", fetcher: "api:wikipedia", topics: [...DEFAULT_WIKI_TOPICS] };
  }
  if (id !== "unlicensed-feed") return sourceWithProvenance(id);
  return { ...sourceWithProvenance(id), license_spdx: null, license_status: "unknown", attribution: "", ingestible: false };
}

// ADM-1: a long digest, so the decide dialog's shortened form is visible.
function connectorApproval() {
  return {
    id: "appr-conn",
    kind: "connector_registration",
    summary: "Register the CRM connector",
    status: "pending",
    artefact_digest: "sha256:9f2c4e1ab37d5e60c8f1aa02b4d7e9c3115f6a8d0e2b4c6d8f0a1b3c5d7e9f20",
    expires_at: null,
    decided_by: null,
    note: "",
  };
}

// Connected systems (blueprint companies plan, 2026-12-22; aura_core/api/admin_companies.py): two of them,
// the live `velvet` and the pre-companies project `p0` (state "legacy"). Members are per system. And the
// teams they may belong to (ADR-094, aura_core/api/admin_teams.py): VELVET on the Team plan, Company B
// with more people than seats, and Company C on Free.
// Only tests/e2e/companies.spec.ts changes them (reset by /__test/reset-companies); the
// company-scoped Sources routes below answer from the same list so a switch is visible on a page.
function team(workspace_id, name, plan, seats, used, people) {
  return { workspace_id, name, plan, seats, used, created_at: "2027-01-01T09:00:00Z",
    people: people.map(([email, role]) => ({ user_id: `u-${email.split("@")[0]}`, email, role, joined_at: "2027-01-01T09:00:00Z" })) };
}
/** One system as the gateway answers it: with its team's name and the length of its own email list. */
function systemView(book, row) {
  return { ...row, workspace_id: row.workspace_id ?? null, team_access: row.workspace_id ? row.team_access : null,
    team_name: book.teams.find((t) => t.workspace_id === row.workspace_id)?.name ?? null, email_list: (book.members[row.slug] ?? []).length };
}
function teamRow(book, t) {
  const system = book.companies.find((row) => row.workspace_id === t.workspace_id);
  const pooled = t.plan === "team";
  return { workspace_id: t.workspace_id, name: t.name, created_at: t.created_at, owner_email: t.people[0]?.email ?? null, plan: t.plan,
    members: t.people.length, seat_limit: t.seats, over_seats: t.people.length > t.seats, messages_used: pooled ? t.used : null,
    messages_allowed: pooled ? 3000 * t.seats : null, subscription: null,
    system: system ? { slug: system.slug, name: system.name, state: system.state, access: system.team_access } : null };
}
/** Who may use a system: its team's people whose role the choice allows, or its own email list. */
function systemPeople(book, slug, workspaceId, access) {
  if (!workspaceId) return (book.members[slug] ?? []).map((row) => ({ email: row.email, role: null }));
  const found = book.teams.find((t) => t.workspace_id === workspaceId);
  return (found?.people ?? []).filter((p) => access === "everyone" || p.role !== "member").map(({ email, role }) => ({ email, role }));
}
function accessChange(book, row, workspaceId, access) {
  const before = systemPeople(book, row.slug, row.workspace_id, row.team_access);
  const after = systemPeople(book, row.slug, workspaceId, access);
  const has = (list, person) => list.some((other) => other.email === person.email);
  const change = { company: row.slug, workspace_id: workspaceId, access,
    keeps: after.filter((p) => has(before, p)), loses: before.filter((p) => !has(after, p)), gains: after.filter((p) => !has(before, p)),
    you_before: !row.workspace_id, you_after: !workspaceId };
  return { ...change, seen: Buffer.from(JSON.stringify(change)).toString("base64").slice(-60) + String(JSON.stringify(change).length) };
}
const COMPANY_SLUG = /^[a-z][a-z0-9_-]{0,31}$/;
function freshCompanies() {
  return {
    companies: [
      { id: "velvet", slug: "velvet", name: "VELVET", state: "active", tag: "vlvt01", created_by: "root@aura.ai", created_at: "2026-12-22T09:00:00Z" },
      { id: "p0", slug: "p0", name: "Original project", state: "legacy", tag: "", created_by: "root@aura.ai", created_at: "2026-11-01T09:00:00Z" },
    ],
    members: {
      velvet: [{ email: "buyer@example.com", added_by: "root@aura.ai", added_at: "2026-12-22T10:00:00Z" }],
      p0: [],
    },
    teams: [
      team("ws-velvet", "VELVET", "team", 5, 310, [["mona@example.com", "owner"], ["amir@example.com", "admin"], ["dina@example.com", "member"]]),
      team("ws-b", "Company B", "team", 2, 2905, [["bassem@example.com", "owner"], ["amir@example.com", "member"], ["dina@example.com", "member"]]),
      team("ws-c", "Company C", "free", 3, 12, [["dina@example.com", "owner"]]),
    ],
    // Every write the console made: "PUT velvet/members/x@y.z", "POST companies/acme", ...
    writes: [],
    keys: [],
  };
}
const COMPANY_CONNECTORS = {
  velvet: [{ id: "velvet-db", kind: "postgres", display_name: "VELVET database", endpoint: "", state: "active", identity_mode: "service_account", has_credential: true, registered_at: "", activated_at: "", approval_id: null }],
  p0: [{ id: "legacy-db", kind: "postgres", display_name: "Legacy database", endpoint: "", state: "active", identity_mode: "service_account", has_credential: true, registered_at: "", activated_at: "", approval_id: null }],
};

const CARE_NOW = "2027-01-02T08:00:00+00:00";

function careState() {
  const fault = (id, severity, title, extra = {}) => ({
    id, kind: "log", service: "AURA-AI", title, severity, state: "open", count: 20, first_seen_at: "2026-12-30T08:00:00+00:00",
    last_seen_at: CARE_NOW, samples: [`aura.llm | ${title} | aura_core/llm/router.py in complete`], part: "models.routing",
    days: { "2026-12-30": 15, "2027-01-02": 5 }, came_back: false, reason: null, decided_by: null, decided_at: null, ...extra,
  });
  return {
    runner: "ok", alerts: false, saves: 0, runs: [],
    schedule: { job: "analysis_fix", interval_minutes: null, times: ["00:30"], weekdays: [0, 1, 2, 3, 4, 5, 6], timezone: "Africa/Cairo",
      paused: false, next_runs: ["2027-01-02T22:30:00+00:00"], updated_at: CARE_NOW, updated_by: null },
    faults: [
      fault("flt_1", "high", "TimeoutError: the turn failed"),
      fault("flt_2", "medium", "POST /api/v3/chat answers 500", { kind: "request", part: null, samples: [], came_back: true }),
      fault("flt_3", "medium", "the check assurance-nightly fails on main", { kind: "check", service: "GitHub", part: null, samples: [],
        ran_at: CARE_NOW, name: { en: "GitHub check fails: assurance-nightly", ar: "اختبار على GitHub بيفشل: assurance-nightly" },
        meaning: { en: "Its AI answers come from a small test model, not from your live ones.", ar: "إجاباته بتيجي من موديل تجربة صغير، مش من الموديلات الشغّالة عندك." } }),
    ],
    notes: [["page-closed", "AURA-Admin", 10], ["page-closed", "AURA-Web", 3], ["relay-off", "aura-worker", 287]].map(([key, service, count]) => ({
      key, service, count, name: { en: key === "relay-off" ? "The link to paired computers is off in a background job" : "A browser closed a page early",
        ar: key === "relay-off" ? "الربط بالكمبيوترات مقفول في خدمة خلفية" : "متصفح قفل صفحة قبل ما تخلص" },
      reason: { en: "Nobody lost anything.", ar: "محدش خسر حاجة." },
    })),
  };
}

const CARE_MAP = {
  commit: "abcdef1", read_at: CARE_NOW, unplaced: ["aura_backend/aura_core/new_thing.py"], unplaced_count: 1,
  modules: [{
    key: "models", name: { en: "AI models and cost", ar: "الموديلات والتكلفة" },
    parts: [
      { key: "models.routing", name: { en: "Choosing a model", ar: "اختيار الموديل" }, files: 8, changed_at: CARE_NOW, checked_at: null, open_faults: 1 },
      { key: "models.cache", name: { en: "Saved answers", ar: "الردود المحفوظة" }, files: 5, changed_at: null, checked_at: null, open_faults: 0 },
    ],
  }],
};

const state = {
  toolCaps: {},
  planLimits: {},
  // 2026-12-24: the model picker's price line and hidden models; null follows the server's own settings.
  modelChoices: { input: null, output: null, hidden: [], by: null },
  planLimitWrites: [],
  care: null,
  clientMinBuilds: {},
  clientMinBuildWrites: [],
  toolCapWrites: [],
  control: { platforms: {}, changes: [], nonces: {}, grants: {}, stepUps: 0, receivedTokens: [], vaultReady: true, railway: freshRailway(), space: freshSpace(), cf: freshCloudflare(), grafana: freshGrafana(), qdrant: freshQdrant() },
  operators: [
    {
      email: "ops@aura.ai",
      auth_subject: "a1",
      display_name: "Ops",
      role: "Developer",
      granted_by: "Access page",
    },
    {
      email: "root@aura.ai",
      auth_subject: "s1",
      display_name: "Root",
      role: "SuperAdmin",
      granted_by: "SUPERADMIN_EMAILS",
    },
  ],
  approvals: [
    {
      id: "appr-1",
      kind: "model_promotion",
      summary: "Promote llama canary",
      status: "pending",
      artefact_digest: "abc",
      expires_at: null,
      decided_by: null,
    },
    {
      id: "appr-bp",
      kind: "blueprint_deployment",
      summary: "Deploy blueprint v3",
      payload: { project_id: "velvet", version: 3 },
      status: "pending",
      artefact_digest: "bp-digest",
      expires_at: null,
      decided_by: null,
    },
    // Decided only by tests/e2e/approvals.spec.ts (ADM-1), as a SuperAdmin, so the Admin-level
    // "Approve" in admin.spec.ts still matches one button. Reset by /__test/reset-approvals.
    connectorApproval(),
  ],
  sources: [
    { id: "docs", type: "web", uri: "https://example.com/docs", enabled: true, trust_tier: 2, last_success_at: null },
    // PATCH on this one fails the way a store outage does, for the console's error banner.
    { id: "flaky", type: "web", uri: "https://example.com/flaky", enabled: true, trust_tier: 2, last_success_at: null },
    // Deleted by the source-delete spec (audit A3); has live documents, so the gateway
    // refuses (409) a delete that does not say what happens to them.
    { id: "old-wiki", type: "web", uri: "https://example.com/old-wiki", enabled: true, trust_tier: 2, last_success_at: null },
    // The three below carry provenance, as aura_core/api/admin.py _source_payload returns it. They are
    // only touched by tests/e2e/knowledge-ops.spec.ts (reset by /__test/reset-ops): provenance and
    // CAG pins on "handbook", takedown on "legacy-feed", a partial takedown on "stubborn-feed",
    // Force all on "unlicensed-feed", topics and held articles on "arabic-wiki".
    ...["handbook", "legacy-feed", "stubborn-feed", "unlicensed-feed", "arabic-wiki"].map((id) => opsSource(id)),
  ],
  sourceDocumentCounts: { "old-wiki": 3 },
  companies: freshCompanies(),
  // What each approval decision sent (ADM-1: the optional note). Read by /__test/approval-decisions.
  approvalDecisions: [],
  // Raw paths (with query) of every DELETE /admin/sources/..., for the specs to read.
  sourceDeletes: [],
  // access token -> status: GET /admin/me answers that status for that session only (an outage
  // seen by one spec, never by the specs running beside it). Set by /__test/me-outage.
  meOutages: {},
  localModels: [{ name: "qwen2.5:3b" }, { name: "library/llama3:8b" }],
  // Raw request paths of DELETE /admin/local-models/..., to check the proxy kept the encoding.
  localModelDeletes: [],
  revoked: [],
  promptPin: null,
  // aura_core/billing/service.py BillingService.customers rows, in workspace_id order.
  customers: [
    {
      workspace_id: "ws-ali", workspace_name: "Ali", kind: "personal", plan: "pro", seats: 1,
      status: "past_due", provider: "fawry", period_end: "2026-11-10T00:00:00+00:00", grace_until: null,
      last_payment: { status: "failed", amount_piastres: 25000, method: "PAYATFAWRY", reference: null, at: "2026-11-10T00:05:00+00:00" },
    },
    {
      workspace_id: "ws-ios", workspace_name: "Mona", kind: "personal", plan: "pro", seats: 1,
      status: "grace", provider: "apple", period_end: "2026-11-12T00:00:00+00:00",
      grace_until: "2026-11-19T00:00:00+00:00", last_payment: null,
    },
    {
      workspace_id: "ws-refund", workspace_name: "Refunded Co", kind: "team", plan: "team", seats: 3,
      status: "past_due", provider: "fawry", period_end: "2026-11-11T00:00:00+00:00", grace_until: null,
      last_payment: { status: "refunded", amount_piastres: 90000, method: "PAYATFAWRY", reference: null, at: "2026-10-11T09:00:00+00:00" },
    },
    {
      workspace_id: "ws-team", workspace_name: "Nile Labs", kind: "team", plan: "team", seats: 5,
      status: "active", provider: "fawry", period_end: "2026-12-01T00:00:00+00:00", grace_until: null,
      last_payment: { status: "paid", amount_piastres: 150000, method: "PAYATFAWRY", reference: null, at: "2026-11-01T10:00:00+00:00" },
    },
  ],
  customerLists: 0,
  graceCalls: 0,
  // Idempotency-Key of each extend-grace call, in order (audit A2).
  graceKeys: [],
  // Recorded offline payments (SaaS P1-G): each call's Idempotency-Key and what it carried.
  recordKeys: [],
  voided: [],
  recorded: [],
  invites: [],
  // Background admin operations by id (audit A6); each succeeds shortly after it starts.
  operations: {},
  operationPolls: 0,
};

const CUSTOMERS_AT_START = JSON.stringify(state.customers);

// WP-11: payment history per workspace and the held-payments queue (aura_core/billing/service.py
// BillingService.payment_history / held_payments). Its own state and its own reset
// (/__test/reset-payments), so payments.spec.ts never disturbs customers.spec.ts in another worker.
const PAYMENT_PRICING = {
  plan: "pro", seats: 1, list_net_piastres: 25000, discount_percent: 20, discount_source: "workspace",
  net_piastres: 20000, vat_rate_bp: 1400, vat_piastres: 2800, gross_piastres: 22800, proration_piastres: 0,
};
function mockPayment(id, workspaceId, fields) {
  return {
    id, workspace_id: workspaceId, plan: "pro", seats: 1, amount_piastres: 22800, method: "PAYATFAWRY",
    purpose: "renewal", status: "paid", held: false, reference: `REF-${id}`, created_at: "2026-11-01T10:00:00+00:00",
    expires_at: null, paid_at: null, pricing: null, ...fields,
  };
}
const PAYMENTS_AT_START = JSON.stringify({
  billingOff: false,
  // Newest first, as the gateway answers.
  byWorkspace: {
    "ws-ali": [
      mockPayment("pay-ali-3", "ws-ali", { status: "mismatch", held: true, amount_piastres: 22800,
        created_at: "2026-11-10T00:05:00+00:00", expires_at: "2026-11-13T00:05:00+00:00", paid_at: "2026-11-11T08:00:00+00:00",
        pricing: PAYMENT_PRICING }),
      mockPayment("pay-ali-2", "ws-ali", { status: "failed", created_at: "2026-10-10T00:05:00+00:00",
        expires_at: "2026-10-13T00:05:00+00:00" }),
      mockPayment("pay-ali-1", "ws-ali", { purpose: "initial", method: "OFFLINE:vodafone_cash", reference: "VC-778812",
        amount_piastres: 25000, created_at: "2026-09-10T00:05:00+00:00", paid_at: "2026-09-10T00:05:00+00:00" }),
    ],
  },
  held: [
    { kind: "credited", at: "2026-11-12T09:00:00+00:00", workspace_id: "ws-team", workspace_name: "Nile Labs",
      payment_id: "pay-team-9", detail: { days: 6, amount_piastres: 30000, plan: "team", seats: 5 },
      payment: mockPayment("pay-team-9", "ws-team", { plan: "team", seats: 5, amount_piastres: 30000 }) },
    { kind: "mismatch", at: "2026-11-11T08:00:00+00:00", workspace_id: "ws-ali", workspace_name: "Ali",
      payment_id: "pay-ali-3", detail: { expected: 22800, paid: 20000 },
      payment: mockPayment("pay-ali-3", "ws-ali", { status: "mismatch", held: true }) },
    { kind: "needs_review", at: "2026-11-09T07:00:00+00:00", workspace_id: null, workspace_name: null,
      payment_id: "pay-gone-1", detail: { reason: "workspace erased" }, payment: null },
  ],
});
let payments = JSON.parse(PAYMENTS_AT_START);
// aura_core/api/billing.py: the plans with a list price (free is not for sale).
const SELLABLE_PLANS = [
  { id: "pro", workspace_kinds: ["personal"], min_seats: 1, max_seats: 1, price_piastres: 15000, per_seat: false },
  { id: "team", workspace_kinds: ["team"], min_seats: 2, max_seats: 50, price_piastres: 12000, per_seat: true },
];

// The Users page (api/admin_platform.py lookup, aura_core/api/admin_plans.py): one person, their
// workspaces and plans, and their own token limit. Reset by /__test/reset-users.
const PLAN_CATALOGUE = [
  { id: "free", workspace_kinds: ["personal", "team"], min_seats: 1, max_seats: 3, engineer: false,
    messages_per_month: 50, tokens_per_user_per_month: 200000 },
  { id: "pro", workspace_kinds: ["personal"], min_seats: 1, max_seats: 1, engineer: true,
    messages_per_month: 1500, tokens_per_user_per_month: 3000000 },
  { id: "team", workspace_kinds: ["team"], min_seats: 2, max_seats: 50, engineer: true,
    messages_per_month: 1500, tokens_per_user_per_month: 3000000 },
];
const USERS_AT_START = JSON.stringify({
  people: [
    { email: "mona@example.com", subject: "u-mona", display_name: "Mona", role: "User", granted_by: null },
    { email: "amir@example.com", subject: "u-amir", display_name: "Amir", role: "User", granted_by: null },
    { email: "bassem@example.com", subject: "u-bassem", display_name: "Bassem", role: "User", granted_by: null },
    { email: "dina@example.com", subject: "u-dina", display_name: "Dina", role: "User", granted_by: null },
  ],
  limits: {},
  workspaces: {
    "u-amir": [
      { workspace_id: "ws-amir", name: "Amir Personal", kind: "personal", role: "owner", plan: "free", seats: 1,
        plan_source: "default", tokens_used: 0 },
    ],
    "u-mona": [
      { workspace_id: "ws-mona", name: "Personal", kind: "personal", role: "owner", plan: "free", seats: 1,
        plan_source: "default", tokens_used: 1500 },
      { workspace_id: "ws-acme", name: "Acme", kind: "team", role: "member", plan: "team", seats: 5,
        plan_source: "subscription", tokens_used: 42000 },
    ],
  },
  writes: [],
});
state.users = JSON.parse(USERS_AT_START);

function userPlans(subject) {
  const limit = state.users.limits[subject] ?? null;
  return {
    user_id: subject,
    token_limit: limit,
    workspaces: (state.users.workspaces[subject] || []).map((row) => {
      const plan = PLAN_CATALOGUE.find((p) => p.id === row.plan);
      return {
        ...row,
        tokens_allowed: limit ? limit.tokens_per_month : plan.tokens_per_user_per_month,
        tokens_allowed_source: limit ? "override" : "plan",
      };
    }),
    plans: PLAN_CATALOGUE,
  };
}

// -- Operator operations added with the gateway/console gap fixes: service keys (ADR-029), source
// provenance, takedown and CAG pins, the scorecard, the model monitor, cloud retention and the
// billing cycle. Reset by /__test/reset-ops?area=...; each area is read by its own spec.
const OPS_SOURCES = ["handbook", "legacy-feed", "stubborn-feed", "unlicensed-feed", "arabic-wiki"];
// SERVICE_ROUTES in aura_core/domain/service_keys.py.
const SERVICE_ROUTES = ["POST /api/v3/chat", "POST /api/v3/knowledge/documents"];
const ALLOWED_LICENCES = ["cc0-1.0", "cc-by-4.0", "mit", "apache-2.0"];

function freshOps() {
  return {
    serviceKeys: [
      {
        key_id: "0123456789abcdef", name: "flame-in-freefall", principal: "service:flame-in-freefall",
        routes: ["POST /api/v3/chat"], rate_per_minute: 10, created_at: "2026-11-30T09:00:00+00:00",
        created_by: "root@aura.ai", revoked_at: null, revoked_by: null,
      },
    ],
    // Every token ever issued, so a test can prove the list never returns one. Not an API.
    issuedTokens: [],
    issueHeaders: [],
    provenanceWrites: [],
    forceAlls: [],
    takedowns: [],
    pins: {},
    topicWrites: [],
    // Adult articles of the public library (GET /admin/knowledge/held-back).
    heldArticles: [
      { document_id: "doc-held-1", title: "Adult article", uri: "https://ar.wikipedia.org/wiki/x", source_id: "arabic-wiki", stored: true, can_allow: true, allowed: false },
      { document_id: "doc-held-2", title: "Another adult article", uri: "https://ar.wikipedia.org/wiki/y", source_id: "arabic-wiki", stored: false, can_allow: true, allowed: false },
    ],
    // Documents a source "has contributed" (GET /admin/sources/{id}/documents lists the first 20).
    documents: {
      handbook: [
        { id: "handbook:intro", title: "Introduction", version: 2 },
        { id: "handbook:faq", title: "FAQ", version: 1 },
        { id: "handbook:draft", title: "Draft notes", version: 1 },
      ],
    },
    monitor: {
      enabled: true,
      report: {
        generated_at: "2026-12-06T10:00:00+00:00", window_hours: 24, min_turns: 20,
        models_observed: ["qwen2.5-7b", "llama-3.1-8b"], observations: 14,
        drift: [
          { model: "qwen2.5-7b", metric: "p95_latency_ms", turns: 240, status: "drift", reference: 1800, current: 3100, change: 0.7222, drift: true },
        ],
        findings: [],
        skipped: [{ model: "llama-3.1-8b", metric: "groundedness", reason: "too few turns" }],
        evaluation_triggered: false, action_required: "evaluate_or_retrain",
        note: "Drift is measured against each series' pinned baseline; re-baseline deliberately after a model change.",
      },
    },
    rebaselines: [],
    retention: { enabled: true, dry_run: true, deletes: false, runs: [] },
    billing: { enabled: true, cycles: [] },
  };
}
state.ops = freshOps();

// Which parts of state.ops each spec owns: specs run in parallel against one gateway, so a spec
// resets only its own area (POST /__test/reset-ops?area=...).
const OPS_AREAS = {
  "service-keys": ["serviceKeys", "issuedTokens", "issueHeaders"],
  knowledge: ["provenanceWrites", "forceAlls", "takedowns", "pins", "documents", "topicWrites", "heldArticles"],
  operations: ["monitor", "rebaselines", "retention"],
  billing: ["billing"],
};

function resetOps(area) {
  const fresh = freshOps();
  for (const field of OPS_AREAS[area] ?? []) state.ops[field] = fresh[field];
  if (area === "knowledge") {
    state.sources = state.sources.filter((row) => !OPS_SOURCES.includes(row.id)).concat(OPS_SOURCES.map(opsSource));
    for (const id of OPS_SOURCES) delete state.sourceDocumentCounts[id];
  }
}

const SUPER_ADMIN_APPROVAL_KINDS = new Set(["connector_registration", "blueprint_deployment"]);

const ENGINEER_ACTIVITY = {
  generated_at: "2026-12-09T12:00:00+00:00",
  window_hours: 24,
  runs: {
    available: true,
    reason: null,
    total: 3,
    truncated: false,
    people: 2,
    by_status: { succeeded: 1, failed: 1, pending: 1 },
    by_tool: { run_command: 2, edit_file: 1 },
    recent: [
      { id: "run-3", user_id: "u-bob", persona: "engineer", tool: "edit_file", status: "pending", created_at: "2026-12-09T11:57:00+00:00" },
      { id: "run-2", user_id: "u-alice", persona: "engineer", tool: "run_command", status: "failed", created_at: "2026-12-09T11:56:00+00:00" },
      { id: "run-1", user_id: "u-alice", persona: "engineer", tool: "run_command", status: "succeeded", created_at: "2026-12-09T11:55:00+00:00" },
    ],
  },
  workspaces: {
    enabled: true,
    available: true,
    by_status: { hot: 1, warm: 1 },
    items: [
      { id: "ws-1", user_id: "u-alice", repo: "acme/api", status: "hot", provider: "docker", last_active_at: "2026-12-09T11:55:00+00:00" },
      { id: "ws-2", user_id: "u-bob", repo: "acme/web", status: "warm", provider: "railway", last_active_at: "2026-12-09T10:00:00+00:00" },
    ],
  },
  daemons: { available: true, scope: "this_worker", people: 1, computers: 2 },
};

const ENGINEER_EMPTY = {
  ...ENGINEER_ACTIVITY,
  window_hours: 168,
  runs: { ...ENGINEER_ACTIVITY.runs, total: 0, people: 0, by_status: {}, by_tool: {}, recent: [] },
  workspaces: { enabled: false, available: true, by_status: {}, items: [] },
  daemons: { available: true, scope: "this_worker", people: 0, computers: 0 },
};

function json(response, status, body) {
  response.writeHead(status, { "content-type": "application/json" });
  response.end(JSON.stringify(body));
}

// AuraError.to_dict() raised as an HTTPException detail: v3's handler puts it at the top level
// and keeps it under `detail` (aura_core/api/v3.py, wrapped_domain_error_handler).
/** A running operation that succeeds with [result] a moment later, as the real tracker does. */
function startOperation(kind, target, result) {
  const id = `op-${Object.keys(state.operations).length + 1}`;
  const operation = {
    id, kind, target, started_by: "mock", status: "running",
    started_at: new Date().toISOString(), finished_at: null, result: null, error: null,
  };
  state.operations[id] = operation;
  setTimeout(() => {
    Object.assign(operation, { status: "succeeded", result, finished_at: new Date().toISOString() });
  }, 300);
  return { ...operation };
}

// Audit-log and learning fixtures. Five audit events, three to a page, so "Load more" has a page.
const AUDIT_PAGE = 3;
const AUDIT_EVENTS = [
  { action: "provider.update", actor: "root@example.com", actor_role: "SuperAdmin", resource: "provider/hosted1", outcome: "success", correlation_id: "c-5", at: "2026-12-05T10:05:00+00:00" },
  { action: "prompt.pin", actor: "ops@example.com", actor_role: "Admin", resource: "prompt/system.orchestrator", outcome: "success", correlation_id: "c-4", at: "2026-12-05T10:04:00+00:00" },
  { action: "provider.update", actor: "root@example.com", actor_role: "SuperAdmin", resource: "provider/hosted2", outcome: "denied", correlation_id: "c-3", at: "2026-12-05T10:03:00+00:00" },
  { action: "knowledge.delete", actor: "ops@example.com", actor_role: "Admin", resource: "source/handbook", outcome: "success", correlation_id: "c-2", at: "2026-12-05T10:02:00+00:00" },
  { action: "user.plan", actor: "root@example.com", actor_role: "SuperAdmin", resource: "ws-mona", outcome: "success", correlation_id: "c-1", at: "2026-12-05T10:01:00+00:00" },
];
const LEARNING_RATINGS = { good: 128, bad: 17, total: 160 };

function auraError(response, status, error, message, retryable = false, details = {}) {
  const body = { error, message, retryable, details };
  json(response, status, { ...body, detail: body });
}

function readBody(request) {
  return new Promise((resolve) => {
    const chunks = [];
    request.on("data", (chunk) => chunks.push(chunk));
    request.on("end", () => {
      const raw = Buffer.concat(chunks).toString("utf8");
      try {
        resolve(raw ? JSON.parse(raw) : {});
      } catch {
        resolve({});
      }
    });
  });
}

function actor(request) {
  const header = request.headers.authorization || "";
  const token = header.replace(/^Bearer\s+/i, "");
  return tokens[token] || null;
}

// aura_core/api/admin.py and v3.py: require_admin / require_super_admin.
function coreGate(response, who, minimum) {
  if (RANK[who.role] >= RANK[minimum]) {
    return true;
  }
  const message =
    minimum === "SuperAdmin"
      ? "this endpoint requires a SuperAdmin role"
      : "this endpoint requires an administrator role";
  auraError(response, 403, "authorization_error", message);
  return false;
}

// api/admin_platform.py: services.rbac.require_role.
function platformGate(response, who, minimum) {
  if (RANK[who.role] >= RANK[minimum]) {
    return true;
  }
  json(response, 403, { detail: `Access forbidden: requires at least ${minimum} role.` });
  return false;
}

function superAdminCount() {
  const emails = new Set(state.operators.filter((row) => row.role === "SuperAdmin").map((row) => row.email));
  for (const [email, [role]] of Object.entries(ENV_GRANTS)) {
    if (role === "SuperAdmin") {
      emails.add(email);
    }
  }
  return emails.size;
}

const server = http.createServer(async (request, response) => {
  const rawPath = (request.url || "/").split("?")[0];
  const url = new URL(request.url || "/", "http://127.0.0.1");
  // Starlette routes on the percent-decoded path, as this does.
  const path = decodeURIComponent(url.pathname);
  const method = request.method || "GET";
  const who = actor(request);

  if (method === "GET" && (path === "/" || path === "/healthz")) {
    json(response, 200, { ok: true });
    return;
  }

  if (method === "POST" && path === "/api/v3/auth/web/token") {
    const idToken = (request.headers.authorization || "").replace(/^Bearer\s+/i, "");
    const principal = principals[idToken];
    if (!principal) {
      json(response, 403, { detail: "operator_required" });
      return;
    }
    json(response, 200, issuePair(principal));
    return;
  }

  if (method === "POST" && path === "/api/v3/auth/refresh") {
    const body = await readBody(request);
    const outage = refreshOutages[body.refresh_token];
    if (outage) {
      json(response, outage, { detail: "Service temporarily unavailable" });
      return;
    }
    const principal = refreshTokens[body.refresh_token];
    if (!principal) {
      refreshReplays[body.refresh_token] = (refreshReplays[body.refresh_token] || 0) + 1;
      json(response, 401, { detail: "Invalid or expired refresh token" });
      return;
    }
    delete refreshTokens[body.refresh_token];
    json(response, 200, issuePair(principal));
    return;
  }

  if (method === "POST" && path === "/api/v3/auth/revoke") {
    const body = await readBody(request);
    delete refreshTokens[body.refresh_token];
    revokedRefresh.push(body.refresh_token);
    json(response, 200, { revoked: true });
    return;
  }

  // Test hooks: expire one access token (as if its 15 minutes ran out), report how many
  // times a spent refresh token was replayed, and what reached the local-model delete.
  if (method === "POST" && path === "/__test/expire-access") {
    const body = await readBody(request);
    delete tokens[body.access_token];
    json(response, 200, { expired: body.access_token });
    return;
  }

  // Makes one refresh token's refresh answer `status` (e.g. 503) until called with status null.
  if (method === "POST" && path === "/__test/refresh-outage") {
    const body = await readBody(request);
    if (body.status) {
      refreshOutages[body.refresh_token] = body.status;
    } else {
      delete refreshOutages[body.refresh_token];
    }
    json(response, 200, { refresh_token: body.refresh_token, status: body.status ?? null });
    return;
  }

  if (method === "POST" && path === "/__test/me-outage") {
    const body = await readBody(request);
    if (body.status) state.meOutages[body.token] = body.status;
    else delete state.meOutages[body.token];
    json(response, 200, { token: body.token, status: body.status ?? null });
    return;
  }

  if (method === "GET" && path === "/__test/operations") {
    json(response, 200, { operations: Object.values(state.operations), polls: state.operationPolls });
    return;
  }

  if (method === "GET" && path === "/__test/source-deletes") {
    json(response, 200, { deletes: state.sourceDeletes });
    return;
  }

  if (method === "GET" && path === "/__test/refresh-replays") {
    json(response, 200, { replays: Object.values(refreshReplays).reduce((a, b) => a + b, 0) });
    return;
  }

  if (method === "GET" && path === "/__test/local-model-deletes") {
    json(response, 200, { paths: state.localModelDeletes });
    return;
  }

  if (method === "GET" && path === "/__test/customer-lists") {
    json(response, 200, { calls: state.customerLists, grace_calls: state.graceCalls, grace_keys: state.graceKeys,
      record_keys: state.recordKeys, voided: state.voided, recorded: state.recorded, invites: state.invites });
    return;
  }

  // Puts the customers back as they started, so customers.spec.ts holds against a reused mock.
  if (method === "GET" && path === "/__test/control") {
    json(response, 200, {
      step_ups: state.control.stepUps,
      tokens_received: state.control.receivedTokens,
      live_grants: Object.keys(state.control.grants).length,
      railway_vars: state.control.railway.services["svc-gw"].vars.AURA_KNOWLEDGE_TOP_K,
      railway_applied: state.control.railway.applied,
      railway_restarts: state.control.railway.restarts,
      space_events: state.control.space.events,
      space_vars: state.control.space.vars,
      space_secret_names: Object.keys(state.control.space.secrets),
      key_values: {
        hfspace: state.control.railway.services["svc-gw"].vars.AURA_PROVIDER_HFSPACE_API_KEY,
        space: state.control.space.secrets.VLLM_API_KEY?.value,
        workersai: state.control.railway.services["svc-gw"].vars.AURA_CF_KEY,
        groq: state.control.railway.services["svc-gw"].vars.AURA_GROQ_KEY,
      },
      cf_tokens: state.control.cf.tokens.map((tok) => tok.name),
      // The gateway variables a Cloudflare provider is made of (a test may read key values; the API never returns them).
      provider_vars: Object.fromEntries(Object.entries(state.control.railway.services["svc-gw"].vars)
        .filter(([name]) => /^AURA_(PROVIDER_CF|LLM_PROVIDERS|ALLOW_HOSTED)/.test(name))),
      pasted_keys: state.control.cf.pasted,
      grafana_loaded: state.control.grafana.loaded,
      qdrant_points: state.control.qdrant.points,
    });
    return;
  }
  if (method === "POST" && path === "/__test/reset-control") {
    const vaultReady = !new URL(request.url, "http://mock").searchParams.has("no-vault");
    state.control = { platforms: {}, changes: [], nonces: {}, grants: {}, stepUps: 0, receivedTokens: [], vaultReady, railway: freshRailway(), space: freshSpace(), cf: freshCloudflare(), grafana: freshGrafana(), qdrant: freshQdrant() };
    if (new URL(request.url, "http://mock").searchParams.has("no-gw-healthcheck")) {
      state.control.railway.services["svc-gw"].healthcheck = "";
    }
    json(response, 200, { ok: true });
    return;
  }
  // What Grafana looks like to the Monitoring tab: changed or leftover groups, or unreadable.
  if (method === "POST" && path === "/__test/grafana-state") {
    const body = await readBody(request);
    Object.assign(state.control.grafana, body);
    json(response, 200, { ok: true });
    return;
  }
  // The end of the five-minute watch: every watched change succeeded. A removed provider's token is
  // revoked only now, and only when no provider reads it any more (Reconciler + revoke_after_success).
  if (method === "POST" && path === "/__test/finish-changes") {
    const control = state.control;
    const vars = control.railway.services["svc-gw"].vars;
    for (const change of control.changes) {
      if (change.status !== "watching") continue;
      change.status = "succeeded";
      const tokenId = change.detail?.revoke_token_id;
      const token = tokenId && control.cf.tokens.find((tok) => tok.token_id === tokenId);
      if (token && !Object.values(vars).includes(token.value)) {
        control.cf.tokens = control.cf.tokens.filter((tok) => tok !== token);
      }
    }
    json(response, 200, { finished: true });
    return;
  }
  // Which state the Cloudflare usage and R2 views simulate. It lives on state.control, so
  // /__test/reset-control returns both to their defaults (usage ok, R2 not enabled: this account).
  if (method === "POST" && path === "/__test/cloudflare-views") {
    const body = await readBody(request);
    const views = cfViews(state.control);
    if (typeof body.usage === "string") views.usage = body.usage;
    if (typeof body.r2 === "string") views.r2 = body.r2;
    json(response, 200, { ...views });
    return;
  }
  // Operator operations (service keys, provenance, takedown, CAG pins, scorecard, model monitor,
  // cloud retention, billing cycle): what reached the gateway, and switches for the unusual states.
  if (method === "GET" && path === "/__test/ops") {
    json(response, 200, {
      issued_tokens: state.ops.issuedTokens, issue_headers: state.ops.issueHeaders,
      provenance_writes: state.ops.provenanceWrites, force_alls: state.ops.forceAlls, takedowns: state.ops.takedowns, pins: state.ops.pins,
      topic_writes: state.ops.topicWrites, held_articles: state.ops.heldArticles,
      rebaselines: state.ops.rebaselines, retention_runs: state.ops.retention.runs, billing_cycles: state.ops.billing.cycles,
    });
    return;
  }
  if (method === "POST" && path === "/__test/reset-ops") {
    resetOps(url.searchParams.get("area"));
    json(response, 200, { reset: true });
    return;
  }
  // { retention_deletes?: boolean, billing_enabled?: boolean }
  if (method === "POST" && path === "/__test/ops-config") {
    const body = await readBody(request);
    if (typeof body.retention_deletes === "boolean") state.ops.retention.deletes = body.retention_deletes;
    if (typeof body.billing_enabled === "boolean") state.ops.billing.enabled = body.billing_enabled;
    json(response, 200, { ok: true });
    return;
  }
  if (method === "POST" && path === "/__test/reset-users") {
    state.users = JSON.parse(USERS_AT_START);
    json(response, 200, { reset: true });
    return;
  }
  if (method === "GET" && path === "/__test/user-writes") {
    json(response, 200, { writes: state.users.writes });
    return;
  }
  // WP-17: pricing.spec.ts resets only its own state, so it never pulls customers out from under
  // customers.spec.ts or offline-payments.spec.ts running in another worker.
  if (method === "POST" && path === "/__test/reset-companies") {
    state.companies = freshCompanies();
    json(response, 200, { ok: true });
    return;
  }
  // Someone else makes a member an Admin while a dialog is open.
  if (method === "POST" && path === "/__test/promote") {
    const found = state.companies.teams.find((t) => t.workspace_id === url.searchParams.get("team"));
    found.people.find((p) => p.email === url.searchParams.get("email")).role = "admin";
    json(response, 200, { ok: true });
    return;
  }
  // The Owner deletes the team in the app: its system goes off and keeps the team's id.
  if (method === "POST" && path === "/__test/delete-team") {
    const gone = url.searchParams.get("team");
    state.companies.teams = state.companies.teams.filter((t) => t.workspace_id !== gone);
    for (const row of state.companies.companies) if (row.workspace_id === gone) row.state = "disabled";
    json(response, 200, { ok: true });
    return;
  }
  if (method === "GET" && path === "/__test/company-writes") {
    json(response, 200, { writes: state.companies.writes });
    return;
  }
  if (method === "POST" && path === "/__test/reset-care") {
    state.care = careState();
    json(response, 200, { ok: true });
    return;
  }
  if (method === "POST" && path === "/__test/reset-approvals") {
    const index = state.approvals.findIndex((row) => row.id === "appr-conn");
    state.approvals[index] = connectorApproval();
    state.approvalDecisions = [];
    json(response, 200, { ok: true });
    return;
  }
  if (method === "GET" && path === "/__test/approval-decisions") {
    json(response, 200, { decisions: state.approvalDecisions });
    return;
  }
  if (method === "POST" && path === "/__test/reset-pricing") {
    state.pricing = undefined; // rebuilt with the starting prices on the next pricing call
    json(response, 200, { ok: true });
    return;
  }
  if (method === "POST" && path === "/__test/reset-payments") {
    payments = JSON.parse(PAYMENTS_AT_START);
    json(response, 200, { reset: true });
    return;
  }
  // payments.spec.ts: AURA_BILLING_ENABLED off, for the payment routes only.
  if (method === "POST" && path === "/__test/payments-billing-off") {
    payments.billingOff = true;
    json(response, 200, { ok: true });
    return;
  }
  if (method === "POST" && path === "/__test/reset-customers") {
    state.customers = JSON.parse(CUSTOMERS_AT_START);
    state.recordKeys = [];
    state.voided = [];
    state.recorded = [];
    state.invites = [];
    state.users = JSON.parse(USERS_AT_START);
    json(response, 200, { reset: true });
    return;
  }

  if (method === "GET" && path === "/__test/revoked-refresh") {
    json(response, 200, { revoked: revokedRefresh });
    return;
  }

  if (!who) {
    auraError(response, 401, "authentication_error", "missing token");
    return;
  }

  if (method === "GET" && path === "/api/v3/admin/me") {
    const outage = state.meOutages[(request.headers.authorization || "").replace(/^Bearer\s+/i, "")];
    if (outage) {
      auraError(response, outage, "unavailable", "the gateway is unavailable", true);
      return;
    }
    if (!platformGate(response, who, "Developer")) return;
    json(response, 200, {
      uid: who.uid,
      email: who.email,
      name: who.name,
      role: who.role,
      is_admin: RANK[who.role] >= RANK.Admin,
      is_super_admin: who.role === "SuperAdmin",
    });
    return;
  }

  // -- control center (aura_core/api/admin_control.py): SuperAdmin only; writes need a step-up
  // grant (X-Aura-Step-Up) bought with a one-time challenge, and the typed confirmation. Tokens
  // are write-only: nothing below ever returns one.
  if (path.startsWith("/api/v3/admin/control/")) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const control = state.control;
    const sub = who.uid;
    const now = Date.now();
    const requireGrant = () => {
      const grant = request.headers["x-aura-step-up"];
      const found = grant && control.grants[grant];
      if (!found || found.sub !== sub || found.expires < now) {
        auraError(response, 403, "authorization_error", "this change needs a fresh sign-in", false, {
          reason: "step_up_required",
        });
        return false;
      }
      return true;
    };
    const journal = (platformName, action) => {
      control.changes.unshift({
        change_id: `chg_${control.changes.length + 1}`, actor: who.email, platform: platformName,
        target: control.platforms[platformName]?.target || platformName, action, status: "recorded",
        detail: {}, deployment_id: null, previous_deployment_id: null, reason: "",
        created_at: new Date(now).toISOString(), updated_at: new Date(now).toISOString(),
      });
    };
    if (method === "GET" && path === "/api/v3/admin/control/overview") {
      json(response, 200, {
        platforms: CONTROL_PLATFORMS.map((name) => {
          const row = control.platforms[name];
          return {
            platform: name, connected: Boolean(row), verified: Boolean(row?.verified),
            verified_at: row?.verified ? row.at : null, verified_detail: row?.detail || "",
            target: row?.target || "", configured_by: row?.by || null, configured_at: row?.at || null,
            token_hint: `A ${name} token.`,
          };
        }),
        open_changes: 0,
        vault_ready: control.vaultReady,
        environment: "local",
        release: { revision: "mock123", git_sha: "mock123" },
      });
      return;
    }
    if (method === "GET" && path === "/api/v3/admin/control/settings") {
      if (!control.platforms.railway) {
        json(response, 200, { source: "process", editable: false, groups: CONTROL_CATALOG });
        return;
      }
      const vars = control.railway.services["svc-gw"].vars;
      const groups = CONTROL_CATALOG.map((group) => ({
        ...group,
        settings: group.settings.map((entry) => ({
          ...entry,
          set: entry.variable in vars,
          raw: entry.secret ? null : (vars[entry.variable] ?? null),
        })),
      }));
      json(response, 200, { source: "railway", editable: true, service_id: "svc-gw", service_name: "gateway", groups });
      return;
    }
    if (method === "GET" && path === "/api/v3/admin/control/changes") {
      json(response, 200, { changes: control.changes });
      return;
    }
    if (method === "POST" && path === "/api/v3/admin/control/step-up/challenge") {
      const nonce = `n${now}${Math.random().toString(36).slice(2, 8)}`;
      control.nonces[nonce] = { sub, expires: now + 300_000 };
      json(response, 200, { nonce, expires_at: new Date(now + 300_000).toISOString(), max_age_s: 300 });
      return;
    }
    if (method === "POST" && path === "/api/v3/admin/control/step-up/revoke") {
      let revoked = 0;
      for (const [grant, row] of Object.entries(control.grants)) {
        if (row.sub === sub) {
          delete control.grants[grant];
          revoked += 1;
        }
      }
      json(response, 200, { revoked });
      return;
    }
    if (method === "POST" && path === "/api/v3/admin/control/step-up") {
      const body = await readBody(request);
      const issued = control.nonces[body.nonce];
      delete control.nonces[body.nonce];
      if (!issued || issued.sub !== sub || body.id_token !== `mock_step_up:${body.nonce}`) {
        auraError(response, 403, "authorization_error", "the re-sign-in was refused", false, {
          reason: "step_up_refused",
        });
        return;
      }
      const grant = `grant-${now}-${Math.random().toString(36).slice(2, 10)}`;
      control.grants[grant] = { sub, expires: now + 300_000 };
      control.stepUps += 1;
      json(response, 200, { grant, expires_at: new Date(now + 300_000).toISOString() });
      return;
    }
    const connectMatch = path.match(/^\/api\/v3\/admin\/control\/platforms\/([a-z_]+)\/(credential|disconnect)$/);
    if (method === "POST" && connectMatch) {
      const [, platformName, op] = connectMatch;
      if (!CONTROL_PLATFORMS.includes(platformName)) {
        auraError(response, 422, "validation_error", "unknown platform");
        return;
      }
      if (!requireGrant()) return;
      const body = await readBody(request);
      if ((body.confirm || "") !== platformName) {
        auraError(response, 422, "validation_error", `type '${platformName}' to confirm`, false, {
          reason: "confirmation_required",
        });
        return;
      }
      if (op === "disconnect") {
        if (!control.platforms[platformName]) {
          auraError(response, 404, "not_found", `${platformName} is not connected`);
          return;
        }
        delete control.platforms[platformName];
        journal(platformName, "disconnect");
        json(response, 200, { platform: platformName, connected: false });
        return;
      }
      if (!control.vaultReady) {
        auraError(response, 422, "validation_error", "the vault key is not set", false, { reason: "vault_not_configured" });
        return;
      }
      if (body.token === "refused-token") {
        auraError(response, 422, "validation_error", `${platformName} refused the token`);
        return;
      }
      // The real verifier (adapters/platform_verify.py) needs the account id with a Cloudflare token.
      if (platformName === "cloudflare" && !/^[0-9a-f]{32}$/.test(body.target || "")) {
        auraError(response, 422, "validation_error", "give the Cloudflare account id: 32 lower-case hexadecimal characters");
        return;
      }
      const replaced = Boolean(control.platforms[platformName]);
      const verified = true; // every platform's token is checked since stage 5
      control.platforms[platformName] = {
        target: body.target || "", by: who.email, at: new Date(now).toISOString(), verified,
        detail: verified ? `${platformName} verified` : "",
      };
      control.receivedTokens.push(body.token);
      journal(platformName, replaced ? "replace_token" : "connect");
      json(response, 200, { platform: platformName, verified, verified_detail: verified ? `${platformName} verified` : "" });
      return;
    }

    // -- Grafana Cloud and Qdrant Cloud (stage 5) ----------------------------------------------
    if (path.startsWith("/api/v3/admin/control/monitoring")) {
      if (!control.platforms.grafana) {
        auraError(response, 404, "not_found", "Grafana Cloud is not connected; connect it in Settings");
        return;
      }
      const gf = control.grafana;
      if (method === "GET" && path === "/api/v3/admin/control/monitoring") {
        const base = "https://api.example.test";
        json(response, 200, {
          stack: { slug: "aurastack", grafana_url: "https://aurastack.grafana.net" },
          rules: {
            namespace: "aura",
            groups: RULE_GROUPS.map(([name, rules]) => {
              const state = ruleState(gf, name);
              return { name, rules, state, loaded: state === "current" || state === "outdated" };
            }),
            all_loaded: RULE_GROUPS.every(([name]) => ruleState(gf, name) === "current"),
            extra: gf.extra,
          },
          scrape: { state: gf.unreadable ? "unknown" : "missing",job: "aura-gateway", url: `${base}/metrics`, interval_s: 60,
            auth: "Bearer: the value of AURA_METRICS_TOKEN on the gateway", metrics_token_set: false },
          uptime: {
            checks: [
              { name: "AURA liveness", url: `${base}/health/live`, frequency_s: 60, success: "status 200" },
              { name: "AURA readiness", url: `${base}/health/ready`, frequency_s: 300, success: 'status 200 and body matches "healthy":\\s*true' },
            ],
            observed: [{ job: "AURA liveness", instance: `${base}/health/live`, success_ratio: 1 }],
          },
          firing: [{ alertname: "AuraHighErrorRate", severity: "warning" }],
          errors: gf.unreadable ? ["Grafana Cloud refused the token (it needs metrics:read)"] : [],
        });
        return;
      }
      if (method === "POST" && path === "/api/v3/admin/control/monitoring/apply") {
        if (!requireGrant()) return;
        const body = await readBody(request);
        if ((body.confirm || "") !== "grafana") {
          auraError(response, 422, "validation_error", "type 'grafana' to confirm", false, { reason: "confirmation_required" });
          return;
        }
        const results = RULE_GROUPS.map(([name]) => {
          const ok = name !== gf.failGroup;
          if (ok && !gf.loaded.includes(name)) gf.loaded.push(name);
          return { group: name, ok, error: ok ? "" : "the ruler refused the rule group" };
        });
        const failed = results.filter((r) => !r.ok).map((r) => r.group);
        const change = {
          change_id: `chg_${control.changes.length + 1}`, actor: who.email, platform: "grafana", target: "aura",
          action: "grafana_apply", status: failed.length ? "failed" : "recorded",
          detail: { service: "Grafana Cloud", results }, deployment_id: null, previous_deployment_id: null,
          reason: failed.length ? `not loaded: ${failed.join(", ")}` : "",
          created_at: new Date(now).toISOString(), updated_at: new Date(now).toISOString(),
        };
        control.changes.unshift(change);
        json(response, 200, { ...change, results });
        return;
      }
      auraError(response, 404, "not_found", "no such route");
      return;
    }
    if (path.startsWith("/api/v3/admin/control/vector")) {
      if (!control.platforms.qdrant) {
        auraError(response, 404, "not_found", "Qdrant is not connected; connect it in Settings");
        return;
      }
      const qd = control.qdrant;
      if (method === "GET" && path === "/api/v3/admin/control/vector") {
        json(response, 200, {
          cluster: control.platforms.qdrant.target || "https://cluster.cloud.qdrant.io",
          healthy: true,
          collections: Object.entries(qd.points).map(([name, points]) => ({
            name, status: "green", points_count: points, indexed_vectors_count: points, segments_count: 2,
            vector_size: 384, distance: "Cosine",
          })),
        });
        return;
      }
      const vm = path.match(/^\/api\/v3\/admin\/control\/vector\/collections\/([^/]+)\/(snapshots|restore)$/);
      const name = vm && decodeURIComponent(vm[1]);
      if (!vm || !(name in qd.points)) {
        auraError(response, 404, "not_found", "the cluster has no such collection");
        return;
      }
      const shot = () => {
        const snap = { name: `${name}-snap-${++qd.seq}.snapshot`, created_at: new Date(Date.now() + qd.seq * 1000).toISOString(), size: qd.points[name] * 100, points: qd.points[name] };
        qd.snaps[name].push(snap);
        return snap;
      };
      const pub = (snap) => ({ name: snap.name, created_at: snap.created_at, size: snap.size });
      if (method === "GET" && vm[2] === "snapshots") {
        json(response, 200, { snapshots: [...qd.snaps[name]].reverse().map(pub) });
        return;
      }
      if (method !== "POST") {
        auraError(response, 404, "not_found", "no such route");
        return;
      }
      if (!requireGrant()) return;
      const body = await readBody(request);
      if ((body.confirm || "") !== name) {
        auraError(response, 422, "validation_error", `type '${name}' to confirm`, false, { reason: "confirmation_required" });
        return;
      }
      const journal = (action, detail, extra) => {
        const change = {
          change_id: `chg_${control.changes.length + 1}`, actor: who.email, platform: "qdrant", target: name, action,
          status: "recorded", detail: { service: name, ...detail }, deployment_id: null, previous_deployment_id: null, reason: "",
          created_at: new Date(now).toISOString(), updated_at: new Date(now).toISOString(),
        };
        control.changes.unshift(change);
        json(response, 200, { ...change, ...extra });
      };
      if (vm[2] === "snapshots") {
        const snap = shot();
        journal("vector_snapshot", { snapshot: snap.name }, { snapshot: pub(snap) });
        return;
      }
      const target = qd.snaps[name].find((s) => s.name === body.snapshot);
      if (!target) {
        auraError(response, 404, "not_found", "that snapshot is not on the cluster");
        return;
      }
      const safety = shot();
      qd.points[name] = target.points;
      journal("vector_restore", { snapshot: target.name, safety_snapshot: safety.name }, { safety_snapshot: safety.name });
      return;
    }

    // -- Cloudflare usage and R2 (stage 6, C3; control/cloudflare.py usage() and r2()) ---------------
    // Read-only. Every outcome is a `state` in a 200; the view modes are set by /__test/cloudflare-views.
    if (method === "GET" && (path === "/api/v3/admin/control/cloudflare/usage" || path === "/api/v3/admin/control/cloudflare/r2")) {
      const credential = control.platforms.cloudflare;
      if (!credential) {
        auraError(response, 422, "validation_error", "connect Cloudflare first, in Settings", false, { reason: "cloudflare_not_connected" });
        return;
      }
      const views = cfViews(control);
      if (path.endsWith("/usage")) {
        const mode = views.usage;
        const base = {
          state: "ok", account_id: credential.target, day: new Date(now).toISOString().slice(0, 10),
          resets_at: `${new Date(now + 86_400_000).toISOString().slice(0, 10)}T00:00:00Z`,
          requests: null, neurons: null, neurons_available: false, neurons_field: "", reason: "",
          allowance_neurons: 10000, allowance_basis: "free_plan", permission: "Account Analytics: Read",
        };
        if (mode === "no_permission") json(response, 200, { ...base, state: "no_permission" });
        else if (mode === "unavailable") json(response, 200, { ...base, state: "unavailable", reason: "http_502" });
        else if (mode === "no_neurons") json(response, 200, { ...base, requests: 128 });
        else if (mode === "near_limit") json(response, 200, { ...base, requests: 910, neurons: 8650.5, neurons_available: true, neurons_field: "totalNeurons" });
        else json(response, 200, { ...base, requests: 128, neurons: 2840.5, neurons_available: true, neurons_field: "totalNeurons" });
        return;
      }
      const mode = views.r2;
      const base = { state: "ok", account_id: credential.target, reason: "", permission: "Workers R2 Storage: Read", more: false, buckets: [] };
      if (mode === "not_enabled" || mode === "no_permission" || mode === "unavailable") {
        json(response, 200, { ...base, state: mode, reason: mode === "unavailable" ? "http_502" : "" });
      } else if (mode === "empty") {
        json(response, 200, base);
      } else {
        json(response, 200, {
          ...base,
          buckets: [
            { name: "aura-backups", created: "2026-10-01T09:30:00.000Z", location: "WEUR", storage_class: "Standard", lock_rules: 1 },
            { name: "aura-scratch", created: "2026-11-02T00:00:00.000Z", location: "", storage_class: "", lock_rules: 0 },
            { name: "aura-archive", created: "2026-11-03T00:00:00.000Z", location: "ENAM", storage_class: "Standard", lock_rules: null },
          ],
        });
      }
      return;
    }

    // -- The Cloudflare tab (stage 6; aura_core/control/cloudflare.py) -----------------------------
    if (path.startsWith("/api/v3/admin/control/cloudflare")) {
      if (method === "GET" && path === "/api/v3/admin/control/cloudflare") {
        json(response, 200, cfOverview(control));
        return;
      }
      if (await cfProviderRoute({ method, path, request, response, control, who, now, requireGrant })) return;
      auraError(response, 404, "not_found", "no such route");
      return;
    }

    // -- Provider keys (stage 4) --------------------------------------------------------------
    if (path.startsWith("/api/v3/admin/control/keys")) {
      const gatewayVars = control.railway.services["svc-gw"].vars;
      const gatewayReady = Boolean(control.platforms.railway);
      const spaceId = control.platforms.hf_space?.target || null;
      const cfReady = Boolean(control.platforms.cloudflare);
      const refuse = (message, reason) => auraError(response, 422, "validation_error", message, false, { reason });
      const rotation = (slot) => {
        if (slot.remote && spaceId && slot.host.startsWith(spaceId.toLowerCase().replace(/[/_.]/g, "-") + ".")) return "both_sides";
        if (slot.account && cfReady) return "create";
        return "replace";
      };
      const inUseId = () => control.cf.tokens.find((tok) => tok.value === gatewayVars.AURA_CF_KEY)?.token_id ?? null;
      if (method === "GET" && path === "/api/v3/admin/control/keys") {
        json(response, 200, {
          gateway_ready: gatewayReady, space_id: spaceId, cloudflare_ready: cfReady,
          slots: KEY_SLOTS.map((slot) => ({
            name: slot.name, kind: slot.kind, host: slot.host, api_key_env: slot.env,
            key_set: gatewayReady ? Boolean(gatewayVars[slot.env]) : null, rotation: rotation(slot),
            healthy: slot.name !== "groq", state: slot.name === "groq" ? "open" : "closed",
            cloudflare_token_id: rotation(slot) === "create" ? inUseId() : null,
          })),
        });
        return;
      }
      if (method === "GET" && path === "/api/v3/admin/control/keys/cloudflare/tokens") {
        if (!cfReady) {
          auraError(response, 404, "not_found", "Cloudflare is not connected; connect it in Settings");
          return;
        }
        const used = inUseId();
        json(response, 200, {
          // Never the token's value: only what the real route returns.
          tokens: control.cf.tokens.map((tok) => ({
            token_id: tok.token_id, name: tok.name, status: tok.status, issued_on: tok.issued_on, in_use: tok.token_id === used,
          })),
        });
        return;
      }
      if (method !== "POST") {
        auraError(response, 404, "not_found", "no such route");
        return;
      }
      if (!requireGrant()) return;
      const body = await readBody(request);
      const record = (action, detail) => {
        const change = {
          change_id: `chg_${control.changes.length + 1}`, actor: who.email, platform: action === "revoke_key" ? "cloudflare" : "railway",
          target: "svc-gw", action, status: action === "revoke_key" ? "recorded" : "watching", detail,
          deployment_id: null, previous_deployment_id: null, reason: "",
          created_at: new Date(now).toISOString(), updated_at: new Date(now).toISOString(),
        };
        control.changes.unshift(change);
        json(response, 200, change);
      };
      const revoke = path.match(/^\/api\/v3\/admin\/control\/keys\/cloudflare\/tokens\/([^/]+)\/revoke$/);
      if (revoke) {
        const tok = control.cf.tokens.find((x) => x.token_id === revoke[1]);
        if (!tok) {
          auraError(response, 404, "not_found", "Cloudflare has no such token");
          return;
        }
        if ((body.confirm || "") !== tok.name) return refuse(`type '${tok.name}' to confirm`, "confirmation_required");
        if (tok.token_id === inUseId()) return refuse("the gateway still uses that token; create a new key first", "token_in_use");
        control.cf.tokens = control.cf.tokens.filter((x) => x !== tok);
        record("revoke_key", { service: tok.name, token_id: tok.token_id });
        return;
      }
      const m = path.match(/^\/api\/v3\/admin\/control\/keys\/([^/]+)\/(replace|rotate)$/);
      const slot = m && KEY_SLOTS.find((s) => s.name === m[1]);
      if (!slot) {
        auraError(response, 404, "not_found", "no provider with that name reads its key from a variable");
        return;
      }
      if ((body.confirm || "") !== slot.name) return refuse(`type '${slot.name}' to confirm`, "confirmation_required");
      if (!gatewayReady) return refuse("connect Railway first", "railway_not_connected");
      if (m[2] === "replace") {
        gatewayVars[slot.env] = body.value;
        record("replace_key", { slot: slot.name, service: "gateway" });
        return;
      }
      const kind = rotation(slot);
      if (kind === "both_sides") {
        const fresh = `rotated-${Math.random().toString(36).slice(2, 12)}`;
        gatewayVars[slot.env] = fresh;
        control.space.secrets.VLLM_API_KEY = { value: fresh, updated_at: new Date(now).toISOString() };
        record("rotate_key", { slot: slot.name, service: "gateway", both_sides: true, space: spaceId });
        return;
      }
      if (kind === "create") {
        const tokenId = `cf-${++control.cf.seq}`;
        const value = `cf-new-${control.cf.seq}`;
        control.cf.tokens.push({ token_id: tokenId, name: `aura-${slot.name}-new`, status: "active", issued_on: new Date(now).toISOString(), value });
        gatewayVars[slot.env] = value;
        record("rotate_key", { slot: slot.name, service: "gateway", cloudflare_token_id: tokenId });
        return;
      }
      refuse("this provider's vendor has no key API here: replace the key with one you paste", "replace_only");
      return;
    }

    // -- GPU Space (stage 3) ------------------------------------------------------------------
    if (path.startsWith("/api/v3/admin/control/space")) {
      const credential = control.platforms.hf_space;
      if (!credential) {
        auraError(response, 404, "not_found", "the GPU Space is not connected; connect it in Settings");
        return;
      }
      const sp = control.space;
      const spaceId = credential.target || "org/aura-inference";
      const name = spaceId.split("/").pop();
      const refuse = (message, reason) => auraError(response, 422, "validation_error", message, false, { reason });
      const busy = () => control.changes.some((c) => c.target === spaceId && c.status === "watching");
      if (method === "GET" && path === "/api/v3/admin/control/space") {
        json(response, 200, {
          space_id: spaceId, name, stage: sp.stage, hardware: sp.hardware, requested_hardware: sp.hardware,
          sleep_time: sp.sleep_time, hardware_options: SPACE_HARDWARE, sleep_choices: SLEEP_CHOICES,
          change_in_progress: busy(), watch_minutes: 20,
        });
        return;
      }
      if (method === "GET" && path === "/api/v3/admin/control/space/variables") {
        json(response, 200, {
          variables: Object.keys(sp.vars).sort().map((n) => ({ name: n, secret: isSecret(n, sp.vars[n]), value: isSecret(n, sp.vars[n]) ? null : sp.vars[n] })),
        });
        return;
      }
      if (method === "GET" && path === "/api/v3/admin/control/space/secrets") {
        json(response, 200, { secrets: Object.keys(sp.secrets).sort().map((n) => ({ name: n, updated_at: sp.secrets[n].updated_at })) });
        return;
      }
      if (method === "GET" && path === "/api/v3/admin/control/space/logs") {
        const kind = new URL(request.url, "http://mock").searchParams.get("kind") || "run";
        json(response, 200, { lines: sp.logs[kind] || [] });
        return;
      }
      const checkVars = (changes) => {
        const clean = {};
        for (const [n, v] of Object.entries(changes || {})) {
          if (v !== null && isSecret(n, v)) return refuse(`${n} looks secret: add it under the Space's secrets`, "secret_as_variable");
          if (v === null && !(n in sp.vars)) continue;
          if (v !== null && sp.vars[n] === v) continue;
          clean[n] = v;
        }
        if (!Object.keys(clean).length) return refuse("every value is already what you asked for", "no_changes");
        return clean;
      };
      if (method === "POST" && path === "/api/v3/admin/control/space/variables/validate") {
        const body = await readBody(request);
        if (!checkVars(body.changes)) return;
        json(response, 200, { ok: true, variables: [] });
        return;
      }
      if (method !== "POST") {
        auraError(response, 404, "not_found", "no such route");
        return;
      }
      if (!requireGrant()) return;
      const body = await readBody(request);
      if ((body.confirm || "") !== name) {
        refuse(`type '${name}' to confirm`, "confirmation_required");
        return;
      }
      const record = (action, status, detail = {}) => {
        const change = {
          change_id: `chg_${control.changes.length + 1}`, actor: who.email, platform: "hf_space", target: spaceId, action,
          status, detail: { service: name, ...detail }, deployment_id: null, previous_deployment_id: null, reason: "",
          created_at: new Date(now).toISOString(), updated_at: new Date(now).toISOString(),
        };
        control.changes.unshift(change);
        json(response, 200, change);
      };
      const op = path.slice("/api/v3/admin/control/space".length);
      if (op === "/variables") {
        if (busy()) return refuse("a change to the Space is still being watched", "change_in_progress");
        const clean = checkVars(body.changes);
        if (!clean) return;
        for (const [n, v] of Object.entries(clean)) {
          if (v === null) delete sp.vars[n];
          else sp.vars[n] = v;
        }
        sp.stage = "APP_STARTING";
        sp.events.push("variables");
        record("space_variables", "watching", { watch_s: 1200, variables: Object.keys(clean).map((n) => ({ name: n })) });
        return;
      }
      if (op === "/secrets") {
        for (const [n, v] of Object.entries(body.changes || {})) {
          if (v === "") return refuse(`give ${n} a value (or delete it)`, "value_required");
          if (v === null) delete sp.secrets[n];
          else sp.secrets[n] = { value: v, updated_at: new Date(now).toISOString() };
        }
        sp.events.push("secrets");
        record("space_secrets", "recorded", { restorable: false, variables: Object.keys(body.changes).map((n) => ({ name: n, secret: true })) });
        return;
      }
      if (op === "/pause") {
        sp.stage = "PAUSED";
        sp.events.push("pause");
        record("space_pause", "recorded");
        return;
      }
      if (op === "/restart") {
        sp.stage = "APP_STARTING";
        sp.events.push(body.factory ? "factory" : "restart");
        record(body.factory ? "space_rebuild" : "space_restart", "recorded");
        return;
      }
      if (op === "/hardware") {
        if (!SPACE_HARDWARE.includes(body.hardware)) return refuse("unknown Space hardware", "bad_hardware");
        if (body.hardware === sp.hardware) return refuse(`the Space already runs on ${body.hardware}`, "no_changes");
        const from = sp.hardware;
        sp.hardware = body.hardware;
        sp.events.push(`hardware:${body.hardware}`);
        record("space_hardware", "recorded", { from, to: body.hardware });
        return;
      }
      if (op === "/sleep-time") {
        if (!SLEEP_CHOICES.includes(body.seconds)) return refuse("choose one of the offered sleep times", "bad_sleep_time");
        sp.sleep_time = body.seconds;
        sp.events.push(`sleep:${body.seconds}`);
        record("space_sleep_time", "recorded", { to: body.seconds });
        return;
      }
      auraError(response, 404, "not_found", "no such route");
      return;
    }

    // -- Railway (stage 2) --------------------------------------------------------------------
    if (path.startsWith("/api/v3/admin/control/railway")) {
      if (!control.platforms.railway) {
        auraError(response, 404, "not_found", "railway is not connected; connect it in Settings");
        return;
      }
      const rw = control.railway;
      const refuse = (message, reason) =>
        auraError(response, 422, "validation_error", message, false, { reason });
      const openTarget = (id) => control.changes.some((c) => c.target === id && c.status === "watching");
      if (method === "GET" && path === "/api/v3/admin/control/railway") {
        json(response, 200, {
          project: { id: "proj-1", name: "aura" },
          environment: { id: "env-1", name: "production" },
          services: Object.entries(rw.services).map(([id, svc]) => ({
            service_id: id, name: svc.name, latest_deployment_id: svc.deployments[0]?.deployment_id ?? null,
            latest_status: svc.deployments[0]?.status ?? null, latest_at: svc.deployments[0]?.created_at ?? null,
            healthcheck_path: svc.healthcheck, is_gateway: id === "svc-gw", change_in_progress: openTarget(id),
          })),
        });
        return;
      }
      const m = path.match(/^\/api\/v3\/admin\/control\/railway\/services\/([^/]+)(\/.*)$/);
      const svc = m && rw.services[m[1]];
      if (!m || !svc) {
        auraError(response, 404, "not_found", "this environment has no such Railway service");
        return;
      }
      const [, id, rest] = m;
      if (method === "GET" && rest === "/variables") {
        json(response, 200, {
          variables: Object.keys(svc.vars).sort().map((name) => {
            const value = svc.vars[name];
            const secret = isSecret(name, value);
            return { name, secret, value: secret ? null : value, reference: value.includes("${{"),
              protected: PROTECTED.has(name), provided: name.startsWith("RAILWAY_") };
          }),
        });
        return;
      }
      if (method === "GET" && rest === "/deployments") {
        json(response, 200, { deployments: svc.deployments });
        return;
      }
      const logs = rest.match(/^\/deployments\/([^/]+)\/logs$/);
      if (method === "GET" && logs) {
        const kind = new URL(request.url, "http://mock").searchParams.get("kind") || "deploy";
        const secrets = Object.entries(svc.vars).filter(([k, v]) => isSecret(k, v)).map(([, v]) => v);
        const lines = (rw.logs[`${kind}:${logs[1]}`] || []).map((l) => ({
          ...l, message: secrets.reduce((text, v) => text.split(v).join("[redacted]"), l.message),
        }));
        json(response, 200, { lines });
        return;
      }
      // What the engine checks before anything is written (control/railway.py `_check`).
      const check = (changes) => {
        const names = Object.keys(changes || {});
        if (!names.length) return refuse("there is nothing to change", "no_changes");
        const clean = {};
        for (const name of names) {
          const value = changes[name];
          if (PROTECTED.has(name)) return refuse(`${name} can only be changed in the Railway dashboard`, "protected_variable");
          if (name.startsWith("RAILWAY_")) return refuse(`${name} is provided by Railway`, "provided_variable");
          if (value !== null && value.includes("${{")) return refuse("references are set in the Railway dashboard", "reference_not_supported");
          if (value === null && !(name in svc.vars)) continue;
          if (value !== null && svc.vars[name] === value) continue;
          clean[name] = value;
        }
        if (!Object.keys(clean).length) return refuse("every value is already what you asked for", "no_changes");
        const runsAura = Object.keys(svc.vars).some((k) => k.startsWith("AURA_"));
        if (runsAura && !svc.healthcheck) return refuse(`${svc.name} has no health-check path`, "healthcheck_not_configured");
        const topK = clean.AURA_KNOWLEDGE_TOP_K;
        if (runsAura && topK !== undefined && topK !== null && Number(topK) > 50) {
          return refuse("the gateway would not start with this change: AURA_KNOWLEDGE_TOP_K must be <= 50", "settings_invalid");
        }
        return { clean, runsAura };
      };
      if (method === "POST" && rest === "/variables/validate") {
        const body = await readBody(request);
        const ok = check(body.changes);
        if (!ok) return;
        json(response, 200, { ok: true, settings_checked: ok.runsAura, variables: Object.keys(ok.clean).map((name) => ({ name })) });
        return;
      }
      if (method !== "POST") {
        auraError(response, 404, "not_found", "no such route");
        return;
      }
      if (!requireGrant()) return;
      const body = await readBody(request);
      if ((body.confirm || "") !== svc.name) {
        refuse(`type '${svc.name}' to confirm`, "confirmation_required");
        return;
      }
      const record = (action, status, detail, deploymentId = null) => {
        const change = {
          change_id: `chg_${control.changes.length + 1}`, actor: who.email, platform: "railway", target: id, action,
          status, detail: { service: svc.name, ...detail }, deployment_id: deploymentId, previous_deployment_id: null, reason: "",
          created_at: new Date(now).toISOString(), updated_at: new Date(now).toISOString(),
        };
        control.changes.unshift(change);
        json(response, 200, change);
      };
      const deploy = () => {
        const deploymentId = `dep-${++rw.seq}`;
        svc.deployments.unshift({ deployment_id: deploymentId, status: "DEPLOYING", created_at: new Date(now).toISOString(),
          can_rollback: true, can_redeploy: true, commit: "85258222c84c", message: "redeploy" });
        return deploymentId;
      };
      if (rest === "/variables") {
        if (openTarget(id)) return refuse(`a change to ${svc.name} is still being watched`, "change_in_progress");
        const ok = check(body.changes);
        if (!ok) return;
        for (const [name, value] of Object.entries(ok.clean)) {
          if (value === null) delete svc.vars[name];
          else svc.vars[name] = value;
        }
        rw.applied.push(Object.keys(ok.clean));
        record("set_variables", "watching", {
          variables: Object.entries(ok.clean).map(([name, value]) => ({ name, secret: isSecret(name, value), deleted: value === null })),
        }, deploy());
        return;
      }
      if (rest === "/redeploy") {
        if (openTarget(id)) return refuse(`a change to ${svc.name} is still being watched`, "change_in_progress");
        record("redeploy", "watching", {}, deploy());
        return;
      }
      if (rest === "/restart") {
        rw.restarts.push(svc.deployments[0].deployment_id);
        record("restart", "recorded", { deployment_id: svc.deployments[0].deployment_id });
        return;
      }
      if (rest === "/rollback") {
        if (!svc.deployments.some((d) => d.deployment_id === body.deployment_id)) {
          auraError(response, 404, "not_found", "that deployment is not one of this service's last 50");
          return;
        }
        record("rollback", "recorded", { to_deployment_id: body.deployment_id }, deploy());
        return;
      }
      auraError(response, 404, "not_found", "no such route");
      return;
    }
  }

  if (method === "GET" && path === "/api/v3/admin/status") {
    if (!coreGate(response, who, "Admin")) return;
    json(response, 200, {
      health: { healthy: true, environment: "local", index: "aura-knowledge__v1__hash__32" },
      providers: [
        {
          provider: "echo",
          state: "closed",
          healthy: true,
          inflight: 0,
          requests: 4,
          failures: 0,
          failure_rate: 0,
          latency_ms: 12,
          ttft_ms: 8,
          circuit_opens: 0,
        },
      ],
      prompts: [
        {
          id: "system.orchestrator",
          versions: ["1.0.0", "1.1.0"],
          active: "1.1.0",
          pinned: state.promptPin,
          checksum: "abc",
        },
      ],
      tools: [
        { name: "web_search", description: "Search the web.", category: "retrieval", sensitivity: "PUBLIC",
          side_effecting: false, requires_confirmation: false, required_capability: null, timeout_s: 15, version: "1" },
        { name: "create_task", description: "Create a task.", category: "productivity", sensitivity: "INTERNAL",
          side_effecting: true, requires_confirmation: false, required_capability: "tasks", timeout_s: 15, version: "1" },
        { name: "delete_note", description: "Erase a note.", category: "productivity", sensitivity: "INTERNAL",
          side_effecting: true, requires_confirmation: true, required_capability: "notes", timeout_s: 15, version: "1" },
      ],
      tool_groups: [
        { condition: "AURA_WEB_SEARCH_URL", registered: [], unregistered: ["web_search"], enabled: false },
        { condition: "AURA_TASKS_ENABLED", registered: ["create_task"], unregistered: [], enabled: true },
      ],
      settings: { security: { allow_mock_auth: true } },
      learning: { total_records: 3 },
      refresh: null,
      providers_scope: "worker",
      worker_pid: 4242,
    });
    return;
  }

  if (method === "POST" && path === "/api/v3/admin/providers/echo/reset-circuit") {
    if (!coreGate(response, who, "Admin")) return;
    json(response, 200, {
      reset: "echo",
      scope: "worker",
      worker_pid: 4242,
      note: "Other gateway workers keep their own breaker state.",
    });
    return;
  }

  if (method === "POST" && path === "/api/v3/admin/prompts/system.orchestrator/pin") {
    if (!coreGate(response, who, "Admin")) return;
    const body = await readBody(request);
    if (typeof body.version !== "string") {
      json(response, 422, {
        detail: [{ type: "missing", loc: ["body", "version"], msg: "Field required", input: body }],
      });
      return;
    }
    state.promptPin = body.version;
    json(response, 200, { pinned: `system.orchestrator@${body.version}`, shared: true, propagation_s: 5 });
    return;
  }

  // Releases a pin (sibling backend change): 200, or 404 for an unknown template.
  const unpin = path.match(/^\/api\/v3\/admin\/prompts\/([^/]+)\/pin$/);
  if (method === "DELETE" && unpin) {
    if (!coreGate(response, who, "Admin")) return;
    if (unpin[1] !== "system.orchestrator") {
      auraError(response, 404, "not_found", `unknown prompt template ${unpin[1]}`);
      return;
    }
    state.promptPin = null;
    json(response, 200, { unpinned: unpin[1], shared: true, propagation_s: 5 });
    return;
  }

  if (method === "GET" && path === "/api/v3/admin/models") {
    if (!coreGate(response, who, "Admin")) return;
    json(response, 200, { models: [] });
    return;
  }

  if (method === "GET" && path === "/api/v3/admin/local-models") {
    if (!coreGate(response, who, "Admin")) return;
    json(response, 200, { available: true, models: state.localModels });
    return;
  }

  if (method === "POST" && path === "/api/v3/admin/local-models/pull") {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const body = await readBody(request);
    const result = { pulled: body.name, progress: {} };
    if (url.searchParams.get("background") === "true") {
      json(response, 202, { operation: startOperation("local_model_pull", body.name, result) });
      return;
    }
    json(response, 200, result);
    return;
  }

  // aura_core/api/admin.py + admin_operations.py (audit A6): a background operation's state.
  if (method === "POST" && path === "/api/v3/admin/index/rebuild") {
    if (!coreGate(response, who, "Admin")) return;
    const result = { index: "aura_chunks__mock__v2", documents: 3, chunks: 9, failures: 0, promoted: true, gate_failures: [], measurements: {} };
    if (url.searchParams.get("background") === "true") {
      json(response, 202, { operation: startOperation("index_rebuild", "aura_chunks__mock__v2", result) });
      return;
    }
    json(response, 200, result);
    return;
  }

  const operationPath = path.match(/^\/api\/v3\/admin\/operations\/([^/]+)$/);
  if (method === "GET" && operationPath) {
    if (!coreGate(response, who, "Admin")) return;
    const operation = state.operations[decodeURIComponent(operationPath[1])];
    if (!operation) {
      auraError(response, 404, "not_found", "no such operation");
      return;
    }
    state.operationPolls += 1;
    json(response, 200, { operation });
    return;
  }

  // `{name:path}` on the real route: the name may contain '/'.
  if (method === "DELETE" && path.startsWith("/api/v3/admin/local-models/")) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const name = path.slice("/api/v3/admin/local-models/".length);
    state.localModelDeletes.push(rawPath);
    const before = state.localModels.length;
    state.localModels = state.localModels.filter((row) => row.name !== name);
    json(response, 200, { deleted: state.localModels.length < before });
    return;
  }

  if (method === "GET" && path === "/api/v3/admin/sources") {
    if (!coreGate(response, who, "Admin")) return;
    json(response, 200, { sources: state.sources });
    return;
  }

  if (method === "GET" && path === "/api/v3/admin/indexes") {
    if (!coreGate(response, who, "Admin")) return;
    json(response, 200, { indexes: [] });
    return;
  }

  // The Knowledge page also reads the latest triggered refresh; none has run in the mock.
  if (method === "GET" && path === "/api/v3/admin/refresh/latest") {
    if (!coreGate(response, who, "Admin")) return;
    json(response, 200, { report: null, run: null });
    return;
  }

  // aura_core/api/admin.py: a source with live documents is not deleted until the caller says
  // what happens to them (?documents=retire|keep); otherwise 409.
  const sourceDocs = path.match(/^\/api\/v3\/admin\/sources\/([^/]+)\/documents$/);
  if (method === "GET" && sourceDocs) {
    if (!coreGate(response, who, "Admin")) return;
    const sourceId = decodeURIComponent(sourceDocs[1]);
    const listed = state.ops.documents[sourceId];
    json(response, 200, {
      source_id: sourceId, count: listed ? listed.length : (state.sourceDocumentCounts[sourceId] ?? 0), documents: listed ?? [],
    });
    return;
  }
  const sourceRow = path.match(/^\/api\/v3\/admin\/sources\/([^/]+)$/);
  if (method === "DELETE" && sourceRow) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const id = decodeURIComponent(sourceRow[1]);
    const choice = url.searchParams.get("documents");
    if ((state.sourceDocumentCounts[id] ?? 0) > 0 && choice !== "retire" && choice !== "keep") {
      auraError(response, 409, "conflict", "say whether to retire or keep its documents", false);
      return;
    }
    state.sourceDeletes.push(`${path}${url.search}`);
    state.sources = state.sources.filter((row) => row.id !== id);
    json(response, 200, { deleted: id, documents: choice ?? "none" });
    return;
  }

  if (method === "PATCH" && path.startsWith("/api/v3/admin/sources/")) {
    if (!coreGate(response, who, "Admin")) return;
    const id = path.slice("/api/v3/admin/sources/".length);
    const body = await readBody(request);
    if (id === "flaky") {
      auraError(response, 503, "store_unavailable", "the source registry is unavailable", true);
      return;
    }
    const source = state.sources.find((row) => row.id === id);
    if (source) {
      source.enabled = Boolean(body.enabled);
    }
    json(response, 200, { source: source ?? { id } });
    return;
  }

  // aura_core/api/admin_companies.py: Super Admin only; a company is {slug, name, state}.
  if (path === "/api/v3/admin/companies" || path.startsWith("/api/v3/admin/companies/")) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const book = state.companies;
    const parts = path.slice("/api/v3/admin/companies".length).split("/").filter(Boolean);
    if (parts.length === 0 && method === "GET") {
      json(response, 200, { companies: book.companies.map((row) => systemView(book, row)) });
      return;
    }
    if (parts.length === 0 && method === "POST") {
      const body = await readBody(request);
      if (typeof body.slug !== "string" || !COMPANY_SLUG.test(body.slug) || typeof body.name !== "string" || !body.name.trim()) {
        auraError(response, 422, "validation_error", "slug must match ^[a-z][a-z0-9_-]{0,31}$ and name is required");
        return;
      }
      if (book.companies.some((row) => row.slug === body.slug)) {
        auraError(response, 409, "conflict", `company ${body.slug} already exists`);
        return;
      }
      const company = { id: body.slug, slug: body.slug, name: body.name.trim(), state: "active", tag: "newtag", created_by: who.email, created_at: new Date().toISOString() };
      book.companies.push(company);
      book.members[company.slug] = [];
      book.writes.push(`POST companies/${company.slug}`);
      json(response, 201, { company: systemView(book, company) });
      return;
    }
    const company = book.companies.find((row) => row.slug === parts[0]);
    if (!company) {
      auraError(response, 404, "not_found", `no company ${parts[0]}`);
      return;
    }
    if (parts.length === 1 && method === "PATCH") {
      const body = await readBody(request);
      if (body.state !== undefined && !["active", "disabled"].includes(body.state)) {
        auraError(response, 422, "validation_error", "state must be active or disabled");
        return;
      }
      if (typeof body.state === "string") company.state = body.state;
      if (typeof body.name === "string" && body.name.trim()) company.name = body.name.trim();
      book.writes.push(`PATCH companies/${company.slug} ${JSON.stringify(body)}`);
      json(response, 200, { company: systemView(book, company) });
      return;
    }
    // ADR-096: questions from the company's own apps. Its keys are kept with the companies, so the
    // service-keys spec, which resets its own list, never sees them.
    if (parts[1] === "ask" && parts.length === 2 && method === "GET") {
      json(response, 200, { used: 14, allowed: 100, per_person: 20, resets_at: "2027-01-03T00:00:00+02:00",
        keys: book.keys.filter((key) => key.company === company.slug && !key.revoked_at) });
      return;
    }
    // ADR-094: who a change would let in and shut out, and the change itself, which carries `seen` back.
    if (parts[1] === "team") {
      const body = method === "PUT" ? await readBody(request) : {};
      const workspaceId = (method === "GET" ? url.searchParams.get("workspace_id") : body.workspace_id) || null;
      const access = (method === "GET" ? url.searchParams.get("access") : body.access) || "admins";
      if (workspaceId && !book.teams.some((t) => t.workspace_id === workspaceId)) {
        auraError(response, 404, "not_found", "team not found");
        return;
      }
      const change = accessChange(book, company, workspaceId, access);
      if (parts[2] === "preview" && method === "GET") {
        json(response, 200, change);
        return;
      }
      const seen = method === "DELETE" ? url.searchParams.get("seen") : body.seen;
      if (seen !== change.seen) {
        json(response, 409, { error: "conflict", message: "who can use this company changed since you looked; look again",
          retryable: false, details: { reason: "people_changed", company: company.slug } });
        return;
      }
      company.workspace_id = workspaceId;
      company.team_access = access;
      book.writes.push(workspaceId ? `PUT ${company.slug}/team ${workspaceId} ${access}` : `DELETE ${company.slug}/team`);
      json(response, 200, { company: company.slug, workspace_id: workspaceId, access });
      return;
    }
    if (parts[1] === "members") {
      const list = book.members[company.slug] ?? (book.members[company.slug] = []);
      if (parts.length === 2 && method === "GET") {
        json(response, 200, { members: list });
        return;
      }
      const email = parts[2] ? parts[2].toLowerCase() : "";
      if (parts.length === 3 && method === "PUT" && company.workspace_id) {
        auraError(response, 409, "conflict", "this company's people are its team's; invite them to the team");
        return;
      }
      if (parts.length === 3 && method === "PUT") {
        let member = list.find((row) => row.email === email);
        if (!member) {
          member = { email, added_by: who.email, added_at: new Date().toISOString() };
          list.push(member);
        }
        book.writes.push(`PUT ${company.slug}/members/${email}`);
        json(response, 200, { member });
        return;
      }
      if (parts.length === 3 && method === "DELETE") {
        book.members[company.slug] = list.filter((row) => row.email !== email);
        book.writes.push(`DELETE ${company.slug}/members/${email}`);
        response.writeHead(204);
        response.end();
        return;
      }
    }
  }

  // aura_core/api/admin_teams.py (ADR-094), and POST in api/admin_platform.py, which finds the Owner.
  if (path === "/api/v3/admin/teams" || path.startsWith("/api/v3/admin/teams/")) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const book = state.companies;
    const id = decodeURIComponent(path.slice("/api/v3/admin/teams/".length));
    if (method === "POST" && !id) {
      const body = await readBody(request);
      const email = String(body.owner_email || "").trim().toLowerCase();
      if (!state.users.people.some((row) => row.email === email)) {
        json(response, 404, { detail: "no user with that email -- they must sign in once first" });
        return;
      }
      const made = team(`ws-new${book.teams.length}`, body.name.trim(), "free", 3, 0, [[email, "owner"]]);
      book.teams.unshift(made);
      book.writes.push(`POST teams ${made.name} ${email}`);
      json(response, 201, { workspace_id: made.workspace_id, name: made.name, owner_email: email });
      return;
    }
    if (method === "GET" && !id) {
      const wanted = (url.searchParams.get("search") || "").toLowerCase();
      const rows = book.teams.map((t) => teamRow(book, t)).filter((row) => `${row.name} ${row.owner_email}`.toLowerCase().includes(wanted));
      json(response, 200, { teams: rows, next: null });
      return;
    }
    const found = book.teams.find((t) => t.workspace_id === id);
    if (method === "GET" && found) {
      const row = teamRow(book, found);
      json(response, 200, { team: row, seats: found.seats, storage_used: 44040192, storage_allowed: 5368709120,
        plans: PLAN_CATALOGUE.filter((p) => p.workspace_kinds.includes("team")),
        members: found.people.map((p) => ({ ...p, may_use_system: row.system ? row.system.access === "everyone" || p.role !== "member" : null })) });
      return;
    }
    auraError(response, 404, "not_found", "team not found");
    return;
  }

  // The Sources tab of Companies, per connected system (/admin/blueprint/{company}/...).
  const scoped = path.match(/^\/api\/v3\/admin\/blueprint\/([^/]+)\/(.+)$/);
  if (method === "GET" && scoped) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const [, slug, rest] = scoped;
    if (!state.companies.companies.some((row) => row.slug === slug)) {
      auraError(response, 404, "not_found", `no company ${slug}`);
      return;
    }
    if (rest === "connectors") {
      json(response, 200, { connectors: COMPANY_CONNECTORS[slug] ?? [] });
      return;
    }
    if (rest === "adaptation/overview") {
      // velvet has its first snapshot and nothing built from it yet; p0 has neither.
      const twin = slug === "velvet" ? { version: 1, created_at: "2027-01-02T01:47:20Z", counts: {} } : null;
      json(response, 200, { active: null, latest_twin: twin, drift: { interval_s: 0, open: 0, paused_tools: 0 }, jobs: [] });
      return;
    }
    if (rest === "blueprints" || rest === "blueprints/active") {
      json(response, 200, rest === "blueprints" ? { blueprints: [] } : { active: null, healthy: true, state: "core_only" });
      return;
    }
    if (rest === "adaptation/drift") {
      json(response, 200, { findings: [] });
      return;
    }
    if (rest === "approvals") {
      json(response, 200, { approvals: [] });
      return;
    }
  }

  if (method === "GET" && path === "/api/v3/admin/approvals") {
    if (!coreGate(response, who, "Admin")) return;
    const status = url.searchParams.get("status");
    const kind = url.searchParams.get("kind");
    json(response, 200, {
      approvals: state.approvals.filter(
        (row) => (!status || row.status === status) && (!kind || row.kind === kind),
      ),
    });
    return;
  }

  const decide = path.match(/^\/api\/v3\/admin\/approvals\/([^/]+)\/decide$/);
  if (method === "POST" && decide) {
    if (!coreGate(response, who, "Admin")) return;
    const row = state.approvals.find((item) => item.id === decide[1]);
    if (!row) {
      auraError(response, 404, "not_found", `no approval ${decide[1]}`);
      return;
    }
    if (SUPER_ADMIN_APPROVAL_KINDS.has(row.kind) && !coreGate(response, who, "SuperAdmin")) return;
    const body = await readBody(request);
    if (row.status !== "pending") {
      auraError(response, 409, "conflict", `approval ${row.id} is already ${row.status}`);
      return;
    }
    row.status = body.approved ? "approved" : "rejected";
    row.decided_by = who.email;
    // admin.py's ApprovalDecideRequest: `note` is optional and defaults to "".
    row.note = typeof body.note === "string" ? body.note : "";
    state.approvalDecisions.push({ id: row.id, approved: Boolean(body.approved), note: body.note });
    json(response, 200, { approval: row });
    return;
  }

  // aura_core/api/admin_service_keys.py (ADR-029): all three Super Admin. The token is in the answer
  // to POST once and nowhere else; the list carries neither it nor the digest.
  if (path === "/api/v3/admin/service-keys" && (method === "GET" || method === "POST")) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    if (method === "GET") {
      json(response, 200, { keys: state.ops.serviceKeys });
      return;
    }
    const body = await readBody(request);
    state.ops.issueHeaders.push(request.headers["idempotency-key"] ?? null);
    const allowedFields = new Set(["name", "routes", "rate_per_minute"]);
    const extra = Object.keys(body).filter((field) => !allowedFields.has(field));
    if (extra.length) {
      json(response, 422, { detail: extra.map((field) => ({ type: "extra_forbidden", loc: ["body", field], msg: "Extra inputs are not permitted" })) });
      return;
    }
    const rate = body.rate_per_minute ?? 10;
    if (typeof body.name !== "string" || body.name.length < 2 || body.name.length > 48) {
      json(response, 422, { detail: [{ type: "string_too_short", loc: ["body", "name"], msg: "String should have at least 2 characters" }] });
      return;
    }
    if (!Number.isInteger(rate) || rate < 1 || rate > 600) {
      json(response, 422, { detail: [{ type: "less_than_equal", loc: ["body", "rate_per_minute"], msg: "Input should be less than or equal to 600" }] });
      return;
    }
    const routes = body.routes ?? ["POST /api/v3/chat"];
    if (!Array.isArray(routes) || routes.length < 1 || routes.length > 8) {
      json(response, 422, { detail: [{ type: "too_short", loc: ["body", "routes"], msg: "List should have at least 1 item" }] });
      return;
    }
    const asks = routes.length === 1 ? /^POST \/api\/v3\/blueprint\/([^/]+)\/ask$/.exec(routes[0]) : null;
    if (asks && !state.companies.companies.some((row) => row.slug === asks[1])) {
      auraError(response, 404, "not_found", `no company ${asks[1]}`);
      return;
    }
    const unknown = asks ? [] : routes.filter((route) => !SERVICE_ROUTES.includes(route));
    if (unknown.length) {
      auraError(response, 422, "validation_error", "routes outside the service allowlist", false, { routes: unknown, allowed: SERVICE_ROUTES });
      return;
    }
    if (!/^[a-z][a-z0-9-]{1,47}$/.test(body.name)) {
      auraError(response, 422, "validation_error", "a service name is a lower-case slug of 2-48 characters, starting with a letter", false, { name: body.name });
      return;
    }
    const keyId = Array.from({ length: 16 }, () => Math.floor(Math.random() * 16).toString(16)).join("");
    const secret = Buffer.from(Array.from({ length: 32 }, () => Math.floor(Math.random() * 256))).toString("base64url");
    const token = `aurask_${keyId}_${secret}`;
    const key = {
      key_id: keyId, name: body.name, principal: `service:${body.name}`, routes: [...new Set(routes)].sort(), company: asks?.[1] ?? null,
      rate_per_minute: rate, created_at: new Date().toISOString(), created_by: who.email, revoked_at: null, revoked_by: null,
    };
    if (asks) {
      state.companies.keys.push(key);
      state.companies.writes.push(`POST service-keys ${key.name} ${key.rate_per_minute} ${key.routes}`);
    } else state.ops.serviceKeys.push(key);
    state.ops.issuedTokens.push(token);
    response.writeHead(201, { "content-type": "application/json", "cache-control": "no-store" });
    response.end(JSON.stringify({ key, token, note: "Store this token now. It is not stored by AURA and cannot be shown again." }));
    return;
  }
  const revokeKey = path.match(/^\/api\/v3\/admin\/service-keys\/([^/]+)\/revoke$/);
  if (method === "POST" && revokeKey) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const key = [...state.ops.serviceKeys, ...state.companies.keys].find((row) => row.key_id === revokeKey[1]);
    if (!key) {
      auraError(response, 404, "not_found", `no service key '${revokeKey[1]}'`);
      return;
    }
    if (!key.revoked_at) Object.assign(key, { revoked_at: new Date().toISOString(), revoked_by: who.email });
    json(response, 200, { key });
    return;
  }

  // aura_core/api/admin.py force_all_sources (ADR-078): Super Admin, a reason of 3 to 500
  // characters. Forces every global source the licence checks keep out, approves one whose
  // licence is already allowed, and leaves taken-down, per-user and ingestible ones alone. The
  // older mock rows with no provenance at all ("docs", "flaky", ...) are left out of it, so the
  // specs that use them in parallel never see them change.
  if (method === "POST" && path === "/api/v3/admin/sources/force-all") {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const body = await readBody(request);
    const reason = String(body.force_reason || "").trim();
    if (reason.length < 3 || reason.length > 500) {
      auraError(response, 422, "validation_error", "force_reason must be 3 to 500 characters");
      return;
    }
    state.ops.forceAlls.push(body);
    const forced = [];
    const approved = [];
    const left = [];
    for (const source of [...state.sources].sort((a, b) => a.id.localeCompare(b.id))) {
      if (source.license_status === undefined) continue;
      if (source.owner) left.push({ id: source.id, why: "per_user_source" });
      else if (source.license_status === "restricted") left.push({ id: source.id, why: "taken_down" });
      else if (["approved", "overridden"].includes(source.license_status)) left.push({ id: source.id, why: "already_in" });
      else if (source.license_spdx && ALLOWED_LICENCES.includes(source.license_spdx.toLowerCase())) {
        source.license_status = "approved";
        source.ingestible = source.enabled;
        approved.push(source.id);
      } else {
        source.license_status = "overridden";
        source.license_override = {
          by: "root@aura.local", by_user_id: "root", at: new Date().toISOString(), reason,
          skipped_checks: [source.license_spdx ? "licence_not_on_allow_list" : "licence_not_stated"],
          license_spdx: source.license_spdx || null,
        };
        source.ingestible = source.enabled;
        forced.push(source.id);
      }
    }
    json(response, 200, { forced, approved, left });
    return;
  }

  // aura_core/api/admin.py update_source_provenance: Super Admin. A licence off the allow-list is
  // refused with the list; a restricted source stays restricted unless `restricted: false` says so.
  const provenance = path.match(/^\/api\/v3\/admin\/sources\/([^/]+)\/provenance$/);
  if (method === "PUT" && provenance) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const source = state.sources.find((row) => row.id === decodeURIComponent(provenance[1]));
    if (!source) {
      auraError(response, 404, "not_found", `unknown source '${provenance[1]}'`);
      return;
    }
    const body = await readBody(request);
    state.ops.provenanceWrites.push(body);
    const checked = (spdx) => {
      if (!spdx || !spdx.trim()) return "unknown";
      if (!ALLOWED_LICENCES.includes(spdx.trim().toLowerCase())) {
        const error = new Error("this licence is not accepted for the global corpus");
        error.details = { license_spdx: spdx, allowed: ALLOWED_LICENCES };
        throw error;
      }
      return "approved";
    };
    try {
      let status = null;
      // ADR-078: a forced update needs a reason and skips the licence checks; a takedown is still
      // lifted only with restricted: false.
      if (body.force === true) {
        const reason = String(body.force_reason || "").trim();
        if (reason.length < 3) throw new Error("a forced add needs force_reason: say why the licence checks are skipped");
        if (body.restricted === true) throw new Error("force and restricted=true contradict each other");
        if (source.license_status === "restricted" && body.restricted !== false) {
          throw new Error("this source was taken down; send restricted=false with force to bring it back");
        }
        const spdx = typeof body.license_spdx === "string" ? body.license_spdx.trim() : source.license_spdx;
        const skipped = !spdx ? ["licence_not_stated"]
          : ALLOWED_LICENCES.includes(spdx.toLowerCase()) ? [] : ["licence_not_on_allow_list"];
        status = skipped.length ? "overridden" : "approved";
        source.license_override = skipped.length ? {
          by: "root@aura.local", by_user_id: "root", at: new Date().toISOString(), reason,
          skipped_checks: skipped, license_spdx: spdx || null,
        } : source.license_override;
      } else if (body.restricted === true) status = "restricted";
      else if (body.license_spdx !== undefined && body.license_spdx !== null) {
        status = source.license_status === "restricted" && body.restricted !== false ? null : checked(body.license_spdx);
      } else if (body.restricted === false) status = checked(source.license_spdx);
      for (const field of ["name", "publisher", "language", "license_spdx", "attribution"]) {
        if (typeof body[field] === "string") source[field] = body[field].trim();
      }
      if (Array.isArray(body.domains)) source.domains = body.domains.map((d) => String(d).trim().toLowerCase()).filter(Boolean);
      if (status) source.license_status = status;
      if (source.license_status !== "overridden") source.license_override = null;
      source.ingestible = ["approved", "overridden"].includes(source.license_status) && source.enabled;
    } catch (err) {
      auraError(response, 422, "validation_error", err.message, false, err.details);
      return;
    }
    json(response, 200, { source });
    return;
  }

  // aura_core/api/admin.py takedown_source: Super Admin, a reason of 3 to 500 characters, global
  // sources only. The source stays listed as restricted and disabled; "stubborn-feed" retires only
  // some of its documents, as a store failure would.
  const takedown = path.match(/^\/api\/v3\/admin\/sources\/([^/]+)\/takedown$/);
  if (method === "POST" && takedown) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const id = decodeURIComponent(takedown[1]);
    const body = await readBody(request);
    if (typeof body.reason !== "string" || body.reason.length < 3 || body.reason.length > 500) {
      json(response, 422, { detail: [{ type: "string_too_short", loc: ["body", "reason"], msg: "String should have at least 3 characters" }] });
      return;
    }
    const source = state.sources.find((row) => row.id === id);
    if (!source) {
      auraError(response, 404, "not_found", `unknown source '${id}'`);
      return;
    }
    state.ops.takedowns.push({ id, reason: body.reason, idempotency_key: request.headers["idempotency-key"] ?? null });
    Object.assign(source, { license_status: "restricted", enabled: false, ingestible: false });
    const retirement = id === "stubborn-feed"
      ? { source_id: id, matched: 5, retired: 3, chunks_removed: 9, failed: ["stubborn-feed:d4", "stubborn-feed:d5"], complete: false }
      : { source_id: id, matched: 4, retired: 4, chunks_removed: 12, failed: [], complete: true };
    if (retirement.complete) {
      state.sourceDocumentCounts[id] = 0;
      if (state.ops.documents[id]) state.ops.documents[id] = [];
    }
    json(response, 200, { source, retirement });
    return;
  }

  // aura_core/api/admin.py set_source_topics: Super Admin; an empty list puts the defaults back.
  const topics = path.match(/^\/api\/v3\/admin\/sources\/([^/]+)\/topics$/);
  if (method === "PUT" && topics) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const source = state.sources.find((row) => row.id === decodeURIComponent(topics[1]));
    const body = await readBody(request);
    if (!source?.topics) {
      auraError(response, 422, "validation_error", "only a Wikipedia source with no article, category or search reads topics");
      return;
    }
    state.ops.topicWrites.push(body.topics);
    source.topics = body.topics.length ? body.topics : [...DEFAULT_WIKI_TOPICS];
    json(response, 200, { source });
    return;
  }

  // aura_core/api/admin.py held_back / allow_held_article / remove_held_article: reading is Admin,
  // deciding is Super Admin, and only a stored article can be removed.
  if (method === "GET" && path === "/api/v3/admin/knowledge/held-back") {
    if (!coreGate(response, who, "Admin")) return;
    json(response, 200, {
      articles: state.ops.heldArticles.filter((row) => !row.allowed), allowed: state.ops.heldArticles.filter((row) => row.allowed),
    });
    return;
  }
  const heldAction = path.match(/^\/api\/v3\/admin\/knowledge\/held-back\/(allow|remove)$/);
  if (method === "POST" && heldAction) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const body = await readBody(request);
    const article = state.ops.heldArticles.find((row) => row.document_id === body.document_id);
    if (!article || (heldAction[1] === "remove" && !article.stored)) {
      auraError(response, 404, "not_found", "that article is not in the public library");
      return;
    }
    if (heldAction[1] === "allow") {
      article.allowed = body.allowed !== false;
      json(response, 200, { document_id: article.document_id, allowed: article.allowed });
    } else {
      state.ops.heldArticles = state.ops.heldArticles.filter((row) => row !== article);
      json(response, 200, { document_id: article.document_id, removed: true });
    }
    return;
  }

  // aura_core/api/admin.py admin_pin_cag / admin_unpin_cag: Admin. A document under VERIFIED trust
  // may not be pinned globally (CAGEngine.set_pin); an unknown one is a 404.
  const cagPin = path.match(/^\/api\/v3\/admin\/knowledge\/documents\/([^/]+)\/cag-pin$/);
  if (cagPin && (method === "POST" || method === "DELETE")) {
    if (!coreGate(response, who, "Admin")) return;
    const documentId = decodeURIComponent(cagPin[1]);
    const known = Object.values(state.ops.documents).flat().find((doc) => doc.id === documentId);
    if (!known) {
      auraError(response, 404, "not_found", `document '${documentId}' not found`, false, { document_id: documentId });
      return;
    }
    if (method === "POST" && documentId === "handbook:draft") {
      auraError(response, 422, "validation_error", "global CAG pins require VERIFIED or INTERNAL trust", false, { document_id: documentId, trust_tier: 1 });
      return;
    }
    state.ops.pins[documentId] = method === "POST";
    json(response, 200, { document_id: documentId, version: known.version, cag_pinned: method === "POST" });
    return;
  }

  // aura_core/api/admin.py scorecard: Admin. A 30-day window has no turns in the mock, which is the
  // empty state; baselines are the saved suites on disk.
  if (method === "GET" && path === "/api/v3/admin/scorecard") {
    if (!coreGate(response, who, "Admin")) return;
    const hours = Number(url.searchParams.get("hours") || 24);
    const empty = hours >= 720;
    json(response, 200, {
      generated_at: new Date().toISOString(), window_hours: hours,
      turns: empty
        ? { turns: 0, since: new Date().toISOString(), error_rate: null, degraded_rate: null, refusal_rate: null, cache_hit_rate: null,
            p50_latency_ms: null, p95_latency_ms: null, avg_prompt_tokens: null, avg_completion_tokens: null,
            avg_cost_usd: null, tool_success_rate: null, avg_groundedness: null }
        : { turns: hours === 168 ? 1480 : 212, since: new Date().toISOString(), error_rate: 0.0425, degraded_rate: 0.012, refusal_rate: 0.003,
            cache_hit_rate: 0.31, p50_latency_ms: 842.5, p95_latency_ms: 2910.2, avg_prompt_tokens: 1204.3,
            avg_completion_tokens: 233.1, avg_cost_usd: 0.000412, tool_success_rate: 0.97, avg_groundedness: 0.88 },
      retrieval: { retrieval_smoke: { recall_at_5: 0.82, mrr: 0.61 } },
    });
    return;
  }

  // aura_core/api/admin.py model_monitor_report / model_monitor_rebaseline: both Admin.
  if (method === "GET" && path === "/api/v3/admin/model-monitor") {
    if (!coreGate(response, who, "Admin")) return;
    json(response, 200, state.ops.monitor);
    return;
  }
  if (method === "POST" && path === "/api/v3/admin/model-monitor/rebaseline") {
    if (!coreGate(response, who, "Admin")) return;
    const model = url.searchParams.get("model");
    state.ops.rebaselines.push(model);
    const report = state.ops.monitor.report;
    const pinned = report.models_observed.filter((name) => !model || name === model).map((name) => `${name}:p95_latency_ms`);
    report.drift = report.drift.filter((finding) => model && finding.model !== model);
    json(response, 200, { rebaselined: pinned });
    return;
  }

  // aura_core/api/cloud_sessions.py register_cloud_retention_admin: Super Admin. dry_run true is the
  // only value honoured as a request; false means "as the settings say" (deletes only when `deletes`).
  if (method === "GET" && path === "/api/v3/admin/cloud-retention") {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const retention = state.ops.retention;
    const last = retention.runs[retention.runs.length - 1];
    json(response, 200, {
      enabled: retention.enabled, dry_run: retention.dry_run && !retention.deletes, deletes: retention.deletes, retention_days: 30,
      last_started_at: last ? new Date().toISOString() : null, last_finished_at: last ? new Date().toISOString() : null,
      last_summary: last ?? {},
    });
    return;
  }
  if (method === "POST" && path === "/api/v3/admin/cloud-retention/run") {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const body = await readBody(request);
    const retention = state.ops.retention;
    const enforce = retention.deletes && body.dry_run === false;
    const summary = {
      mode: enforce ? "enforce" : "dry_run", cutoff: "2026-11-07T00:00:00+00:00", candidates: 3, more: false,
      deleted: enforce ? 3 : 0, failed: 0, skipped_running: 0, workspace_failed: 0,
    };
    retention.runs.push(summary);
    json(response, 200, summary);
    return;
  }

  // aura_core/api/billing.py run_billing_cycle: Super Admin; 503 billing_unavailable when billing is off.
  if (method === "POST" && path === "/api/v3/admin/billing/run-cycle") {
    if (!coreGate(response, who, "SuperAdmin")) return;
    if (!state.ops.billing.enabled) {
      auraError(response, 503, "billing_unavailable", "billing is not enabled on this deployment");
      return;
    }
    state.ops.billing.cycles.push({ idempotency_key: request.headers["idempotency-key"] ?? null });
    json(response, 200, { renewals: 2, advanced: 1, expired: 1, reconciled: 0, errors: 0 });
    return;
  }

  // aura_core/api/admin_pricing.py (WP-17): SuperAdmin-only, answers the whole Pricing view. The
  // same bounds as the gateway: 1-90% discounts, VAT 0-10000 bp, a sale ending after it starts.
  // An increase for existing subscribers waits 30 days; this mock reports one subscriber told.
  if (path.startsWith("/api/v3/admin/pricing") || /^\/api\/v3\/admin\/workspaces\/[^/]+\/discount$/.test(path)) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    state.pricing ??= {
      plans: { pro: { net: 15000, existingNet: 15000, existingFrom: null, source: "setting" },
               team: { net: 12000, existingNet: 12000, existingFrom: null, source: "setting" } },
      vat: { rate: 1400, existing: 1400, existingFrom: null },
      sales: [], discounts: {}, history: [], keys: [],
    };
    const p = state.pricing;
    const view = (change = null) => ({
      plans: Object.entries(p.plans).map(([plan, v]) => ({
        plan, per_seat: plan === "team", net_piastres: v.net, existing_net_piastres: v.existingNet,
        existing_from: v.existingFrom, source: v.source,
      })),
      vat: { rate_bp: p.vat.rate, existing_rate_bp: p.vat.existing, existing_from: p.vat.existingFrom },
      sales: p.sales, discounts: Object.values(p.discounts), history: [...p.history].reverse(),
      store_reminder: "App Store and Google Play prices are set in their own consoles.", change,
    });
    const now = new Date();
    const later = new Date(now.getTime() + 30 * 86400000).toISOString();
    if (method !== "GET") p.keys.push(request.headers["idempotency-key"] ?? null);
    if (method === "GET" && path === "/api/v3/admin/pricing") return json(response, 200, view());
    const planMatch = path.match(/^\/api\/v3\/admin\/pricing\/plans\/([^/]+)$/);
    if (method === "PUT" && planMatch) {
      const plan = p.plans[decodeURIComponent(planMatch[1])];
      const body = await readBody(request);
      if (!plan) return auraError(response, 422, "validation_error", "that plan is not a paid plan", false);
      if (!Number.isInteger(body.net_piastres) || body.net_piastres < 1) {
        return auraError(response, 422, "validation_error", "a price is a whole number of piastres", false);
      }
      const increase = body.net_piastres > plan.existingNet;
      plan.net = body.net_piastres;
      plan.source = "console";
      if (increase) plan.existingFrom = later;
      else { plan.existingNet = body.net_piastres; plan.existingFrom = null; }
      p.history.push({ kind: "plan", plan: decodeURIComponent(planMatch[1]), value: body.net_piastres,
                       created_at: now.toISOString(), created_by: who.email, existing_from: increase ? later : now.toISOString() });
      return json(response, 200, view({ existing_from: increase ? later : now.toISOString(), subscribers_told: increase ? 1 : 0 }));
    }
    if (method === "PUT" && path === "/api/v3/admin/pricing/vat") {
      const body = await readBody(request);
      if (!Number.isInteger(body.rate_bp) || body.rate_bp < 0 || body.rate_bp > 10000) {
        return auraError(response, 422, "validation_error", "the VAT rate is in basis points", false);
      }
      const increase = body.rate_bp > p.vat.existing;
      p.vat.rate = body.rate_bp;
      if (increase) p.vat.existingFrom = later;
      else { p.vat.existing = body.rate_bp; p.vat.existingFrom = null; }
      p.history.push({ kind: "vat", plan: null, value: body.rate_bp, created_at: now.toISOString(),
                       created_by: who.email, existing_from: increase ? later : now.toISOString() });
      return json(response, 200, view({ existing_from: increase ? later : now.toISOString(), subscribers_told: increase ? 1 : 0 }));
    }
    if (method === "POST" && path === "/api/v3/admin/pricing/sales") {
      const body = await readBody(request);
      if (!Number.isInteger(body.percent) || body.percent < 1 || body.percent > 90) {
        return auraError(response, 422, "validation_error", "a discount is 1 to 90 percent", false);
      }
      if (!(new Date(body.ends_at) > new Date(body.starts_at))) {
        return auraError(response, 422, "validation_error", "a sale must end after it starts", false);
      }
      const running = new Date(body.starts_at) <= now && now < new Date(body.ends_at);
      p.sales.unshift({ id: `sale-${p.sales.length + 1}`, plan: body.plan ?? null, percent: body.percent,
                        starts_at: body.starts_at, ends_at: body.ends_at, state: running ? "running" : "scheduled",
                        created_by: who.email, canceled_at: null });
      return json(response, 200, view());
    }
    const cancel = path.match(/^\/api\/v3\/admin\/pricing\/sales\/([^/]+)\/cancel$/);
    if (method === "POST" && cancel) {
      const sale = p.sales.find((s) => s.id === decodeURIComponent(cancel[1]));
      if (!sale) return auraError(response, 404, "not_found", "no such sale", false);
      if (sale.state === "canceled") return auraError(response, 409, "conflict", "this sale is already canceled", false);
      sale.state = "canceled";
      sale.canceled_at = now.toISOString();
      return json(response, 200, view());
    }
    const discount = path.match(/^\/api\/v3\/admin\/workspaces\/([^/]+)\/discount$/);
    if (discount) {
      const workspaceId = decodeURIComponent(discount[1]);
      if (method === "PUT") {
        const body = await readBody(request);
        if (!Number.isInteger(body.percent) || body.percent < 1 || body.percent > 90) {
          return auraError(response, 422, "validation_error", "a discount is 1 to 90 percent", false);
        }
        p.discounts[workspaceId] = { workspace_id: workspaceId, percent: body.percent, set_at: now.toISOString(),
                                     set_by: who.email, note: body.note ?? "" };
        return json(response, 200, view());
      }
      if (method === "DELETE") {
        if (!p.discounts[workspaceId]) return auraError(response, 404, "not_found", "this workspace has no discount", false);
        delete p.discounts[workspaceId];
        return json(response, 200, view());
      }
    }
    return auraError(response, 405, "method_not_allowed", "not supported", false);
  }

  // aura_core/api/billing.py: both SuperAdmin-only (SaaS P1-F1).
  if (method === "GET" && path === "/api/v3/admin/customers") {
    if (!coreGate(response, who, "SuperAdmin")) return;
    state.customerLists += 1;
    // MOCK_CUSTOMER_PAGE caps the page so "Load more" is exercised with four rows.
    const cap = Number(process.env.MOCK_CUSTOMER_PAGE || 3);
    const limit = Math.max(1, Math.min(Number(url.searchParams.get("limit") || 50), 200, cap));
    const after = url.searchParams.get("after");
    const page = state.customers.filter((row) => !after || row.workspace_id > after).slice(0, limit);
    // As BillingService.customers: a full page always names a cursor, even when nothing follows.
    json(response, 200, {
      customers: page,
      next: page.length === limit ? page[page.length - 1].workspace_id : null,
      plans: SELLABLE_PLANS,
    });
    return;
  }

  // aura_core/api/billing.py (WP-11): SuperAdmin first, then the kill switch (WP-12), as the gateway.
  // MOCK_PAYMENT_PAGE caps both pages at 2 so "Load more" is exercised.
  const paymentsMatch = path.match(/^\/api\/v3\/admin\/customers\/([^/]+)\/payments$/);
  if (method === "GET" && (paymentsMatch || path === "/api/v3/admin/billing/held")) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    if (payments.billingOff) {
      return auraError(response, 503, "billing_unavailable", "billing is not enabled on this deployment", true);
    }
    const cap = Number(process.env.MOCK_PAYMENT_PAGE || 2);
    const limit = Math.max(1, Math.min(Number(url.searchParams.get("limit") || 50), 200, cap));
    const before = url.searchParams.get("before");
    if (paymentsMatch) {
      const workspaceId = decodeURIComponent(paymentsMatch[1]);
      const all = payments.byWorkspace[workspaceId] ?? [];
      let start = 0;
      if (before) {
        start = all.findIndex((p) => p.id === before) + 1;
        if (start === 0) return auraError(response, 422, "validation_error", "before must name a payment of this workspace");
      }
      const page = all.slice(start, start + limit);
      const customer = state.customers.find((row) => row.workspace_id === workspaceId);
      return json(response, 200, {
        workspace_id: workspaceId,
        workspace_name: customer ? customer.workspace_name : null,
        payments: page,
        next: page.length === limit ? page[page.length - 1].id : null,
      });
    }
    const page = payments.held.filter((row) => !before || row.at < before).slice(0, limit);
    const more = payments.held.filter((row) => !before || row.at < before).length > page.length;
    return json(response, 200, { held: page, next: more ? page[page.length - 1].at : null });
  }

  // aura_core/api/billing.py record_offline_payment (SaaS P1-G): SuperAdmin, a step-up grant, and
  // the same validation. The grant is checked first, as the gateway does, so a refusal is never keyed.
  const record = path.match(/^\/api\/v3\/admin\/customers\/([^/]+)\/record-payment$/);
  if (method === "POST" && record) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const grant = request.headers["x-aura-step-up"];
    const found = grant && state.control.grants[grant];
    if (!found || found.sub !== who.uid || found.expires < Date.now()) {
      auraError(response, 403, "authorization_error", "this change needs a fresh sign-in", false, { reason: "step_up_required" });
      return;
    }
    const body = await readBody(request);
    state.recordKeys.push(request.headers["idempotency-key"] ?? null);
    const workspaceId = decodeURIComponent(record[1]);
    const owned = Object.values(state.users.workspaces).flat().find((w) => w.workspace_id === workspaceId);
    const existing = state.customers.find((item) => item.workspace_id === workspaceId);
    const target = owned || (existing && { kind: existing.kind, name: existing.workspace_name });
    const plan = SELLABLE_PLANS.find((p) => p.id === body.plan);
    const today = Date.now();
    const paidOn = Date.parse(`${body.paid_on}T00:00:00Z`);
    if (!target) return auraError(response, 422, "validation_error", "no such workspace");
    if (!plan || !plan.workspace_kinds.includes(target.kind)) return auraError(response, 422, "validation_error", `plan '${body.plan}' is not for a ${target.kind} workspace`);
    if (!Number.isInteger(body.amount_piastres) || body.amount_piastres <= 0) return auraError(response, 422, "validation_error", "the amount must be more than zero");
    if (!["cash", "bank_transfer", "instapay", "vodafone_cash", "other"].includes(body.method)) return auraError(response, 422, "validation_error", "unknown payment method");
    if (!body.reference || !String(body.reference).trim()) return auraError(response, 422, "validation_error", "a reference is needed");
    if (!(paidOn <= today) || paidOn < today - 61 * 86_400_000) return auraError(response, 422, "validation_error", "the payment date must be within the last 60 days");
    if (existing && (existing.provider === "apple" || existing.provider === "google")) return auraError(response, 409, "conflict", "this workspace is subscribed through an app store; cancel it there first");
    const periodEnd = new Date(Date.now() + 30 * 86_400_000).toISOString();
    const last = { id: `pay-${state.recorded.length + 1}`, status: "paid", amount_piastres: body.amount_piastres, method: `OFFLINE:${body.method}`, reference: body.reference, at: new Date(paidOn).toISOString() };
    if (existing) {
      Object.assign(existing, { plan: plan.id, seats: body.seats, status: "active", provider: "manual", period_end: periodEnd, grace_until: null, last_payment: last });
    } else {
      state.customers.push({
        workspace_id: workspaceId, workspace_name: target.name, kind: target.kind, plan: plan.id, seats: body.seats,
        status: "active", provider: "manual", period_end: periodEnd, grace_until: null, last_payment: last,
      });
      state.customers.sort((a, b) => (a.workspace_id < b.workspace_id ? -1 : 1));
    }
    if (owned) Object.assign(owned, { plan: plan.id, seats: body.seats, plan_source: "subscription" });
    state.recorded.push({ workspace_id: workspaceId, ...body });
    json(response, 200, {
      payment_id: last.id, status: "paid", provider: "manual", plan: plan.id, seats: body.seats,
      period_end: periodEnd, receipt: body.email ? "sent" : "no_address",
    });
    return;
  }

  // aura_core/api/billing.py void_offline_payment (SaaS P1-G): SuperAdmin + step-up grant; only the
  // payment holding the current period of a manual subscription; the plan ends.
  const voidMatch = path.match(/^\/api\/v3\/admin\/customers\/([^/]+)\/void-payment$/);
  if (method === "POST" && voidMatch) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const grant = request.headers["x-aura-step-up"];
    const found = grant && state.control.grants[grant];
    if (!found || found.sub !== who.uid || found.expires < Date.now()) {
      auraError(response, 403, "authorization_error", "this change needs a fresh sign-in", false, { reason: "step_up_required" });
      return;
    }
    const body = await readBody(request);
    const workspaceId = decodeURIComponent(voidMatch[1]);
    const row = state.customers.find((item) => item.workspace_id === workspaceId);
    if (!body.reason || !String(body.reason).trim()) return auraError(response, 422, "validation_error", "a reason is needed");
    if (!row || row.provider !== "manual" || !row.last_payment || row.last_payment.id !== body.payment_id) {
      return auraError(response, 409, "conflict", "that is not the offline payment holding the current period");
    }
    Object.assign(row, { status: "expired" });
    row.last_payment = { ...row.last_payment, status: "refunded" };
    state.voided.push({ workspace_id: workspaceId, payment_id: body.payment_id, reason: body.reason });
    json(response, 200, { payment_id: body.payment_id, status: "refunded", subscription: "expired" });
    return;
  }

  const grace = path.match(/^\/api\/v3\/admin\/customers\/([^/]+)\/extend-grace$/);
  if (method === "POST" && grace) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    state.graceCalls += 1;
    state.graceKeys.push(request.headers["idempotency-key"] ?? null);
    const body = await readBody(request);
    if (!Number.isInteger(body.days) || body.days < 1 || body.days > 30) {
      auraError(response, 422, "validation_error", "days must be between 1 and 30");
      return;
    }
    const row = state.customers.find((item) => item.workspace_id === grace[1]);
    if (!row || !["fawry", "manual"].includes(row.provider) || !["past_due", "grace", "expired"].includes(row.status)) {
      auraError(response, 409, "conflict", "only a Fawry subscription that is past due, in grace or expired can get more grace");
      return;
    }
    if (row.last_payment?.status === "refunded") {
      auraError(response, 409, "conflict", "this subscription's last payment was refunded");
      return;
    }
    // grace_until, or period_end plus the default 7 grace days, never before "now" (2026-11-18).
    const base = Math.max(Date.parse(row.grace_until || row.period_end) + (row.grace_until ? 0 : 7 * 86_400_000), Date.parse("2026-11-18T00:00:00Z"));
    row.status = "grace";
    row.grace_until = new Date(base + body.days * 86_400_000).toISOString();
    json(response, 200, { status: "grace", grace_until: row.grace_until });
    return;
  }

  if (method === "GET" && path === "/api/v3/admin/operators") {
    if (!platformGate(response, who, "Admin")) return;
    json(response, 200, { operators: state.operators });
    return;
  }

  const roleMatch = path.match(/^\/api\/v3\/admin\/operators\/([^/]+)\/role$/);
  if (method === "PATCH" && roleMatch) {
    if (!platformGate(response, who, "SuperAdmin")) return;
    const email = roleMatch[1];
    const body = await readBody(request);
    if (!(body.role in RANK)) {
      json(response, 422, { detail: { allowed: Object.keys(RANK) } });
      return;
    }
    const person = state.users.people.find((row) => row.email === email);
    if (person && !state.operators.some((row) => row.email === email)) {
      person.role = body.role;
      person.granted_by = body.role === "User" ? null : "Access page";
      json(response, 200, { email, role: body.role, granted_by: person.granted_by, revoked: { sessions: 0, devices: 0 } });
      return;
    }
    const target = state.operators.find((row) => row.email === email);
    if (!target) {
      json(response, 404, {
        detail: "no user with that email -- they must sign in once before a role can be assigned",
      });
      return;
    }
    const floor = ENV_GRANTS[email];
    if (floor && RANK[body.role] < RANK[floor[0]]) {
      json(response, 409, {
        detail: `${email} is granted ${floor[0]} by ${floor[1]}; remove them there to lower their role`,
      });
      return;
    }
    if (target.role === "SuperAdmin" && body.role !== "SuperAdmin") {
      if (superAdminCount() <= 1) {
        json(response, 403, { detail: "cannot demote the last SuperAdmin" });
        return;
      }
      if (who.email === email) {
        json(response, 403, { detail: "cannot change your own SuperAdmin role" });
        return;
      }
    }
    target.role = body.role;
    target.granted_by = "Access page";
    json(response, 200, {
      email,
      role: body.role,
      granted_by: "Access page",
      revoked: { sessions: 0, devices: 0 },
    });
    return;
  }

  const revokeMatch = path.match(/^\/api\/v3\/admin\/operators\/([^/]+)\/revoke-sessions$/);
  if (method === "POST" && revokeMatch) {
    if (!platformGate(response, who, "SuperAdmin")) return;
    const email = revokeMatch[1];
    if (!state.operators.some((row) => row.email === email)) {
      json(response, 404, { detail: "operator not found" });
      return;
    }
    state.revoked.push(email);
    json(response, 200, { email, revoked: 1 });
    return;
  }

  const forgetMatch = path.match(/^\/api\/v3\/admin\/users\/([^/]+)\/forget$/);
  if (method === "POST" && forgetMatch) {
    if (!platformGate(response, who, "SuperAdmin")) return;
    const notErased = [
      "feedback records",
      "agent run history",
    ];
    // A store that failed mid-erasure: the real handler keeps the users row and says so.
    if (forgetMatch[1] === "partial@example.com") {
      json(response, 200, {
        forgotten: false,
        counts: { sessions: 1, memories: 3 },
        failed: ["documents"],
        not_erased: notErased,
      });
      return;
    }
    json(response, 200, {
      forgotten: true,
      counts: { sessions: 1, sync_rows: 4, user: 1 },
      failed: [],
      not_erased: notErased,
    });
    return;
  }

  // api/admin_platform.py list_users: everyone who has signed in, by email; q matches part of an
  // email or name; next is the last email of a full page (the real one fetches one extra row).
  if (method === "GET" && path === "/api/v3/admin/users") {
    if (!platformGate(response, who, "SuperAdmin")) return;
    const q = (url.searchParams.get("q") || "").trim().toLowerCase();
    const after = (url.searchParams.get("after") || "").toLowerCase();
    const limit = Math.max(1, Math.min(Number(url.searchParams.get("limit") || 50), 100, Number(process.env.MOCK_DIRECTORY_PAGE || 3)));
    const all = state.users.people
      .filter((row) => !q || row.email.toLowerCase().includes(q) || (row.display_name || "").toLowerCase().includes(q))
      .filter((row) => !after || row.email.toLowerCase() > after)
      .sort((a, b) => (a.email.toLowerCase() < b.email.toLowerCase() ? -1 : 1));
    const page = all.slice(0, limit);
    json(response, 200, { users: page, next: all.length > limit ? page[page.length - 1].email : null });
    return;
  }

  if (method === "POST" && path === "/api/v3/admin/users/invite-signin") {
    if (!platformGate(response, who, "SuperAdmin")) return;
    const body = await readBody(request);
    const wanted = String(body.email || "").trim().toLowerCase();
    if (state.users.people.some((row) => row.email.toLowerCase() === wanted)) {
      json(response, 409, { detail: "they already have an account; find them in the user list" });
      return;
    }
    state.invites.push(wanted);
    json(response, 200, { email: wanted, sent: true });
    return;
  }

  if (method === "GET" && path === "/api/v3/admin/users/lookup") {
    if (!platformGate(response, who, "SuperAdmin")) return;
    const email = (url.searchParams.get("email") || "").trim().toLowerCase();
    const person =
      state.users.people.find((row) => row.email === email) ||
      state.operators
        .filter((row) => row.email === email)
        .map((row) => ({ email: row.email, subject: row.auth_subject, display_name: row.display_name,
          role: row.role, granted_by: row.granted_by }))[0];
    if (!person) {
      json(response, 404, { detail: "no user with that email -- they must sign in once first" });
      return;
    }
    json(response, 200, person);
    return;
  }

  const userPlansMatch = path.match(/^\/api\/v3\/admin\/users\/([^/]+)\/plans$/);
  if (method === "GET" && userPlansMatch) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    json(response, 200, userPlans(decodeURIComponent(userPlansMatch[1])));
    return;
  }

  // aura_core/api/admin_plans.py: per-plan daily tool caps (WP-TL-08).
  const capView = () => ({
    tools: ["fetch_url", "web_search"],
    caps: ["free", "pro", "team"].flatMap((plan) =>
      ["fetch_url", "web_search"].map((tool) => {
        const set = state.toolCaps[`${plan}:${tool}`];
        return {
          plan, tool,
          calls: set !== undefined ? set : null,
          source: set !== undefined ? "console" : "none",
          catalogue_calls: null,
        };
      }),
    ),
    operator_default: { web_search: 50 },
  });
  // Generated media (ADR-084, docs/plans/generated-media_plan.md): Super Admin only.
  if (method === "GET" && path === "/api/v3/admin/generated-media") {
    if (!coreGate(response, who, "SuperAdmin")) return;
    json(response, 200, {
      switches: {
        files: { on: true, reason: null },
        images: { on: false, reason: "Image making is off: AURA_ALLOW_IMAGE_INFERENCE is not true." },
        code_files: { on: false, reason: "The cloud sandbox is off (AURA_GENERATED_MEDIA_SANDBOX_ENABLED)." },
        videos: { on: false, reason: "The cloud sandbox is off (AURA_GENERATED_MEDIA_SANDBOX_ENABLED)." },
        ai_video: "not_built",
      },
      plans: {
        free: { files: 20, images: 10, videos: 2, storage_bytes: 104857600, retention_days: 30 },
        pro: { files: 300, images: 200, videos: 30, storage_bytes: 2147483648, retention_days: null },
        team: { files: null, images: 500, videos: 60, storage_bytes: 5368709120, retention_days: null },
      },
      month: { period: "2026-12", files: 1234, images: 87, videos: 5, image_cost_usd: 0.42, stored_bytes: 1572864 },
      reports: [
        { id: "rep-1", file_id: "file-9f2c", kind: "report", reason: "The chart shows the wrong totals.", created_at: "2026-12-18T09:30:00Z" },
        { id: "rep-2", file_id: null, kind: "refusal", reason: "The image request failed the safety check.", created_at: "2026-12-19T14:05:00Z" },
      ],
    });
    return;
  }
  // 2026-12-20: each plan's daily, hourly and monthly limits.
  const PLAN_LIMIT_CATALOGUE = {
    free: { messages_per_day: 10, hour_share_percent: 40, tokens_per_user_per_day: 40000, messages_per_month: 150, tokens_per_user_per_month: 600000, coding_tokens_per_user_per_month: null },
    pro: { messages_per_day: 80, hour_share_percent: 30, tokens_per_user_per_day: 200000, messages_per_month: 1500, tokens_per_user_per_month: 3000000, coding_tokens_per_user_per_month: null },
    team: { messages_per_day: 80, hour_share_percent: 30, tokens_per_user_per_day: 200000, messages_per_month: 1500, tokens_per_user_per_month: 3000000, coding_tokens_per_user_per_month: null },
  };
  const limitsView = () => ({
    day_tz: "UTC",
    plans: Object.entries(PLAN_LIMIT_CATALOGUE).map(([plan, catalogue]) => {
      const set = state.planLimits[plan];
      return {
        plan, messages_pooled_per_seat: plan === "team",
        limits: set ? set.limits : catalogue, catalogue,
        source: set ? "console" : "catalogue",
        updated_at: set ? "2026-12-20T18:00:00+00:00" : null, updated_by: set ? set.by : null,
      };
    }),
  });
  // 2026-12-24: which models people may pick (aura_core/api/model_choices.py).
  const CHOICE_MODELS = [
    ["hosted1", "GPT-OSS 120B", "openai/gpt-oss-120b", 0.33, 0.71, "hosted1", true],
    ["haiku", "Claude Haiku 5.5", "claude-haiku-5-5", 0.1, 0.5, "claude1", false],
    ["sonnet", "Claude Sonnet 5.6", "claude-sonnet-5-6", 2, 10, "claude1", false],
    ["claude1", "Claude Opus 5.5", "claude-opus-5-5", 4, 20, "claude1", false],
    ["vps", "qwen3.5-4b", "qwen3.5-4b", null, null, "vps", true],
  ];
  const choicesView = () => {
    const set = state.modelChoices;
    const [maxIn, maxOut] = [set.input ?? 2, set.output ?? 10];
    return {
      max_input_usd_per_m: maxIn, max_output_usd_per_m: maxOut,
      max_input_source: set.input === null ? "environment" : "console",
      max_output_source: set.output === null ? "environment" : "console",
      default_input_usd_per_m: 2, default_output_usd_per_m: 10,
      models: CHOICE_MODELS.map(([id, name, model, input, output, account, reads]) => {
        const reason = id === "vps" ? "backup_only" : set.hidden.includes(id) ? "hidden"
          : input > maxIn || output > maxOut ? "above_price_line" : null;
        return {
          id, name, model, maker: null, hosted_by: null, input_usd_per_m: input, output_usd_per_m: output,
          offered: reason === null, reason, hidden: set.hidden.includes(id), reads_documents: reads,
          coding: true, account, pick_only: account !== id,
        };
      }),
      problems: [{ id: "broken", problem: "picker model 'broken' must declare a model" }],
      spend: [{
        account: "claude1", daily_cap_usd: 3, spent_today_usd: 0.42, picks_cap_usd: 1.5, picks_spent_today_usd: 0.12,
      }],
      spend_resets_at: "2026-12-25T00:00:00+00:00",
      updated_at: set.by ? "2026-12-24T18:00:00+00:00" : null, updated_by: set.by, cache_seconds: 15,
    };
  };
  if (method === "GET" && path === "/api/v3/admin/model-choices") {
    if (!coreGate(response, who, "SuperAdmin")) return;
    json(response, 200, choicesView());
    return;
  }
  if (method === "PUT" && path === "/api/v3/admin/model-choices") {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const body = await readBody(request);
    const price = (value) => value === null || (typeof value === "number" && value >= 0 && value <= 1000);
    const known = ["max_input_usd_per_m", "max_output_usd_per_m", "hidden"];
    if (Object.keys(body).length === 0 || Object.keys(body).some((k) => !known.includes(k))
      || !price(body.max_input_usd_per_m ?? null) || !price(body.max_output_usd_per_m ?? null)
      || (body.hidden && body.hidden.some((id) => !CHOICE_MODELS.some(([known_id]) => known_id === id)))) {
      json(response, 422, { error: "validation_error", message: "invalid model choices" });
      return;
    }
    const set = state.modelChoices;
    if ("max_input_usd_per_m" in body) set.input = body.max_input_usd_per_m;
    if ("max_output_usd_per_m" in body) set.output = body.max_output_usd_per_m;
    if (body.hidden) set.hidden = body.hidden;
    set.by = who.email;
    json(response, 200, choicesView());
    return;
  }
  if (method === "GET" && path === "/api/v3/admin/plans/limits") {
    if (!coreGate(response, who, "SuperAdmin")) return;
    json(response, 200, limitsView());
    return;
  }
  const planLimitMatch = path.match(/^\/api\/v3\/admin\/plans\/([^/]+)\/limits$/);
  if ((method === "PUT" || method === "DELETE") && planLimitMatch) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const plan = decodeURIComponent(planLimitMatch[1]);
    if (!(plan in PLAN_LIMIT_CATALOGUE)) {
      json(response, 400, { error: "validation_error", message: `unknown plan '${plan}'` });
      return;
    }
    if (method === "DELETE") {
      delete state.planLimits[plan];
      state.planLimitWrites.push({ plan, value: null });
      json(response, 200, limitsView());
      return;
    }
    const body = await readBody(request);
    const keys = Object.keys(PLAN_LIMIT_CATALOGUE.free);
    const CODING = "coding_tokens_per_user_per_month";
    const wrong = (k) => !Number.isInteger(body[k]) || body[k] < 0;
    const bad = keys.some((k) => (k === CODING ? body[k] != null && wrong(k) : wrong(k))) || body.hour_share_percent > 100
      || Object.keys(body).some((k) => !keys.includes(k));
    if (bad) {
      json(response, 422, { detail: [{ loc: ["body"], msg: "invalid limits" }] });
      return;
    }
    state.planLimits[plan] = { limits: body, by: who.email };
    state.planLimitWrites.push({ plan, value: body, key: request.headers["idempotency-key"] || null });
    json(response, 200, limitsView());
    return;
  }

  // 2026-12-21: the lowest installed app build each platform may use (aura_core/api/client_updates.py).
  const CLIENT_PLATFORMS = ["android", "windows", "linux", "macos", "ios"];
  const CLIENT_ENV = { windows: 30 };
  const clientPolicyView = () => ({
    cache_seconds: 30,
    platforms: CLIENT_PLATFORMS.map((platform) => {
      const set = state.clientMinBuilds[platform];
      const env = CLIENT_ENV[platform] ?? null;
      return {
        platform,
        min_build: set ? set.build : env,
        source: set ? "console" : env !== null ? "environment" : "none",
        console_min_build: set ? set.build : null,
        environment_min_build: env,
        updated_at: set ? "2026-12-21T09:00:00+00:00" : null,
        updated_by: set ? set.by : null,
      };
    }),
  });
  if (method === "GET" && path === "/api/v3/client/update-policy") {
    json(response, 200, { platforms: Object.fromEntries(clientPolicyView().platforms.map((r) => [r.platform, { min_build: r.min_build }])) });
    return;
  }
  if ((method === "GET" || method === "PUT") && path === "/api/v3/admin/client/update-policy") {
    if (!coreGate(response, who, "SuperAdmin")) return;
    if (method === "PUT") {
      const body = await readBody(request);
      const platforms = body && typeof body.platforms === "object" && body.platforms ? body.platforms : null;
      const bad = !platforms || Object.keys(body).some((k) => k !== "platforms") || Object.keys(platforms).length === 0
        || Object.entries(platforms).some(([k, v]) => !CLIENT_PLATFORMS.includes(k)
          || (v !== null && (!Number.isInteger(v) || v < 0 || v > 2147483647)));
      if (bad) {
        json(response, 422, { detail: [{ loc: ["body"], msg: "invalid platforms" }] });
        return;
      }
      for (const [platform, build] of Object.entries(platforms)) {
        if (build) state.clientMinBuilds[platform] = { build, by: who.email };
        else delete state.clientMinBuilds[platform];
      }
      state.clientMinBuildWrites.push({ platforms, key: request.headers["idempotency-key"] || null });
    }
    json(response, 200, clientPolicyView());
    return;
  }

  // System care (ADR-093, aura_core/api/admin_care.py). Runs end on the next read after they start.
  if (path === "/api/v3/admin/care" || path.startsWith("/api/v3/admin/care/")) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const care = (state.care ??= careState());
    const where = path.slice("/api/v3/admin/care".length);
    if (method === "GET" && where === "") {
      if (care.runs[0]?.state === "queued") {
        care.runs[0] = { ...care.runs[0], state: "running", started_at: CARE_NOW };
      } else if (care.runs[0]?.state === "running") {
        care.runs[0] = { ...care.runs[0], state: "succeeded", finished_at: CARE_NOW,
          summary: { read: ["logs", "checks", "health"], unread: ["requests"], partial: [], opened: 1, came_back: 0 } };
      }
      const open = { critical: 0, high: 0, medium: 0, low: 0 };
      for (const f of care.faults) if (f.state === "open") open[f.severity] += 1;
      const current = care.runs.find((r) => r.state === "queued" || r.state === "running") ?? null;
      json(response, 200, {
        runner: { state: care.runner, last_seen_at: care.runner === "never" ? null : CARE_NOW, sources: ["logs", "requests", "checks", "health"] },
        schedule: care.schedule, current, last: care.runs.find((r) => r.finished_at) ?? null, open, alerts_on: care.alerts,
      });
      return;
    }
    if (method === "GET" && where === "/runs") { json(response, 200, { runs: care.runs }); return; }
    if (method === "POST" && where === "/runs") {
      const run = { id: `care_${care.runs.length + 1}`, job: "analysis_fix", trigger: "button", state: "queued", requested_at: CARE_NOW,
        requested_by: "u-root", started_at: null, finished_at: null, summary: {}, reason: null };
      care.runs.unshift(run);
      json(response, 202, { run, created: true });
      return;
    }
    if (where === "/schedule/preview" || where === "/schedule") {
      const body = await readBody(request);
      const interval = body.interval_minutes ?? null;
      const times = body.times ?? [];
      const weekdays = body.weekdays ?? [];
      if (!body.timezone || (interval === null ? !times.length || !weekdays.length : interval < 60 || times.length || weekdays.length)) {
        json(response, 422, { error: "validation_error", message: "a schedule has an interval or a calendar rule, not both" });
        return;
      }
      // Not the gateway's arithmetic: three fixed times, different for an interval, so a test sees the answer change.
      const next_runs = interval === null
        ? ["2027-01-03T22:30:00+00:00", "2027-01-04T22:30:00+00:00", "2027-01-05T22:30:00+00:00"]
        : ["2027-01-02T10:00:00+00:00", "2027-01-05T10:00:00+00:00", "2027-01-08T10:00:00+00:00"];
      if (where === "/schedule/preview") { json(response, 200, { next_runs }); return; }
      if (body.expected_updated_at !== care.schedule.updated_at) {
        json(response, 409, { error: "conflict", message: "the schedule changed meanwhile", details: { reason: "stale" } });
        return;
      }
      care.saves += 1;
      care.schedule = { ...care.schedule, interval_minutes: interval, times, weekdays, next_runs, updated_by: "u-root",
        updated_at: `2027-01-02T08:0${care.saves}:00+00:00` };
      json(response, 200, care.schedule);
      return;
    }
    if (method === "PUT" && where === "/paused") {
      care.schedule = { ...care.schedule, paused: (await readBody(request)).paused };
      json(response, 200, care.schedule);
      return;
    }
    if (method === "PUT" && where === "/alerts") {
      care.alerts = (await readBody(request)).on;
      json(response, 200, { alerts_on: care.alerts });
      return;
    }
    if (method === "GET" && where === "/faults") {
      const wanted = new URL(request.url, "http://mock").searchParams.get("state");
      json(response, 200, { faults: care.faults.filter((f) => !wanted || f.state === wanted), notes: care.notes, notes_at: CARE_NOW });
      return;
    }
    const decided = where.match(/^\/faults\/([^/]+)\/(set-aside|reopen)$/);
    if (method === "POST" && decided) {
      const fault = care.faults.find((f) => f.id === decided[1]);
      if (!fault) { json(response, 404, { error: "not_found", message: "no such fault" }); return; }
      const body = decided[2] === "set-aside" ? await readBody(request) : {};
      Object.assign(fault, { state: decided[2] === "set-aside" ? "set_aside" : "open", reason: body.reason ?? null, decided_at: CARE_NOW });
      json(response, 200, fault);
      return;
    }
    if (method === "GET" && where === "/map") { json(response, 200, CARE_MAP); return; }
  }

  if (method === "GET" && path === "/api/v3/admin/plans/tool-caps") {
    if (!coreGate(response, who, "SuperAdmin")) return;
    json(response, 200, capView());
    return;
  }
  const capMatch = path.match(/^\/api\/v3\/admin\/plans\/([^/]+)\/tool-caps\/([^/]+)$/);
  if (method === "PUT" && capMatch) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const body = await readBody(request);
    const value = body.calls;
    if (value !== null && (!Number.isInteger(value) || value < 0 || value > 1000000)) {
      json(response, 422, { detail: [{ loc: ["body", "calls"], msg: "must be between 0 and 1000000" }] });
      return;
    }
    const key = `${decodeURIComponent(capMatch[1])}:${decodeURIComponent(capMatch[2])}`;
    if (value === null) delete state.toolCaps[key];
    else state.toolCaps[key] = value;
    state.toolCapWrites.push({ key, value });
    json(response, 200, capView());
    return;
  }

  const limitMatch = path.match(/^\/api\/v3\/admin\/users\/([^/]+)\/token-limit$/);
  if (method === "PUT" && limitMatch) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const subject = decodeURIComponent(limitMatch[1]);
    const body = await readBody(request);
    const value = body.tokens_per_month;
    if (value !== null && (!Number.isInteger(value) || value < 0)) {
      json(response, 422, { detail: [{ loc: ["body", "tokens_per_month"], msg: "must be >= 0" }] });
      return;
    }
    if (value === null) delete state.users.limits[subject];
    else state.users.limits[subject] = { tokens_per_month: value, updated_at: "2026-12-02T10:00:00+00:00", updated_by: who.email };
    state.users.writes.push({ kind: "token-limit", subject, value, key: request.headers["idempotency-key"] || null });
    json(response, 200, userPlans(subject));
    return;
  }

  const wsPlanMatch = path.match(/^\/api\/v3\/admin\/workspaces\/([^/]+)\/plan$/);
  if (method === "PUT" && wsPlanMatch) {
    if (!coreGate(response, who, "SuperAdmin")) return;
    const workspaceId = decodeURIComponent(wsPlanMatch[1]);
    const body = await readBody(request);
    const plan = PLAN_CATALOGUE.find((p) => p.id === body.plan);
    const company = state.companies.teams.find((t) => t.workspace_id === workspaceId);
    if (company && plan && body.seats >= plan.min_seats && body.seats <= plan.max_seats) {
      company.plan = plan.id;
      company.seats = body.seats;
      state.companies.writes.push(`PUT ${workspaceId}/plan ${plan.id} ${body.seats}`);
      json(response, 200, { workspace_id: workspaceId, entitlement: { plan: plan.id, seats: body.seats, source: "manual" } });
      return;
    }
    const row = Object.values(state.users.workspaces).flat().find((w) => w.workspace_id === workspaceId);
    if (!row || !plan || !plan.workspace_kinds.includes(row.kind)) {
      json(response, 422, { error: "validation_error", message: `plan '${body.plan}' is not for a ${row ? row.kind : "missing"} workspace`, retryable: false });
      return;
    }
    if (body.seats < plan.min_seats || body.seats > plan.max_seats) {
      json(response, 422, { error: "validation_error", message: `plan '${plan.id}' takes ${plan.min_seats}-${plan.max_seats} seats`, retryable: false });
      return;
    }
    row.plan = plan.id;
    row.seats = body.seats;
    row.plan_source = "manual";
    state.users.writes.push({ kind: "plan", workspaceId, plan: plan.id, seats: body.seats });
    json(response, 200, { workspace_id: workspaceId, entitlement: { plan: plan.id, seats: body.seats, source: "manual" } });
    return;
  }

  // -- audit log (api/admin.py `GET /admin/audit`): newest first, paged back with `before` (the
  // `at` of the last row shown); `action` is a prefix. An action prefix of "explode" stands in for
  // a store that is down, so the page's error state can be driven.
  if (method === "GET" && path === "/api/v3/admin/audit") {
    if (!coreGate(response, who, "Admin")) return;
    const prefix = url.searchParams.get("action") || "";
    if (prefix === "explode") {
      auraError(response, 503, "dependency_unavailable", "the audit store is unavailable", true);
      return;
    }
    const before = url.searchParams.get("before");
    const matching = AUDIT_EVENTS.filter((event) => event.action.startsWith(prefix));
    const start = before ? matching.findIndex((event) => event.at === before) + 1 : 0;
    const page = matching.slice(start, start + AUDIT_PAGE);
    const more = start + AUDIT_PAGE < matching.length;
    json(response, 200, { events: page, next_before: more ? page[page.length - 1].at : null });
    return;
  }

  // -- Engineer activity (api/admin_engineer.py `GET /admin/engineer/activity`, ENG-A01):
  // metadata only. The 30-day window stands in for a run store that is down, so the page's
  // error state can be driven; the 7-day window has no runs and workspaces turned off.
  if (method === "GET" && path === "/api/v3/admin/engineer/activity") {
    if (!coreGate(response, who, "Admin")) return;
    const hours = Number(url.searchParams.get("hours") || "24");
    if (hours === 720) {
      auraError(response, 503, "dependency_unavailable", "the run store is unavailable", true);
      return;
    }
    json(response, 200, hours === 168 ? ENGINEER_EMPTY : ENGINEER_ACTIVITY);
    return;
  }

  // -- learning (api/admin.py `/admin/learning/ratings`): counts, never a chat.
  if (method === "GET" && path === "/api/v3/admin/learning/ratings") {
    if (!coreGate(response, who, "Admin")) return;
    json(response, 200, { days: Number(url.searchParams.get("days") || "30"), ...LEARNING_RATINGS });
    return;
  }

  json(response, 404, { detail: "Not Found" });
});

server.listen(PORT, "127.0.0.1", () => {
  process.stdout.write(`mock-gateway listening on ${PORT}\n`);
});
