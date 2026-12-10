"""从冻结的订单、双图及千问原文重评逻辑链路，同时保留采集记录与原评测版本。"""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from artifact_io import save
from entity_labels import frozen_labels
from .prepare_scene import read_json
from .route_view import write_route
from .transport import EVALUATION_VERSION, SUPPORTED_VERSIONS, case_reference, downstream_projection, inspect_transport, state_for, topology_reference


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def evaluation_references(root, protocol):
    """检查评分版本、独立对照表与原推理协议的绑定。"""
    path = root/"evaluation.json"
    if not path.is_file():
        raise ValueError("当前目录尚未按逻辑链路复评，请运行 main.py report")
    info = read_json(path)
    if info["version"] not in SUPPORTED_VERSIONS or info["inference_protocol_sha256"]!=digest(root/"protocol.json"):
        raise ValueError("链路评测与冻结的模型运行不一致")
    archive_path=root/info.get("source_archive","evaluation-source.zip")
    if info["source_zip_sha256"] != digest(archive_path):
        raise ValueError("链路评分源码快照不符")
    if "reference_sha256" in info:
        with ZipFile(archive_path) as archive:
            raw=archive.read("references.json")
            if sha256(raw).hexdigest()!=info["reference_sha256"] or json.loads(raw)!=info["expected"]:
                raise ValueError("实际评分所用的预期与快照不符")
    if info.get("reference_source") == "inference-protocol":
        original = {s:topology_reference(e) for s,e in protocol["example_checks"].items()}
        if info["expected"] != original:
            raise ValueError("链路评测与已登记的预期不符")
    return info["expected"]


def write_archive(target, base, files, *, references=None):
    """先写完临时压缩包，再替换发布文件。"""
    with NamedTemporaryFile(dir=target.parent,delete=False) as temp:
        path=Path(temp.name)
    try:
        with ZipFile(path,"w",compression=ZIP_DEFLATED) as archive:
            for f in sorted(files):
                archive.write(f,f.relative_to(base).as_posix())
            if references is not None:
                archive.writestr("references.json",references)
        path.replace(target)
    finally:
        path.unlink(missing_ok=True)


def backup_original_grading(root,protocol):
    """只在迁移第一版归档前保留旧的派生判定和图片，采集原件继续使用原路径。"""
    target=root/"previous-evaluation.zip"
    if protocol["schema_version"]!="transport-chain-experiment/1" or target.exists():
        return
    files=[root/name for name in ("index.html","summary.json","README.md","示例与实验说明.md") if (root/name).is_file()]
    for sid,variant in protocol["cases"]:
        stage=root/sid/variant/"stage1"
        for name in ("status.json","validation.json","result.json","view.png",
                     f"{sid}-route.json","candidate-route.json","device-route.svg"):
            if (stage/name).is_file():
                files.append(stage/name)
    write_archive(target,root,files)


def publish_case(folder, scene, top_image, item, expected):
    """保存链路判定；结构合法但尚无预期的场景仍可导出工艺段供下游使用。"""
    from .chain_report import write_view
    stage=folder/"stage1"
    answer=item["answer"]
    check=inspect_transport(answer,scene,expected)
    state=dict(item["state"])
    sid=item["scene_id"]
    for key in ("artifact","artifact_sha256","evidence_count","error"):
        state.pop(key,None)
    state.update(status=state_for(check), path_passed=check["passed"], route_valid=check["route_valid"],
                 evaluation_version=EVALUATION_VERSION, phase="path_evaluation")
    if answer is None and item["state"].get("status") in ("transport_error","interrupted_response"):
        state["status"]=item["state"]["status"]
    if check["errors"]:
        state["error"]=item.get("response_error") or "；".join(check["errors"])
    if check["route_valid"]:
        projection=downstream_projection(answer)
        official=stage/f"{sid}-route.json"
        candidate=stage/"candidate-route.json"
        target,other=(candidate,official) if check["passed"] is False else (official,candidate)
        for existing in (target,other):
            if existing.is_file() and read_json(existing)!=projection:
                raise ValueError(f"已保存的路线投影与首答不同：{existing}")
        if other.is_file():
            other.replace(target)
        if not target.is_file():
            save(target,projection)
        if target==official:
            state.update(artifact=target.name,artifact_sha256=digest(target))
        if not (stage/"device-route.svg").is_file():
            write_route(stage,{"name":sid},projection)
    save(stage/"validation.json",check)
    write_view(stage,top_image,scene,item["order"]["instruction"],check)
    save(stage/"status.json",state)


def reassess(root, expected_file=None):
    """在持有实验目录写锁时调用。核验采集来源后离线重新生成每场判定、配图及总图册。"""
    from work_area_report import audit
    from .chain_report import render
    protocol,items=audit(root,inference_only=True)
    backup_original_grading(root,protocol)
    if expected_file is not None:
        expected={s:topology_reference(e) for s,e in read_json(expected_file).items()}
        reference_source="provided-file"
    elif (root/"evaluation.json").is_file():
        expected=evaluation_references(root,protocol)
        reference_source=read_json(root/"evaluation.json")["reference_source"]
    else:
        expected={s:topology_reference(e) for s,e in protocol["example_checks"].items()}
        reference_source="inference-protocol"
    with ZipFile(root/"inputs.zip") as inputs:
        for item in items:
            sid,variant=item["scene_id"],item["variant"]
            scene=json.loads(inputs.read(f"{sid}/scene.json"))
            top=BytesIO(inputs.read(f"{sid}/{scene['views'][0]['image']}"))
            reference=case_reference(expected,sid,variant,frozen_labels(inputs,sid,scene))
            publish_case(root/sid/variant,scene,top,item,reference)
    src=Path(__file__).resolve().parents[1]
    files=[src/"stage1"/n for n in ("transport.py","route_schema.py","chain_assessment.py","chain_report.py","chain_review.py")]
    files.extend([src/"work_area_report.py",src/"artifact_io.py",src/"entity_labels.py"])
    code={f.relative_to(src).as_posix():digest(f) for f in files}
    refs=json.dumps(expected,ensure_ascii=False,sort_keys=True,indent=2).encode("utf-8")
    ref_hash=sha256(refs).hexdigest()
    # 先发布不可变的版本包，再原子更新指针，评测中断时上一版指针仍可核验。
    version=sha256(json.dumps([code,ref_hash],sort_keys=True).encode()).hexdigest()
    archive=root/"evaluation-sources"/f"{version}.zip"
    archive.parent.mkdir(exist_ok=True)
    if not archive.is_file():
        write_archive(archive,src,files,references=refs)
    save(root/"evaluation.json",{"version":EVALUATION_VERSION,"inference_protocol_sha256":digest(root/"protocol.json"),
                                 "reference_source":reference_source,"expected":expected,"reference_sha256":ref_hash,
                                 "source_archive":archive.relative_to(root).as_posix(),
                                 "source_sha256":code,"source_zip_sha256":digest(archive)})
    return render(root)


def verify(root):
    """只读对照原始推理和本轮评分，核验主索引及全部单场发布结果。"""
    from work_area_report import audit
    from .chain_report import collect_results
    protocol,rows=audit(root)
    results=collect_results(root)
    if read_json(root/"summary.json")!=results:
        raise ValueError("运输链汇总与实际链路评测不符")
    for r in results:
        if read_json(root/r["relative"]/"stage1/result.json")!=r:
            raise ValueError(f"单场运输链报告与复评不符 {r['relative']}")
    return protocol,rows
