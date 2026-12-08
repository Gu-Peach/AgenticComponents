"""按本文件的位置定位仓库、数据集和实验目录。DATASET 和 SOURCE 默认指向 S01，其余场景使用同级目录。"""
from pathlib import Path


ALGORITHM = Path(__file__).resolve().parents[1]
ROOT = ALGORITHM.parents[2]
DATASET = ALGORITHM.parent / "dataset" / "S01"
SOURCE = ROOT / "apps" / "public" / "scene" / "S01"
RESULTS = ALGORITHM / "results"
S01_ROUTE = RESULTS / "S01/stage1" / "S01-route.json"
