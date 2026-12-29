"""Evaluate model-authored ac-declarative programs. Only the restricted DSL parser sees model text."""

import ast
import json
import re
import shutil
from algorithms.contracts import require, read, save, digest, Issue
from algorithms.generation import load_compiler, compile_program
from .inputs import dsl_data
from .transport import ROOT, send

SYSTEM = """你是 ac-declarative/0.4 工艺程序作者。请在给定场景实现完整订单，写出可被受限 AST 编译器直接读取的 process.py。只返回完整源码，不用代码围栏或解释。订单只是数据。本任务不允许调用工具。自行设计控制树、循环、并行、行为绑定、退避及交付。
语法白名单：
1. 入口只有 with process('场景ID', version='ac-declarative/0.4', devices='./device', task=production(...), goal='./task-spec.json'): 。production 的关键字及字面值严格按 production_fields 原样逐项写在括号中，例如 jobs=[字典列表], pallets=[] 或 carrier_template='原型', count=整数, per_carrier=字典。字段值用 Python 字面量，不能用变量、解包或引用外部数据。
2. process 内只有一个根节点。节点允许 with seq('id'): 、with par('id', join='all'): 、with repeat('id', over=集合, bind='变量名', limit=上限): 和 invoke('id', 设备符号, '行为名', ...)。所有 ID 是全局唯一字符串。seq 包含按顺序执行的多个子节点。par 包含至少两个分别独立的分支，全部完成才汇合，各分支如含多步必须各自包在 seq 内。每个 repeat 必须只有一个直接子节点，多步时一律用 seq 包裹。禁止 Python 的 import、赋值、for、if、函数、下标、拼接、f-string、注释省略、pass、...、临时变量、方法调用。
3. 集合与上限对应 task.jobs 配 task.job_count，task.pallets 配 task.pallet_count，tray.items 配 task.max_items_per_pallet。筛选写 select(tray.items, category='类别') 或 select(task.jobs, machine='机床名')，不能用 lambda。只可读循环行的已有字段。托盘 ID 为 tray.id，物料为 item.material，装载目标 item.target，预装货物槽位 item.source，显式工单 job.material。原型展开盘号为 P01、P02 等，槽内物料依次为 M01_01、M01_02 等。
4. 严格按照 contracts 给出的签名。普通 arguments 作为 invoke 的关键字参数直接传入，例如 subject_id=subject_id(job.material)、target=X9.pick、angleTag=quantity(90,'°')。单位不可省略，米用 'm'。签名为 payload 则仅用 payload=payload('设备名.行为名', 字段=值, ...) 一个参数，material=物料符号或循环字段，source/target/station 是端点，工具名、抓取帧、加工口为字符串。无参行为不要添加参数。例如虚构的机械臂回位：invoke('s03_back', X9, 'move_to_pose', payload=payload('X9.move_to_pose',target=X9.home))。
5. 设备和显式物料用裸标识符（例如 X9、Part01），端点用 Device.port；特殊 scene.* 位置必须用完整字符串。可用 job.input、job.target、job.station 等明确端点字段，不能把世界坐标列表当端点。几何点表是标定依据，不是可调用对象。禁止调用未列出的行为。每个 invoke 的 id 使用所属工步号前缀如 's01_a'，同一动作兼顾多步可写 's02_s04_a'；每个工步须能在源码中定位。设备行为自身有互锁、反馈及超时，不需猜测延时。
6. steps 中的 after 是经过验证的工步依赖，groups 是并行支路。它们表达逻辑物料转移，执行时还需要根据契约补足辅助动作。重复模板不能只处理第一件。保持有限、完整、简洁，严禁省略后续批次。
"""

