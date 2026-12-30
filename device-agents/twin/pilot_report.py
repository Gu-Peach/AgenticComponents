"""Qualifying evidence, kept separate from the frozen comparison batch."""

from __future__ import annotations

import argparse

from .observe import STAGES, fmt, log
from .run import save
from .scene import BASE, read
from .suite import ROOT


def render(folder):
    gate = read(folder / "gate.json")
    report = BASE / "results" / folder.name
    report.mkdir(parents=True, exist_ok=True)
    a0 = read(ROOT / gate["a0"] / "a0.json")
    ab = a0["checks"]["A0.4"]
    lookup = a0["checks"]["A0.3"]
    save(report / "A0.json", a0)
    lines = [
        "# S16 先导验收",
        "",
        f"本组使用 `{gate['model']}`。先导记录覆盖不同开发版本，单独统计。正式 18 场另用一个固定版本复验。",
        "",
        "## 局部技能检验",
        "",
        f"初次选择命中所需章节 {lookup['first_topic_correct']}/20，继续查阅后 {lookup['references_read']}/20。"
        f"等待时长与门槛均读对 {ab['observation_correct']}/20，通知或等待选对 {ab['action_correct']}/20。"
        f"只切换技能中的追问门槛，配对成功 {ab['pairs']}/10。"
        f"四盒取放、取消、旧版本与损坏记录测试见 [A0 记录](A0.json)，本轮实际请求 {a0['attempts']} 次。",
        "",
        "## 整单与故障",
        "",
        "| 工况 | 执行项 | 确认的交付 | 模型请求 | 首答 | 修正后 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    stages = []
    items = {"nominal": "名义订单", "stress": "组合扰动", "cancel": "持整垛取消"}
    for case in items:
        doc = read(folder / (case + ".json"))
        save(report / (case + ".json"), doc)
        result = read(ROOT / doc["run"] / "final.json")
        metrics = doc["metrics"]
        calls = metrics["calls"]
        n = doc["stats"]["actions"] + doc["stats"]["services"]
        lines.append(
            f"| [{items[case]}]({case}.json) | {n} | {len(result['delivered'])} | {calls['requests']} "
            f"| {fmt(calls['first'])} | {fmt(calls['final'])} |"
        )
        for k in ("allocate", "accept", "choose", "notify", "review"):
            s = metrics["stages"][k]
            stages.append(
                f"| {items[case]} | {STAGES[k]} | {s['requests']} | {fmt(s['first'])} | {fmt(s['final'])} |"
            )
        if case == "stress":
            events = list(log(ROOT / doc["run"]))

    def ts(kind, step=None):
        return next(e["ms"] for e in events if e["kind"] == kind and (not step or e.get("step") == step))

    lines.extend(
        [
            "",
            "每份完整订单包含 322 个工艺动作和 1,185 个内部服务。持载取消按预期停止判断，不能计为交付。"
            "首答按第一次 HTTP 200 的结构及业务校验计分，详细记录中的 first_http 还包括首次网络请求失败。",
            "",
            "## 组合扰动的因果关系",
            "",
            f"- 北侧缺件消息从 {ts('DELAY')} ms 开始延迟 22,000 ms。"
            f"南侧在 {ts('DONE', 'ArmS/M02_01')} ms 完成首组，北侧在 {ts('DONE', 'ArmN/M01_01')} ms 完成首组。",
            f"- 缠膜位在 {ts('BUSY')} ms 被占用，至 {ts('AVAILABLE')} ms 释放，"
            f"首盘在 {ts('START', 'WrapDeck/P01')} ms 进入该段。",
            f"- 过期和重复消息均被隔离。丢失的消息在 {ts('RETRY') - ts('LOST')} ms 后重投，未触发重复交付。",
            "",
            "## 逐阶段",
            "",
            "| 工况 | 阶段 | 请求 | 首答 | 修正后 |",
            "| --- | --- | ---: | ---: | ---: |",
            *stages,
            "",
            "名义和扰动试验使用早期自由文本分工，分工得分只核对覆盖与结构。复查发现分盘器职责可能被误写成缠膜。"
            "持整垛取消复验和正式批次使用受控角色代码，逐台复核具体角色。"
            "名义与扰动两轮同时更改过观测表达和扰动条件，不能仅凭两轮差异归因于某一改动。",
        ]
    )
    (report / "先导验收.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    print(report / "先导验收.md")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("gate")
    render(ROOT / p.parse_args().gate)
