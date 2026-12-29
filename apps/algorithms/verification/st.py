"""Expand a bounded process, emit an inspectable IEC 61131-3 ST scan and its source map."""

import re
import sys
import json
from pathlib import Path
from algorithms.contracts import APPS, PUBLIC, read, save, require, Issue, digest, encode


def evaluate(expr, scope):
    kind = expr["kind"]
    if kind == "literal":
        return expr["value"]
    if kind == "ref":
        return scope.get(expr["name"], expr["name"])
    if kind == "field":
        base = evaluate(expr["base"], scope)
        return base[expr["field"]] if isinstance(base, dict) else str(base) + "." + expr["field"]
    if kind in ("add", "sub"):
        return evaluate(expr["left"], scope) + (1 if kind == "add" else -1) * evaluate(expr["right"], scope)
    if kind == "list":
        return [evaluate(a, scope) for a in expr["items"]]
    if kind == "map":
        return {k: evaluate(a, scope) for k, a in expr["items"].items()}
    args = [evaluate(x, scope) for x in expr.get("args", [])]
    kw = {k: evaluate(x, scope) for k, x in expr.get("kwargs", {}).items()}
    if kind == "quantity":
        return {"value": args[0], "unit": args[1]}
    if kind == "payload":
        return {"binding": args[0], "fields": kw}
    if kind == "select":
        return [row for row in args[0] if all(row[k] == v for k, v in kw.items())]
    if kind == "chunks":
        return [args[0][i : i + kw["size"]] for i in range(0, len(args[0]), kw["size"])]
    if kind == "subject_id":
        return args[0]
    if kind == "eq":
        return args[0] == args[1]
    if kind == "ne":
        return args[0] != args[1]
    if kind in ("seconds", "milliseconds"):
        return args[0] * (1000 if kind == "seconds" else 1)
    raise Issue("ST_EXPRESSION", "ST 展开不支持表达式 " + kind)


def expand(flow, aliases):
    states = []
    commands = [None]
    nodes = {}

    def walk(n, parent, scope, lane, ordinal, iteration):
        require(len(states) < 20000, "ST_BUDGET", "程序超过 ST 有限展开预算")
        ident = len(states) + 1
        kind = n["kind"]
        key = n["id"]
        nodes[key] = {
            k: v
            for k, v in n.items()
            if k
            in (
                "source",
                "kind",
                "behavior",
                "device",
                "arguments",
                "payload",
                "over",
                "count",
                "bind",
                "limit",
            )
        }
        row = {
            "state": ident,
            "source": key,
            "parent": parent,
            "lane": lane,
            "ordinal": ordinal,
            "iteration": iteration,
            "children": [],
            "command": 0,
            "resources": [],
        }
        states.append(row)

        def child(node, index, env=scope, cycles=iteration):
            row["children"].append(walk(node, ident, env, index if kind == "par" else lane, index, cycles))

        if kind in ("seq", "par"):
            for i, node in enumerate(n["children"], 1):
                child(node, i)
        elif kind == "repeat":
            values = evaluate(n["over"], scope) if "over" in n else range(evaluate(n["count"], scope))
            if "limit" in n:
                require(len(values) <= evaluate(n["limit"], scope), "ST_BUDGET", "循环超出声明范围")
            for i, item in enumerate(values, 1):
                child(n["body"], i, {**scope, n["bind"]: item} if "bind" in n else scope, iteration + [i])
        elif kind == "invoke":
            who = evaluate(n["device"], scope)
            args = {k: evaluate(v, scope) for k, v in n["arguments"].items()}
            cmd = {"device": who, "behavior": n["behavior"], "arguments": args}
            if n.get("payload"):
                cmd["payload"] = evaluate(n["payload"], scope)
            fields = cmd.get("payload", {}).get("fields", {})
            subject = fields.get("material", args.get("subject_id"))
            row["command"] = len(commands)
            commands.append(cmd)
            row["resources"] = ["device/" + who]
            if subject:
                cmd["subjectId"] = subject
                row["resources"].append("subject/" + str(subject))
            for tag in ("source", "target", "station"):
                if tag in fields:
                    row["resources"].append("location/" + str(fields[tag]))
        elif kind == "delay":
            row["delay_ms"] = evaluate(n["duration"], scope)
        elif kind == "fail":
            row["failure"] = n.get("code", "FAIL")
        elif kind == "branch":
            selected = [c for c in n["cases"] if evaluate(c["condition"], scope)]
            require(n.get("mode") != "exclusive" or len(selected) <= 1, "ST_BRANCH", "互斥分支不唯一")
            child(selected[0]["body"] if selected else n["otherwise"], 1)
        else:
            raise Issue("ST_NODE", "无法展开控制节点 " + kind)
        return ident

    walk(flow["body"], 0, {"task": flow["task"], **aliases}, 1, 1, [])
    return nodes, states, commands


