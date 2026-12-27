"""论文图表的版式、字体与可复现导出。"""

import hashlib
import json
import warnings
from pathlib import Path

import matplotlib as mpl
from matplotlib import font_manager, style

REPOSITORY = Path(__file__).resolve().parents[4]
STYLE = Path(__file__).resolve().parents[1] / "styles/thesis.mplstyle"
WIDTH = 156 / 25.4  # mm → inch
# Preserve the data-plot designation when a file is copied out of its export directory.
DATA_MARKER = "AgenticComponents:thesis-figures/1:data"
EXPORT_METADATA = {
    "svg": {"Date": None, "Description": DATA_MARKER},
    "pdf": {"CreationDate": None, "Subject": DATA_MARKER},
    "png": {"Description": DATA_MARKER},
}


def source_path(path):
    """项目内文件使用可迁移路径，独立运行时允许仓库外输入。"""
    path = path.resolve()
    return (path.relative_to(REPOSITORY) if path.is_relative_to(REPOSITORY) else path).as_posix()


def export(out, stats, scripts, build_figures, *, inputs):
    """在统一样式中调用 build_figures，全部导出成功后才写清单。"""
    fonts = {font.name for font in font_manager.fontManager.ttflist}
    cjk = next((s for s in ("SimSun", "Source Han Serif SC", "Noto Serif CJK SC") if s in fonts), None)
    if not cjk:
        raise ValueError("需要宋体 SimSun、Source Han Serif SC 或 Noto Serif CJK SC")
    latin = "Times New Roman" if "Times New Roman" in fonts else "STIXGeneral"
    stats["renderer"] = {"matplotlib": mpl.__version__, "fonts": [latin, cjk], "width_mm": 156}
    # 输入摘要取自复算时解析的那一份字节。若读入后源数据已变，更换目录重跑。
    stats.update(schema="thesis-figures/1", kind="data", inputs={}, sources={})
    for name, path in inputs.items():
        digest = stats["sha256"][name]
        if digest != hashlib.sha256(path.read_bytes()).hexdigest():
            raise ValueError(f"复算期间输入已变更，请重试。{path}")
        stats["inputs"][source_path(path)] = digest
    for path in (STYLE, Path(__file__), *scripts):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        stats["sources"][source_path(path)] = digest
        stats["sha256"][path.name] = digest
    out.mkdir(parents=True, exist_ok=False)
    with style.context(STYLE, after_reset=True), warnings.catch_warnings():
        mpl.rcParams["font.family"] = [latin, cjk]
        warnings.filterwarnings("error", message=r"Glyph .* missing from font")
        for name, figure in build_figures().items():
            for kind, metadata in EXPORT_METADATA.items():
                target = out / f"{name}.{kind}"
                figure.savefig(target, metadata=metadata.copy())
                stats["sha256"][target.name] = hashlib.sha256(target.read_bytes()).hexdigest()
    (out / "manifest.json").write_text(json.dumps(stats, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
                                       encoding="utf-8")
