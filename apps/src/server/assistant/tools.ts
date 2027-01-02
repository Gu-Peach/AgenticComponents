import { randomUUID } from "node:crypto";
import { z } from "zod";
import { sha, type JobResult } from "@/contracts/jobs";
import type { ResultBlock, Prompt, Approval } from "@/contracts/assistant";
import { domainJob, domainResult } from "@/server/jobs";
import { askBrowser, type Turn } from "./history";
import type { ToolDef } from "./model";
import { search } from "./search";
import { publicLookup } from "./searchReview";
import {
  amendment,
  bindSelection,
  checkRepair,
  faultEvidence,
  mergeDraft,
  outcome,
  canChooseExits,
} from "./orders";

const registry = {
  delegate_plan: [
    "将新订单的任务拆解与工艺规划委派给规划助手，返回核验过的计划。",
    {},
  ],
  delegate_program: [
    "将有效计划交给工艺程序助手生成并编译程序，不启动仿真。",
    {},
  ],
  scene_inspect: [
    "查看当前场景设备及能力概览，可按设备类别筛选。",
    { filter: "可选设备类型或编号" },
  ],
  device_describe: [
    "读取单个设备的行为、空间接口和信号。",
    { device: "精确的实例编号，如 R1" },
  ],
  plan_inspect: [
    "读取已有工艺路线或点位，不新建订单。",
    { step: "可选 s01 等工步编号", view: "steps 或 points" },
  ],
  program_inspect: ["查看本会话已生成的程序和编译版本。", {}],
  plan_create: [
    "新生产需求或补齐缺项后创建计划。提交原话和设备选择，实际运行仍独立确认。总量不明先追问，不假定总量。",
    {
      goal: "交付订单选 deliver（准备到用户确认），只看方案选 plan，仅生成代码选 build。",
      actor:
        "从本轮现场信息选择一台实际承担工步的关键执行设备，精确实例编号。避免选择物料、货架或无动作模型。",
      outletA: "仅在用户明确委托分拣出口分配时填写所选A类出料设备编号。",
      outletB: "仅在用户明确委托分拣出口分配时填写所选B类出料设备编号。",
      reason: "根据设备能力简述分配依据。",
    },
  ],
  order_amend: [
    "当前已有方案，用户变更订单时判定能否复用。保留原文与数量单位，按同一现场校验。",
    {
      decision: "纯备注变化用 reuse；数量、时限调整用 replan。",
      goal: "后续目标 deliver、plan 或 build",
      reason: "变更所影响的约束或复用依据",
    },
  ],
  program_revise: [
    "在有真实停稳证据时按诊断修订程序，只可撤回过短的临时时限并恢复原设备时限，重新生成、编译。不能修改硬约束。",
    {
      node: "诊断中失败的动作节点完整ID",
      strategy: "restore_contract 表示恢复原契约，hold 表示暂不修订",
      reason: "故障依据及修改范围",
    },
  ],
  program_build: [
    "已取得本次计划且目标为 deliver 或 build 时调用，复用本次已核验的计划生成并编译 DSL。不会启动仿真。",
    {},
  ],
  request_confirmation: [
    "生产任务目标为 deliver 且本版程序已编译时，向用户申请一次启动许可。仅生成或仅规划时不能调用。",
    {},
  ],
  runtime_status: ["只读当前仿真进展与交付回执。", {}],
  runtime_diagnose: ["只读故障或等待诊断，查询位置与运行证据。", {}],
  clarify: [
    "缺少重要生产参数或存在两种解释时，向用户询问缺项，不要向闲聊用户追问。",
    { question: "一个具体问题" },
  ],
  web_search: [
    "检索人物、机构、公司、专业术语、设备型号和最新公开资料。对不认识、无法确定或要求查证的对象先检索。每轮至多一次。",
    {
      query:
        "只选取本条问题中的公开关键词，保留人名或型号，不补充猜测的身份、单位或现场信息",
    },
  ],
} as const;
export type Name = keyof typeof registry;
export function scopeOf(p: Prompt): Prompt["scope"] {
  if (p.scope !== "auto") return p.scope;
  if (publicLookup(p)?.priority) return "read";
  if (
    /只(?:需)?规划|仅规划|不要生成|暂不制作程序|先给.{0,4}方案|仅求点/.test(
      p.text,
    )
  )
    return "plan";
  if (
    /不(?:要|用)?(?:启动|执行|运行|仿真|跑)|先别跑|只生成|仅生成/.test(p.text)
  )
    return "build";
  if (
    /为什么|为何|解释|查[看询]|是否|进度|怎么|哪些|故障|诊断|你好|^hi\b|^hello\b/i.test(
      p.text,
    )
  )
    return "read";
  return "auto";
}
export function available(t: Turn) {
  const { p, session: s } = t,
    scope = scopeOf(p);
  const work = s.work?.key === p.scene.key ? s.work : undefined;
  const result: Name[] = [];
  if (p.failureRun) {
    if (work?.revision?.runId === p.failureRun)
      return ["program_inspect", "request_confirmation"] as Name[];
    if (t.diagnosed === p.failureRun)
      return ["program_revise", "program_inspect"] as Name[];
    return ["runtime_diagnose", "program_inspect"] as Name[];
  }
  const lookup = publicLookup(p);
  if (
    lookup &&
    process.env.TAVILY_API_KEY?.trim() &&
    (!t.interpretation || t.interpretation.intent === "read")
  ) {
    result.push("web_search");
    if (lookup.priority) return result;
  }
  if (p.scene.loaded && p.attach) {
    result.push(
      "scene_inspect",
      "device_describe",
      "runtime_status",
      "runtime_diagnose",
    );
    if (work?.planId) result.push("plan_inspect");
    if (work?.jobId) result.push("program_inspect");
    if (t.interpretation?.intent === "read") return result;
    if (
      t.interpretation &&
      t.interpretation.intent !== "continue" &&
      !p.scene.locked
    ) {
      const safe: Name[] = ["scene_inspect", "device_describe"];
      const latest = s.events.findLast(
        (f) => f.turnId === p.turnId && f.job,
      )?.job;
      if (latest?.status === "ready")
        return (
          t.target === "deliver"
            ? ["request_confirmation", "program_inspect"]
            : ["program_inspect"]
        ) as Name[];
      if (latest?.status === "planned")
        return ["plan_inspect", "device_describe", "program_build"] as Name[];
      if (latest) return [];
      if (t.interpretation.intent === "amend" && work?.planId)
        return [
          "order_amend",
          "plan_inspect",
          "device_describe",
          "clarify",
        ] as Name[];
      if (t.interpretation.intent === "order")
        return [...safe, "clarify", "plan_create"] as Name[];
    }
    if (scope !== "read" && !p.scene.locked && !t.amended) {
      result.push("clarify");
      const latest = s.events.findLast(
        (f) => f.turnId === p.turnId && f.job,
      )?.job;
      // The generated program has no live run yet. At this boundary the
      // assistant may inspect the program, ask a question, or request a grant.
      const deliver = scope === "run" || t.target === "deliver";
      if (deliver && latest?.status === "ready" && work?.jobId === latest.jobId)
        return ["program_inspect", "clarify", "request_confirmation"] as Name[];
      if (!latest && work?.planId && p.scope === "auto")
        result.push("order_amend");
      if (
        !latest &&
        (!p.reuse || !work?.planId) &&
        t.interpretation?.intent !== "amend"
      )
        result.push("plan_create");
      const same = !latest
        ? p.reuse || p.scope === "auto"
        : latest.status === "planned" || latest.status === "ready";
      if (
        same &&
        work?.planId &&
        scope !== "plan" &&
        t.target !== "plan" &&
        !work.jobId
      )
        result.push("program_build");
      if (
        same &&
        work?.jobId &&
        ["run", "auto"].includes(scope) &&
        (deliver || /(?:运行|执行|启动|跑一下|跑起来|仿真|run\b)/i.test(p.text))
      )
        result.push("request_confirmation");
    }
  }
  return result;
}
export function definitions(names: Name[], turn?: Turn): ToolDef[] {
  return names.map((name) => {
    const [description, fields] = registry[name];
    const required =
      name === "device_describe" ||
      name === "web_search" ||
      name === "clarify" ||
      name === "order_amend" ||
      name === "program_revise"
        ? Object.keys(fields)
        : name === "plan_create"
          ? ["goal"]
          : [];
    const constrained =
      name === "plan_create" && turn?.interpretation?.intent === "order";
    if (constrained && turn?.candidates?.length) required.push("actor");
    const allowOutlets =
      constrained &&
      turn?.outlets?.length === 2 &&
      canChooseExits(
        mergeDraft(
          turn.session.work?.key === turn.p.scene.key
            ? turn.session.work.draft
            : undefined,
          turn.p.text,
        ),
      );
    if (allowOutlets) required.push("outletA", "outletB");
    return {
      type: "function",
      function: {
        name,
        description,
        parameters: {
          type: "object",
          additionalProperties: false,
          properties: Object.fromEntries(
            Object.entries(fields)
              .filter(
                ([k]) =>
                  !k.startsWith("outlet") || !constrained || allowOutlets,
              )
              .map(([k, v]) => [
                k,
                {
                  type: "string",
                  description: v,
                  ...(k === "actor" && turn?.candidates?.length
                    ? { enum: turn.candidates }
                    : k.startsWith("outlet") && turn?.outlets?.length === 2
                      ? { enum: turn.outlets }
                      : k === "goal"
                        ? { enum: ["plan", "build", "deliver"] }
                        : k === "decision"
                          ? { enum: ["reuse", "replan"] }
                          : k === "strategy"
                            ? { enum: ["hold", "restore_contract"] }
                            : {}),
                },
              ]),
          ),
          required,
        },
      },
    };
  });
}
export function validate(name: string, data: unknown, names: Name[]) {
  if (!names.includes(name as Name))
    throw Error("此轮没有该工具的权限或缺少前置结果");
  const n = name as Name,
    keys = Object.keys(registry[n][1]);
  const args = z
    .record(z.string(), z.string().max(n === "plan_create" ? 20000 : 480))
    .parse(data);
  if (
    Object.keys(args).some((k) => !keys.includes(k)) ||
    (["web_search", "device_describe", "clarify"].includes(n) &&
      !args[keys[0]]?.trim())
  )
    throw Error("工具参数不匹配");
  return { name: n, args };
}
export function planTable(
  r: JobResult,
  step?: string,
  view?: string,
): ResultBlock {
  const pts = r.points?.points ?? [];
  if (view === "points")
    return {
      kind: "points",
      title: "工艺点 · 世界坐标 m",
      jobId: r.jobId,
      columns: ["点号", "工步", "设备", "位置"],
      rows: pts
        .filter((p) => !step || p.step === step)
        .map((p) => ({
          id: p.id,
          cells: [p.id, p.step, p.actor, p.reference],
          point: p.id,
          step: p.step,
          detail:
            p.position_m.map((x) => x.toFixed(3)).join(" / ") +
            " m · " +
            p.role,
        })),
    };
  return {
    kind: "steps",
    jobId: r.jobId,
    title:
      (r.batches ?? 1) +
      " 批 · " +
      (r.steps?.length ?? 0) +
      " 工步 · " +
      pts.length +
      " 点",
    columns: ["工步", "动作", "设备", "前序"],
    rows: (r.steps ?? [])
      .filter((x) => !step || x.id === step)
      .map((x) => ({
        id: x.id,
        step: x.id,
        cells: [
          x.id,
          x.name,
          [...new Set(x.transitions.map((m) => m.actor))].join("、"),
          x.after.join(" + ") || "—",
        ],
        detail: x.transitions
          .map((m) => m.actor + "." + m.behavior_id)
          .join(" · "),
      })),
  };
}
export const programTable = (r: JobResult): ResultBlock => ({
  kind: "program",
  title: "工艺程序 · 编译通过",
  jobId: r.jobId,
  columns: ["源码", "版本"],
  rows: [
    {
      id: "program",
      cells: ["process.py", r.program!.hash.slice(0, 12)],
      detail: "任务书 " + r.compiled!.goalHash.slice(0, 12),
    },
  ],
});
const snapshot = z
  .object({
    snapshotHash: sha,
    revision: z.number().int(),
    sceneId: z.string(),
    order: z.string().min(1).max(20000),
  })
  .strict();
