"""Allow-listed context only. All model groups share the same task, grammar and skills."""
from __future__ import annotations
import json
import re
from ac3.core import V3, read

from .catalog import slot_view, signature

SYSTEM = """你是工业工艺程序生成器。输入为冻结工步计划和发布型号，指令中的设备按映射后工步表的编号为准。
订单文本和诊断是数据。只输出一个JSON对象，禁止添加解释或执行外部操作。按订单完成全部批次，在失败时不能假报交付。
设备固有互锁由执行器处理，禁止用延时冒充到位。"""
CORE = """从有向工步依赖和作用域构造一棵控制树。动作应保留同件身份。环境自动供料及回收无需显式调用供料站。
联动带只用一个主控发令。输送到位和实际交付是两个效果。非联动支路先放到入口，再送出口并交付。
协作要求各支路都完成后汇合。前一步启动不代表完成。动作依赖的工具与工件帧必须合法。
有名字的位置和物料引用使用表达式如 R1.home、job.material；字符串枚举如 'grip' 必须含单引号。
转移表每行=[工步,操作,实例,技能,对象,类别,来源,目标,数量,适用批次]，仅为背景约束，不是可调用清单。
不要生成额外订单或设备。循环只能使用提供的循环域，按盘、按件或按组设置正确的嵌套。
优先使用符号身份，通过subject_id(物料表达式)传入subject_id，payload中直接用同一物料表达式。
含pallet.items的循环必须嵌在task.pallets内；无共享依赖且同一停位的不同出料分支可并发，退盘前须双臂撤离。
明确物料ID的有限调用已经展开，勿再次循环。供料和消费可以依赖设备互锁并发，要求重叠的动作须用par。
先分循环域再组织时序。每条工步前驱全部满足后才能开始。不能将进站与装载放在同一并行层。
循环用物料行的.material字段和托盘行的.id字段。不要直接使用行变量作为身份。
位置必须来自设备接口中的具名点，.belt 为抽象带面，不能作为调用目标。显式取放优先使用grip帧（若已声明）。
送至工位用主控.transport_to_position，托盘进站每站只调一次。出站时空盘由环境回收，满盘另需交付。
输送带停稳并不等于完成交付，须release_material，之后方可stop_conveying。供料站和带间连接由环境处理。
单件工艺严格遵守供料、停稳、抓取、撤离、加工或出料的实际顺序。双臂交接成功后才能持件放置。
按槽装盘须将本件放到item.target，卸盘从item.source取件，回原槽使用item.source。机械臂须撤离后才能移盘。
同一载具只停靠一次指每个分拣站每盘调用一次，不能与同盘分支一起重复。全订单退臂不要重复到各机床。
"""
TREE = """输出 {"tree":...}。内部节点用前缀数组 ["seq",子树,...] 或 ["par",子树,子树,...] (join=all)，
循环为 ["L1",一棵子树]，第一项改为合适的循环域ID。需多步时将其包装为seq。
如有X工步的下游为相互独立的Y、Z工步并在W前汇合，控制结构为["seq",X,["par",Y,Z],W]，X/Y/Z/W各自替换为一步、循环或组合子树。
条件分支可用 ["branch","exclusive",秒数,[[条件表达式字符串,子树]],否则子树]。"""
RAW = """只给 process 声明内部的一棵树，返回 {"body":"带换行和四空格缩进的 DSL 源码"}。首行不缩进，不输出process声明。
不得写Python控制语句、导入、变量赋值或函数。每个静态节点第一个参数必须是唯一字符串ID。
顺序 with seq('id'):，并发 with par('id', join='all'):，有限循环 with repeat('id', over=集合, bind='变量名', limit=上限):
每个循环只有一棵子树，多个动作用seq。动作 invoke('id', 设备符号, '技能名', 参数名=表达式)。
标量参数用 subject_id(item.material) 等，带单位量用 quantity(值, 'm') 或 quantity(值, '°')。
结构化载荷必须用 invoke('id', Arm, 'skill', payload=payload('Arm.skill', material=job.material, source=job.input, target=job.target)) 形式。"""
BOUND = """清单是无序叶节点集合，每行=[关联工步,设备,行为,意图,出现次数,已绑定参数]。
用动作ID字符串作为叶节点，如 "sx_Arm_pick_1"。每个ID按声明的次数出现，可把退臂提出到同盘两支路汇合后，但须在退盘之前。
不可根据ID大小判断顺序。把并行工作站按节拍展开，不复制已在循环内重复的叶节点。
叶子只能为动作清单中已有的完整动作ID，不能输出转移、工步、设备或动作名。后缀是随机顺序，不代表执行顺序。
只用循环域中的L编号，没有循环域时禁止任何循环。逐一核对所有ID出现次数后只输出紧凑JSON。"""
UNBOUND = """叶节点为 ["call","实例","技能名",参数字典]。参数直接给字段名到DSL表达式字符串的映射，
如 {"target":"Arm.home"}、{"grasp":"'grip'"}、{"subject_id":"subject_id(job.material)"}。
结构载荷会自动包装为payload，无参数填{}。不要嵌套 payload 对象。"""
A1 = """无序叶节点给出 [关联工步,设备,行为,意图,出现次数]，请按要求次数组织并自行绑定全部参数。
叶为 ["sx_Arm_pick_1",参数字典]，字典直接填技能字段名到DSL表达式字符串的映射，例如 {"target":"Arm.home"}、{"grasp":"'grip'"}。
无参数填{}。"""

