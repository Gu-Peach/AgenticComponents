"""论文图表的版式、字体与可复现导出。"""

import hashlib
import json
import warnings
from pathlib import Path

import matplotlib as mpl
from matplotlib import font_manager, style

STYLE = Path(__file__).resolve().parents[1] / "styles/thesis.mplstyle"
WIDTH = 156 / 25.4  # mm → inch


def export(out, stats, scripts, build_figures):
    """在统一样式中调用 build_figures，全部导出成功后才写清单。"""
    fonts = {font.name for font in font_manager.fontManager.ttflist}
    cjk = next((s for s in ("SimSun", "Source Han Serif SC", "Noto Serif CJK SC") if s in fonts), None)
    if not cjk:
        raise ValueError("需要宋体 SimSun、Source Han Serif SC 或 Noto Serif CJK SC")
    latin = "Times New Roman" if "Times New Roman" in fonts else "STIXGeneral"
    stats["renderer"] = {"matplotlib": mpl.__version__, "fonts": [latin, cjk], "width_mm": 156}
    for path in (STYLE, Path(__file__), *scripts):
        stats["sha256"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    out.mkdir(parents=True, exist_ok=False)
    with style.context(STYLE, after_reset=True), warnings.catch_warnings():
        mpl.rcParams["font.family"] = [latin, cjk]
        warnings.filterwarnings("error", message=r"Glyph .* missing from font")
        for name, figure in build_figures().items():
            for kind, metadata in (("svg", {"Date": None}), ("pdf", {"CreationDate": None}), ("png", {})):
                target = out / f"{name}.{kind}"
                figure.savefig(target, metadata=metadata)
                stats["sha256"][target.name] = hashlib.sha256(target.read_bytes()).hexdigest()
    (out / "manifest.json").write_text(json.dumps(stats, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
                                       encoding="utf-8")