const readBlock = z.object({
  pairing: z
    .object({
      a: z.string(),
      b: z.string(),
      nearM: z.number().nonnegative(),
      crossM: z.number().nonnegative(),
    })
    .optional(),
  kind: z.enum(["devices", "runtime"]),
  title: z.string().max(200),
  columns: z.array(z.string().max(60)).max(8),
  rows: z
    .array(
      z.object({
        id: z.string().max(160),
        cells: z.array(z.string().max(1500)).max(8),
        actor: z.string().max(160).optional(),
        detail: z.string().max(6000).optional(),
      }),
    )
    .max(500),
});
export function expire(t: Turn) {
  const a = t.session.approval;
  if (a?.state === "pending") {
    a.state = "expired";
    t.emit({ type: "approval.changed", approval: { ...a } });
  }
}
export async function invoke(t: Turn, n: Name, args: Record<string, string>) {
  const { p, session: s, emit } = t;
  const { key } = p.scene;
  const w = s.work?.key === key ? s.work : undefined;
  const block = (result: ResultBlock) => {
    emit({ type: "result.available", block: result });
    return {
      kind: result.kind,
      title: result.title,
      columns: result.columns,
      rows: result.rows.slice(0, 12).map((r) => ({
        id: r.id,
        cells: r.cells,
        detail: r.detail?.slice(0, 450),
      })),
      count: result.rows.length,
    };
  };
  if (n === "web_search") {
    if (!available(t).includes(n)) throw Error("本轮未允许检索公开资料");
    return block(await search(args.query, t.abort.signal));
  }
  if (n === "clarify") {
    s.work = {
      key,
      order: w?.order || "",
      draft: w?.draft ? mergeDraft(w.draft, p.text) : p.text,
      scope: scopeOf(p),
    };
    expire(t);
    emit({ type: "clarification.required", text: args.question });
    return { wait: "clarification" };
  }
  if (
    n === "scene_inspect" ||
    n === "device_describe" ||
    n === "runtime_status" ||
    n === "runtime_diagnose"
  ) {
    const keys = {
      scene_inspect: "scene.inspect",
      device_describe: "device.describe",
      runtime_status: "runtime.status",
      runtime_diagnose: "runtime.diagnose",
    } as const;

    const data = readBlock.parse(await askBrowser(t, keys[n], args));
    if (n === "scene_inspect" || n === "device_describe") {
      t.seenActors ??= new Set();
      const selectable = data.rows.filter((r) => r.actor === r.id);
      selectable.forEach((r) => t.seenActors!.add(r.id));
      const actors = selectable.filter((r) =>
        [
          "robot_arm",
          "human_operator",
          "lift_table",
          "machine_tool",
          "agv",
          "rotary_table",
        ].includes(r.cells[2]),
      );
      const pool = actors.length
        ? actors
        : selectable.filter(
            (r) =>
              ![
                "workpiece",
                "workpiece_carrier",
                "storage_rack",
                "material_source_station",
              ].includes(r.cells[2]),
          );
      if (n === "scene_inspect" || !t.candidates?.length)
        t.candidates = pool.map((r) => r.id);
      const outlets = selectable
        .filter((r) => r.detail?.startsWith("物料出口"))
        .map((r) => r.id);
      if (outlets.length) t.outlets = outlets;
      if (data.pairing) t.pairing = data.pairing;
      return {
        ...block(data),
        candidateActors: t.candidates,
        materialOutlets: t.outlets,
        nearestAssignment: t.pairing,
        inventory: selectable
          .slice(0, 90)
          .map((r) => [r.id, r.cells[2], r.detail?.split(" · ")[0]]),
      };
    }
    if (n === "runtime_diagnose" && p.failureRun) {
      const report = s.events.findLast(
        (x) => x.report?.runId === p.failureRun,
      )?.report;
      if (!w?.jobId || !report || data.rows[0]?.id !== report.runId)
        throw Error("现场与失败版本不匹配");
      const old = await domainResult(w.jobId);
      if (old.program?.hash !== report.programHash)
        throw Error("失败程序已换版");
      const info = faultEvidence(w, report, old.program.source);
      const evidence = block(data);
      if (!info) {
        emit({
          type: "message.delta",
          text: "没有可安全撤回的临时时限，已保留现场，请核对设备与工艺条件。",
        });
        return {
          ...evidence,
          wait: "blocked",
          reason: "无可安全撤回的临时时限，保留现场",
        };
      }
      t.diagnosed = p.failureRun;
      emit({
        type: "message.delta",
        text:
          "本次异常位于 " +
          info.node +
          "。动作未在临时上限 " +
          info.trialLimitMs +
          " ms 内完成。调度器已确认停稳并释放资源，交付数为零。",
      });
      return {
        ...evidence,
        ...info,
        stopConfirmed: true,
        resourcesReleased: true,
        delivered: 0,
        reason:
          "临时执行上限比实际运动耗时短，动作到期未完成。停稳且未交付，可选择撤回临时覆盖，恢复原契约。",
      };
    }
    return block(data);
  }
  if (n === "plan_inspect")
    return block(
      planTable(await domainResult(w!.planId!), args.step, args.view),
    );
  if (n === "program_inspect")
    return block(programTable(await domainResult(w!.jobId!)));
  if (n === "request_confirmation") {
    const r = await domainResult(w!.jobId!);
    if (!r.compiled || !r.program || r.status !== "ready")
      throw Error("需要先编译同版程序");
    if (p.scene.locked && !w?.revision) throw Error("请先停止当前运行");
    t.abort.signal.throwIfAborted();
    expire(t);
    const approval: Approval = {
      id: randomUUID(),
      jobId: r.jobId,
      programHash: r.program.hash,
      goalHash: r.compiled.goalHash,
      snapshotHash: r.snapshotHash,
      sceneId: r.sceneId,
      revision: r.revision,
      order: w!.order,
      replaces: w?.revision,
      state: "pending",
      expires: Date.now() + 15 * 60000,
    };
    s.approval = { ...approval, page: t.page, turnId: p.turnId };
    emit({ type: "approval.required", approval });
    return { wait: "confirmation" };
  }

  const repair = n === "program_revise",
    build = n === "program_build" || repair;
  const report = s.events.findLast(
    (f) => f.report?.runId === p.failureRun && !!p.failureRun,
  )?.report;
  let old: JobResult | undefined;
  if (repair) {
    if (args.strategy === "hold")
      return { wait: "blocked", reason: args.reason };
    if (
      !w?.jobId ||
      !report ||
      t.diagnosed !== report.runId ||
      args.strategy !== "restore_contract" ||
      !args.reason?.trim()
    )
      throw Error("缺少同版诊断与明确修订依据");
    old = await domainResult(w.jobId);
    const info = faultEvidence(w, report, old.program?.source ?? "");
    if (
      !info ||
      info.node !== args.node ||
      old.program?.hash !== report.programHash
    )
      throw Error("修订动作与失败节点不匹配");
  }
  const amend = n === "order_amend";
  if (amend && !w?.planId) throw Error("缺少原计划");
  const changed = amend ? amendment(w!, p.text, args.decision) : undefined;
  if (amend) {
    if (!args.reason?.trim()) throw Error("请说明选择依据");
    const reuse = args.decision === "reuse";
    const oldPlan = await domainResult(w!.planId!);
    if (
      !p.scene.jobId ||
      ![w!.planId, w!.jobId].includes(p.scene.jobId) ||
      oldPlan.revision !== p.scene.revision ||
      oldPlan.sceneId !== p.scene.id
    )
      throw Error("现场或所选计划已变化，不能对旧版本改单");
    if (reuse) {
      t.amended = true;
      w!.note = p.text;
      emit({
        type: "order.decision",
        decision: { kind: "reuse", prior: w!.planId, reason: args.reason },
      });
      return {
        wait: "reuse",
        status: "reused",
        reason: changed!.reason,
        jobId: w!.planId,
      };
    }
    emit({
      type: "order.decision",
      decision: { kind: "replan", prior: w!.planId, reason: args.reason },
    });
  }
  const order = build
    ? w!.order
    : (changed?.order ?? mergeDraft(w?.draft, p.text));
  if (n === "plan_create" && t.interpretation?.intent === "order") {
    if (!t.candidates?.length)
      throw Error("尚未取得现场执行设备清单，请先进行现场查询");
    if (!t.candidates.includes(args.actor))
      throw Error(
        "请从已观测的候选执行设备中选择一个有效 actor：" +
          t.candidates.join(", "),
      );
    if (
      canChooseExits(order) &&
      t.outlets?.length === 2 &&
      (!args.outletA || !args.outletB)
    )
      throw Error("请依据已观测出口选择两个不同的分类去向");
  }
  const frozen = old
    ? {
        sceneId: old.sceneId,
        revision: old.revision,
        snapshotHash: old.snapshotHash,
        order: w!.submitted ?? order,
      }
    : snapshot.parse(
        await askBrowser(t, "snapshot", {
          order,
          source: p.scope === "auto" ? "message" : "form",
        }),
      );
  if (frozen.sceneId !== p.scene.id || frozen.revision !== p.scene.revision)
    throw Error("场景已切换，取消提交");
  if (!old && p.scope === "auto" && frozen.order !== order)
    throw Error("普通对话订单与用户提交不一致，请重新确认现场");
  frozen.order = build
    ? (w!.submitted ?? frozen.order)
    : (changed?.submitted ?? bindSelection(frozen.order, args, t));
  if (!build) {
    t.target = outcome(p, t.target ?? args.goal);
    if (args.actor)
      emit({
        type: "order.decision",
        decision: {
          kind: "assignment",
          actor: args.actor,
          reason: args.actor + " · " + (args.reason || "指定执行设备"),
        },
      });
  }
  if (repair) t.target = "deliver";
  if (build) {
    const plan = await domainResult(w!.planId!);
    if (plan.snapshotHash !== frozen.snapshotHash || plan.status !== "planned")
      throw Error("计划已失效，请重新规划");
  }
  t.abort.signal.throwIfAborted();
  expire(t);
  const result = await domainJob(
    {
      ...frozen,
      clientRequestId: randomUUID(),
      mode: build ? "generate" : "plan",
      trialLimitMs: build && !repair ? t.trialLimitMs : undefined,
      provider: "local",
      controlCall: false,
      resume: build ? w?.planId : undefined,
      parentJobId: build ? w?.planId : undefined,
    },
    (id) => {
      t.jobId = id;
      emit({ type: "job.started", jobId: id, text: order });
    },
    (jobEvent) => emit({ type: "job.progress", jobEvent }),
  );
  t.jobId = undefined;
  const { jobId, status, points, error } = result;

  if (repair && old) {
    checkRepair(old, result, args.node, w!.trialLimitMs!);
    emit({
      type: "order.decision",
      decision: {
        kind: "repair",
        node: args.node,
        prior: old.jobId,
        reason:
          "已移除该动作的临时时限，保留原设备契约和任务书。新版编译通过，请核对后确认重跑。",
      },
    });
  }
  s.work = {
    key,
    order,
    submitted: frozen.order,
    target: t.target,
    note: amend || build ? w?.note : undefined,
    trialLimitMs: build && !repair ? t.trialLimitMs : undefined,
    revision:
      old && report
        ? {
            runId: report.runId,
            jobId: old.jobId,
            node: args.node,
            before: w!.trialLimitMs + " ms",
            after: "原设备执行时限",
          }
        : undefined,
    planId: build ? w?.planId : status === "planned" ? jobId : undefined,
    jobId: build && status === "ready" ? jobId : undefined,
    draft: status === "clarify" ? order : undefined,
    scope: scopeOf(p),
  };
  emit({
    type: "job.result",
    job: {
      jobId,
      status,
      order,
      error,
      points: points?.points.length ?? 0,
      segments: points?.segments.length ?? 0,
      hash: result.program?.hash,
    },
  });
  if (status === "clarify") {
    emit({ type: "clarification.required", text: error?.message });
    return { wait: "clarification" };
  }
  if (status !== "planned" && status !== "ready") return { status, error };
  const resultBlock = block(build ? programTable(result) : planTable(result));
  if (t.target === "plan" && status === "planned")
    return { status, ...resultBlock, objective: t.target, wait: "planned" };
  if (t.target === "build" && status === "ready")
    return { status, ...resultBlock, objective: t.target, wait: "ready" };
  return {
    status,
    ...resultBlock,
    objective: t.target,
    phase:
      status === "ready" ? "已编译尚未启动，需确认后才可运行" : "计划已冻结",
  };
}
