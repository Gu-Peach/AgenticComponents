"""Expose an unordered set of candidate actions and typed argument bindings.

Cell adapters can use a default schedule internally (also used by B0). No edges of
that schedule, loop nesting, reference source or evaluation metadata are exposed
to the model. The model synthesizes all control edges of its own submission.
"""
from __future__ import annotations

import ast
from collections import defaultdict, Counter
from copy import deepcopy
import re

from ac3.core import sha, require
from .planner import synthesize
from .tree import walk, emit, assign_ids


def arguments(node):
    return node["fields"] or node["args"]


def signature(x, dev, name):
    s = x.devices[dev]["skills"][name]
    return {"scalar": {k: {f: v[f] for f in ("type", "unit", "min", "max", "required") if f in v}
                       for k, v in s["args"].items()}, "payload": s["fields"], "extra": s["optional"]}


def origins(x, node, point_ids):
    schema = signature(x, node["device"], node["behavior"])
    result = {}
    for arg, expr in arguments(node).items():
        spec = schema["scalar"].get(arg) or schema["payload"].get(arg) or schema["extra"].get(arg)
        src = "instance"
        if re.search(r"\b(pallet|item|job)\.", expr):
            src = "task_row"
        elif expr.startswith("quantity("):
            src = "planned_setpoint_or_device_home"
        elif arg in ("grasp", "receiver_grasp", "giver_grasp", "tool", "process"):
            src = "interface"
        if expr.startswith("subject_id("):
            src = "subject_registry"
        result[arg] = dict(expression=expr, schema=spec, source=src, points=point_ids)
    return result


def extract(x):
    head, default = synthesize(x)
    step = {op["transition"]: op["step"] for op in x.operations}
    by_tr = defaultdict(list)
    for pt in x.points:
        by_tr[pt["transition"]].append(pt["id"])
    actions, loops = {}, {}
    for node, _ in walk(default):
        k = node["kind"]
        if k == "repeat":
            spec = {key:node[key] for key in ("over","bind","limit")}
            loops[sha(spec)] = spec
        elif k == "invoke":
            # Identical invocations can be shared in different positions by repeating a token.
            key = sha(node)
            if key not in actions:
                actions[key] = {"leaf": deepcopy(node), "uses": 0}
            actions[key]["uses"] += 1
    catalog = {}
    seen = Counter()
    verbs = {"move_to_pose":"home", "transport_to_position":"move", "transport_to_exit":"exit",
             "release_material":"release", "stop_conveying":"stop","pick_and_place":"pick",
             "process_material":"process", "machine_material":"machine", "carry_material":"carry",
             "pick_and_handoff":"handoff","place_held_material":"place","rotate_to_station":"index"}
    for i, (_, a) in enumerate(sorted(actions.items()), 1):
        node = a["leaf"]
        tids = node["sources"]
        point_ids = [p for t in tids for p in by_tr[t]]
        a["steps"] = sorted({step[t] for t in tids})
        a["bindings"] = origins(x, node, point_ids)
        a["points"] = point_ids
        verb = verbs.get(node["behavior"], node["behavior"])
        label = a["steps"][0]+"_"+node["device"]+"_"+verb
        seen[label] += 1
        catalog[f"{label}_{seen[label]}"] = a
    choices = {f"L{i}": s for i,(_,s) in enumerate(sorted(loops.items()),1)}
    return head, default, catalog, choices


def slot_view(catalog, bound):
    rows = {}
    for key,v in catalog.items():
        n = v["leaf"]
        row = ["/".join(v["steps"]), n["device"], n["behavior"], n["reason"], v["uses"]]
        if bound:
            row.append(arguments(n))
        rows[key] = row
    return rows


