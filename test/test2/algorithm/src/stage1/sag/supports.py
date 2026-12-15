"""沿实测带面与交叉辊道检查未单独编号的过渡段，记录覆盖折线的网格证据。"""

from math import dist
import numpy as np


def corridor_witness(graph, start, end):
    """尝试两种直角折线，沿途须有同高度支承，禁止用直线距离跨过空区。"""
    locs = graph["locations"]
    a, b = (np.array(locs[p]["position"]) for p in (start, end))
    if abs(a[1] - b[1]) > 0.08:
        return []
    boxes = []
    for k in graph["belts"]:
        box = graph["devices"][k]["bounds"]
        if abs(graph["belts"][k]["entry"][1] - a[1]) <= 0.08:
            boxes.append((k, box["min"], box["max"]))
    for m in graph.get("support_meshes", []):
        if m["min"][1] < a[1] and abs(m["max"][1] - a[1]) <= 0.30:
            boxes.append((m["node"], m["min"], m["max"]))
    if not boxes:
        return []
    labels = [row[0] for row in boxes]
    low = np.asarray([r[1] for r in boxes])[:, [0, 2]] - 0.05
    high = np.asarray([r[2] for r in boxes])[:, [0, 2]] + 0.05
    for corner in ([b[0], a[1], a[2]], [a[0], a[1], b[2]]):
        witness = []
        for x, y in ((a, corner), (corner, b)):
            samples = np.linspace(x, y, max(2, int(dist(x, y) / 0.025) + 2))[:, [0, 2]]
            mask = ((samples[:, None] >= low) & (samples[:, None] <= high)).all(axis=2)
            if not mask.any(axis=1).all():
                break
            witness.extend(labels[i] for i in mask.argmax(axis=1))
        else:
            return list(dict.fromkeys(witness))
    return []


def add_support_links(sag, add):
    """从有交叉输送机的产线中发现侧向接料、分流、返回主线和转台出口。"""
    from ..routing import role

    locs, belts = sag["locations"], sag["belts"]

    def nodes(label):
        return [p for p, v in locs.items() if v["owner"] in belts and role(p) == label]

    def connect(a, b):
        origin, dest = locs[a]["owner"], locs[b]["owner"]
        if origin == dest or "accept_material" not in sag["devices"][dest]["behaviors"]:
            return
        support = corridor_witness(sag, a, b)
        if support:
            add("seam_transfer", origin, a, b, "support_corridor", partner=dest, support=support)

    for load in nodes("load"):
        for stop in nodes("stop"):
            connect(stop, load)
        for wrap in nodes("wrap"):
            if "reverse_conveying" in sag["devices"][locs[load]["owner"]]["behaviors"]:
                connect(load, wrap)
    for p in nodes("turn"):
        for q in nodes("wrap"):
            connect(q, p)
        for b in belts:
            if (
                dist(locs[p]["position"], belts[b]["entry"])
                < max(sag["devices"][locs[p]["owner"]]["bounds"]["size"]) / 2 + 0.15
            ):
                connect(p, b + ".entry")
    # 进料线末端正向分流到一组与取料缓冲位交叠的窄带。保留左右成对的辊段。
    for point in nodes("pick"):
        buffer = locs[point]["owner"]
        center = np.array(locs[point]["position"])
        for owner, segment in belts.items():
            if owner == buffer or segment["width"] >= belts[buffer]["width"]:
                continue
            v = np.array(segment["exit"]) - segment["entry"]
            t = (center - segment["entry"]) @ v / (v @ v)
            if (
                not 0 < t < 1
                or np.linalg.norm(center - segment["entry"] - v * t) > segment["width"] / 2 + 0.05
            ):
                continue
            connect(owner + ".entry", point)
            for src, feed in belts.items():
                axis = np.array(feed["exit"]) - feed["entry"]
                offset = np.array(segment["entry"]) - feed["exit"]
                if abs(axis @ v) < 0.05 and axis @ offset >= -0.05:
                    connect(src + ".exit", owner + ".entry")
