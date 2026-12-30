"""S16 supervisor derives work from the empty pallet slots and the two feeder lanes.

process.py contributes its production header. Its invoke tree is used only in the
independent comparison after execution, never for dispatching this scene.
"""

from __future__ import annotations

from collections import defaultdict
from math import dist

from .scene import Plan, require
from .world import World


def packaging_plan(scene):
    env = scene.env[0]
    sides = env["sides"]
    pids = list(scene.pallets)
    require(len(pids) == len(env["stack_nodes"]) and len(sides) == 2, "托盘或料道数量与场景不符")
    plan = Plan()

    def convey(dev, item, target, after, **tags):
        return plan.add(
            f"{dev}/{item}",
            dev,
            "transport_to_position",
            {"subject_id": item, "target": f"{dev}.{target}"},
            after,
            **tags,
        )

    def transfer(dev, op, subject, after, **args):
        return plan.add(f"{dev}/{subject}", dev, op, {"material": subject, **args}, after, service=True)

    def fork(group, src, dst, prev):
        return plan.add(
            f"Fork/{group}",
            "Fork",
            "transport_group",
            dict(group=group, source="Fork." + src, target="Fork." + dst),
            [prev],
        )

    def rotate(dev, pallet, degrees, prev):
        return plan.add(
            f"{dev}/{pallet}/{degrees}",
            dev,
            "rotate_to_station",
            {"angleTag": degrees},
            [prev],
            subject=pallet,
        )

    def rail(item, where, prev):
        return plan.add(
            f"Rail/{item}/{where}",
            "Rail",
            "move_to_location",
            {"target": "Rail." + where},
            [prev],
            subject=item,
        )

    at_pick = convey("Supply", pids[0], "pickup", [])
    stack = fork("stack", "stack", "main", at_pick)
    main = transfer("Main", "@pass", "stack", [stack], source="Fork.main", target="Main.entry")
    prior = convey("Gate", pids[0], "stop", [main])
    feed_tail, previous_pick = {}, {}
    for pair in range(0, len(pids), len(sides)):
        # Reserve one bay per side. A second pair can only enter after both pallets leave.
        pair_ids = pids[pair : pair + len(sides)]
        for lane, pid in enumerate(pair_ids):
            bays = sides[lane]["bays"]
            bay = bays[pair // len(sides) % len(bays)]
            release = transfer("Dispenser", "@dispense", pid, [prior], target=bay)
            prior = convey(bay, pid, "load", [release])
        loaded = []
        for lane, pid in enumerate(pair_ids):
            side = sides[lane]
            robot = side["robot"]
            buffers = side["buffers"]
            source = side["source"]
            pad = side["magazine"]
            lane_id = robot.removeprefix("Arm")
            items = scene.pallets[pid]
            step, index, box_group = prior, 0, 0
            feeds = defaultdict(list)
            while index < len(items):
                head = items[index]
                material = head["material"]
                if head["category"] == "box":
                    buffer = buffers[box_group % len(buffers)]
                    members = items[index : index + 4]
                    require(
                        len(members) == 4 and all(x["category"] == "box" for x in members),
                        "四箱组不完整",
                    )
                    src = buffer + ".pick"
                    need = [previous_pick[buffer]] if buffer in previous_pick else []
                    for pos, member in enumerate(members):
                        box = member["material"]
                        branch = f"Branch{lane_id}{1 + box_group % 2}{1 + pos % 2}"
                        feeds[buffer].append((box, branch, need))
                    ready = convey(
                        buffer,
                        material,
                        "pick",
                        [step, *[f"{row[1]}/{row[0]}" for row in feeds[buffer][-4:]]],
                        members=[x["material"] for x in members],
                    )
                    box_group += 1
                else:
                    require(head["category"] == "pad", "未知分层物料")
                    members = [head]
                    src = pad + ".top"
                    ready = transfer(pad, "@pad", material, [step], target=src)
                step = plan.add(
                    f"{robot}/{material}",
                    robot,
                    "pick_and_place",
                    dict(material=material, source=src, target=head["target"], grasp="grip"),
                    [ready],
                    members=[x["material"] for x in members],
                    pallet=pid,
                )
                if len(members) == 4:
                    previous_pick[buffer] = step
                index += len(members)
            loaded.append(step)
            # Two independent box sources start at t=0. Alternate *individual* boxes,
            # never four at once. Reuse a buffer only after its previous group is picked.
            require(len({len(feeds[b]) for b in buffers}) == 1, "双支路数量不均")
            for pair_boxes in zip(*(feeds[b] for b in buffers), strict=True):
                for buffer, (box, branch, need) in zip(buffers, pair_boxes, strict=True):
                    incoming = "In" + lane_id
                    f = transfer(source, "@feed", box, feed_tail.get(source, []) + need, target=buffer)
                    feed_tail[source] = [f]
                    line = transfer(incoming, "@pass", box, [f], source=source, target=branch)
                    transfer(branch, "@pass", box, [line], source=incoming, target=buffer)
        deps = loaded
        for pid in pair_ids:
            at_wrap = convey("WrapDeck", pid, "wrap", deps)
            wrapped = rotate("Wrap", pid, 0, rotate("Wrap", pid, 180, at_wrap))
            at_turn = convey("TurnDeck", pid, "turn", [wrapped])
            turned = rotate("Turn", pid, 90, at_turn)
            through = transfer(
                "Through", "@pass", pid, [turned], source="TurnDeck.turn", target="RailDeck"
            )
            at_rail = convey("RailDeck", pid, "receive", [through])
            shift = rail(pid, "send", rotate("Turn", pid, 0, at_rail))
            pickup = convey("Pickup", pid, "fork", [shift])
            out = fork(pid, "full", "end", rail(pid, "receive", pickup))
            prior = convey("End", pid, "exit", [out])
            if pid != pids[-1]:
                prior = plan.add(f"clear/{pid}", "End", "release_material", {"subject_id": pid}, [prior])
            deps = [prior]
    return plan


class Packaging(World):
    def __init__(self, scene):
        super().__init__(scene)
        self.plan = packaging_plan(scene)
        self.sides = scene.env[0]["sides"]
        self.stage = dict.fromkeys(scene.pallets, "stock")
        self.loaded = {p: [] for p in scene.pallets}
        self.boxes = {}
        self.wrapped = dict.fromkeys(scene.pallets, 0)
        self.in_bay = {}
        self.next_stack = 0
        self.positions.update(Rail="Rail.receive")
        self.angles.update(Turn=0, Wrap=0)
        self.exit = self.wrapper = self.table = self.shuttle = None
        self.pads = {s["magazine"]: len(s["board_nodes"]) for s in self.sides}

    def duration(self, s, default):
        if s.device == "Rail":
            return round(
                1000
                * self.scene.env[0]["shuttle_travel_m"]
                / self.scene.params["Rail"]["travel_speed_mps"]
            )
        if s.op == "transport_group":
            a, b = (self.scene.locations[s.args[k]]["position"] for k in ("source", "target"))
            return round(1000 * (dist(a, b) / self.scene.params[s.device]["speed_mps"] + 2))
        return super().duration(s, default)

    def begin(self, s, now):
        dev, obj, a = s.device, s.subject, s.args
        if s.op == "transport_group":
            if obj == "stack":
                require(set(self.stage.values()) == {"supply"}, "整垛尚未到取件位")
            else:
                require(self.stage[obj] == "pickup" and self.wrapped[obj] == 360, "满盘未就绪")
            self.hold(dev, obj)
        if s.op == "pick_and_place":
            pid, members = s.tags["pallet"], s.tags["members"]
            require(self.stage[pid] == "loading", f"{pid} 不在装载位")
            require(all(self.boxes.get(x) == a["source"] for x in members), f"{s.key} 来源或组数不符")
            source = a["source"].split(".")[0]
            side = next(side for side in self.sides if dev == side["robot"])
            require(
                source in [*side["buffers"], side["magazine"]] and self.in_bay[pid] in side["bays"],
                f"{s.key} 不允许跨侧抓取",
            )
            idx = len(self.loaded[pid])
            slots = self.scene.pallets[pid][idx : idx + len(members)]
            require(
                slots
                and slots[0]["target"] == a["target"]
                and [x["material"] for x in slots] == members,
                f"{s.key} 落点或顺序错误",
            )
            self.hold(dev, members)
            self.boxes.update(dict.fromkeys(members, dev))

    def commit(self, s, now):
        dev, obj, a = s.device, s.subject, s.args
        goal = a.get("target")
        if s.op == "@feed":
            require(obj not in self.boxes, f"重复供料 {obj}")
            self.boxes[obj] = dev
        elif s.op == "@pad":
            require(self.pads[dev] > 0 and obj not in self.boxes, "垫板库存不足或重复使用")
            self.pads[dev] -= 1
            self.boxes[obj] = goal
        elif dev == "Supply":
            require(set(self.stage.values()) == {"stock"}, "重复整垛")
            self.stage = dict.fromkeys(self.stage, "supply")
        elif dev == "Fork":
            self.drop(dev, obj)
            if obj == "stack":
                self.stage = dict.fromkeys(self.stage, "on_main")
            else:
                self.stage[obj] = "received"
        elif dev == "Main":
            require(set(self.stage.values()) == {"on_main"}, "主线整垛未接收")
            self.stage = dict.fromkeys(self.stage, "main")
        elif dev == "Gate":
            require(set(self.stage.values()) == {"main"}, "挡停前缺少整垛")
            self.stage = dict.fromkeys(self.stage, "gated")
        elif dev == "Dispenser":
            require(
                obj == list(self.stage)[self.next_stack] and self.stage[obj] == "gated",
                "未按底部顺序分盘",
            )
            self.next_stack += 1
            self.stage[obj] = "dispensed"
        elif dev.startswith("Bay"):
            require(
                self.stage[obj] == "dispensed" and dev not in self.in_bay.values(),
                "未分盘或装载工位被占",
            )
            self.in_bay[obj], self.stage[obj] = dev, "loading"
        elif dev.startswith("Buffer"):
            seen = {x for x, loc in self.boxes.items() if loc == dev}
            require(len(seen) == 4 and seen == set(s.tags["members"]), f"{dev} 需四盒齐备")
            self.boxes.update(dict.fromkeys(seen, goal))
            return {"members": sorted(seen), "waiting_for": "待机械臂取组"}
        elif s.op == "pick_and_place":
            pid, members = s.tags["pallet"], s.tags["members"]
            self.drop(dev, members)
            slots = self.scene.pallets[pid][len(self.loaded[pid]) :][: len(members)]
            self.loaded[pid].extend(members)
            for x in slots:
                self.boxes[x["material"]] = x["target"]
            return {"pallet": pid, "members": members, "slots": [x["target"] for x in slots]}
        elif dev == "WrapDeck":
            require(
                self.stage[obj] == "loading"
                and self.wrapper is None
                and all(self.boxes.get(x["material"]) == x["target"] for x in self.scene.pallets[obj]),
                f"{obj} 缠膜前缺料或工位占用",
            )
            self.in_bay.pop(obj)
            self.wrapper, self.stage[obj] = obj, "wrapping"
        elif dev == "Wrap":
            require(
                self.wrapper == obj and (self.wrapped[obj], a["angleTag"]) in ((0, 180), (180, 0)),
                "缠膜必须连续正向两次半圈",
            )
            self.angles[dev] = a["angleTag"]
            self.wrapped[obj] += 180
        elif dev == "TurnDeck":
            require(
                self.wrapper == obj and self.wrapped[obj] == 360 and not self.table, "未缠膜或转向位忙"
            )
            self.wrapper, self.table, self.stage[obj] = None, obj, "turn"
        elif dev == "Turn":
            deg = a["angleTag"]
            require(
                (deg == 90 and self.table == obj) or (deg == 0 and not self.table), "转向台未完成交接"
            )
            self.angles[dev] = deg
        elif dev == "Through":
            require(
                self.table == obj
                and self.angles["Turn"] == 90
                and self.positions["Rail"] == "Rail.receive",
                "转向与滑轨尚未对接",
            )
            self.stage[obj] = "through"
        elif dev == "RailDeck":
            require(not self.shuttle and self.stage[obj] == "through", "横移台未收到正向来盘")
            self.table, self.shuttle, self.stage[obj] = None, obj, "shuttle"
        elif dev == "Rail":
            require(
                (goal == "Rail.send" and self.shuttle == obj)
                or (goal == "Rail.receive" and not self.shuttle),
                "横移台必须重载送出、空载返回",
            )
            self.positions[dev] = goal
        elif dev == "Pickup":
            require(self.shuttle == obj and self.positions["Rail"] == "Rail.send", "横移台未到出料端")
            self.shuttle, self.stage[obj] = None, "pickup"
        elif dev == "End" and s.op == "release_material":
            require(self.exit == obj, "错误的末端出线主体")
            self.exit, self.stage[obj] = None, "discharged"
        elif dev == "End":
            require(
                self.exit is None and self.stage[obj] == "received" and goal == "End.exit",
                "末端未腾空或盘未到",
            )
            self.exit, self.stage[obj] = obj, "delivered"
            self.delivered.append(obj)
        elif s.op == "@pass":
            require(self.boxes.get(obj) == a["source"], f"{dev} 未收到 {obj}")
            self.boxes[obj] = dev if dev.startswith("In") else goal
        else:
            require(False, f"未知包装段 {dev}")
        return {"stage": self.stage.get(obj)} if obj in self.stage else {}

    def snapshot(self):
        return super().snapshot() | dict(
            stages=self.stage,
            wrapped=self.wrapped,
            exit=self.exit,
            pads_left=self.pads,
            slots=self.boxes,
            in_bay=self.in_bay,
            wrapper=self.wrapper,
            shuttle=self.shuttle,
            table=self.table,
        )
