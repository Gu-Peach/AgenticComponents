/** Reconcile actual model HTTP attempts with fresh assistant browser trials and independent audits. */
import {
  readFileSync,
  writeFileSync,
  mkdirSync,
  existsSync,
  readdirSync,
  copyFileSync,
} from "node:fs";
import { join } from "node:path";
import { strict as assert } from "node:assert";
import {
  attempts,
  root,
  readJson,
  type Attempt,
} from "../src/server/assistant/usage";
import type { Frame } from "../src/contracts/assistant";

interface Trial {
  suiteId: string;
  caseId: string;
  sceneId: string;
  trialId: string;
  turnId?: string;
  buildId?: string;
  specialists?: boolean;
  passed: boolean;
  jobId?: string;
  sourceHash?: string;
  goalHash?: string;
  pointsHash?: string;
  tools?: string[];
  runId?: string;
  tick?: number;
  modelCalls?: number;
  deliveries?: number;
  events?: number;
  start: number;
  end?: number;
  clock?: string;
}
type Verified = {
  outcome: "verified" | "blocked";
  error?: {
    code: string;
    reference: string;
    material: string;
    message: string;
  };
  browserJournal?: string;
  replay?: {
    runId: string;
    checks: string[];
    sourceHash: string;
    ticks: number;
    delivered: number;
    unit: string;
    candidate: string;
  };
};
type TestInput = {
  caseId: string;
  sceneId: string;
  order: string | { instruction: string };
  expected: { outcome: string; total?: number; unit?: string };
};
const suite = process.env.AC_ASSISTANT_SUITE;
assert(suite && /^[a-zA-Z0-9_-]+$/.test(suite), "Specify AC_ASSISTANT_SUITE");
const release =
  process.env.AC_ASSISTANT_BUILD ||
  readFileSync(
    process.env.AC_VALIDATION_BUILD === "1"
      ? ".next-acceptance/BUILD_ID"
      : ".next/BUILD_ID",
    "utf8",
  ).trim();
const manifest = readJson<{
  cases: TestInput[];
  limits: Record<string, number>;
}>("docs/development-plans/fixtures/018/cases.json")!;
const base = join(root, "runs", suite);
const out = join("docs/development-plans/evidence/018", suite);
const dirs = (p: string) =>
  existsSync(p)
    ? readdirSync(p, { withFileTypes: true })
        .filter((x) => x.isDirectory())
        .map((x) => x.name)
    : [];
const ledger = attempts(suite).sort((a, b) => a.startedAt - b.startedAt);
assert.equal(
  new Set(ledger.map((x) => x.attemptId)).size,
  ledger.length,
  "duplicate attempts",
);
assert(
  ledger.every(
    (x) =>
      x.suiteId === suite &&
      x.provider === "llm" &&
      x.model === "qwen4-35b-a3b" &&
      (!x.returnedModel || x.returnedModel === x.model),
  ),
  "provider mismatch",
);
const write = (file: string, s: string) =>
  writeFileSync(join(out, file), s, "utf8");
const writeJson = (file: string, obj: unknown) =>
  write(file, JSON.stringify(obj, null, 2) + "\n");
function csv(file: string, rows: Record<string, unknown>[]) {
  if (!rows.length) return;
  const names = Object.keys(rows[0]);
  const quote = (x: unknown) =>
    '"' + String(x ?? "").replaceAll('"', '""') + '"';
  write(
    file,
    "\uFEFF" +
      [
        names.join(","),
        ...rows.map((r) => names.map((n) => quote(r[n])).join(",")),
      ].join("\n") +
      "\n",
  );
}
function totals(a: Attempt[]) {
  return {
    calls: a.length,
    succeeded: a.filter((x) => x.outcome === "ok").length,
    failed: a.filter((x) => x.outcome === "failed").length,
    cancelled: a.filter((x) => x.outcome === "cancelled").length,
    timeouts: a.filter((x) => x.outcome === "timeout").length,
    pending: a.filter((x) => x.outcome === "pending").length,
    retries: a.filter((x) => x.retryOf).length,
    knownTokens: a.reduce((n, x) => n + (x.tokens ?? 0), 0),
    unknownTokens: a.filter((x) => x.tokens === undefined).length,
    modelMs: a.reduce((n, x) => n + (x.elapsedMs ?? 0), 0),
  };
}
const trials = dirs(base)
  .flatMap((k) =>
    dirs(join(base, k)).flatMap((id) => {
      const folder = join(base, k, id),
        t = readJson<Trial>(join(folder, "web.json"));
      if (!t) return [];
      const proof = readJson<Verified>(join(folder, "verified.json"));
      const events = readJson<Frame[]>(join(folder, "events.json")) || [];
      const interrupted = readJson<{ reason: string; attempts: number }>(
        join(folder, "interrupted.json"),
      );
      const usages = ledger.filter(
        (x) =>
          x.caseId === k &&
          (x.trialId === id || (!!t.turnId && t.turnId === x.turnId)),
      );
      const billed = events.flatMap((e) =>
        e.usage ? [e.usage.attemptId] : [],
      );
      const reconciled =
        !!usages.length &&
        usages.length === billed.length &&
        billed.length === (t.modelCalls ?? interrupted?.attempts) &&
        usages.every((a) => billed.includes(a.attemptId));
      const level = t.specialists
        ? "specialist"
        : t.buildId === release
          ? "release"
          : "pilot";
      return [
        {
          ...t,
          level,
          ...totals(usages),
          interrupted,
          reconciled,
          proof,
          elapsedMs: t.end ? t.end - t.start : null,
          ids: usages.map((x) => x.attemptId),
        },
      ];
    }),
  )
  .sort((a, b) => a.start - b.start);