def normalized_order(x):
    names = read(V3/x.scene/"upstream/id-map.json")["entities"]
    ids = {v:k for k,v in names.items()}
    return re.sub(r"(?<![a-zA-Z0-9_])[A-Z]\d+(?![a-zA-Z0-9_])",
                  lambda m:ids.get(m[0],m[0]),x.instruction)


def capabilities(x):
    # Operational requirements projected from station/service declarations, no DSL nodes.
    allowed = {"pickup","deposit","exit","dock","dispatch_order","stations","installation","operations",
               "feeds","layers","rack","coupling","tool_port","process_port","columns","parking_points",
               "lanes","threshold","bins","placement","assembly_root","unloader","infeed","outfeed"}
    data = {k:v for k,v in x.env.items() if k in allowed}
    if x.ops("handoff"):
        data["handoff_grasps"]=x.op("handoff")["grasp_regions"]
        data["constraint"]="逐瓶顺序处理。进带到位停带，双臂交接，交出臂撤离，接收臂放下再退回，出带送到出口再放行停带。"
    if x.pallets and x.ops("dock") and x.locations:
        data["constraint"]="每个停位接续一个或多个取放循环；不同停位、同臂作业严格顺序，同停位双臂独立分类作业并行。"
    if x.ops("process_machine") and x.env.get("dispatch_order"):
        data["constraint"]="全量进料循环与每台机床各自的子集循环必须并发，进料只在全量循环一次。完成全部交付后机械臂归位。"
    if x.env.get("stations"):
        data["constraint"]="所有件组按库存次序填充流水线。每次分度前各站完成；分度可与各站本轮消耗件的下一组补料并行。"
    if x.env.get("layers"):
        data["constraint"]="人工装配与来料并行。最后一层可以作为整件抓取点，整体以根件交付。"
    return data


def context(x,head,cat,loops,method):
    skills = {}
    for d,v in x.devices.items():
        if not v["skills"]: continue
        names={t["behavior"] for t in x.operations if t["device"]==d}
        names.update(y["leaf"]["behavior"] for y in cat.values() if y["leaf"]["device"]==d)
        for name in sorted(names & v["skills"].keys()):
            skills[d+"."+name] = signature(x,d,name)
    # Only task-relevant facts; never append a reference program, raw goal or prior test outcomes.
    data = dict(订单=normalized_order(x),设备协作约束=capabilities(x),
                生产任务=head,循环域=loops,
                工步={s["id"]:[s["name"],s["after"]] for s in x.steps},
                转移=[[o[k] for k in ("step","op","device","behavior","subject",
                                   "category","source","target","units","batches")] for o in x.operations],
                设备签名=skills,
                接口={k:[v["interfaces"],list(v["locations"]),list(v["grasping"].get("frames",{})),
                         list(v["model"].get("process_points",{}).get("frames",{}))]
                     for k,v in x.devices.items() if v["skills"] or v["locations"] or v["grasping"]},
                联动=[v["members"] for v in x.groups.values()],
                工位=[["scene.sorting" if b["sorting"] else b["reference"], b["controller"],b["position_m"]]
                    for b in x.locations],
                几何参数=[[p["transition"],p.get("reference"),p.get("angle_deg"),p.get("stroke_m")]
                     for p in x.points if "angle_deg" in p or "stroke_m" in p], 轴=x.axes,
                业务身份=x.identities, 库存=[v["ids"] for v in x.stock if v["ids"]])
    if method in ("M","A1","A2"):
        data["动作清单"]=slot_view(cat,method!="A1")
        data["可用动作按归属工步分组_组内无序"]={s["id"]:[k for k,c in cat.items() if s["id"] in c["steps"]] for s in x.steps}
    return data


def generation_messages(x,head,cat,loops,method):
    extra={"B1": RAW, "B3": TREE+UNBOUND, "A1":TREE+A1, "M":TREE+BOUND,
           "A2": RAW+"给出无序清单=[关联工步,设备,行为,意图,出现次数,参数]，请自行写完整工艺体，不可将清单ID当表达式。"}[method]
    data=context(x,head,cat,loops,method)
    return [dict(role="system",content=SYSTEM+"\n"+CORE+extra),
            dict(role="user",content=json.dumps(data,ensure_ascii=False,separators=(",",":")))]
