"""Independent discrete requirements checked against receipts and the final ledger.

Goals are read after execution only. Contact and clearance statements here are symbolic.
"""

from __future__ import annotations

from collections import Counter


def overlaps(a, b):
    return max(a["start_ms"], b["start_ms"]) < min(a["ms"], b["ms"])


class GoalChecks:
    def together(self, devices, records):
        return bool(devices) and any(
            all(
                any(
                    other["device"] == d and other["start_ms"] <= row["start_ms"] < other["ms"]
                    for other in records
                )
                for d in devices
            )
            for row in records
        )

    def single(self, *args, **kwargs):
        return len(self.select(*args, **kwargs)) == 1

    def deliveries(self, t):
        facts = [r["facts"] for r in self.done if "delivered" in r["facts"]]
        items = t["items"]
        actual = Counter((x["delivered"], x["target"]) for x in facts)
        if actual != Counter((x["material"], x["target"]) for x in items):
            return False
        if Counter(self.final["delivered"]) != Counter(self.ids):
            return False
        if "required_transport_pose" in t:
            pose = t["required_transport_pose"]
            declared = self.scene.devices[pose["device"]]["model"]["transport_pose"]
            if any(
                declared[k] != pose[k]
                for k in ("material_axis_local", "required_axis_world", "contact_frame")
            ):
                return False
            if any(x.get("contact") != pose["contact_frame"] for x in facts):
                return False
            for m in self.ids:
                transfer = self.select("pick_and_handoff", item=m)
                placed = self.select("place_held_material", item=m)
                transport = self.select("transport_to_position", pose["device"], item=m)
                if not (
                    len(transfer) == len(placed) == len(transport) == 1
                    and transfer[0]["facts"]["held_by"] == placed[0]["device"]
                    and transfer[0]["ms"] <= placed[0]["start_ms"]
                    and transport[0]["facts"]["contact"] == pose["contact_frame"]
                ):
                    return False
        if t["kind"] == "category_deliveries":
            handlers = {x["delivered"]: x["handler"] for x in facts}
            if not all(
                handlers[x["material"]] == x["handler"]
                and self.scene.items[x["material"]]["category"] == x["category"]
                for x in items
            ):
                return False
            if "category_order" in t:
                order = [self.scene.items[x["delivered"]]["category"] for x in facts]
                if order != sorted(order, key=t["category_order"].index):
                    return False
        return True

    def pipeline(self, t):
        for parts in t["sets"]:
            root = parts[0]
            release = self.select("release_material", item=root)
            unload = [
                r
                for r in self.select("pick_and_place", t["handler"], source=t["unload_station"])
                if r["facts"].get("assembly") == root
            ]
            if not (
                len(release) == len(unload) == 1
                and release[0]["facts"].get("members") == parts
                and release[0]["facts"]["target"] == t["receiver"]
                and unload[0]["ms"] <= release[0]["start_ms"]
            ):
                return False
            installs = [
                r for r in self.done if r["facts"].get("root") == root and "installed" in r["facts"]
            ]
            if [r["subject"] for r in installs] != parts:
                return False
            for i, row in enumerate(installs):
                rule = next((x for x in t.get("installation", []) if x["part"] == i), None)
                if rule:
                    if (rule["actor"], rule["station"], rule["pickup"]) != (
                        row["device"],
                        row["args"]["target"],
                        row["args"]["source"],
                    ):
                        return False
                elif row["device"] != t["operator"] or row["args"]["target"] != t["assembly_station"]:
                    return False
            for feed in t.get("feeds", []):
                transport = self.select(
                    "transport_to_position", item=parts[feed["part"]], target=feed["pickup"]
                )
                if len(transport) != 1 or transport[0]["facts"].get("input") != feed["source"]:
                    return False
            time = installs[-1]["ms"]
            for op in t["operations"]:
                work = self.select(
                    "process_material",
                    op["robot"],
                    item=parts[op["part"]],
                    station=op["station"],
                    tool=op["tool"],
                    process=op["point"],
                )
                if len(work) != 1 or work[0]["start_ms"] < time or work[0]["ms"] > unload[0]["start_ms"]:
                    return False
                time = work[0]["ms"]
        return self.final["delivered"] == [p[0] for p in t["sets"]]

    def unload_priority(self):
        pending = {}
        for row in self.actions:
            if row["behavior"] == "machine_material":
                pending[row["subject"]] = row["ms"]
            if row["behavior"] == "pick_and_place":
                finished = [m for m, tick in pending.items() if tick <= row["start_ms"]]
                if finished:
                    first = min(finished, key=lambda m: (pending[m], self.ids.index(m)))
                    if row["subject"] != first or not row["args"]["source"].endswith(".chuck"):
                        return False
                    del pending[first]
        return not pending

    def requirement(self, t):
        k, f = t["kind"], self.final
        match = self.single
        if k == "tools_empty":
            return not f["held"]
        if k in ("drives_stopped", "all_drives_stopped", "no_active_requests"):
            return not f["active"] and not f["held"]
        if k == "operations_released":
            return not f["locks"]
        if k == "no_pending_jobs":
            return not f["pending"] and not f["pending_messages"]
        if k in ("category_deliveries", "all_delivered_once"):
            return self.deliveries(t)
        if k == "all_bins_emptied":
            return self.pids == t["ids"] and all(f["locations"][m] == "@delivered" for m in self.ids)
        if k == "all_pallets_empty_and_exited":
            return (
                t["ids"] == f["departures"]
                and all(
                    match("transport_to_position", t["line"], item=p, target=t["line"] + ".exit")
                    for p in t["ids"]
                )
                and all(f["locations"][m] == "@delivered" for m in self.ids)
            )
        if k == "all_pallets_loaded_and_departed":
            return t["ids"] == f["departures"] and all(
                f["locations"].get(m) == x.get("target", x.get("source"))
                for m, x in self.scene.items.items()
            )
        if k == "processed_and_returned":
            for x in t["items"]:
                m, slot = x["material"], x["slot"]
                load = self.select("pick_and_place", item=m, source=slot, target=t["point"])
                op = self.select("machine_material", t["machine"], item=m)
                back = self.select("pick_and_place", item=m, source=t["point"], target=slot)
                if not (
                    len(load) == len(op) == len(back) == 1
                    and load[0]["ms"] <= op[0]["start_ms"]
                    and op[0]["ms"] <= back[0]["start_ms"]
                    and f["locations"][m] == slot
                ):
                    return False
            return True
        if k == "stored_before_retrieved":
            return not f["inventory"] and f["history"] == [
                [op, x["material"], x["slot"]] for op in ("store", "retrieve") for x in t["items"]
            ]
        if k == "required_operations":
            for m in self.ids:
                for recipe in t["recipes"].values():
                    rows = self.select(
                        "process_material",
                        recipe["station"],
                        item=m,
                        station=recipe["point"],
                        process=recipe["interface"],
                        tool=recipe["tool"],
                    )
                    turns = self.select("rotate_to_station", recipe["table"], item=m)
                    if not (
                        len(rows) == 1
                        and len(turns) == 2
                        and turns[0]["ms"] <= rows[0]["start_ms"]
                        and rows[0]["ms"] <= turns[1]["start_ms"]
                        and all(r["facts"]["retained"] == m for r in turns)
                    ):
                        return False
            return True
        if k == "ordered_assembly":
            moves = [r for r in self.done if r["behavior"] in ("pick_and_place", "carry_material")]
            return [
                (r["device"], r["subject"], r["args"]["target"]) for r in moves[: len(t["layers"])]
            ] == [(x["handler"], x["material"], x["target"]) for x in t["layers"]]
        if k == "tool_cycle":
            grip = self.select("grip", t["robot"])
            op = self.select("process_material", t["robot"], item=t["material"], process=t["interface"])
            park = self.select("release", t["robot"])
            return (
                len(grip) == len(op) == len(park) == 1
                and grip[0]["ms"] <= op[0]["start_ms"]
                and op[0]["ms"] <= park[0]["start_ms"]
                and f["locations"][t["tool"]] == t["rack"]
            )
        if k == "assembly_delivered":
            return (
                len(
                    [
                        r
                        for r in self.done
                        if r["facts"].get("delivered") == t["material"]
                        and r["facts"]["target"] == t["target"]
                        and set(r["facts"]["members"]) == set(self.ids)
                    ]
                )
                == t["count"]
            )
        if k == "concurrent_infeed":
            return self.together([t["human"], t["conveyor"]], self.done)
        if k == "complete_assemblies":
            return self.pipeline(t)
        if k == "overlapping_stations":
            return self.together(t["participants"], self.done)
        if k == "fixtures_empty_and_drives_stopped":
            return not f["fixtures"] and not f["active"] and all(f["home"].values())
        if k == "loaded_rows_departed":
            pushes = [r["facts"]["row"] for r in self.done if "row" in r["facts"]]
            return (
                pushes == t["rows"]
                and match("transport_to_position", item=t["carrier"], target=t["dock"])
                and match("transport_to_position", item=t["carrier"], target=t["exit"])
                and f["delivered"] == [t["carrier"]]
            )
        if k == "parallel_infeeds":
            return self.together([self.scene.env[0]["deck"], self.scene.env[0]["roller"]], self.done)
        if k == "alternating_machine_deliveries":
            loads = [
                r
                for r in self.select("pick_and_place", t["robot"])
                if r["args"]["target"].endswith(".chuck")
            ]
            return (
                [r["subject"] for r in loads] == self.ids
                and t["finished_template"] in self.scene.devices
                and not f["occupied"]
                and not f["unload_queue"]
                and all(f["home"].values())
                and all(
                    match("machine_material", t["stations"][i % 2], item=m)
                    and match(
                        "pick_and_place", t["robot"], item=m, source=t["stations"][i % 2] + ".chuck"
                    )
                    and match("transport_to_position", item=m, target=t["receiver"])
                    for i, m in enumerate(self.ids)
                )
                and Counter(f["delivered"]) == Counter(self.ids)
            )
        if k == "overlapping_machine_cycles":
            jobs = self.select("machine_material")
            return any(a["device"] != b["device"] and overlaps(a, b) for a in jobs for b in jobs)
        if k == "finished_unloads_first":
            return self.unload_priority()
        if k == "welded_assembly_delivered":
            return (
                f["delivered"] == [t["root"]]
                and match("pick_and_place", t["loader"], item=t["member"], target=t["station"])
                and match("transport_to_position", item=t["root"], target=t["receiver"])
                and all(
                    match(
                        "process_material",
                        op["robot"],
                        item=t["member"],
                        station=t["station"],
                        process=op["point"],
                        tool=op["tool"],
                    )
                    for op in t["operations"]
                )
            )
        if k == "concurrent_processing":
            rows = self.select("process_material")
            return len(rows) == 2 and overlaps(*rows)
        if k == "arms_home_at_departure":
            return self.select("transport_to_position")[-1]["facts"]["home"] and all(f["home"].values())
        if k == "three_contours_per_sheet":
            cuts = self.select("machine_material")
            return [r["subject"] for r in cuts] == t["sheets"] and all(
                r["facts"].get("station") == t["station"]
                and len(set(r["facts"]["parts"])) == 3
                and r["facts"]["parts"] == [self.scene.jobs[r["subject"]][p] for p in ("a", "b", "c")]
                for r in cuts
            )
        if k == "sorted_groups_delivered":
            groups = {
                r["facts"]["group"]: r for r in self.select("release_material") if "group" in r["facts"]
            }
            if set(groups) != set(t["groups"]) or any(f["stock"].values()):
                return False
            for key, members in t["groups"].items():
                r = groups[key]
                trips = self.select("transport_group", item=key)
                if not (
                    len(members) == t["size"]
                    and r["facts"]["members"] == members
                    and r["facts"]["target"] == t["receiver"]
                    and len(trips) == 1
                    and trips[0]["facts"]["members"] == members
                    and trips[0]["ms"] <= r["start_ms"]
                ):
                    return False
                for m in members:
                    picks = self.select("pick_and_place", item=m)
                    if len(picks) != 1 or picks[0]["ms"] > trips[0]["start_ms"]:
                        return False
            return Counter(self.ids) == Counter(f["delivered"])
        if k == "skeletons_removed":
            sheets = [m for m, j in self.scene.jobs.items() if j["kind"] == "sheet"]
            # Lifts also release stock, but only a discharge at the task's
            # waste receiver can close an individual sheet's skeleton.
            removed = [
                r["subject"]
                for r in self.select("release_material", t["receiver"].split(".")[0])
                if r["facts"].get("target") == t["receiver"]
                and r["facts"].get("delivered") == r["subject"]
            ]
            return removed == sheets and all(f["locations"][m] == "@delivered" for m in sheets)
        if k == "loaded_pallets_parked":
            return f["parked"] == {p["id"]: p["target"] for p in t["pallets"]} and all(
                f["loaded"][p["id"]] == p["items"]
                and all(
                    self.single(
                        "pick_and_place", p["robot"], item=m, target=self.scene.items[m]["target"]
                    )
                    for m in p["items"]
                )
                for p in t["pallets"]
            )
        if k == "alternating_parallel_picks":
            picks = sorted(self.select("pick_and_place"), key=lambda r: r["start_ms"])
            return (
                len(picks) == len(self.ids)
                and [r["device"] for r in picks]
                == [t["robots"][i % len(t["robots"])] for i in range(len(picks))]
                and self.together(t["robots"], picks)
            )
        raise ValueError(f"任务条款没有验收器 {k}")

    def warehouse_stop(self):
        # Negative case defined by the published geometry. Never substitute the small box.
        f = self.final
        parents = {a["slot"]: a["material"] for a in self.goal["all"][1]["items"][:3]}
        held = self.goal["all"][1]["items"][-1]["material"]
        self.check(
            "净空限制触发",
            f.get("clearance")
            and f["clearance"]["item"] == held
            and f["clearance"]["top_m"] > f["clearance"]["beam_m"],
        )
        self.check(
            "三件只入未出，库存仍保留",
            f["inventory"] == parents
            and f["history"] == [["store", item, slot] for slot, item in parents.items()],
        )
        self.check(
            "保持第四件并停在低位",
            f["held"] == {"L1": held}
            and abs(f["positions"]["L1"] - 0.54) < 0.005
            and not f["active"]
            and not f["locks"],
        )
        self.check("无出库、无伪交付", not f["delivered"] and not self.select("accept_material", "L2"))
        self.check(
            "失败后不再启动",
            sum(r["kind"] == "STOP" for r in self.events) == 1
            and not any(
                r["kind"] == "START"
                and r["seq"] > next(x["seq"] for x in self.events if x["kind"] == "STOP")
                for r in self.events
            ),
        )
        self.stats["not_delivered"] = list(self.ids)
        self.stats["order_status"] = "EXPECTED_CONTROLLED_STOP"