def emit_st(nodes, states, commands, program_hash):
    """A finite scan with external, correlated command, resource and evidence ports."""
    size = len(states)
    out = [
        "(* Workbench control projection · source SHA-256 " + program_hash + " *)",
        "(* The bridge supplies command arguments, guards, leases and matching physical receipts. *)",
        "PROGRAM ACMain",
        "VAR_INPUT",
        "  enable, abortRun, resetRun, goalVerified : BOOL;",
        "  scanTick : DINT;",
        f"  permitted, maintained, completed, faulted, stopped : ARRAY[1..{size}] OF BOOL;",
        f"  resultId : ARRAY[1..{size}] OF DINT;",
        "END_VAR",
        "VAR_OUTPUT",
        f"  issue, cancelCommand : ARRAY[1..{size}] OF BOOL;",
        f"  requestId : ARRAY[1..{size}] OF DINT;",
        "  delivered, errorRun, safeStop : BOOL;",
        "END_VAR",
        "VAR",
        f"  active, done : ARRAY[1..{size}] OF BOOL;",
        f"  entered : ARRAY[1..{size}] OF DINT;",
        "  idx : INT;",
        "  nextId : DINT := 1;",
        "  started : BOOL;",
    ]
    angles = [0] + [
        commands[r["command"]]["arguments"].get("angleTag", {}).get("value", -1) if r["command"] else 0
        for r in states
    ]
    out.append(f"  angleDeg : ARRAY[0..{size}] OF REAL := [")
    for i in range(0, len(angles), 16):
        out.append(
            "    "
            + ", ".join(str(float(v)) for v in angles[i : i + 16])
            + ("," if i + 16 < len(angles) else "")
        )
    out.extend(["  ];", f"  commandId : ARRAY[1..{size}] OF INT := ["])
    for i in range(0, size, 16):
        out.append(
            "    " + ", ".join(str(v["command"]) for v in states[i : i + 16]) + ("," if i + 16 < size else "")
        )
    out.extend(
        [
            "  ];",
            "END_VAR",
            "IF resetRun AND (safeStop OR NOT started OR delivered) THEN",
            "  started := FALSE; errorRun := FALSE; delivered := FALSE; safeStop := FALSE;",
            f"  FOR idx := 1 TO {size} DO",
            "    done[idx] := FALSE; active[idx] := FALSE;",
            "    issue[idx] := FALSE; cancelCommand[idx] := FALSE; requestId[idx] := 0; entered[idx] := 0;",
            "  END_FOR;",
            "ELSIF abortRun OR errorRun THEN",
            "  errorRun := TRUE; safeStop := TRUE;",
            f"  FOR idx := 1 TO {size} DO",
            "    IF issue[idx] THEN",
            "      cancelCommand[idx] := TRUE;",
            "      IF stopped[idx] AND (resultId[idx] = requestId[idx]) THEN",
            "        issue[idx] := FALSE; cancelCommand[idx] := FALSE;",
            "      ELSE safeStop := FALSE; END_IF;",
            "    END_IF;",
            "  END_FOR;",
            "ELSIF enable THEN",
            "  IF NOT started THEN started := TRUE; active[1] := TRUE; END_IF;",
        ]
    )
    for row in states:
        k = row["state"]
        node = nodes[row["source"]]
        kind = node["kind"]
        begin = len(out) + 1
        out.append(f"  IF active[{k}] AND NOT done[{k}] AND NOT errorRun THEN")
        children = row["children"]
        if kind == "invoke":
            out.extend(
                [
                    f"    IF NOT issue[{k}] THEN",
                    f"      IF permitted[{k}] THEN",
                    f"        requestId[{k}] := nextId; nextId := nextId + 1; issue[{k}] := TRUE;",
                    "      END_IF;",
                    f"    ELSIF faulted[{k}] OR NOT maintained[{k}] THEN",
                    "      errorRun := TRUE;",
                    f"    ELSIF completed[{k}] AND (resultId[{k}] = requestId[{k}]) THEN",
                    f"      done[{k}] := TRUE; issue[{k}] := FALSE;",
                    "    END_IF;",
                ]
            )
        elif kind == "fail":
            out.append("    errorRun := TRUE;")
        elif kind == "delay":
            ticks = int((row["delay_ms"] * 60 + 999) // 1000)
            out.extend(
                [
                    f"    IF entered[{k}] = 0 THEN entered[{k}] := scanTick + 1; END_IF;",
                    f"    done[{k}] := scanTick + 1 - entered[{k}] >= {ticks};",
                ]
            )
        else:
            for index, child in enumerate(children):
                if kind == "par" or index == 0:
                    out.append(f"    active[{child}] := TRUE;")
                else:
                    out.append(f"    IF done[{children[index-1]}] THEN active[{child}] := TRUE; END_IF;")
            test = (
                " AND ".join("done[" + str(c) + "]" for c in children)
                if kind == "par"
                else f"done[{children[-1]}]" if children else "TRUE"
            )
            out.append(f"    done[{k}] := {test};")
        out.append("  END_IF;")
        row["stLines"] = [begin, len(out)]
    out.extend(["  delivered := done[1] AND goalVerified AND NOT errorRun;", "END_IF;", "END_PROGRAM"])
    return "\n".join(out) + "\n"


def structure(text):
    """Index original ST line numbers, including shared function and control blocks."""
    stack = []
    groups = []
    comment = False
    for line_no, line in enumerate(text.splitlines(), 1):
        trimmed = line.strip()
        if "(*" in trimmed:
            comment = True
        if comment:
            if "*)" in trimmed:
                comment = False
            continue
        if not trimmed:
            continue
        head = trimmed.split()[0].strip(";").upper()
        if head.startswith("END_"):
            if stack:
                stack.pop()["end"] = line_no
            continue
        if head not in {
            "VAR",
            "VAR_INPUT",
            "VAR_OUTPUT",
            "VAR_GLOBAL",
            "VAR_IN_OUT",
            "FUNCTION",
            "FUNCTION_BLOCK",
            "PROGRAM",
            "CONFIGURATION",
            "RESOURCE",
            "IF",
            "FOR",
            "WHILE",
            "CASE",
            "REPEAT",
        }:
            continue
        if head == "PROGRAM" and " WITH " in trimmed:
            continue
        row = {"title": trimmed[:105], "start": line_no, "end": line_no, "depth": len(stack), "kind": head}
        groups.append(row)
        if not re.search(r"\bEND_\w+", trimmed):
            stack.append(row)
    return groups


def project(bundle, aliases=None, output=None):
    sid = bundle["id"]
    hash_value = bundle["source_hashes"]["process.py"]
    nodes, states, commands = expand(bundle["process"], aliases or {})
    origin = "平台生成 · 结构核查"
    ports = {}
    bindings = {}
    for device in bundle["devices"]:
        ident = device["instance_id"]
        contract = device["contract"]
        if device.get("asset_kind") in ("runtime_material", "runtime_carrier"):
            continue
        ports[ident] = [
            {k: v for k, v in port.items() if k in ("port_id", "direction", "plc_type", "unit")}
            for port in contract.get("signal_ports", [])
        ]
        for a in contract.get("transport_behaviors", []):
            if not a.get("schedulable"):
                continue
            bindings[ident + "." + a["behavior_id"]] = {
                "conditions": a.get("condition_contract"),
                "completion": a.get("completion_contract"),
                "input": a.get("input_signals"),
                "output": a.get("output_signals"),
            }
    ref = APPS / "algorithms/resources/openplc" / (sid + "-O") if sid in ("S01", "S08") else None
    archived = read(ref / "manifest.json") if ref else None
    if (
        archived
        and archived["sources"] == bundle["source_hashes"]
        and archived["model"] == bundle["model_sha256"]
    ):
        for filename, expected in archived["files"].items():
            require(digest((ref / filename).read_bytes()) == expected, "ST_SOURCE", "封存 ST 文件摘要不一致")
        raw = (ref / "program.st").read_bytes()
        text = raw.decode()
        reference = read(ref / "node-map.json")
        mapped = reference["states"]
        require(
            [r["source"] for r in states] == [r["source"] for r in mapped],
            "ST_SOURCE",
            "ST 与当前控制树不匹配",
        )
        commands = read(ref / "ports.json")["commands"]
        bindings.update(read(ref / "binding-map.json"))
        lines = text.splitlines()
        angle = next(i for i, v in enumerate(lines, 1) if "angleDeg : ARRAY" in v)
        cmd = next(i for i, v in enumerate(lines, 1) if "commandId : ARRAY" in v)
        scan = next(i for i, v in enumerate(lines, 1) if "commandId[t]" in v)
        origin = "OpenPLC · " + archived["case"]
        for row, saved in zip(states, mapped):
            row.update(saved)
            act = commands[saved["command"]]
            first = angle if act and act["behavior"] == "rotate_to_station" else cmd
            last = next(i for i in range(first, len(lines) + 1) if "];" in lines[i - 1])
            row.update(stLines=[first, last], scanLine=scan)
    else:
        text = emit_st(nodes, states, commands, hash_value)
        raw = text.encode()
    node_map = {
        "source": nodes,
        "states": states,
        "pou": "ACMain",
        "programHash": hash_value,
        "stHash": digest(raw),
    }
    view = {
        **node_map,
        "commands": commands,
        "origin": origin,
        "structure": structure(text),
        "st": text,
        "ports": ports,
        "bindings": bindings,
    }
    if output:
        save(output / "program.st", raw)
        save(output / "node-map.json", node_map)
        save(output / "ports.json", {"commands": commands, "devices": ports})
        save(output / "binding-map.json", bindings)
        save(output / "program-view.json", view)
    return view


if __name__ == "__main__":
    sid = sys.argv[1]
    require(re.fullmatch(r"S[0-9]{2}", sid), "ST_SOURCE", "无效场景")
    raw = (PUBLIC / "scene" / sid / ".generated/scene.bundle.json").read_bytes()
    require(digest(raw) == sys.argv[2], "STALE", "场景包已变化")
    sys.stdout.buffer.write(encode(project(json.loads(raw))))
