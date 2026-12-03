// k6 scenarios against the disposable stack (never production: run_k6.py checks the target).
// Facts for readers: the stack answers with the echo provider, so these measure AURA's own
// pipeline, stores and streaming -- not model speed.
import http from 'k6/http';
import { check, sleep } from 'k6';
import crypto from 'k6/crypto';
import encoding from 'k6/encoding';
import { Rate, Trend } from 'k6/metrics';

const BASE = __ENV.TARGET;
const SECRET = __ENV.AURA_QA_JWT_SECRET;
const MODE = __ENV.MODE || 'load';
const LIMITS = JSON.parse(__ENV.LIMITS);
const failures = new Rate('aura_request_failures');
const streamDone = new Rate('aura_stream_completed');
const firstByte = new Trend('aura_stream_first_byte_ms', true);

function token(uid) {
  const now = Math.floor(Date.now() / 1000);
  const b64 = (v) => encoding.b64encode(JSON.stringify(v), 'rawurl');
  const head = b64({ alg: 'HS256', typ: 'JWT' });
  const body = b64({
    sub: uid, email: `${uid}@example.com`, role: 'User', email_verified: true,
    iat: now, exp: now + 14400, iss: 'aura-qa', aud: 'aura-qa-api',
  });
  const sig = crypto.hmac('sha256', SECRET, `${head}.${body}`, 'base64rawurl');
  return `${head}.${body}.${sig}`;
}

const ramp = (target, hold) => [
  { duration: '15s', target },
  { duration: hold, target },
  { duration: '10s', target: 0 },
];

const SHAPES = {
  // Concurrent chat users, plain API traffic and streaming at once.
  load: {
    chat: { executor: 'ramping-vus', exec: 'chat', stages: ramp(10, '60s') },
    api: { executor: 'constant-arrival-rate', exec: 'api', rate: 20, timeUnit: '1s', duration: '85s', preAllocatedVUs: 20 },
    stream: { executor: 'ramping-vus', exec: 'stream', stages: ramp(5, '60s') },
  },
  burst: {
    burst: { executor: 'ramping-arrival-rate', exec: 'chat', startRate: 1, timeUnit: '1s', preAllocatedVUs: 200,
      stages: [{ duration: '10s', target: 2 }, { duration: '5s', target: 40 }, { duration: '20s', target: 40 },
        { duration: '5s', target: 2 }, { duration: '20s', target: 2 }] },
  },
  stress: {
    chat: { executor: 'ramping-vus', exec: 'chat', stages: [{ duration: '30s', target: 20 }, { duration: '30s', target: 60 },
      { duration: '30s', target: 100 }, { duration: '20s', target: 0 }] },
  },
  // Long-running sessions: the same conversation growing for the whole run.
  soak: {
    sessions: { executor: 'constant-vus', exec: 'session', vus: 8, duration: __ENV.SOAK_DURATION || '3m' },
    api: { executor: 'constant-arrival-rate', exec: 'api', rate: 5, timeUnit: '1s', duration: __ENV.SOAK_DURATION || '3m', preAllocatedVUs: 10 },
  },
};

export const options = {
  scenarios: SHAPES[MODE],
  thresholds: {
    aura_request_failures: [`rate<=${LIMITS.max_failure_rate}`],
    http_req_duration: [`p(95)<=${LIMITS.p95_ms}`, `p(99)<=${LIMITS.p99_ms}`],
    ...(MODE === 'load' ? { aura_stream_completed: ['rate>=0.99'] } : {}),
  },
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

const params = (uid, extra = {}) => ({
  headers: { Authorization: `Bearer ${token(uid)}`, 'Content-Type': 'application/json' },
  timeout: '60s', ...extra,
});
// 429 and 503 are deliberate load shedding under burst and stress, not failures there.
const shedding = MODE === 'burst' || MODE === 'stress';
function record(response, name) {
  const ok = response.status === 200 || (shedding && (response.status === 429 || response.status === 503));
  failures.add(!ok);
  // Which status, from which request: a failure rate alone cannot be diagnosed.
  if (!ok) {
    check(response, { [`${name} failed with HTTP ${response.status}`]: () => false });
    if (__ITER < 2) console.warn(`${name} HTTP ${response.status}: ${String(response.body).slice(0, 200)}`);
  }
  check(response, { [`${name} answered`]: () => ok });
}

export function chat() {
  const uid = `load-${__VU}`;
  record(http.post(`${BASE}/api/v3/chat`, JSON.stringify({ message: `question ${__ITER}` }), params(uid)), 'chat');
  sleep(1);
}

export function api() {
  const uid = `api-${__VU}`;
  const roll = __ITER % 3;
  const response = roll === 0 ? http.get(`${BASE}/api/v3/memory`, params(uid))
    : roll === 1 ? http.get(`${BASE}/api/v3/tools`, params(uid))
      : http.post(`${BASE}/api/v3/knowledge/search`, JSON.stringify({ query: 'leave policy' }), params(uid));
  record(response, 'api');
}

export function stream() {
  const response = http.post(`${BASE}/api/v3/chat/stream`, JSON.stringify({ message: 'stream under load' }), params(`stream-${__VU}`));
  record(response, 'stream');
  streamDone.add(response.status === 200 && /"type":\s*"done"/.test(response.body));
  firstByte.add(response.timings.waiting);
  sleep(1);
}

export function session() {
  const response = http.post(`${BASE}/api/v3/chat`,
    JSON.stringify({ message: `turn ${__ITER}`, session_id: `soak-${__VU}` }), params(`soak-${__VU}`));
  record(response, 'session');
  sleep(1);
}

export function handleSummary(data) {
  const tests = [];
  for (const [metric, value] of Object.entries(data.metrics)) {
    for (const [expression, outcome] of Object.entries(value.thresholds || {})) {
      tests.push({
        name: `${MODE}: ${metric} ${expression}`,
        status: outcome.ok ? 'passed' : 'failed',
        message: outcome.ok ? '' : `observed ${JSON.stringify(value.values)}`,
        severity: metric === 'aura_request_failures' ? 'high' : 'medium',
      });
    }
  }
  const pick = (name) => (data.metrics[name] ? data.metrics[name].values : undefined);
  const metrics = {
    failures_by_status: data.root_group.checks.filter((c) => c.name.includes('failed with HTTP'))
      .map((c) => ({ name: c.name, count: c.fails })),
    requests: pick('http_reqs'), duration_ms: pick('http_req_duration'),
    failure_rate: pick('aura_request_failures'), stream_first_byte_ms: pick('aura_stream_first_byte_ms'),
  };
  return {
    '/out/result.json': JSON.stringify({ tests, metrics }, null, 2),
    stdout: `${tests.map((t) => `${t.status} ${t.name}`).join('\n')}\n`,
  };
}