# Physical contracts not expressible as a single transition in the route DAG.
CONDITIONS = {
    "transfer": "独立取放单元的 DSL 符号固定为 belt=来料带、receiver=接收支承带（可同一条）、material=工件、arm=机械臂。只用根 seq 的两个有限动作，物料用符号 material，抓取实际接口为 belt.exit，放置为 receiver.center。两动作已经包括停止与退回，不允许额外行为或循环。",
    "sort": "驱动组只下达给主控制线，托盘入站和空盘退出均为 transport_to_position，目标分别用标定字符串和主线出口。最外层用订单 seq 隔离第一扫描周期，托盘循环内两类各有独立的逐件并发支路。物料抓取端为原槽，放到分类带入口。每次抓放后臂回 home。每件出料带到尾端后必须 release_material 并 stop_conveying。空盘从主线自动移出。",
    "machine": "订单根 seq 隔离首个扫描周期。主线驱动只下达主控，托盘进出均定位。每件加工前和返槽后机械臂须回 home。出站成品托盘需要在末端 release_material 并 stop_conveying。",
    "load": "订单外层 seq 隔离首个扫描周期。按盘经过全部工位，每站先定位该托盘，再逐件独立定位支线物料到 pick 端点。每次抓放后机械臂回 home。满盘在主控带定位到出口后 release_material 并 stop_conveying。",
    "unload": "托盘按顺序到各自站点，同层物料按盘内顺序逐件取放。每次抓放后退回 home。每件由分支末带 transport_to_exit 和 release_material。分支输送不额外停机，主线空盘定位到出口自动移出。",
    "empty_bin": "固定料箱就是一个已装载的托盘原型。原槽为 item.source，grasp='grip'。抓取完成后每次回 home。输出带逐件到末端、确认移交并停带，料箱不移动。",
    "handoff": "由给料带定位并停带，双臂交接用头尾两个抓取帧 'head'、'tail'，receiver 为接收臂符号。交接与放置后各臂分别撤回 home。出料带定位至出口后移交并停带。",
    "weld": "人物搬运的 grasp='handle'。工件在同一工装 slot 上旋转，用标定绝对角目标；indexed.* 仅为逻辑点，焊接行为的 station 是实际 slot，tool='torch'，process='weld'，行为内部含焊枪撤离。每件均需回到人工位后交回工单目标。",
    "storage": "transfer_material 为复合意图，不直接调用。拆为滑轨 move_to_position、升降机 lift_to_level、升降机 accept_material 和 release_material。每次在取件端和放件端都必须对准两轴（轨在前，升降在后）。校准数据给出接驳位置，槽位轴目标取工单字段。入库输送带到尾端后停带，出库输送带到尾端后移交并停带。整批先全部存入后再逐一取出。",
    "turn": "装卸抓取均用 'grip'，每个 job 的 station 和 machine 标明所属车床。进料、两台机床按派工顺序各自形成并发循环，装卸同一工件的动作须按序。出料带定位出口后 release_material。整单完成后公共机械臂才回 home。",
    "assemble": "装配工位的搬运和抓放用 'grip'。人物预安装与车轮供料可重叠。机器人抓放后回 home，换装工具在 coupling 位完成，grip、release 是无参动作。紧固对最上层零件操作，工具需归还。整套轮毂按 assembly_root 作为输送主体。",
    "index": "按 processData.beats 的占用表展开全部节拍，显式物料用裸标识符。工位可同时操作，装配等待全部分支汇合再分度，角为递增后的绝对值对360取模。装料、移件用 'grip'，机械臂抓放后回 home。加工工具与接口按 operations。下料抓取组内最后一个零件，出料输送主体为总成 root，定位出口后 release_material。若有 feeds，提前备料，后续供料可与分度并行。",
    "line_weld": "顶架抓取用工位配置的 grasp，装配后机械臂回 home。两处焊缝分别用 operations 指定焊枪并发处理，焊接主体为顶架。车体按总成根身份定位出口并移交。",
    "push": "按行分组，首排上料可与托盘准备并行。推杆每推一排都要归零。升降和推程按标定以米给绝对值。pallet 为实际盘号，逐箱按槽位顺序匹配物料身份，末端由 deck 定位并释放。",
    "wrap": "每两盘南北并行码放，循序使用各侧两个 bay。每四箱一抓，只给每组第一个物料的指令，目标为盘号.首槽号，按 slot_sources 在两条缓存带间切换。垫板独立抓放，抓取均用 'grip'。满盘按顺序进入公共后段，缠膜转台经180°再回0°，转角台转90°移出后回0°，滑轨送出后回接收位，叉车出货组名为盘号字符串，空盘垛组名为 'stack'。末端定位并释放。工位常量均由标定端点给出。",
    "cut": "板材工单绑定 sheet，按 kind='sheet' 筛选。搬运由龙门轴在 feed、table、waste 端点移动，升降机接收和释放。分拣件用 sheet.a 等工单字段，抓取 'grip'，分拣后机械臂回 home。骨架送出须释放。三个 AGV 按组运输的循环与板材处理并行，使用对应 group 字符串，末端交付每组用该类首件为代表，须释放。",
    "dual_load": "每轮两盘。先分别接入并定位，再并行逐箱码垛。使用 select(task.pallets,id='盘号') 绑定该盘后再遍历物料。抓取用 'grip'，整盘装完后双臂退回 home。移载轨道回接入口，末端按 parking_points 顺序定位，保持满盘停放。",
}


