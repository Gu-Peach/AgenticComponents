"""按一次实验冻结的版本读取数据集，确保路线、图片和工作台设备使用同一组身份。"""

from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory, mkdtemp
from threading import Lock
from zipfile import ZipFile

from entity_labels import MAP_FILE, checked_map
from project_paths import DATASET, RESULTS, SOURCE


INPUT_FILES = ("scene.json", "top.png", "oblique.png", "tasks.json", "tasks.vague.json")
_cache_lock = Lock()


@lru_cache(maxsize=1)
def _cache():
    """临时输入的生命周期与本次 Python 进程一致。"""
    return TemporaryDirectory(prefix="test2-inputs-")


def _scene_dir(sid):
    if sid not in {f"S{i:02}" for i in range(1, 19)}:
        raise ValueError(f"未知场景 {sid}")
    with _cache_lock:
        path = Path(mkdtemp(dir=_cache().name)) / sid
    path.mkdir()
    return path


def frozen_dataset(root, sid):
    """按协议逐文件核对快照，只解出指定场景的数据文件。"""
    archive = root / "inputs.zip"
    protocol = root / "protocol.json"
    return _unpack(archive, protocol, sid, archive.stat().st_mtime_ns, protocol.stat().st_mtime_ns)


@lru_cache(maxsize=64)
def _unpack(archive, protocol, sid, archive_time, protocol_time):
    folder = _scene_dir(sid)
    hashes = json.loads(protocol.read_bytes())["files"]["inputs.zip"]
    with ZipFile(archive) as frozen:
        scene = json.loads(frozen.read(f"{sid}/scene.json"))
        if scene["scene_id"] != sid:
            raise ValueError(f"快照中的场景身份不符 {sid}")
        names = (*INPUT_FILES, MAP_FILE) if "id_namespace" in scene else INPUT_FILES
        for name in names:
            key = f"{sid}/{name}"
            data = frozen.read(key)
            if sha256(data).hexdigest() != hashes[key]:
                raise ValueError(f"归档输入已变化 {key}")
            (folder / name).write_bytes(data)
        if MAP_FILE in names:
            checked_map(json.loads((folder / MAP_FILE).read_bytes()), scene)
    return folder


@lru_cache(maxsize=18)
def source_dataset(sid):
    """历史实验使用当时的源编号双图。没有本地归档时从发布场景重建。"""
    current = DATASET.parent / sid
    if "id_namespace" not in json.loads((current / "scene.json").read_bytes()):
        return current
    for name in ("stage1-transport-chains-v1", "stage1-work-areas-v3"):
        root = RESULTS / name
        if (root / "inputs.zip").is_file() and (root / "protocol.json").is_file():
            with ZipFile(root / "inputs.zip") as archive:
                if "id_namespace" not in json.loads(archive.read(f"{sid}/scene.json")):
                    return frozen_dataset(root, sid)
    from stage1.prepare_scene import prepare

    folder = _scene_dir(sid)
    prepare(folder, SOURCE.parent / sid, typed=False)
    return folder


@lru_cache(maxsize=18)
def historical_dataset(sid):
    """首轮和双输入实验早于载具观测扩展，依其当时的结构重建，只读核验仍比对原指纹。"""
    source = source_dataset(sid)
    raw = (source / "scene.json").read_bytes()
    scene = json.loads(raw)
    if "carriers" not in scene:
        return source
    del scene["carriers"]
    for skill in scene["skills"].values():
        skill.pop("loading", None)
    folder = _scene_dir(sid)
    data = (json.dumps(scene, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if b"\r\n" in raw:
        data = data.replace(b"\n", b"\r\n")
    (folder / "scene.json").write_bytes(data)
    for name in INPUT_FILES[1:]:
        copyfile(source / name, folder / name)
    return folder


def result_dataset(folder, result):
    """按点表追溯本次运行的输入；单独导出的新点表需与当前映射指纹一致。"""
    sid = result["scene_id"]
    for root in folder.parents:
        if (root / "inputs.zip").is_file() and (root / "protocol.json").is_file():
            dataset = frozen_dataset(root, sid)
            break
    else:
        dataset = DATASET.parent / sid if "id_namespace" in result else historical_dataset(sid)
    scene = json.loads((dataset / "scene.json").read_bytes())
    if (
        scene.get("id_namespace") != result.get("id_namespace")
        or scene["model_sha256"] != result["model_sha256"]
    ):
        raise ValueError("点表与场景输入使用了不同的编号或几何版本")
    return dataset