def tree_from_answer(x, answer, catalog, loops, method):
    # Grammar uses prefix arrays to avoid indentation errors. Every occurrence is fresh.
    count = 0
    def convert(node, depth):
        nonlocal count
        count += 1
        require(count <= 10000 and depth <= 60, "Tree budget exceeded")
        if isinstance(node,list) and len(node)==1 and method=="M":
            node=node[0]
        if isinstance(node,str):
            require(method == "M" and node in catalog, "Unknown action slot: "+str(node)[:80])
            return dict(deepcopy(catalog[node]["leaf"]), slot=node)
        require(isinstance(node,list) and node and isinstance(node[0],str), "Expected control array")
        op, *args = node
        if op in ("seq","par"):
            require(args and (op == "seq" or len(args) >= 2), "Invalid control arity")
            obj = dict(kind=op, children=[convert(k,depth+1) for k in args])
            if op=="par":
                obj["join"]="all"
            return obj
        if op in loops:
            require(args, "Repeat requires a body")
            body=args[0] if len(args)==1 else ["seq",*args]
            return dict(kind="repeat",**loops[op],children=[convert(body,depth+1)])
        if op=="branch":
            mode, timeout, cases, fallback = args
            require(mode in ("ordered","exclusive") and isinstance(timeout,(float,int))
                    and 0<timeout<=86400 and cases, "Bad branch")
            return dict(kind=op, mode=mode, timeout=timeout,
                        guards=[expr(row[0]) for row in cases]+[None],
                        children=[convert(row[1],depth+1) for row in cases]+[convert(fallback,depth+1)])
        if method=="A1":
            require(op in catalog and len(args)==1, "Missing unbound slot")
            n = deepcopy(catalog[op]["leaf"])
            param = args[0]
            n["args"],n["fields"],n["slot"]={},{},op
        else:
            require(method=="B3" and op=="call" and len(args)==3, "Unknown controller or missing call")
            dev,name,param=args
            require(dev in x.devices and name in x.devices[dev]["skills"],"Unavailable skill")
            n = dict(kind="invoke",device=dev,behavior=name,args={},fields={},reason="model",sources=[])
        fields = "fields" if signature(x,n["device"],n["behavior"])["payload"] else "args"
        require(isinstance(param,dict) and all(k.isidentifier() for k in param), "Malformed arguments")
        n[fields]={k:expr(v) for k,v in sorted(param.items())}
        return n
    return assign_ids(convert(answer["tree"],0))


def expr(value):
    require(isinstance(value,str) and len(value)<256, "Expected DSL expression string")
    # Parse a single value. No access to files, calls, statements or Python evaluation.
    node = ast.parse(value,mode="eval")
    for n in ast.walk(node):
        require(isinstance(n,(ast.Expression,ast.Constant,ast.Attribute,ast.Name,ast.Load,
                              ast.Call,ast.UnaryOp,ast.USub,ast.BinOp,ast.Add,ast.Sub,ast.keyword)),
                "Malformed DSL expression")
        if isinstance(n,ast.Call):
            require(isinstance(n.func,ast.Name) and n.func.id in {
                "eq","ne","quantity","subject_id","calibration","select","items_at","chunks"},
                "Unsupported DSL expression function")
    return ast.unparse(node.body)


def map_actions(x, body):
    """Archive the actual emitted bindings, distinguish implicit coverage from direct calls."""
    action_rows, binds, trace = [], [], {}
    points = defaultdict(list)
    for p in x.points:
        points[p["transition"]].append(p["id"])
    for node, scope in walk(body):
        if node["kind"] != "invoke":
            continue
        tids = node.get("sources",[])
        pid = [p for t in tids for p in points[t]]
        action_rows.append({k:node.get(k) for k in ("id","device","behavior","reason","sources","slot")})
        binds.append(dict(id=node["id"], scope=scope, fields=origins(x,node,pid)))
        trace[node["id"]]=tids
    coverage = {}
    for o in x.operations:
        t = o["transition"]
        direct = [k for k,v in trace.items() if t in v]
        if o["op"] in ("source","source_feed"):
            treatment="supply_service"
        elif o["op"] in ("store","retrieve"):
            treatment="inventory_service"
        elif o["op"] in ("seam_transfer","convey"):
            treatment="coordinated_motion"
        elif direct:
            treatment="explicit_or_grouped"
        else:
            treatment="check_in_replay"
        matches=[a["id"] for a in action_rows if a["device"]==o["device"]
                 and a["behavior"]==o["behavior"]]
        coverage[t]=dict(step=o["step"], op=o["op"], treatment=treatment,
                         bound_nodes=direct, matching_skill_nodes=matches, points=points[t])
    return action_rows, binds, coverage
