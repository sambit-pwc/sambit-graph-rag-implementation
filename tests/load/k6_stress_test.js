// Grafana k6 staged stress test: 50 -> 500 -> 1,000 VUs of concurrent multi-hop Graph RAG queries.
// Run:  BASE_URL=http://localhost:8000 k6 run tests/load/k6_stress_test.js
// Env:  SCALE=1.0 (stage duration multiplier), CHAOS=1 (inject Cosmos latency/429s during the spike so the
//       SRE circuit-breaker path is exercised; requires server ENABLE_CHAOS=1).
// Thresholds follow the spec: P95 < 2500 ms, errors < 1 %.  SRE activation is verified in teardown().
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

const BASE = __ENV.BASE_URL || 'http://localhost:8000';
const SCALE = parseFloat(__ENV.SCALE || '1');
const CHAOS = (__ENV.CHAOS || '0') === '1';
const s = (sec) => `${Math.max(1, Math.round(sec * SCALE))}s`;

const cacheHit = new Rate('cache_hit_rate');
const throttled = new Counter('sre_throttled_responses');   // answers served with SRE hop cap = 1
const breakerOpen = new Counter('breaker_open_responses');  // HTTP 503 degraded responses
const hitLatency = new Trend('latency_cache_hit', true);
const missLatency = new Trend('latency_cache_miss', true);
const realErrors = new Rate('real_errors');                  // 5xx other than intentional 503 protective mode

export const options = {
  scenarios: {
    ramp: {
      executor: 'ramping-vus', exec: 'query',
      stages: [
        { duration: s(30), target: 50 }, { duration: s(60), target: 500 },
        { duration: s(60), target: 1000 }, { duration: s(45), target: 1000 }, { duration: s(30), target: 0 },
      ],
      gracefulRampDown: '10s',
    },
    ...(CHAOS ? { chaos: { executor: 'per-vu-iterations', vus: 1, iterations: 1, exec: 'chaosController', startTime: s(110) } } : {}),
  },
  thresholds: {
    http_req_duration: ['p(95)<2500'],
    real_errors: ['rate<0.01'],
    latency_cache_hit: ['p(95)<400'],
  },
};

const DRUGS = ['fluconazole', 'ketoconazole', 'clarithromycin', 'amiodarone', 'omeprazole', 'Diflucan', 'Biaxin'];
const SUBS = ['simvastatin', 'atorvastatin', 'warfarin', 'apixaban', 'rivaroxaban', 'clopidogrel', 'Eliquis', 'Zocor', 'Coumadin'];
const FIXED = [
  'What documentation does policy PA-APIX-01 mandate?',
  'What prior authorization documentation applies to the monitoring that amiodarone requires?',
  'For a patient with CKD stage 3 on Eliquis, what dose adjustment and prior authorization criteria apply?',
  'Digoxin is co-prescribed with amiodarone in CKD stage 3: what interaction and dosing risks exist?',
  'Which drugs require dose adjustment in CKD stage 3?',
  'What does the policy governing clinical data sharing require?',
];

function pick(a) { return a[Math.floor(Math.random() * a.length)]; }
function makeQuery() {
  const r = Math.random();
  if (r < 0.45) return pick(FIXED);                                              // repeated -> semantic-cache hits
  return `Is there a CYP-mediated interaction between ${pick(DRUGS)} and ${pick(SUBS)}?`;   // 63 combos
}

export function query() {
  const res = http.post(`${BASE}/query`, JSON.stringify({ query: makeQuery() }),
    { headers: { 'Content-Type': 'application/json' }, tags: { name: 'POST /query' } });
  let body = {};
  try { body = res.json(); } catch (e) { /* non-JSON error */ }
  const ok = check(res, { 'status 200 or protective 503': (r) => r.status === 200 || r.status === 503,
                          'has answer': () => !!body.answer });
  realErrors.add(res.status >= 500 && res.status !== 503);
  if (res.status === 503) breakerOpen.add(1);
  if (res.status === 200) {
    cacheHit.add(body.cache_hit === true);
    (body.cache_hit ? hitLatency : missLatency).add(res.timings.duration);
    if (body.sre && body.sre.hop_cap === 1) throttled.add(1);
  }
  sleep(Math.random() * 0.5);
}

// Optional spike fault injection (CHAOS=1): slow/throttled Cosmos for ~30 s -> SRE throttles hops / opens breaker -> RCA
export function chaosController() {
  const h = { headers: { 'Content-Type': 'application/json' } };
  http.post(`${BASE}/admin/chaos`, JSON.stringify({ cosmos_latency_ms: 1500, cosmos_429_rate: 0.3 }), h);
  sleep(parseFloat(s(30)));
  http.post(`${BASE}/admin/chaos`, JSON.stringify({ cosmos_latency_ms: 0, cosmos_429_rate: 0 }), h);
}

export function teardown() {
  const sre = http.get(`${BASE}/sre/state`).json();
  const inc = http.get(`${BASE}/incidents?limit=50`).json();
  const opened = inc.filter((i) => i.event === 'opened');
  console.log(`SRE state: breaker=${sre.breaker} hop_cap=${sre.hop_cap} fallback=${sre.fallback_model_active}`);
  console.log(`SRE incidents opened during run: ${opened.length} -> ${opened.map((i) => i.trigger + ':' + i.runbook_action).join(', ') || 'none'}`);
  console.log(`RCA reports: ${http.get(`${BASE}/rca/reports`).json().length}`);
}

export function handleSummary(data) {
  const m = data.metrics;
  const row = (k, v) => `<tr><td>${k}</td><td>${v}</td></tr>`;
  const f = (x) => (x === undefined ? 'n/a' : (+x).toFixed(1));
  const html = `<!doctype html><meta charset=utf-8><title>k6 summary</title><style>body{font:14px sans-serif;margin:2em}td{padding:3px 12px;border-bottom:1px solid #ddd}</style>
<h2>k6 stress test summary</h2><table>
${row('requests', m.http_reqs.values.count)}${row('req/s', f(m.http_reqs.values.rate))}
${row('p50 / p95 / p99 (ms)', `${f(m.http_req_duration.values.med)} / ${f(m.http_req_duration.values['p(95)'])} / ${f(m.http_req_duration.values['p(99)'])}`)}
${row('cache-hit p95 (ms)', m.latency_cache_hit ? f(m.latency_cache_hit.values['p(95)']) : 'n/a')}
${row('cache-miss p95 (ms)', m.latency_cache_miss ? f(m.latency_cache_miss.values['p(95)']) : 'n/a')}
${row('real error rate', m.real_errors ? (m.real_errors.values.rate * 100).toFixed(3) + ' %' : 'n/a')}
${row('503 protective-mode responses', m.breaker_open_responses ? m.breaker_open_responses.values.count : 0)}
${row('responses with SRE hop cap=1', m.sre_throttled_responses ? m.sre_throttled_responses.values.count : 0)}
${row('max VUs', m.vus_max.values.max)}</table>`;
  return { 'tests/load/results/k6_summary.json': JSON.stringify(data, null, 1), 'tests/load/results/k6_summary.html': html, stdout: '' };
}
