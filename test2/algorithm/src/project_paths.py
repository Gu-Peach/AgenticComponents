"""Resolve shared research inputs and outputs independently of the working directory."""
from pathlib import Path


ALGORITHM = Path(__file__).resolve().parents[1]
ROOT = ALGORITHM.parent.parent
DATASET = ALGORITHM.parent / "dataset" / "S01"
SOURCE = ROOT / "apps" / "public" / "scene" / "S01"
RESULTS = ALGORITHM / "results"
S01_ROUTE = RESULTS / "S01-stage1" / "S01-route.json"
