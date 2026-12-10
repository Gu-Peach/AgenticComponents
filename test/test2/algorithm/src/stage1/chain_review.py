"""读取事后逐场复核记录，核对绑定的模型首答、评测预期和引用的场景原件。"""
from hashlib import sha256
from pathlib import PurePosixPath
from zipfile import ZipFile
import json

from artifact_io import fingerprint
from .prepare_scene import read_json


def read_case_reviews(root):
    """源码摘自与本批 GLB 相符的发布场景。复核备注不参与模型请求或程序评分。"""
    path=root/"case-reviews.json"
    if not path.is_file():
        return {}
    review=read_json(path)
    index=root/"review-evidence"/"manifest.json"
    if (review["protocol_sha256"]!=sha256((root/"protocol.json").read_bytes()).hexdigest()
            or review["evidence_manifest_sha256"]!=sha256(index.read_bytes()).hexdigest()):
        raise ValueError("逐场复核与推理协议或场景证据不符")
    evidence=read_json(index)
    orders=read_json(root/"protocol.json")["cases"]
    if sorted(orders)!=sorted(review["orders"]) or set(review["cases"])!={f"{s}/{v}" for s,v in orders}:
        raise ValueError("逐场复核未覆盖本批全部订单")
    evidence_lines={}
    with ZipFile(root/"inputs.zip") as archive:
        for sid in {s for s,_ in orders}:
            proof=evidence["scenes"][sid]
            scene=json.loads(archive.read(f"{sid}/scene.json"))
            if scene["model_sha256"]!=proof["model_sha256"]:
                raise ValueError(f"参考场景与推理布局版本不一致 {sid}")
            for view in ("top","oblique"):
                if sha256(archive.read(f"{sid}/{view}.png")).hexdigest()!=proof["views_sha256"][view]:
                    raise ValueError(f"复核使用的视图与实际请求不符 {sid} {view}")
            for name,source in proof["files"].items():
                path=PurePosixPath(name)
                if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
                    raise ValueError(f"场景证据路径无效 {name}")
                data=(root/"review-evidence"/sid/name).read_bytes()
                if sha256(data).hexdigest()!=source["sha256"]:
                    raise ValueError(f"发布场景证据字节已变化 {sid}/{name}")
                evidence_lines[sid,name]=data.decode("utf-8-sig").splitlines()
    result={}
    for key,record in review["cases"].items():
        sid,variant=key.split("/")
        if sid not in evidence["scenes"] or [sid,variant] not in review["orders"]:
            raise ValueError(f"复核场景身份不符 {key}")
        bodies=list((root/sid/variant/"stage1").glob("attempt-*/response.txt"))
        if len(bodies)!=1 or sha256(bodies[0].read_bytes()).hexdigest()!=record["response_sha256"]:
            raise ValueError(f"复核引用的原回答已变化 {key}")
        if type(record["passed"]) is not bool or not record["note"].strip():
            raise ValueError(f"缺少逐场复核结论 {key}")
        sources=[]
        for ref in record["sources"]:
            name,_,number=ref.rpartition(":")
            source=evidence["scenes"][sid]["files"].get(name)
            if source is None or not number.isdigit() or int(number)<1:
                raise ValueError(f"复核来源未登记 {key} {ref}")
            file=root/"review-evidence"/sid/name
            lines=evidence_lines[sid,name]
            if int(number)>len(lines):
                raise ValueError(f"复核引用的文件或行号不符 {key} {ref}")
            sources.append({"name":name,"line":int(number),"path":file.relative_to(root).as_posix(),
                            "text":lines[int(number)-1].strip()})
        result[key]={**record,"reviewer":review["reviewer"],"sources":sources}
    return result


def applicable_review(reviews, key, comparison):
    """更换预期时保留原记录，当前报告只显示针对当前首答和预期的复核。"""
    if key not in reviews or not comparison:
        return None
    row=reviews[key]
    if row["reference_sha256"]!=fingerprint(comparison["expected"]):
        return None
    if [f"{s['name']}:{s['line']}" for s in row["sources"]]!=comparison["expected"].get("basis",{}).get("sources"):
        raise ValueError(f"逐场复核与登记对照所引用的行号不同 {key}")
    return row