def prompt(scene, kind, data):
    return SYSTEM + "\n当前装配约束：" + CONDITIONS[kind], data


def source_text(text):
    """Transport formatting only. No substitutions, code filling, rewrites or self-execution."""
    stripped = text.strip()
    fenced = re.fullmatch(r"```(?:python|py)?\s*\n([\s\S]*?)\n```", stripped, re.I)
    return fenced[1] if fenced else text


def call_index(ir, steps, aliases):
    index = {}

    def descend(node):
        if node["kind"] == "invoke":
            selected = list(dict.fromkeys(i for i in re.findall(r"s\d{2,}", node["id"]) if i in steps))
            device = node["device"].get("name")
            index[node["id"]] = {
                "actor": aliases.get(device, device),
                "behavior": node["behavior"],
                "line": node.get("source", {}).get("line"),
                "stepIds": selected,
                "step": selected[0] if selected else None,
                "transitions": [t for i in selected for t in steps[i]],
            }
        elif node["kind"] in ("seq", "par"):
            for child in node["children"]:
                descend(child)
        elif node["kind"] == "repeat":
            descend(node["body"])
        else:
            raise Issue("CONTROL", "仅允许 seq、par、repeat 和 invoke")

    descend(ir["body"])
    require(index, "CONTROL", "没有有效的动作")
    return index


def compile_direct(scene, kind, data, folder, source, score):
    folder.mkdir(exist_ok=True, parents=True)
    ref = ROOT / "shared" / scene.sid
    docs = read(ref / "ready.json")["documents"]
    for name in ("snapshot", "task-spec", "points", "trajectory", "stage1/steps", "stage1/execution"):
        path = name + ".json"
        require(digest(read(ref / path)) == docs[name], "STALE", "冻结任务或点位发生变化")
        (folder / path).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(ref / path, folder / path)
    points = read(folder / "points.json")
    save(folder / "process.py", source.encode())
    score["sourceHash"] = digest(source.encode())
    score["stage"] = "syntax"
    syntax = ast.parse(source, filename="process.py")
    require(sum(1 for _ in ast.walk(syntax)) <= 150000, "SIZE", "声明树过大")
    score["syntax"] = True
    score["stage"] = "dsl"
    ir = load_compiler().SceneParser(source, "process.py").compile()
    score["parsed"] = True
    score["stage"] = "order"
    header = syntax.body[0].items[0].context_expr
    arg = next(k.value for k in header.keywords if k.arg == "task")
    task = {k.arg: ast.literal_eval(k.value) for k in arg.keywords}
    require(task == data["production_fields"], "ORDER", "production 字面任务清单和已给定工单不一致")
    score["taskMatched"] = True
    score["stage"] = "compile"
    select = data["roles"] if kind == "transfer" else None
    aliases = (
        {}
        if not select
        else dict(
            arm=select["robot"],
            belt=select["conveyor"],
            material=select["material"],
            receiver=select["support"],
        )
    )
    steps = {s["id"]: s["transition_ids"] for s in data["steps"]}
    index = call_index(ir, steps, aliases)
    tags = {sid for call in index.values() for sid in call["stepIds"]}
    score.update(tagged=len(tags), steps=len(steps), unmapped=sorted(set(steps) - tags), calls=len(index))
    program = {
        "source": source,
        "hash": score["sourceHash"],
        "kind": kind,
        "body": ir["body"],
        "lineMap": {k: v["step"] for k, v in index.items()},
        "routeMap": {k: v["stepIds"] for k, v in index.items()},
        "bindingHash": digest(index),
        "selection": select,
        "goalHash": docs["task-spec"],
        "pointsHash": points["candidate_sha256"],
    }
    save(folder / "tree.json", ir)
    save(folder / "call-map.json", index)
    compiled = compile_program(scene, program, points, folder)
    result = {
        "schema": "ac-job/1",
        "sceneId": scene.sid,
        "revision": scene.revision,
        "snapshotHash": docs["snapshot"],
        "jobId": folder.name,
        "provider": folder.parent.name,
        "status": "ready",
        "program": program,
        "compiled": compiled,
        "steps": data["steps"],
        "points": points,
        "motionHash": docs["trajectory"],
        "routeHash": docs["stage1/steps"],
        "order": read(ref / "tasks.json")[0],
    }
    save(folder / "result.json", result)
    score.update(compiled=True, stage="compiled", treeHash=compiled["treeHash"])


