"""Contract-only hints for a single correction turn. Never import a reference program."""

import ast


def inspect_draft(text, data, kind):
    messages = {}

    def warn(node, msg):
        lines = messages.setdefault(msg, [])
        if len(lines) < 6:
            lines.append(node.lineno)

    bindings = data["contracts"]
    signatures = bindings.get("signatures")

    def signature(who, name):
        if signatures is None:
            return bindings.get(who, {}).get(name)
        ref = bindings["deviceBindings"].get(who, {}).get("type")
        return signatures.get(ref, {}).get(name)

    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return []

    def name(node):
        return getattr(getattr(node, "func", None), "id", None)

    ids = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.With):
            prefix = node.items[0].context_expr
            if name(prefix) in ("repeat", "process") and len(node.body) != 1:
                warn(
                    node,
                    "process/repeat 只能包一个子树。将所有相关操作放到同一个 seq 内，再将该 seq 放进循环。",
                )
            if name(prefix) == "par" and len(node.body) < 2:
                warn(node, "par 至少有两个直接子节点。")
        if isinstance(node, ast.BinOp):
            warn(node, "不能拼接字符串或运算端点，直接使用已绑定的字段。")
        if not isinstance(node, ast.Call):
            continue
        op = name(node)
        kw = {k.arg: k.value for k in node.keywords}
        if op == "production":
            try:
                values = {k: ast.literal_eval(v) for k, v in kw.items()}
            except (TypeError, ValueError):
                values = {}
            if values != data["production_fields"]:
                warn(node, "production 不允许附加字段、漏字段或改动字面值。严格复制提供的任务声明。")
        if op == "select" and not kw:
            warn(node, "select 需要筛选关键字；不筛选时直接 over=task.jobs 或 over=task.pallets 等原集合。")
        if op not in (
            "invoke",
            "seq",
            "par",
            "repeat",
            "process",
            "production",
            "subject_id",
            "quantity",
            "payload",
            "select",
            "chunks",
        ):
            warn(
                node,
                "不在表达式白名单内的调用 " + str(op)[:45] + "。物料、端点和设备直接引用，不包装为函数。",
            )
        if op in ("invoke", "repeat", "seq", "par") and node.args:
            label = getattr(node.args[0], "value", None)
            if isinstance(label, str):
                if label in ids:
                    warn(node, "静态节点 ID 重复。")
                ids.add(label)
        if op != "invoke" or len(node.args) != 3:
            continue
        who = getattr(node.args[1], "id", "")
        skill = getattr(node.args[2], "value", "")
        if not isinstance(skill, str):
            continue
        sig = signature(who, skill)
        if sig is None:
            warn(node, "设备符号或行为签名未登记，检查 contracts。")
            continue
        if "payload" in sig:
            payload = kw.get("payload")
            if set(kw) != {"payload"} or name(payload) != "payload":
                warn(
                    node,
                    skill
                    + " 只允许 payload=payload('设备."
                    + skill
                    + "', …)，必填字段 "
                    + ",".join(sig["payload"]),
                )
            else:
                fields = {k.arg: k.value for k in payload.keywords}
                if (
                    not set(sig["payload"])
                    <= fields.keys()
                    <= set(sig["payload"]) | set(sig.get("optional", {}))
                ):
                    warn(
                        node,
                        skill
                        + " 载荷字段不匹配，必须 "
                        + ",".join(sig["payload"])
                        + "，可选 "
                        + ",".join(sig.get("optional", {})),
                    )
                if not payload.args or getattr(payload.args[0], "value", None) != who + "." + skill:
                    warn(node, "payload 首参必须是对应的 '设备ID.行为名' 字符串。")
                if (
                    kind == "load"
                    and skill == "pick_and_place"
                    and getattr(fields.get("target"), "attr", None) != "target"
                ):
                    warn(
                        node,
                        "装盘要在 item 循环针对本件一次抓放，target=item.target，不能让同一件反复去各槽。",
                    )
        else:
            args = sig["arguments"]
            required = {k for k, v in args.items() if v[2]}
            if not required <= kw.keys() <= args.keys():
                warn(
                    node,
                    skill
                    + " 是普通参数行为，不允许 payload。直接传入关键字 "
                    + (",".join(args) or "无，删除多余参数"),
                )
            for k, v in kw.items():
                if k == "subject_id" and name(v) != "subject_id":
                    warn(
                        node,
                        "subject_id 必须传 subject_id(物料或托盘符号)，例如 subject_id(item.material) 或 subject_id(tray.id)。",
                    )
                if k in args and args[k][1] not in (None, "1"):
                    if (
                        name(v) != "quantity"
                        or len(v.args) != 2
                        or getattr(v.args[1], "value", None) != args[k][1]
                    ):
                        warn(node, k + " 需用 quantity(值, '" + str(args[k][1]) + "') 指明单位。")
        if skill == "accept_material" and who.startswith("C"):
            warn(node, "传送带按运输行为自动接料，避免自行加入不必要的接收动作。")
    return [{"lines": v, "issue": k} for k, v in messages.items()][:30]


def repair_instructions(text, data, kind):
    args = ", ".join(k + "=" + repr(v) for k, v in data["production_fields"].items())
    declaration = f"with process({data['scene']!r}, version='ac-declarative/0.4', devices='./device', task=production({args}), goal='./task-spec.json'):"
    constraints = [
        "首行须逐字照录 orderHeader。生产字段是不可改的订单数据，原程序若不同请丢弃原声明。",
        "process 下只放一个根节点。循环多步用 repeat > 单个 seq > 多个 invoke，切勿在 repeat 下并列多个 seq。遍历全部集合直接用 over=task.jobs 或 task.pallets 或 tray.items，无筛选时禁止 select。",
        "每个 invoke 的 ID 以工步号开头。设备用裸符号。subject_id 的值一律用 subject_id(主体) 包装，payload 内的 material 则直接用物料本身。",
        "输送带、机床、转台、滑轨的普通参数直接写在 invoke 里，禁止包装成 payload。机械臂的搬运、回位、加工及人员搬运必须用 payload('设备名.对应行为名',…).",
        "严格依照 steps 的行为，保留辅助的退回和交付互锁。不能虚构方法、字符串拼接、增加未登记的供料动作或省略批次。",
    ]
    if kind == "transfer":
        constraints.append(
            "仅两条 invoke 直接放在一个 seq 下，不要中间层。固定符号 belt、arm、material、receiver；subject_id 的取值是 subject_id(material)。"
        )
    if kind in ("sort", "load", "unload", "machine", "empty_bin", "dual_load"):
        constraints.append(
            "物料循环作用域内每件只处理一次，使用 item.material、item.source 或 item.target。禁止把托盘原型位置当作运行实例，禁止将标识与槽位拼接。盘号用 tray.id。"
        )
    if kind == "storage":
        constraints.append(
            "入/出货架交接由升降机 payload 的 accept_material 和 release_material 完成。两轴分别使用 position_m=quantity(值,'m') 与 move_to_level=quantity(值,'m')。"
        )
    return dict(orderHeader=declaration, checks=inspect_draft(text, data, kind), instructions=constraints)
