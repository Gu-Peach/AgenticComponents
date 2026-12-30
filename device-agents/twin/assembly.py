"""Assembly rules. A fixture or finished assembly retains the identities of its members."""

from __future__ import annotations

from .handling import Cell
from .scene import require


class Welding(Cell):
    """S08"""

    def __init__(self, scene):
        super().__init__(scene)
        self.table = next(k for k, t in scene.types.items() if t == "rotary_table")
        self.policy = scene.devices[self.table]["model"]["indexing_policy"]
        self.angles[self.table] = self.policy["home_deg"]
        self.part = None

    def commit(self, s, now):
        a, obj = s.args, s.subject
        angle = self.angles[self.table]
        slot = self.table + ".slot1"
        if s.op == "carry_material":
            require(
                a["grasp"] == "handle" and angle == self.policy["home_deg"], "搬运接口或人员侧工位错误"
            )
            if a["source"] == slot:
                require(self.part == obj and obj in self.done_ops, "工件尚未焊接")
                self.place(s.device, obj, a["target"])
                self.part = None
                return self.release(obj, a["target"])
            require(not self.part and a["target"] == slot, "工装未清空或放置点错误")
            self.place(s.device, obj, slot)
            self.part = obj
        elif s.op == "rotate_to_station":
            require(self.part and not self.held and all(self.home.values()), "分度前未固定或未清场")
            self.angles[s.device] = a["angleTag"]
            return {"retained": self.part, "from": angle, "to": a["angleTag"]}
        elif s.op == "process_material":
            require(
                obj == self.part and angle == self.policy["process_deg"] and a["station"] == slot,
                "加工位未对齐或工件不符",
            )
            return self.process(obj, s, now)
        else:
            require(False, f"未知分度行为 {s.op}")


class Bench(Cell):
    """S09"""

    def __init__(self, scene):
        super().__init__(scene)
        self.layers = []
        self.at[self.cfg["tool"]] = self.cfg["rack"]

    def commit(self, s, now):
        a, obj, d, c = s.args, s.subject, s.device, self.cfg
        tool, root = c["tool"], c["assembly_root"]
        if s.op == "transport_to_position":
            if a["target"] == c["exit"]:
                require(
                    self.at[root] == c["deposit"] and all(self.home.values()), "总成未交接或机械臂未退回"
                )
                self.at[root] = c["exit"]
                return self.release(root, c["exit"]) | {"members": list(self.layers)}
            require(a["target"] == c["pickup"] and obj == root, "进料错误")
            self.at[obj] = a["target"]
        elif s.op in ("pick_and_place", "carry_material"):
            if a["target"] == c["deposit"]:
                require(obj in self.done_ops and self.at[tool] == c["rack"], "工具未归还或缺少紧固结果")
                self.place(d, obj, c["deposit"])
                self.at[root] = c["deposit"]
                for part in self.layers:
                    if part != root:
                        self.at[part] = "assembly/" + root
            else:
                layer = c["layers"][len(self.layers)]
                require((obj, a["target"]) == (layer["material"], layer["location"]), "装配层序错误")
                self.place(d, obj, a["target"])
                self.layers.append(obj)
        elif s.op == "move_to_pose":
            self.positions[d] = a["target"]
            if a["target"].endswith(".home"):
                self.retreat(s)
            else:
                self.home[d] = False
        elif s.op in ("grip", "release"):
            require(self.positions[d] == c["coupling"], "工具架未对接")
            if s.op == "grip":
                self.take(d, tool, c["rack"])
            else:
                self.place(d, tool, c["rack"])
            return {"tool": tool, "rack": c["rack"]}
        elif s.op == "process_material":
            require(
                self.held.get(d) == tool
                and a["tool"] == c["tool_port"]
                and a["process"] == c["process_port"]
                and self.at[obj] == a["station"]
                and len(self.layers) == len(c["layers"]),
                "紧固工具、工件或装配状态不符",
            )
            self.positions[d] = a["station"]
            return self.process(obj, s, now)
        else:
            require(False, f"未知装配行为 {s.op}")


