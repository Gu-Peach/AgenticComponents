"""从已解析的工步推导物流图和可视化线路。树投影之外的交叉接续仍保存在完整图里。"""

from collections import defaultdict, deque


def derive_flow(result, sag):
    paths = defaultdict(list)
    neighbors = defaultdict(set)
    for edge in result["flow_edges"]:
        a, b = edge["from"], edge["to"]
        paths[edge["subject"]].append(edge)
        neighbors[a].add(b)
        neighbors[b].add(a)
    for step in result["steps"]:
        for d in step["devices"]:
            neighbors[d]
    carrier_paths = {k: v for k, v in paths.items() if k.split("#")[0] in sag["carriers"]}
    candidates = []
    for rows in (carrier_paths or paths).values():
        path = []
        for e in rows:
            if not path or path[-1] != e["from"] or e["to"] in path:
                if path:
                    candidates.append(path)
                path = [e["from"]]
            if e["to"] != path[-1]:
                path.append(e["to"])
        if path:
            candidates.append(path)
    main = max(candidates, key=len) if candidates else list(neighbors)[:1]
    chains = []
    links = []
    tree_edges = set()
    used = set(main)

    def chain(path):
        ident = f"l{len(chains)}"
        chains.append({"id": ident, "role": "branch" if chains else "main", "devices": path})
        tree_edges.update(frozenset((a, b)) for a, b in zip(path, path[1:]))
        return ident

    queue = deque([(chain(main), main)]) if main else deque()
    while queue:
        parent, devices = queue.popleft()
        for anchor in devices:
            for first in sorted(neighbors[anchor] - used):
                if first in used:
                    continue
                path = [first]
                used.add(first)
                while len(neighbors[path[-1]] - used) == 1 and len(neighbors[path[-1]]) <= 2:
                    nxt = next(iter(neighbors[path[-1]] - used))
                    used.add(nxt)
                    path.append(nxt)
                child = chain(path)
                queue.append((child, path))
                links.append(
                    {
                        "id": f"j{len(links)+1}",
                        "from": parent,
                        "to": child,
                        "at": anchor,
                        "via": [anchor, first],
                    }
                )
                tree_edges.add(frozenset((anchor, first)))
    return {
        "edges": result["flow_edges"],
        "carrier_paths": carrier_paths,
        "material_paths": dict(paths),
        "transport_chains": chains,
        "links": links,
        "unconnected": sorted(set(neighbors) - used),
        "extra_edges": [e for e in result["flow_edges"] if frozenset((e["from"], e["to"])) not in tree_edges],
    }
