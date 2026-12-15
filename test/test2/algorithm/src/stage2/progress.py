"""长批次处理期间提供只读图册。待验收的提交明确标注为 E0，最终报告由 benchmark 重建。"""

from shutil import copyfile

from stage1.prepare_scene import read_json
from .assessment import grade, brief_error
from .map_views import scene_maps, title_of
from .report import SOURCE_DIR, SCENES, head, finish, links, interactive, e, image_index, scene_page
from .statistics_report import cell_stats


def publish_progress(root, out):
    if (out / "report.json").exists():
        raise ValueError("已有正式报告，不得用过程图册覆盖")
    jobs = read_json(out / "protocol.json")["jobs"]
    labels = read_json(out / "preflight.json")
    (out / "assets").mkdir(exist_ok=True)
    for name in ("atlas.css", "atlas.js"):
        copyfile(SOURCE_DIR / name, out / "assets" / name)
    cards = []
    for sid in SCENES:
        subset = [j for j in jobs if j["scene"] == sid]
        main = next(j for j in subset if j["layout"] == "original" and j["method"] == "Ours")
        folder = out / main["path"]
        result = read_json(folder / "points.json")
        checked = (folder / "replay.json").exists()
        if checked:
            row = grade(folder, main, labels[sid + "/original"])
        else:
            feasible = result["geometry_feasible"]
            row = {
                **main,
                "pending": feasible,
                "accepted": False,
                "verdict": "等待执行核验" if feasible else "几何受阻",
                "reason": "" if feasible else brief_error(result["errors"][0]),
                "level": "E0",
            }
        cards.append(row)
        scene_maps(out, sid, row)
        if all((out / j["path"] / "replay.json").exists() for j in subset):
            rows = [grade(out / j["path"], j, labels[sid + "/" + j["layout"]]) for j in subset]
            scene_page(root, out, sid, rows, cell_stats(rows))
        else:
            html = head(
                sid + "　" + title_of(sid),
                read_json(root / sid / "deterministic/input.json")["instruction"],
                "核验进行中",
                [("#locator", "逐点定位"), ("../figures/index.html", "完整图册")],
                True,
            )
            html += f'<p class="note">{e(row["verdict"])}　{e(row["reason"])}　完整方法对比将在该场所有回执到齐后生成。</p>'
            html += (
                '<div class="row actionbar">'
                + links(
                    [
                        ("original/Ours/points.json", "完整点表"),
                        ("original/Ours/trajectory.json", "运动方案"),
                        ("../figures/" + sid + ".png", "俯视图"),
                        ("../oblique/" + sid + ".png", "斜视图"),
                    ]
                )
                + "</div>"
            )
            html += f'<div class="frame"><a id="main-link" href="../figures/{sid}.png"><img id="main-image" src="../figures/{sid}.png" alt="{sid} 主要工艺点"></a></div>'
            html2, payload = interactive(out, sid, result)
            (out / sid / "index.html").write_text(html + html2 + finish(payload, True), encoding="utf-8")
        print(sid, row["verdict"], flush=True)
    image_index(out, cards)
    content = head(
        "原始布局的工艺落点",
        "18 个场景已冻结工艺点。工作台正在核验各方法，图册会在全部回执到齐后更新。",
        "过程图册",
        [("figures/index.html", "连续查看落点图"), ("protocol.json", "实验协议")],
    )
    content = content.replace('href="summary.md">实验说明', 'href="requirements.json">工步需求')
    content += '<section class="gallery">'
    for r in cards:
        sid = r["scene"]
        content += f'<article class="card"><div class="top row between"><strong><a href="{sid}/index.html">{sid}　{e(title_of(sid))}</a></strong><span class="badge">{e(r["verdict"])}</span></div><a href="{sid}/index.html"><img src="{sid}/views/preview.png" alt="{sid}"></a></article>'
    (out / "index.html").write_text(content + "</section>" + finish(), encoding="utf-8")


if __name__ == "__main__":
    from .benchmark import DEFAULT
    from stage1.process_experiment import ROOT

    publish_progress(ROOT, DEFAULT)
