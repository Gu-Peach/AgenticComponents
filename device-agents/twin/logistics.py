"""Shared-resource decisions for row loading, machine tending and parallel palletizing."""

from __future__ import annotations

from .handling import Cell
from .scene import require


class Rows(Cell):
    """S13"""

    def __init__(self, scene):
        super().__init__(scene)
        self.staged, self.loaded = [], []
        self.strokes = []
        self.heights = scene.devices[self.cfg["lift"]]["model"]["simulation"]
        self.positions[self.cfg["lift"]] = self.heights["receive_height_m"]
        self.positions[self.cfg["pusher"]] = 0

    def commit(self, s, now):
        a, dev, m, c = s.args, s.device, s.subject, self.cfg
        if dev == c["roller"]:
            require(
                a["target"] == c["columns"][len(self.staged)]
                and not self.positions[c["pusher"]]
                and m not in self.at,
                "排料列或推板状态错误",
            )
            self.staged.append(m)
            self.at[m] = a["target"]
        elif dev == c["lift"]:
            state = "departure" if len(self.loaded) == len(self.scene.items) else "loading"
            height = self.heights[state + "_height_m"]
            require(abs(a["move_to_level"] - height) < 0.002, "升降台未调平")
            self.positions[dev] = height
        elif dev == c["pusher"]:
            travel = a["position_m"]
            if travel == 0:
                require(self.positions[dev] > 0, "未推料即回程")
                self.positions[dev] = 0
                return
            bounds = self.scene.devices[dev]["model"]["simulation"]["limits_m"]
            pitch = self.scene.params[self.scene.template]["slot_pitch_z_m"]
            require(
                bounds[0] < travel <= bounds[1]
                and self.positions[dev] == 0
                and (not self.strokes or abs(self.strokes[-1] - travel - pitch) < 0.002),
                "推板行程异常",
            )
            require(
                self.at[c["pallet"]] == c["dock"]
                and self.positions[c["lift"]] == self.heights["loading_height_m"]
                and len(self.staged) == len(c["columns"]),
                "缺件或未对齐",
            )
            self.positions[dev] = travel
            self.strokes.append(travel)
            for item in self.staged:
                self.at[item] = self.scene.items[item]["target"]
            self.loaded.extend(self.staged)
            members, self.staged = self.staged, []
            return {"row": members}
        elif dev == c["deck"] and s.op == "transport_to_position":
            if a["target"] == c["exit"]:
                require(
                    len(self.loaded) == len(self.scene.items)
                    and not self.positions[c["pusher"]]
                    and self.positions[c["lift"]] == self.heights["departure_height_m"],
                    "托盘尚不可出线",
                )
            self.at[m] = a["target"]
        elif s.op == "release_material":
            return self.release(m, c["exit"])
        else:
            require(False, "未知排料工步")


class Tending(Cell):
    """S14. MC1 and MC2 compete for R1, and R1 also serves the infeed."""

    def __init__(self, scene):
        super().__init__(scene)
        self.blank, self.output = None, None
        self.queue = []
        self.loaded = []
        self.occupied = {}

    def ready(self, s):
        c, m = self.cfg, s.subject
        if s.device == c["infeed"] and self.blank:
            return "取料位仍有 " + self.blank
        if s.op == "pick_and_place":
            if s.args["source"] == c["pickup"]:
                if self.queue:
                    return "让已完工的工件先卸料"
                if self.blank != m:
                    return f"等待 {m} 到取料位"
                if self.scene.jobs[m]["machine"] in self.occupied:
                    return "目标车床仍占用"
            else:
                if not self.queue or min(self.queue)[2] != m:
                    return "等待最早完工的工件卸料"
                if self.output is not None:
                    return f"等出料线释放 {self.output}"
        return ""

    def rank(self, s):
        if s.op == "pick_and_place" and s.args["target"] == self.cfg["deposit"]:
            return (0, self.done_ops[s.subject]["ms"])
        return (1, 0)

    def commit(self, s, now):
        d, a, m, c = s.device, s.args, s.subject, self.cfg
        job = self.scene.jobs.get(m, {})
        if d == c["infeed"]:
            require(not self.blank and a["target"] == c["pickup"], "进料点占用或错误")
            self.blank = m
            self.at[m] = c["pickup"]
        elif s.op == "pick_and_place":
            machine = job["machine"]
            if a["source"] == c["pickup"]:
                require(
                    self.blank == m and a["target"] == job["station"] and machine not in self.occupied,
                    "毛坯或车床不匹配",
                )
                self.blank = None
                self.occupied[machine] = m
                self.loaded.append(m)
            else:
                require(
                    self.occupied.get(machine) == m
                    and m in self.done_ops
                    and a["target"] == c["deposit"]
                    and not self.output,
                    "卸料口或成品身份错误",
                )
                del self.occupied[machine]
                self.queue.remove(min(self.queue))
                self.output = m
            self.place(d, m, a["target"])
            return {"station": machine, "occupied": dict(self.occupied)}
        elif s.op == "machine_material":
            require(self.occupied.get(d) == m and self.at[m] == job["station"], "机床未装夹本件")
            self.queue.append((now, self.scene.materials.index(m), m))
            return self.process(m, s, now)
        elif s.op == "move_to_pose":
            self.retreat(s)
        elif d == c["outfeed"] and s.op == "transport_to_position":
            require(m == self.output and self.at[m] == c["deposit"], "出料带缺件")
            self.at[m] = a["target"]
        elif d == c["outfeed"] and s.op == "release_material":
            require(m == self.output and m in self.done_ops, "交付前缺少加工")
            self.output = None
            return self.release(m, c["exit"])
        else:
            require(False, "未知上下料工步")

    def snapshot(self):
        return super().snapshot() | dict(
            occupied=self.occupied, unload_queue=self.queue, blank=self.blank, output=self.output
        )


