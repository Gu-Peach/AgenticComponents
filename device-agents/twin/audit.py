"""Read independent task specs only after simulation. Reconstruct results from the event log."""

from __future__ import annotations

import json
import re
from collections import Counter

from .goals import GoalChecks, overlaps
from .scene import read


def signature(row):
    return row["device"], row["behavior"], json.dumps(row["args"], ensure_ascii=False, sort_keys=True)


class Audit(GoalChecks):
    def __init__(self, scene, records, final):
        self.scene, self.events, self.final = scene, records, final
        self.goal = read(scene.folder / scene.spec["goal"])
        self.exp = self.goal["expected"]
        self.tests = []
        self.handled = []
        self.stats = {}
        self.done = [r for r in records if r["kind"] == "DONE"]
        self.actions = [r for r in self.done if not r["service"]]
        self.ids = self.exp["material_ids"]
        self.pids = self.exp["pallet_ids"]

    def check(self, label, passed, detail=""):
        self.tests.append(dict(name=label, passed=bool(passed), detail=detail))

    def goal_test(self, spec, passed, detail=""):
        self.handled.append(spec["kind"])
        self.check(spec["kind"], passed, detail)

    def select(self, op=None, dev=None, *, item=None, **fields):
        return [
            r
            for r in self.done
            if (not op or r["behavior"] == op)
            and (not dev or r["device"] == dev)
            and (item is None or r["subject"] == item)
            and all(r["args"].get(k) == v for k, v in fields.items())
        ]

    def common(self, plan, error=None):
        rows = self.events
        self.check(
            "订单与场景相符",
            self.goal["scene_id"] == self.scene.id
            and self.ids == self.scene.materials
            and self.pids == list(self.scene.pallets)
            and len(self.ids) == self.exp["material_count"]
            and len(self.pids) == self.exp["pallet_count"],
        )
        self.check(
            "单一运行与事件时序",
            len({r["run"] for r in rows}) == 1
            and all(
                a["ms"] <= b["ms"] and a["seq"] + 1 == b["seq"]
                for a, b in zip(rows, rows[1:], strict=False)
            ),
        )
        outgoing, ack, starts, completed, proposals = {}, {}, {}, {}, {}
        valid = True
        state = {}
        last_end = {}
        for r in rows:
            dev, k, key = r["device"], r["kind"], r.get("step")
            if k == "STATE":
                state[dev] = r["state"]
            if k == "ACTION_COMPLETED":
                prev = completed.get(key, {})
                valid &= (
                    r["message"] not in outgoing
                    and dev == prev.get("device")
                    and r["request"] == prev.get("request")
                    and r["subject"] == prev.get("subject")
                )
                outgoing[r["message"]] = r
            elif k == "ACK":
                sent = outgoing.get(r["message"], {})
                edge = (r["predecessor"], key)
                valid &= (
                    sent.get("recipient") == dev
                    and sent.get("successor") == key
                    and sent.get("step") == r["predecessor"]
                    and sent.get("device") == r["sender"]
                    and sent.get("subject") == r["subject"]
                    and sent.get("request") == r["request"]
                    and edge not in ack
                    and key in plan
                    and dev == plan[key].device
                    and edge[0] in plan[key].after
                )
                ack[edge] = r
            elif k == "PROPOSE":
                valid &= (
                    key in plan
                    and dev == plan[key].device
                    and key in r["candidates"]
                    and all((p, key) in ack for p in plan[key].after)
                    and key not in proposals
                )
                proposals[key] = r
            elif k == "START":
                valid &= (
                    key in proposals
                    and key not in starts
                    and state.get(dev) == "EXECUTING"
                    and r["ms"] >= last_end.get(dev, 0)
                )
                starts[key] = r
            elif k == "DONE":
                start = starts.get(key, {})
                valid &= (
                    key in plan
                    and key not in completed
                    and state.get(dev) == "VERIFYING"
                    and r["ms"] > r["start_ms"] == start.get("ms")
                    and r["request"] == start.get("request")
                    and dev == start.get("device") == plan[key].device
                    and r["args"] == plan[key].args
                    and r["behavior"] == plan[key].op
                    and r["subject"] == plan[key].subject
                    and r["service"] == plan[key].service
                )
                completed[key] = r
                last_end[dev] = r["ms"]
        self.check(
            "设备提案、状态和消息因果关系",
            valid and len({e["request"] for e in starts.values()}) == len(starts),
        )
        self.check("已发送的依赖消息均确认", len(ack) == len(outgoing))
        self.stats.update(
            actions=len(self.actions),
            services=len(self.done) - len(self.actions),
            devices=len(last_end),
            messages=len(outgoing),
            cross_device=sum(m["recipient"] != m["device"] for m in outgoing.values()),
            acks=len(ack),
            ignored=sum(r["kind"] in ("STALE", "DUPLICATE") for r in rows),
        )
        if error is None:
            self.check(
                "工步完整且每个激活只执行一次",
                set(completed) == set(starts) == set(plan)
                and len(ack) == sum(len(s.after) for s in plan.values()),
            )
            self.check(
                "所有设备空闲且无持件",
                state and set(state.values()) == {"IDLE"} and not self.final["held"],
            )

    def packaging(self):
        target = self.goal["all"][0]
        expected = Counter(s.signature() for s in self.scene.reference().values())
        self.check(
            "工艺动作与源程序逐项匹配（含参数和次数）",
            Counter(signature(r) for r in self.actions) == expected,
        )
        groups = self.select("pick_and_place")
        self.check(
            "整垛进料、主线限位及逐盘分离",
            len(self.select(dev="Gate")) == 1
            and [r["subject"] for r in self.select("@dispense")] == self.pids,
        )
        self.check(
            "叉车整垛及逐盘转运",
            [r["subject"] for r in self.select("transport_group")] == ["stack", *self.pids],
        )
        delivered = self.select("transport_to_position", "End", target=target["receiver"])
        self.check(
            "最后一盘留在出口，其余全部离开",
            self.final["exit"] == self.pids[-1]
            and self.final["stages"]
            == {p: "discharged" if p != self.pids[-1] else "delivered" for p in self.pids}
            and [r["subject"] for r in self.select("release_material", "End")] == self.pids[:-1],
        )
        self.check(
            "转台、横移台已复位，工位腾空",
            self.final["positions"].get("Rail") == "Rail.receive"
            and self.final["angles"] == {"Wrap": 0, "Turn": 0}
            and not any(self.final[k] for k in ("wrapper", "shuttle", "table", "in_bay")),
        )
        sides = self.scene.env[0]["sides"]
        fed, picked, pads = [], [], []
        for side in sides:
            rows = self.select("@feed", side["source"])
            n = len(rows)
            fed.extend(r["subject"] for r in rows)
            self.check(
                f"{side['source']} 逐盒交替进入两个缓存",
                2 * n == target["box_count"]
                and all(r["args"]["target"] == side["buffers"][j % 2] for j, r in enumerate(rows)),
                str(n),
            )
        valid_pallets = []
        for i, pid in enumerate(self.pids):
            side = sides[i % 2]
            rows = [r for r in groups if r["facts"]["pallet"] == pid]
            needed = target["boxes_per_layer"] // target["boxes_per_pick"]
            pattern = []
            for layer in range(target["layers"]):
                if layer:
                    pattern.extend([1] * target["sheets_between_layers"])
                pattern.extend([target["boxes_per_pick"]] * needed)
            ok = [len(r["facts"]["members"]) for r in rows] == pattern
            ok &= [r["device"] for r in rows] == [side["robot"]] * len(pattern)
            bay = side["bays"][(i // 2) % len(side["bays"])]
            ok &= len(self.select("transport_to_position", bay, item=pid, target=bay + ".load")) == 1
            actual = []
            count = 0
            for r in rows:
                members = r["facts"]["members"]
                slots = r["facts"]["slots"]
                ok &= len(members) == len(slots)
                actual.extend(zip(members, slots, strict=False))
                if len(members) == 1:
                    pads.extend(members)
                    ok &= r["args"]["source"] == side["magazine"] + ".top"
                else:
                    picked.extend(members)
                    ok &= r["args"]["source"] == side["buffers"][count % 2] + ".pick"
                    cells = [re.fullmatch(re.escape(pid) + r"\.L(\d+)R(\d+)C(\d+)", x) for x in slots]
                    if not all(cells):
                        ok = False
                    else:
                        coords = [tuple(map(int, x.groups())) for x in cells]
                        rr, cc = {x[1] for x in coords}, {x[2] for x in coords}
                        ok &= (
                            len(set(coords)) == 4
                            and len(rr) == len(cc) == 2
                            and max(rr) - min(rr) == max(cc) - min(cc) == 1
                            and {x[0] for x in coords} == {count // needed + 1}
                        )
                    count += 1
            ok &= actual == [(x["material"], x["target"]) for x in self.scene.pallets[pid]]
            ok &= all(self.final["slots"].get(m) == t for m, t in actual)
            ok &= self.final["wrapped"].get(pid) == 360
            ok &= [r["args"]["angleTag"] for r in self.select(dev="Wrap", item=pid)] == [180, 0]
            ok &= [r["args"]["angleTag"] for r in self.select(dev="Turn", item=pid)] == [90, 0]
            self.check(
                f"{pid} 逐槽、2×2 抓取、层间垫板及转角",
                ok,
                str([len(r["facts"]["members"]) for r in rows]),
            )
            if ok:
                valid_pallets.append(pid)
        self.check(
            "两侧机械臂确实重叠工作",
            all(
                any(
                    overlaps(a, b)
                    for a in groups
                    if a["facts"]["pallet"] == p
                    for b in groups
                    if b["facts"]["pallet"] == q
                )
                for p, q in zip(self.pids[::2], self.pids[1::2], strict=True)
            ),
        )
        self.goal_test(
            target,
            valid_pallets
            == target["pallets"]
            == self.pids
            == [r["subject"] for r in delivered]
            == self.final["delivered"]
            and len(picked) == target["box_count"]
            and len(pads) == target["sheet_count"]
            and Counter(picked) == Counter(fed)
            and Counter(picked + pads) == Counter(self.ids)
            and not any(self.final["pads_left"].values()),
        )
        self.stats.update(
            boxes=len(picked),
            sheets=len(pads),
            groups=len(groups),
            turns=sum(v == 360 for v in self.final["wrapped"].values()),
            forklift_trips=len(self.select("transport_group")),
        )

    def evaluate(self, plan, error=None):
        self.common(plan, error)
        if self.scene.id == "S06" and self.scene.params["Workpiece"]["height_m"] > 0.39:
            self.check("原始四件任务按预期停止", error and error["code"] == "TARGET_UNREACHABLE")
            if error and error["code"] == "TARGET_UNREACHABLE":
                self.warehouse_stop()
            return all(t["passed"] for t in self.tests)
        if self.scene.id == "S16" and not error:
            self.packaging()
        elif not error:
            if self.scene.id == "S01":
                self.check("分拣有效并行", self.together(["R1", "R2"], self.select("pick_and_place")))
            for t in self.goal["all"]:
                try:
                    self.goal_test(t, self.requirement(t))
                except (KeyError, IndexError, ValueError, TypeError) as exc:
                    self.goal_test(t, False, f"证据缺失或格式错误 {exc}")
        else:
            self.check("完整执行", False, error["reason"])
        self.check(
            "全部任务条款均有判据", Counter(self.handled) == Counter(c["kind"] for c in self.goal["all"])
        )
        return bool(self.tests) and all(row["passed"] for row in self.tests)