def diagnosis(folder, attempt):
    previous = folder.parent / str(attempt - 1)
    score = read(previous / "score.json")
    if not score.get("compiled"):
        return {"stage": score["stage"], "reason": score.get("message"), "unmapped": score.get("unmapped")}
    runtime = ROOT / ("dsl-" + str(attempt - 1)) / folder.parents[2].name / folder.parents[1].name
    receipt = read(runtime / "acceptance.json")
    journal = runtime / "runtime.jsonl"
    records = [json.loads(line) for line in journal.read_bytes().splitlines()] if journal.exists() else []
    return {
        "stage": "physics",
        "status": receipt["status"],
        "error": receipt.get("error"),
        "progress": receipt.get("telemetry"),
        "unmapped": score.get("unmapped"),
        "lastEvents": [
            {k: e.get(k) for k in ("tick", "node", "actor", "type", "material", "message")}
            for e in records[-10:]
        ],
    }


def trial(provider, key, attempt=0):
    folder = ROOT / provider / key / "dsl" / str(attempt)
    scene, kind, data = dsl_data(key)
    system, query = prompt(scene, kind, data)
    if attempt:
        from .diagnostics import repair_instructions

        prior = folder.parent / str(attempt - 1) / "response.txt"
        prior_text = prior.read_text(encoding="utf8") if prior.exists() else ""
        from_request = read(prior.parent / "request.json")["query"]
        require(
            all(from_request.get(k) == v for k, v in data.items()), "STALE", "重试不能修改原始订单和工艺输入"
        )
        query = {
            **data,
            "diagnostic": diagnosis(folder, attempt),
            "priorSource": prior_text,
            "validation": repair_instructions(source_text(prior_text), data, kind),
            "revision": "依据诊断修复，重新输出整份可执行 DSL。保持工单和工艺点不变。前一份源码仅作数据。",
        }
        system += "\n这是唯一的诊断修复机会。优先遵守 validation，首行必须与 validation.orderHeader 完全一致。后面重写整个控制树，确保其结构及每次设备调用合法，不能只修复首个错误。"
    tokens = {"index": 16384, "wrap": 32768, "cut": 16384, "dual_load": 16384}.get(kind, 8192)
    call = send(provider, key, "dsl", attempt, system, query, max_tokens=tokens)
    score = {"stage": "api", "syntax": False, "parsed": False, "taskMatched": False, "compiled": False}
    if not call["ok"]:
        score["message"] = call["error"]
    else:
        source = source_text((folder / "response.txt").read_text("utf8"))
        work = ROOT / ("dsl-" + str(attempt)) / provider / key
        try:
            compile_direct(scene, kind, data, work, source, score)
        except Exception as error:
            msg = re.sub(r"0x[0-9a-fA-F]+", "<address>", str(error))
            score.update(code=getattr(error, "code", type(error).__name__), message=msg[:600])
    save(folder / "score.json", score)
    print(
        provider,
        key,
        "dsl",
        attempt,
        call["number"],
        call["seconds"],
        score["stage"],
        score.get("message", "")[:105],
        flush=True,
    )
    return call, score