type Row = (typeof trials)[number];
const valid = (run: Row | undefined, item: TestInput) => {
  if (
    !run?.passed ||
    !run.reconciled ||
    run.proof?.outcome !== item.expected.outcome ||
    run.pending ||
    !run.end ||
    !run.tools?.includes("plan_create")
  )
    return false;
  if (item.expected.outcome === "blocked")
    return (
      !!run.proof.error && !run.runId && !run.tools.includes("program_build")
    );
  const r = run.proof.replay;
  return (
    !!r &&
    r.runId !== run.runId &&
    r.sourceHash === run.sourceHash &&
    run.tick === r.ticks &&
    r.delivered === item.expected.total &&
    r.unit === item.expected.unit &&
    run.deliveries === r.delivered
  );
};
const nameMap = new Map<string, string>([["casting-demo", "缸体输送抓放"]]);
for (const catalog of [
  "public/scene/index.json",
  "public/workcells/index.json",
]) {
  const data = readJson<{ entries: { id: string; name: string }[] }>(catalog);
  for (const x of data?.entries ?? [])
    nameMap.set(x.id, x.name.replace(/^[SW]\d+：/, ""));
}
mkdirSync(join(out, "previews"), { recursive: true });
const cases = manifest.cases.map((item) => {
  const runs = trials.filter((r) => r.caseId === item.caseId),
    selected = runs.filter((r) => r.level === "release");
  const last = selected.at(-1),
    peer = runs
      .filter((r) => r.level === "specialist" && r.buildId === release)
      .at(-1);
  const result = valid(last, item)
    ? item.expected.outcome
    : !last
      ? "not_run"
      : !last.end
        ? "running"
        : !last.passed
          ? "failed"
          : "pending_audit";
  const name = nameMap.get(item.sceneId) ?? item.sceneId;
  const previews: string[] = [];
  if (last) {
    for (const stage of item.expected.outcome === "blocked"
      ? ["plan"]
      : ["running", "accepted"]) {
      const picture = join(base, item.caseId, last.trialId, stage + ".png");
      const destination = "previews/" + item.caseId + "-" + stage + ".png";
      if (existsSync(picture)) {
        copyFileSync(picture, join(out, destination));
        previews.push(destination);
      }
    }
  }
  return {
    ...item,
    name,
    previews,
    order: typeof item.order === "string" ? item.order : item.order.instruction,
    result,
    firstWebPass: selected[0]?.passed ?? false,
    firstEverWebPass: runs[0]?.passed ?? false,
    trialCount: selected.length,
    calls: last?.calls ?? 0,
    releaseCalls: selected.reduce((n, x) => n + x.calls, 0),
    allCalls: ledger.filter((x) => x.caseId === item.caseId).length,
    totalTokens: last?.knownTokens ?? 0,
    trial: last,
    comparison: peer ? { verified: valid(peer, item), trial: peer } : undefined,
  };
});
const assigned = trials.flatMap((r) => r.ids);
assert(
  new Set(assigned).size === assigned.length,
  "requests attributed to more than one trial",
);
const unassigned = ledger.filter(
  (x) => !assigned.includes(x.attemptId) && !x.caseId?.startsWith("_"),
);
const byLevel = Object.fromEntries(
  ["release", "pilot", "specialist"].map((level) => {
    const ids = new Set(
      trials.filter((t) => t.level === level).flatMap((t) => t.ids),
    );
    return [level, totals(ledger.filter((r) => ids.has(r.attemptId)))];
  }),
);
const aux = ledger.filter((r) => r.caseId?.startsWith("_"));
const overall = totals(ledger);
const verified = cases.filter((c) => c.result === "verified").length,
  blocked = cases.filter((c) => c.result === "blocked").length;
