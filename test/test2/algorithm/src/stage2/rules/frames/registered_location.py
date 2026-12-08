"""展开已登记的位置，保留所属物体、原坐标系与标定状态。输入位置的单位为米。"""


def register_locations(name, d, points):
    """以原有位置 ID 建立点记录，将标定状态单独保存到 calibration，便于追溯来源。"""
    for ref, loc in d["locations"].items():
        meta = {k: v for k, v in loc.items() if k not in ("position", "status")}
        points[ref] = {**meta, "position_m": loc["position"], "source": f"{name}/locations/{ref}",
                       "method": "registered", "calibration": loc.get("status", "declared")}