class Pipeline(Cell):
    """S11/S12. Rotate the actual fixture contents one station per index."""

    def __init__(self, scene):
        super().__init__(scene)
        self.stations = self.cfg["stations"]
        self.slots = {}
        self.members = {g["root"]: g["parts"] for g in self.cfg["groups"]}
        self.parent = {item: root for root, members in self.members.items() for item in members}
        self.completed = {root: set() for root in self.members}
        self.installed = {root: [] for root in self.members}
        self.angles[self.cfg["table"]] = 0

    def commit(self, s, now):
        d, m, a, c = s.device, s.subject, s.args, self.cfg
        if s.op == "rotate_to_station":
            expected = (self.angles[d] + 360 / len(self.stations)) % 360
            require(
                a["angleTag"] == expected and not self.held and all(self.home.values()),
                "分度错位或机械臂仍在装配区",
            )
            require(self.stations[-1] not in self.slots, "末位未卸空")
            new = {}
            for i, station in enumerate(self.stations[:-1]):
                if station in self.slots:
                    root = self.slots[station]
                    new[self.stations[i + 1]] = root
                    for x in self.installed[root]:
                        self.at[x] = self.stations[i + 1]
            self.slots = new
            self.angles[d] = expected
            return {"fixtures": dict(new)}
        if s.op == "move_to_pose":
            self.retreat(s)
            return
        root = self.parent[m]
        if s.op == "transport_to_position":
            if a["target"] == c["exit"]:
                require(self.at[m] == c["placement"] and self.home[c["unloader"]], "总成未卸至出料线")
            else:
                require(
                    self.at[m] == self.scene.jobs[m]["input"] and a["target"] not in self.at.values(),
                    f"进料位占用 {a['target']}",
                )
            self.at[m] = a["target"]
            return {"input": self.scene.jobs[m]["input"]}
        if s.op in ("pick_and_place", "carry_material"):
            target = a["target"]
            if target == c["placement"]:
                require(
                    self.slots.get(a["source"]) == root
                    and self.installed[root] == self.members[root]
                    and self.completed[root] == set(range(len(c["operations"]))),
                    f"总成 {root} 工序不完整",
                )
                del self.slots[a["source"]]
                self.place(d, m, target)
                for part in self.members[root]:
                    self.at[part] = target if part == root else "assembly/" + root
                return {"assembly": root, "members": list(self.installed[root])}
            require(target in self.stations, f"未知安装位 {target}")
            if m == root:
                require(target == self.stations[0] and target not in self.slots, "首站未清空")
                self.slots[target] = root
            require(
                self.slots.get(target) == root and m == self.members[root][len(self.installed[root])],
                f"工件 {m} 进入错误工装或装配顺序不符",
            )
            self.installed[root].append(m)
            self.place(d, m, target)
            return {"installed": m, "root": root}
        if s.op == "process_material":
            require(
                self.slots.get(a["station"]) == root and self.at[m] == a["station"],
                f"加工对象 {m} 未到位",
            )
            idx = len(self.completed[root])
            op = c["operations"][idx]
            require(
                (op["robot"], op["station"], op["tool"], op["point"], self.members[root][op["part"]])
                == (d, a["station"], a["tool"], a["process"], m),
                "加工接口或顺序错误",
            )
            self.completed[root].add(idx)
            return {"processed": m, "root": root}
        if s.op == "release_material":
            return self.release(m, c["exit"]) | {"members": list(self.installed[root])}
        require(False, f"未知流水线行为 {s.op}")

    def snapshot(self):
        return super().snapshot() | {"fixtures": self.slots, "installed": self.installed}


class WeldLine(Cell):
    """S15. Independent tools operate concurrently on two different seams."""

    def __init__(self, scene):
        super().__init__(scene)
        self.seams = set()

    def begin(self, s, now):
        super().begin(s, now)
        if s.op == "process_material":
            self.home[s.device] = False

    def commit(self, s, now):
        d, m, a, c = s.device, s.subject, s.args, self.cfg
        dock = c["dock"]
        if s.op == "transport_to_position":
            require(m == c["root"], "基件错误")
            if a["target"] == c["exit"]:
                require(
                    self.seams == {o["point"] for o in c["operations"]} and all(self.home.values()),
                    "焊缝缺失或机器人未退回",
                )
                self.at[c["member"]] = "assembly/" + m
            self.at[m] = a["target"]
            return {"home": all(self.home.values())}
        if s.op == "pick_and_place":
            require(self.at[c["root"]] == dock == a["target"] and c["member"] == m, "外壳尚未就位")
            self.place(d, m, dock)
        elif s.op == "move_to_pose":
            self.retreat(s)
        elif s.op == "process_material":
            require(
                self.at[m] == dock == a["station"]
                and self.home[c["loader"]]
                and a["process"] not in self.seams,
                "焊接条件不成立",
            )
            self.seams.add(a["process"])
            self.home[d] = True
            return {"seam": a["process"]}
        elif s.op == "release_material":
            return self.release(m, c["exit"]) | {"members": [m, c["member"]]}
        else:
            require(False, f"未知焊接行为 {s.op}")
