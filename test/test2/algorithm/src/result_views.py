"""首轮实验的离线图册入口。从保存的路线和点表绘图，并将已具备完整图件的场景收录到总索引。"""
import argparse
from pathlib import Path

from stage1.prepare_scene import read_json
from stage1.route_view import write_route
from stage2.views import write_point_views
from project_paths import RESULTS, SOURCE


def write_gallery(root):
    """按场景收集设备路线、主路线和点位双视图，生成带预览的 Markdown 索引。"""
    cells = []
    for folder in sorted(root.glob("S[0-9][0-9]")):
        scene = folder.name
        required = ("stage1/device-route.svg", "stage2/截图索引.md",
                    "stage2/views/main-route-top.png", "stage2/views/overview-top.png", "stage2/views/overview-oblique.png")
        if not all((folder / file).is_file() for file in required):
            continue
        name = read_json(SOURCE.parent / scene / "scene.json")["name"]
        page = f"{scene}/stage2/截图索引.md"
        view = f"{scene}/stage2/views/overview"
        main = f"{scene}/stage2/views/main-route-top.png"
        cells.append(f"**{name}**<br>[![{scene} 主工艺路径]({main})]({main})<br>"
                     f"[主路线图]({main}) · [设备路线]({scene}/stage1/device-route.svg) · [俯视]({view}-top.png) · "
                     f"[斜视]({view}-oblique.png) · [编号索引]({page})")
    if cells:
        lines = ["# 两阶段实验结果视图", "", "点击预览可打开主路线俯视图。彩色箭头对应右侧物料流向，点号可在该场景的编号索引中查询。", "",
                 "| | | |", "| --- | --- | --- |"]
        for i in range(0, len(cells), 3):
            row = cells[i:i+3]
            lines.append("| " + " | ".join(row + [""]*(3-len(row))) + " |")
        (root / "结果视图.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenes", nargs="*", help="Defaults to all scene folders in --results")
    parser.add_argument("--results", type=Path, default=RESULTS)
    args = parser.parse_args()
    scenes = args.scenes or sorted(p.name for p in args.results.glob("S[0-9][0-9]"))
    if not scenes or set(scenes) - {f"S{i:02d}" for i in range(1, 19)}:
        parser.error("Expected saved scene folders named S01 through S18")
    for scene in scenes:
        folder, source = args.results / scene, SOURCE.parent / scene
        manifest = read_json(source / "scene.json")
        if scene != "S01" or not (folder / "stage1/device-route.svg").exists():
            write_route(folder / "stage1", manifest, read_json(folder / "stage1" / f"{scene}-route.json"))
        if scene != "S01":  # S01 的求解器在回放时分别绘制停盘与空盘状态。
            write_point_views(folder / "stage2", source, manifest, read_json(folder / "stage2/result.json"))
        print(f"{scene}: {folder}", flush=True)
    write_gallery(args.results)