class ParallelPallets(Cell):
    """S18. A single belt alternates arrivals while two robots can work at once."""

    def __init__(self, scene):
        super().__init__(scene)
        self.lanes = self.cfg["lanes"]
        self.positions[self.cfg["input_shuttle"]] = self.lanes[0]["in_rail"]
        self.arrivals = 0
        self.parked = {}
        self.loaded = {p: [] for p in scene.pallets}
        self.index = {p: i for i, p in enumerate(scene.pallets)}

    def duration(self, step, default):
        c = self.cfg
        if step.device == c["box_line"]:
            period = self.scene.params[c["source"]]["cycle_time_s"]
            gap = c["feed_gap_m"] / self.scene.params[step.device]["speed_mps"]
            return round(1000 * max(period, gap))
        return super().duration(step, default)

    def ready(self, step):
        if step.device == self.cfg["box_line"]:
            if step.args["target"] != self.lanes[self.arrivals % len(self.lanes)]["pickup"]:
                return "等待另一支路交替进料"
        return ""

    def commit(self, s, now):
        d, a, obj, c = s.device, s.args, s.subject, self.cfg
        if s.op == "move_to_pose":
            self.retreat(s)
            return
        if s.op == "move_to_location":
            self.positions[d] = a["target"]
            return
        if d == c["box_line"]:
            require(obj not in self.at and a["target"] not in self.at.values(), "重复进料或取料点未清空")
            self.at[obj] = a["target"]
            self.arrivals += 1
            return
        if s.op == "pick_and_place":
            pid = a["target"].split(".")[0]
            lane = self.lanes[self.index[pid] % 2]
            require(
                self.at[pid] == lane["load"]
                and d == lane["robot"]
                and a["source"] == lane["pickup"]
                and self.scene.items[obj]["target"] == a["target"],
                "跨线放件或错槽",
            )
            self.place(d, obj, a["target"])
            self.loaded[pid].append(obj)
            return {"pallet": pid}
        idx = self.index[obj]
        lane = self.lanes[idx % len(self.lanes)]
        if d == c["infeed"]:
            require(self.at[obj] == "stock", "重复空盘")
        elif d == lane["conveyor"]:
            if a["target"] == lane["load"]:
                require(
                    self.at[obj] == c["infeed"] + ".receive"
                    and self.positions[c["input_shuttle"]] == lane["in_rail"],
                    "进料横移台未对接",
                )
            else:
                require(
                    all(self.home.values())
                    and self.positions[c["output_shuttle"]] == lane["out_rail"]
                    and self.loaded[obj] == [i["material"] for i in self.scene.pallets[obj]],
                    "出线时尚未装满或未对接",
                )
        elif d == c["exit_line"]:
            require(
                self.positions[c["output_shuttle"]] == c["output_shuttle"] + ".out"
                and self.at[obj] == lane["conveyor"] + ".merge"
                and a["target"] == c["parking_points"][idx],
                "出料端点错误",
            )
            self.parked[obj] = a["target"]
            self.delivered.append(obj)
        else:
            require(False, f"错误装盘线 {d}")
        self.at[obj] = a["target"]

    def snapshot(self):
        return super().snapshot() | dict(loaded=self.loaded, parked=self.parked)


