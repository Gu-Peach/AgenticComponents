import type { Prompt, Report } from "@/contracts/assistant";
import type { JobResult } from "@/contracts/jobs";
import type { Turn, Work } from "./history";

export function outcome(
  p: Prompt,
  requested?: string,
): "plan" | "build" | "deliver" {
  if (
    p.scope === "plan" ||
    /先给.{0,5}方案|不(?:要|用)?(?:制作|生成).{0,3}(?:程序|代码)|仅规划|只规划|先不生成/.test(
      p.text,
    )
  )
    return "plan";
  if (
    p.scope === "build" ||
    /不要运行|不启动|先别跑|只生成|暂不运行|仅生成|不要仿真/.test(p.text)
  )
    return "build";
  if (p.scope === "run" || requested === "deliver") return "deliver";
  if (requested === "build") return "build";
  return "plan";
}
type Order = {
  instruction: string;
  requirements: Record<string, unknown>;
  [key: string]: unknown;
};
function object(text: string): Order {
  if (!text.startsWith("{")) return { instruction: text, requirements: {} };
  const o = JSON.parse(text);
  if (typeof o.instruction !== "string") throw Error("订单缺少正文");
  return { ...o, requirements: { ...o.requirements } };
}
export function mergeDraft(draft: string | undefined, text: string) {
  if (!draft) return text;
  const prev = draft.replace(/总量待确认[。.]?/g, "");
  // Quantity at the front stays distinct from per-pallet content and slot numbers.
  return /^(?:总共|总量|一共|按)?\s*[0-9一二两三四五六七八九十]+\s*(件|瓶|套|扇|盘|张|箱)/.test(
    text,
  )
    ? text + " " + prev
    : prev + " " + text;
}
export function canChooseExits(text: string) {
  return (
    /不同(?:的可达)?出料口|不同出口|不同的出口|由现场分配|出口自选/.test(
      text,
    ) && !/C\d+\.exit/i.test(text)
  );
}
export function quantityEvidence(text: string) {
  // Packaging separators and per-tray quantities alone do not set production volume.
  return (
    text.match(
      /(?:[0-9一二两三四五六七八九十]+\s*(?:张空|空)?(?:件|瓶|箱|托盘|盘|套|张(?!垫板)|扇)|这件|该件|单件)/g,
    ) ?? []
  );
}
export function bindSelection(
  order: string,
  args: Record<string, string>,
  t: Turn,
) {
  const o = object(order);
  if (args.actor) {
    const id = args.actor.trim();
    if (!t.seenActors?.has(id))
      throw Error("设备必须来自本轮现场观测，请先核对设备编号");
    if (o.requirements.required_actor && o.requirements.required_actor !== id)
      throw Error("已有指定设备，不可替换");
    o.requirements.required_actor = id;
  }
  if (args.outletA || args.outletB) {
    const ids = [args.outletA, args.outletB].map((x) =>
      (x || "").replace(/\.exit$/, ""),
    );
    if (ids[0] === ids[1] || ids.some((id) => !t.seenActors?.has(id)))
      throw Error("需要两个不同的已观测交付口");
    if (!canChooseExits(o.instruction) || o.requirements.delivery_targets) {
      const original = o.requirements.delivery_targets as
        Record<string, string> | undefined;
      const exact = ["A", "B"].every((name, i) => {
        const target =
          original?.[name] ??
          new RegExp(
            name + "\\s*类?\\s*(?:送到|送至|到|至|→)\\s*([\\w-]+\\.exit)",
            "i",
          ).exec(o.instruction)?.[1];
        return target === ids[i] + ".exit";
      });
      if (!exact) throw Error("订单未授权重新分配出口，请保留原始交付条件");
      return args.actor ? JSON.stringify(o) : order;
    }
    if (t.pairing && (ids[0] !== t.pairing.a || ids[1] !== t.pairing.b))
      throw Error(
        "自由分配应避免反向跨带搬运。根据当前装载槽中心与入口的距离，应选 A → " +
          t.pairing.a +
          "、B → " +
          t.pairing.b +
          "。请重新提交。",
      );
    o.requirements.delivery_targets = {
      A: ids[0] + ".exit",
      B: ids[1] + ".exit",
    };
  }
  return args.actor || args.outletA || args.outletB ? JSON.stringify(o) : order;
}
export function amendment(work: Work, text: string, decision: string) {
  const note = /备注|标签|工单名|批次名/.test(text);
  const fields = [
    ...text.matchAll(
      /([+-]?\d+(?:\.\d+)?)\s*(盘|瓶|件|扇|套|张板料|箱|毫秒|秒)/g,
    ),
  ];
  if (fields.length > 1)
    throw Error("请逐项确认变更的数量或时限，避免遗漏其他要求");
  const changed = fields[0];
  if (decision === "reuse") {
    if (
      !note ||
      changed ||
      /出口改|换(?:成|用)设备|变更数量|改到|[A-Z]\d+\./i.test(text)
    )
      throw Error("未能确认只是备注变化，需要重新评估工艺");
    return {
      order: work.order,
      submitted: work.submitted ?? work.order,
      reason: "保留同版工艺与点表 · " + text,
    };
  }
  if (decision !== "replan" || !changed)
    throw Error("请说明实际变更的数量、单位或首个动作时限");
  const o = object(work.submitted ?? work.order),
    n = Number(changed[1]),
    unit = changed[2];
  o.instruction = o.instruction.replace(
    /先(?:给|看|出)[^。]*方案[^。]*。?$/,
    "",
  );
  if (!Number.isSafeInteger(n) || n < 1) throw Error("数量或时限必须为正整数");
  if (unit === "秒" || unit === "毫秒") {
    if (!/首个.*(?:动作|工步).*时限/.test(text))
      throw Error("请明确时限适用的动作");
    const value = n * (unit === "秒" ? 1000 : 1);
    if (value > 86400000) throw Error("执行时限不得超过一天");
    o.requirements.first_action_ms = value;
    o.instruction =
      o.instruction.replace(/首个设备动作执行时限为\d+毫秒。/g, "") +
      "首个设备动作执行时限为" +
      value +
      "毫秒。";
  } else {
    const before = o.instruction,
      quantity =
        /([0-9一二两三四五六七八九十]+)(张?空?(?:托盘|盘|件|瓶|扇|套|张板料|箱))/;
    const old = quantity.exec(before);
    if (!old || !old[2].endsWith(unit)) throw Error("变更单位与原订单不匹配");
    o.instruction = before.replace(quantity, () => String(n) + old[2]);
    o.requirements.count = n;
    for (const k of ["pallet_count", "material_count"])
      if (k in o.requirements) o.requirements[k] = n;
  }
  return {
    order: o.instruction,
    submitted: JSON.stringify(o),
    reason: "工艺约束发生变化 · " + text,
  };
}
export function faultEvidence(
  work: Work | undefined,
  r: Report | undefined,
  source: string,
) {
  if (
    !r ||
    !work?.jobId ||
    r.status !== "failed" ||
    !r.resourcesReleased ||
    r.delivered !== 0 ||
    r.jobId !== work.jobId ||
    !work.trialLimitMs ||
    work.revision
  )
    return;
  const node = /Deadline exceeded: ([A-Za-z0-9_]+) \(running\)/.exec(
    r.fault ?? "",
  )?.[1];
  if (!node) return;
  const suffix = ", execution_limit_ms=" + work.trialLimitMs + ")";
  const lines = source
    .split("\n")
    .filter((l) => l.includes("invoke('" + node + "'") && l.endsWith(suffix));
  if (lines.length !== 1) return;
  return {
    node,
    diagnosis: r.fault,
    trialLimitMs: work.trialLimitMs,
    sourceLine: lines[0].trim(),
    runId: r.runId,
  };
}
export function checkRepair(
  old: JobResult,
  updated: JobResult,
  node: string,
  ms: number,
) {
  const src = old.program?.source ?? "",
    before = src.split("\n").find((l) => l.includes("invoke('" + node + "'"));
  const after = before?.replace(", execution_limit_ms=" + ms + ")", ")");
  if (
    !before ||
    !after ||
    before === after ||
    updated.status !== "ready" ||
    !updated.compiled ||
    !updated.program ||
    old.jobId === updated.jobId ||
    old.program?.hash !== old.compiled?.hash ||
    updated.compiled.hash !== updated.program.hash ||
    old.orderHash !== updated.orderHash ||
    updated.program.hash === old.program?.hash ||
    updated.program.source !== src.replace(before, after) ||
    updated.compiled.goalHash !== old.compiled?.goalHash ||
    updated.snapshotHash !== old.snapshotHash ||
    updated.compiled.pointsHash !== old.compiled?.pointsHash ||
    updated.parentJobId !== old.parentJobId
  )
    throw Error("修订改变了订单、几何、控制结构或其他动作，拒绝启用");
}