const releasePass =
  verified === 24 &&
  blocked === 1 &&
  unassigned.length === 0 &&
  trials.every((t) => t.calls === 0 || t.reconciled) &&
  overall.pending === 0 &&
  new Set(cases.filter((c) => c.result === "verified").map((c) => c.sceneId))
    .size === 24;
const summary = {
  suite,
  release,
  provider: "llm",
  model: "qwen4-35b-a3b",
  generated: new Date().toISOString(),
  clock: "1/60 s · Jolt",
  limits: manifest.limits,
  overall,
  modelCalls: overall.calls,
  finalSuiteCalls: byLevel.release.calls,
  officialComparisonCalls: cases.reduce(
    (sum, c) => sum + (c.comparison?.trial.calls ?? 0),
    0,
  ),
  stageSelectionRetries: ledger.filter((x) => x.stage === "goal-check").length,
  byLevel,
  auxiliary: totals(aux),
  auxByCase: Object.fromEntries(
    [...new Set(aux.map((x) => x.caseId!))].map((x) => [
      x,
      totals(aux.filter((a) => a.caseId === x)),
    ]),
  ),
  unassigned: unassigned.length,
  incompleteAccounting: trials
    .filter((r) => r.calls > 0 && !r.reconciled)
    .map((r) => r.trialId),
  firstPass: cases.filter((r) => r.firstWebPass).length,
  verified,
  blocked,
  releasePass,
  required: cases.length,
  retriedTrials: cases.reduce((n, x) => n + Math.max(0, x.trialCount - 1), 0),
  byStage: Object.fromEntries(
    [...new Set(ledger.map((x) => x.stage))].map((k) => [
      k,
      totals(ledger.filter((x) => x.stage === k)),
    ]),
  ),
};
assert.equal(
  Object.values(byLevel).reduce((n, x) => n + x.calls, 0) +
    aux.length +
    unassigned.length,
  ledger.length,
);
mkdirSync(out, { recursive: true });
copyFileSync(
  "docs/development-plans/fixtures/018/cases.json",
  join(out, "manifest.json"),
);
writeJson("summary.json", summary);
writeJson("cases.json", cases);
writeJson("trials.json", trials);
write(
  "model-requests.jsonl",
  ledger.map((row) => JSON.stringify(row)).join("\n") + "\n",
);
csv(
  "cases.csv",
  cases.map((x) => ({
    caseId: x.caseId,
    sceneId: x.sceneId,
    name: x.name,
    expected: x.expected.outcome,
    result: x.result,
    firstWebPass: x.firstWebPass,
    trialCount: x.trialCount,
    finalCalls: x.calls,
    releaseCalls: x.releaseCalls,
    allCalls: x.allCalls,
    tokens: x.totalTokens,
    delivered: x.trial?.deliveries,
    unit: x.expected.unit,
    tick: x.trial?.tick,
    checks: x.trial?.proof?.replay?.checks.length,
    sourceHash: x.trial?.sourceHash,
    programJob: x.trial?.jobId,
    browserRun: x.trial?.runId,
    replayRun: x.trial?.proof?.replay?.runId,
    comparison: x.comparison?.verified,
  })),
);
csv(
  "attempts.csv",
  ledger.map((x) => ({
    attemptId: x.attemptId,
    startedAt: new Date(x.startedAt).toISOString(),
    provider: x.provider,
    model: x.model,
    caseId: x.caseId,
    trialId: x.trialId || trials.find((r) => r.turnId === x.turnId)?.trialId,
    threadId: x.threadId,
    turnId: x.turnId,
    stage: x.stage,
    outcome: x.outcome,
    ms: x.elapsedMs,
    http: x.http,
    tokens: x.tokens,
    input: x.input,
    output: x.output,
    retryOf: x.retryOf,
    agentRunId: x.agentRunId,
  })),
);
const json = JSON.stringify({ summary, cases }).replaceAll("<", "\\u003c");
write(
  "index.html",
  readFileSync("scripts/assistant-report.html", "utf8").replace(
    "__REPORT_JSON__",
    () => json,
  ),
);
console.log(
  "assistant",
  release,
  "cases",
  verified,
  "+",
  blocked,
  "of",
  cases.length,
  "calls",
  overall.calls,
  "unassigned",
  unassigned.length,
  "pending",
  overall.pending,
);
if (!releasePass && process.env.AC_ALLOW_PARTIAL !== "1") process.exitCode = 1;