class Cutting(Cell):
    """S17. Cutting creates three traceable parts, then a skeleton remains."""

    def __init__(self, scene):
        super().__init__(scene)
        self.bins = {row["group"]: row for row in self.cfg["bins"]}
        self.stock = {k: [] for k in self.bins}
        self.shipments = {}
        self.sorted_parts = set()
        self.terminal = None
        self.at = {k: v for k, v in self.at.items() if scene.jobs[k]["kind"] == "sheet"}
        # The transport branches run in parallel with cutting. Join the placement
        # receipts of this bin only, so one full bin need not wait for the others.
        for task in self.plan.values():
            if task.op == "transport_group":
                dest = self.bins[task.subject]["point"]
                task.after.update(
                    k
                    for k, p in self.plan.items()
                    if p.op == "pick_and_place" and p.args["target"] == dest
                )

    def ready(self, s):
        if s.op == "transport_group" and len(self.stock[s.subject]) < self.cfg["threshold"]:
            return f"{s.subject} 尚未满箱"
        if s.op == "transport_group" and self.terminal:
            return "等待末端交付上一个料组"
        return ""

    def begin(self, s, now):
        super().begin(s, now)
        if s.op == "transport_group":
            group = s.subject
            require(
                len(self.stock[group]) == self.cfg["threshold"]
                and s.args["source"] == self.bins[group]["pickup"],
                "料箱未满或提取点错误",
            )
            self.hold(s.device, group)

    def commit(self, s, now):
        d, m, a, c = s.device, s.subject, s.args, self.cfg
        g = c["gauges"]
        if d == c["gantry"]:
            self.positions[d] = a["target"]
        elif s.op in ("accept_material", "release_material") and d == c["lift"]:
            endpoint = a.get("source", a.get("target"))
            rail = {g["feed"]: "feed", g["sort"]: "table", g["waste"]: "waste"}[endpoint]
            require(self.positions[c["gantry"]] == c["gantry"] + "." + rail, "滑轨未对准交接点")
            if s.op == "accept_material":
                if endpoint == g["sort"]:
                    require(
                        m in self.done_ops
                        and all(self.home.values())
                        and set(self.done_ops[m]["parts"]) <= self.sorted_parts,
                        "骨架仍有零件",
                    )
                self.take(d, m, endpoint)
            else:
                self.place(d, m, endpoint)
        elif s.op == "transport_to_position":
            if d == c["terminal"]:
                require(self.terminal and self.stock[self.terminal][0] == m, "满箱首件不匹配")
            elif d != c["feed"]:
                self.on_line(m, d)
            if d == c["table"] and a["target"] == g["sort"]:
                require(m in self.done_ops, "切割床返回时缺少切件")
                for part in self.done_ops[m]["parts"]:
                    require(self.at[part] == g["cut"], "切割床带回错误工件")
                    self.at[part] = g["sort"]
            self.at[m] = a["target"]
        elif s.op == "machine_material":
            require(
                self.at[m] == g["cut"] and m not in self.done_ops and d == c["laser"], "板材未正确就位"
            )
            parts = [self.scene.jobs[m][k["category"].lower()] for k in self.bins.values()]
            self.done_ops[m] = {"parts": parts, "station": self.at[m]}
            for part in parts:
                require(part not in self.at, "重复切件")
                self.at[part] = g["cut"]
            return self.done_ops[m]
        elif s.op == "pick_and_place":
            bin_info = next(
                x for x in self.bins.values() if x["category"] == self.scene.jobs[m]["prototype"]
            )
            require(bin_info["point"] == a["target"], "错分料箱")
            self.place(d, m, a["target"])
            self.stock[bin_info["group"]].append(m)
            self.sorted_parts.add(m)
        elif s.op == "move_to_pose":
            self.retreat(s)
        elif s.op == "transport_group":
            self.drop(d, m)
            require(a["target"] == g["agv_target"] and not self.terminal, "末端被占")
            self.terminal = m
            for x in self.stock[m]:
                self.at[x] = g["drop"]
            return {"members": list(self.stock[m])}
        elif s.op == "release_material":
            if d == c["terminal"]:
                key = self.terminal
                require(key and self.stock[key][0] == m and self.at[m] == d + ".exit", "终端料组不匹配")
                members = self.stock[key]
                self.shipments[key] = members
                for x in members:
                    self.at[x] = "@delivered"
                    self.delivered.append(x)
                self.terminal, self.stock[key] = None, []
                return {"group": key, "members": members, "target": d + ".exit"}
            return self.release(m, d + ".exit")
        else:
            require(False, f"未知切割行为 {s.op}")

    def snapshot(self):
        return super().snapshot() | dict(shipments=self.shipments, stock=self.stock)
