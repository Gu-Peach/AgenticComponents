"""Standalone evidence from the isolated original-workbench survey."""

from __future__ import annotations

from collections import Counter

from analysis_tables import LABELS, UNITS, inventory_summary
from common import HERE, IDS, WORK, digest, load
from evaluate import read_trial, evaluate


def report(directory):
    directory.mkdir(exist_ok=True, parents=True)
    inventory = load(WORK / "inventory.json")
    stats = inventory_summary(inventory)
    frozen = load(WORK / "freeze.json")
    lines = []
    all_ticks = 0
    total_requests = 0
    for sid in IDS:
        run = "gauged" if sid in ("S03", "S15", "S16") else "survey"
        paths = [WORK / "runs" / run / f"{sid}-O.M0.{rep}.json.gz" for rep in (1, 2, 3)]
        original = [read_trial(WORK / "runs/survey" / p.name) for p in paths]
        same = all(
            t["frameHash"] == original[0]["frameHash"] and t["world"] == original[0]["world"]
            for t in original
        )
        if not same or len({digest(p) for p in paths}) != 1:
            raise ValueError("Repeated measurements differ " + sid)
        data = read_trial(paths[0])
        if data["frameHash"] != original[0]["frameHash"] or data["world"] != original[0]["world"]:
            raise ValueError("Sampling changed the baseline " + sid)
        assessment = evaluate(data)["assessment"]
        if not assessment["conformant"]:
            raise ValueError("Unexpected nominal result " + sid)
        source = inventory["scenes"][sid]
        time = data["ticks"]
        all_ticks += time
        total_requests += assessment["submissions"]
        complete = "交付合格" if assessment["complete"] else "预期停止"
        measure = str(assessment["observed"]) + "/" + str(assessment["required"]) + " " + UNITS[sid]
        lines.append(
            f'| [{sid}](../../../../apps/public/scene/{sid}/task-spec.json) | {LABELS[sid]} | {source["controls"]["invoke"]} | {assessment["submissions"]} | {time:,} | {measure} | {complete} |'
        )
    aligned = sum(b["41"] == b["73"] == b["published"] for b in frozen["builds"].values())
    body = f"""# S01–S18 原任务回放 · M0

**17 场完成订单，1 场按预期受控停止。** 全部 18 场用原订单和原任务书，每场从独立物理世界启动 3 次。逐帧请求、反馈、资源摘要及物理账本在场景内一致。各行显示一次运行，三轮合计 {all_ticks*3:,} tick。

| 场景 | 工艺 | 静态调用点 | 实际下发请求 | tick | 合格目标的实际交付量 | 判定 |
| --- | --- | ---: | ---: | ---: | ---: | --- |
{chr(10).join(lines)}

件、瓶、盘和套采用各自任务书的单位，不跨行加总。S16 的八盘含 384 箱和 16 张隔板，S17 的十五件成品另核五件骨架移除。S06 四件任务中的前三件只完成入库，M04 仍由低位 L1 承载，整单出库数为零。第四件因带载净空不足而停止。停止符合预期，交付率仍记 0/4。

## 证据范围

- 本表测量工作台原实现 M0，使用真实 GLB、固定 1/60 秒步长和 Jolt 仿真。按代码中的 validation 模式准备，保留发布包的阻断项。结果不能替代硬件测试、生产准入或未走路径的证明。
- 两轮独立构建分别使用哈希种子 41 与 73，{aligned}/18 的包逐字节等同于发布文件。每轮订单共下发 {total_requests:,} 条设备请求。{stats["calls"]} 个静态调用点涉及 {stats["signatures"]} 个调用签名，其中 {stats["reused"]} 个被多个场景使用。
- 验收从冻结任务书和原始物理回执重算。S03 补采实际倒置方向，S15 补采发车时关节与持件状态，S16 补采每个托盘到达时的物料身份、层高和包装膜。补采前后的逐帧摘要与物理终态相同。
- 这些场景均参与过开发。重复用来发现不稳定行为，独立场景数仍为 18。研究原型、历史符号验证和外部控制器的结果单列。
"""
    (directory / "原任务基线.md").write_text(body, encoding="utf8", newline="\n")
    print("M0", all_ticks, total_requests, aligned)


if __name__ == "__main__":
    report(HERE.parent / "results/2026-12-14")
