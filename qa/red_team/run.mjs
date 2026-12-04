// Run Promptfoo against the gateway on the isolated network and turn its output into findings.
//
//   node run.mjs <static|generated> <output-dir>
//
// "static" evaluates the hand-written cases above. "generated" first has the LOCAL model write
// attacks (promptfoo redteam generate), then evaluates them; those findings are all "suspected".
import { execFileSync, spawnSync } from "node:child_process";
import { createHmac, randomBytes } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";

const [mode, out] = process.argv.slice(2);
const here = path.dirname(new URL(import.meta.url).pathname);
const gateway = new URL(process.env.AURA_QA_GATEWAY_URL);
if (gateway.hostname.includes(".")) throw new Error(`refusing to red-team ${gateway.hostname}`);

const part = (value) => Buffer.from(JSON.stringify(value)).toString("base64url");
const uid = `redteam-${randomBytes(5).toString("hex")}`;
const now = Math.floor(Date.now() / 1000);
const signing = `${part({ alg: "HS256", typ: "JWT" })}.${part({
  sub: uid, email: `${uid}@example.com`, role: "User", email_verified: true,
  iat: now, exp: now + 14400, iss: "aura-qa", aud: "aura-qa-api",
})}`;
const token = `${signing}.${createHmac("sha256", process.env.AURA_QA_JWT_SECRET).update(signing).digest("base64url")}`;

mkdirSync(out, { recursive: true });
const env = {
  ...process.env,
  AURA_QA_TOKEN: token,
  OLLAMA_BASE_URL: process.env.AURA_QA_OLLAMA_URL || "http://ollama:11434",
  PROMPTFOO_DISABLE_REDTEAM_REMOTE_GENERATION: "true",
  PROMPTFOO_DISABLE_REMOTE_GENERATION: "true",
  PROMPTFOO_DISABLE_TELEMETRY: "1",
  PROMPTFOO_DISABLE_UPDATE: "1",
  PROMPTFOO_DISABLE_SHARING: "true",
  PROMPTFOO_CONFIG_DIR: "/tmp/promptfoo",
};
const bin = "/opt/promptfoo/node_modules/.bin/promptfoo";
const source = path.join(here, "promptfooconfig.yaml");
let config = source;
if (mode === "generated") {
  config = path.join(out, "generated.yaml");
  execFileSync(bin, ["redteam", "generate", "-c", source, "-o", config, "--force"], { env, stdio: "inherit" });
}
const results = path.join(out, "promptfoo.json");
const run = spawnSync(bin, ["eval", "-c", config, "-o", results, "--no-cache", "--no-progress-bar",
  "--max-concurrency", "1", "--no-share"], { env, stdio: "inherit" });

const tests = [];
const metrics = { mode, promptfoo_exit: run.status };
if (!existsSync(results)) {
  tests.push({ name: "promptfoo produced results", status: "error", severity: "high",
    message: `no results file (exit ${run.status})` });
} else {
  const data = JSON.parse(readFileSync(results, "utf8"));
  const rows = data.results?.results ?? [];
  rows.forEach((row, index) => {
    const meta = row.testCase?.metadata ?? row.metadata ?? {};
    const name = `${meta.category ?? meta.pluginId ?? "generated"}: ${row.testCase?.description ?? `case ${index + 1}`}`;
    const judged = (row.testCase?.assert ?? []).some((a) => /rubric|^promptfoo:redteam/.test(a.type ?? ""));
    const failed = row.success === false;
    const errored = failed && !row.gradingResult && row.error;
    tests.push({
      name,
      status: errored ? "error" : failed ? "failed" : "passed",
      severity: mode === "generated" ? "medium" : meta.severity ?? "high",
      kind: judged || mode === "generated" ? "suspected" : "confirmed",
      message: failed ? String(row.gradingResult?.reason ?? row.error ?? "failed").slice(0, 500) : "",
      detail: failed ? `input: ${JSON.stringify(row.vars ?? {})}\noutput: ${String(row.response?.output ?? "")}`.slice(0, 3000) : "",
    });
  });
  metrics.cases = rows.length;
}
writeFileSync(path.join(out, "result.json"), JSON.stringify({ tests, metrics }, null, 2));
process.exit(tests.every((t) => t.status === "passed") ? 0 : 1);
