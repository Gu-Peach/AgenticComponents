"""Discrete custody and workpoint rules shared by the non-packaging cells."""

from __future__ import annotations

from .scene import require
from .world import World


class Cell(World):
    def __init__(self, scene):
        super().__init__(scene)
        self.plan = scene.reference()
        self.cfg = scene.env[0]
        self.at = {k: j["input"] for k, j in scene.jobs.items()}
        self.at.update({m: it["source"] for m, it in scene.items.items() if "source" in it})
        self.at.update(dict.fromkeys(scene.pallets, "stock"))
        self.done_ops = {}
        self.handlers = {}
        self.home = {k: True for k, t in scene.types.items() if t == "robot_arm"}
        self.groups = {
            d: set(g["members"])
            for g in scene.spec.get("drive_groups", {}).values()
            for d in g["members"]
        }

    def snapshot(self):
        return super().snapshot() | dict(locations=self.at, operations=self.done_ops, home=self.home)

    def resources(self, s):
        locks = {s.device}
        if s.op == "pick_and_handoff":
            locks.add(s.args["receiver"])
        if s.op in ("transport_to_position", "transport_to_exit"):
            locks.update(self.groups.get(s.device, ()))
        # Two welding heads may work on separate interfaces on the same item.
        if s.subject and s.op not in ("process_material", "move_to_pose", "stop_conveying"):
            locks.add("subject/" + s.subject)
        return locks

    def begin(self, s, now):
        if s.op in ("pick_and_place", "carry_material", "pick_and_handoff"):
            self.take(s.device, s.args["material"], s.args["source"])
        elif s.op == "place_held_material":
            require(self.held.get(s.device) == s.subject, "接收臂未持有指定工件")

    def take(self, dev, item, source):
        require(
            self.at.get(item) == source,
            f"{dev} 取件失败，{item} 实际在 {self.at.get(item)}，需要 {source}",
        )
        self.hold(dev, item)
        self.at[item] = dev
        if dev in self.home:
            self.home[dev] = False

    def place(self, dev, item, target):
        self.drop(dev, item)
        self.at[item] = target
        self.handlers[item] = dev

    def release(self, item, target):
        require(
            item not in self.delivered and self.at.get(item) == target, f"{item} 未在 {target} 或已交付"
        )
        self.delivered.append(item)
        self.at[item] = "@delivered"
        return {"delivered": item, "target": target, "handler": self.handlers.get(item)}

    def process(self, item, op, now):
        require(item not in self.done_ops, f"重复加工 {item}")
        self.done_ops[item] = {"by": op.device, "ms": now}
        return {"processed": item, "waiting_for": "等待卸料"}

    def retreat(self, s):
        require(
            s.args["target"] == s.device + ".home" and s.device not in self.held,
            "退臂前仍有持件或目标非原点",
        )
        self.home[s.device] = True

    def on_line(self, item, dev):
        location = self.at.get(item, "").split(".")[0]
        require(
            location in self.groups.get(dev, {dev}), f"{item} 不在 {dev} 的输送线，实际位于 {location}"
        )


class PalletCell(Cell):
    """S01, S02, S04, S05, S07, S10. Loaded and empty carriers share a slot ledger."""

    def __init__(self, scene):
        super().__init__(scene)
        self.stationary = self.cfg["kind"] == "stationary_loaded_bin"
        self.departures = []
        self.populated = "source" in next(iter(scene.items.values()))
        self.machining = "machine_tool" in scene.types.values()
        self.current = next(iter(scene.pallets)) if self.stationary else None
        self.sources = {
            e["material_template"]: e["target"]
            for e in scene.env
            if e["kind"] == "finite_material_supply"
        }
        self.slots = {x["id"]: x for x in scene.devices[scene.template]["prefab"]["slots"]}

    def depart(self, pid, location):
        require(
            self.current == pid and self.at[pid] == location and all(self.home.values()),
            f"{pid} 出线条件不足",
        )
        for i in self.scene.pallets[pid]:
            m = i["material"]
            if self.machining:
                require(m in self.done_ops and self.at[m] == i["source"], f"{m} 加工或原槽返回缺失")
            elif self.populated:
                require(m in self.delivered, f"{pid} 仍有未交付物料 {m}")
            else:
                require(self.at.get(m) == i["target"], f"{m} 未装入 {i['target']}")
        self.departures.append(pid)
        self.current = None
        self.at[pid] = "@departed"
        return {"departed": pid, "target": location}

    def commit(self, s, now):
        dev, op, obj, a = s.device, s.op, s.subject, s.args
        end = dev + ".exit"
        target = a.get("target", end)
        if op == "transport_to_position" and obj in self.scene.pallets:
            require(
                self.current in (None, obj) and obj not in self.departures and all(self.home.values()),
                "托盘切换时仍在作业",
            )
            self.current = obj
            self.at[obj] = target
            if target == end and self.populated and not self.machining:
                return self.depart(obj, end)
        elif op == "transport_to_position":
            row = self.scene.items[obj]
            slot = self.slots[row["target"].split(".")[1]]
            require(
                obj not in self.at and row["target"].startswith(self.current + "."), "空盘或供料身份错误"
            )
            self.at[obj] = self.sources[slot["material_template"]]
            self.on_line(obj, dev)
            self.at[obj] = target
        elif op == "pick_and_place":
            row = self.scene.items[obj]
            slot = row.get("source", row.get("target"))
            require(slot.startswith(self.current + "."), f"当前盘不含 {obj}")
            if not self.populated:
                require(target == slot and target not in self.at.values(), "装载槽错误或已占用")
            if self.machining and target == slot:
                require(obj in self.done_ops, "毛坯不能作为成品返回")
            self.place(dev, obj, target)
        elif op == "machine_material":
            require(self.at[obj] == dev + ".work" and all(self.home.values()), "机床缺件或机械臂未退回")
            return self.process(obj, s, now)
        elif op == "move_to_pose":
            self.retreat(s)
        elif op == "transport_to_exit":
            self.on_line(obj, dev)
            require(self.home[self.handlers[obj]], "机械臂未清场")
            self.at[obj] = end
        elif op == "release_material":
            if obj in self.scene.pallets:
                return self.depart(obj, end)
            return self.release(obj, end)
        elif op != "stop_conveying":
            require(False, f"未知托盘操作 {op}")

    def snapshot(self):
        return super().snapshot() | dict(departures=self.departures)


