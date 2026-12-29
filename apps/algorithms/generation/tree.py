"""Control-tree constructors. Nothing supplied by a model is executed or interpolated as code."""

from dataclasses import dataclass, field
from algorithms.contracts import require
import json
from .bindings import Bindings
import re


@dataclass
class Node:
    kind: str
    name: str
    params: str = ""
    children: list = field(default_factory=list)
    actor: str = ""
    behavior: str = ""
    ref: str = ""
    origin: str = ""
    targets: tuple = ()
    support: bool = False


def seq(*children):
    return Node("seq", "sequence", children=list(children)) if len(children) != 1 else children[0]


def parallel(*branches):
    return Node("par", "parallel", "join='all'", list(branches)) if len(branches) != 1 else branches[0]


def repeat(over, bind, limit, *children):
    return Node("repeat", "each_" + bind, f"over={over}, bind={bind!r}, limit=task.{limit}", [seq(*children)])


def pallets(*children):
    return repeat("task.pallets", "tray", "pallet_count", *children)


def items(actions, category=None):
    collection = "tray.items" if not category else f"select(tray.items, category={category!r})"
    return repeat(collection, "item", "max_items_per_pallet", *actions)


def clean_symbol(s):
    require(
        re.fullmatch(r"[a-zA-Z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)?", s),
        "SYMBOL",
        "设备或端点符号不合法",
    )
    return s


def action(who, skill, **args):
    return Node(
        "invoke",
        skill,
        ", ".join([clean_symbol(who), repr(skill)] + [f"{k}={v}" for k, v in args.items()]),
        actor=who,
        behavior=skill,
    )


def payload(who, skill, **kwargs):
    name = who + "." + skill
    args = ", ".join(f"{k}={v}" for k, v in kwargs.items())
    return action(who, skill, payload=f"payload({name!r}, {args})")


def drive(who, subject, target):
    node = action(
        who,
        "transport_to_position",
        subject_id=f"subject_id({subject})",
        target=target if target.startswith("'") else clean_symbol(target),
    )
    node.ref = target.strip("'")
    return node


def output(who, subject, halt=False):
    actions = [action(who, "release_material", subject_id=f"subject_id({subject})")]
    if halt:
        actions.append(action(who, "stop_conveying"))
    return actions


def convey(who, subject):
    return action(who, "transport_to_exit", subject_id=f"subject_id({subject})")


def move(who, part, source, target, grasp=None, manual=False):
    args = {"material": clean_symbol(part), "source": clean_symbol(source), "target": clean_symbol(target)}
    if grasp:
        args["grasp"] = repr(grasp)
    node = payload(who, "carry_material" if manual else "pick_and_place", **args)
    node.ref = target
    node.origin = source
    return node


def home(who, target=None):
    node = payload(who, "move_to_pose", target=target or who + ".home")
    node.support = target is None
    return node


def process(who, material, station, tool, point):
    return payload(
        who, "process_material", material=material, station=station, tool=repr(tool), process=repr(point)
    )


def index(table, angle):
    return action(table, "rotate_to_station", angleTag=f"quantity({angle}, '°')")


def rail(who, target):
    return action(who, "move_to_location", target=target)


def emit(root, sid, task, net, source_hash, aliases=None):
    """Attach each concrete call to a route step, including auxiliary releases and returns."""
    aliases = aliases or {}
    # Convert numeric scalars from geometry into DSL literals across NumPy 1.x and 2.x.
    task = json.loads(json.dumps(task, ensure_ascii=False, allow_nan=False))
    trace = Bindings(net)
    lines = ["# 由当前工步与冻结点表生成 · " + source_hash[:16]]
    args = ", ".join(f"{k}={v!r}" for k, v in task.items())
    lines.extend(
        [
            f"with process({sid!r}, version='ac-declarative/0.4', devices='./device',",
            f"             task=production({args}), goal='./task-spec.json'):",
        ]
    )
    links = {}
    details = {}
    serial = 0

    def render(node, depth):
        nonlocal serial
        serial += 1
        name = f"op_{serial:04}_{node.name}"
        suffix = ", " + node.params if node.params else ""
        indent = "    " * depth
        if node.kind == "invoke":
            who = aliases.get(node.actor, node.actor)
            require(node.behavior in net.scene.skills(who), "SKILL", who + " 未发布 " + node.behavior)
            hits = trace.select(node, who)
            step = hits[0][0]
            links[name] = step
            details[name] = {
                "actor": who,
                "behavior": node.behavior,
                "line": len(lines) + 1,
                "step": step,
                "transition": hits[0][1]["id"],
                "stepIds": [s for s, _ in hits],
                "transitions": [t["id"] for _, t in hits],
            }
            lines.append(indent + f"invoke({name!r}{suffix})")
        else:
            require(node.children, "CONTROL", "控制节点缺少子树")
            lines.append(indent + f"with {node.kind}({name!r}{suffix}):")
            for child in node.children:
                render(child, depth + 1)

    render(root, 1)
    trace.verify()
    return "\n".join(lines) + "\n", links, details