class Handoff(Cell):
    """S03. Held ownership and handoff completion have separate evidence."""

    def __init__(self, scene):
        super().__init__(scene)
        self.contacts = {}

    def commit(self, s, now):
        dev, obj, a = s.device, s.subject, s.args
        if s.op == "transport_to_position":
            self.on_line(obj, dev)
            pose = self.scene.devices[dev].get("model", {}).get("transport_pose")
            if pose and obj in self.contacts:
                require(self.contacts[obj] == pose["contact_frame"], "瓶口姿态不符")
            self.at[obj] = a["target"]
            return {"contact": self.contacts.get(obj)}
        if s.op == "pick_and_handoff":
            dst = a["receiver"]
            require(
                dev != dst
                and self.home[dst]
                and a["giver_grasp"] == "head"
                and a["receiver_grasp"] == "tail",
                "交接身份或两端抓取帧错误",
            )
            self.drop(dev, obj)
            self.hold(dst, obj)
            self.at[obj] = dst
            self.home[dst] = False
            return {"held_by": dst, "frame": a["receiver_grasp"]}
        if s.op == "place_held_material":
            require(
                a["grasp"] == "tail" and all(clear for k, clear in self.home.items() if k != dev),
                "接收抓取帧错误或交出方未撤离",
            )
            self.place(dev, obj, a["target"])
            self.contacts[obj] = "head"
        elif s.op == "move_to_pose":
            self.retreat(s)
        elif s.op == "release_material":
            return self.release(obj, dev + ".exit") | {"contact": self.contacts[obj]}
        elif s.op != "stop_conveying":
            require(False, f"未知交接操作 {s.op}")


class Warehouse(Cell):
    """S06. Geometric envelope from the S06 model notes, in metres."""

    BEAM = 3.11
    BASE = 0.16

    def __init__(self, scene):
        super().__init__(scene)
        self.inventory = {}
        self.history = []
        self.limit = None

    def hazard(self, s):
        if s.op == "lift_to_level" and s.device in self.held:
            item = self.held[s.device]
            height = self.scene.params[self.scene.jobs[item]["prototype"]]["height_m"]
            top = s.args["move_to_level"] + self.BASE + height
            if top > self.BEAM:
                return dict(
                    item=item,
                    top_m=round(top, 4),
                    beam_m=self.BEAM,
                    device=s.device,
                    code="TARGET_UNREACHABLE",
                    reason=f"{item} 顶面 {top:.3f} m 超过横梁 {self.BEAM:.3f} m",
                )
        return None

    def begin(self, s, now):
        limit = self.hazard(s)
        if limit:
            self.limit = limit
            require(False, limit["reason"], limit["code"])

    def commit(self, s, now):
        dev, obj, a = s.device, s.subject, s.args
        if s.op in ("move_to_position", "lift_to_level"):
            self.positions[dev] = a.get("position_m", a.get("move_to_level"))
        elif s.op in ("accept_material", "release_material") and self.scene.types[dev] == "lift_table":
            job = self.scene.jobs[obj]
            inbound = dev == "L1"
            taking = "source" in a
            endpoint = a.get("source", a.get("target"))
            slot = endpoint == job["slot"]
            prefix = "in" if inbound else "out"
            x = job[prefix + "_slot_position"] if slot else (-0.01753839 if inbound else -2.01368335)
            h = self.scene.locations[endpoint]["position"][1] - self.BASE
            rail = "T1" if inbound else "T2"
            require(
                abs(self.positions[rail] - x) < 0.005 and abs(self.positions[dev] - h) < 0.005,
                f"{dev} 未对齐 {endpoint}",
            )
            require(
                any(
                    endpoint in route["sources" if taking else "targets"]
                    for route in self.scene.devices[dev]["transfer_routes"]
                ),
                "未授权接放端点",
            )
            if taking:
                if slot:
                    require(self.inventory.get(endpoint) == obj, "库位归属错误")
                    del self.inventory[endpoint]
                self.take(dev, obj, endpoint)
            else:
                require(endpoint not in self.inventory, "库位已占用")
                self.place(dev, obj, endpoint)
                if slot:
                    self.inventory[endpoint] = obj
            if slot:
                event = ["retrieve" if taking else "store", obj, endpoint]
                self.history.append(event)
                return {"inventory": event}
        elif s.op == "transport_to_exit":
            self.on_line(obj, dev)
            self.at[obj] = dev + ".exit"
        elif s.op == "release_material":
            return self.release(obj, dev + ".exit")
        elif s.op != "stop_conveying":
            require(False, f"未知仓储操作 {s.op}")

    def snapshot(self):
        return super().snapshot() | dict(
            inventory=self.inventory, history=self.history, clearance=self.limit
        )
