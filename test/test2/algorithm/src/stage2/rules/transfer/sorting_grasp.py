"""在给定停位下，按槽内工件和接收带几何推导抓取、进退、释放 TCP 和工件放置中心。"""
import numpy as np


def slot_positions(cell, slot, stop):
    """按槽内物料边界、顶部抓取偏置和接收带面计算抓取、抬升与释放位置，供各候选停位逐槽检验位置逆解。"""
    b = cell.branches[slot["appearance"]["semantic_category"]]
    bounds = slot["source_world"]["bounds"]
    size = np.array(bounds["size"])
    center = (np.array(bounds["min"]) + bounds["max"]) / 2 + stop - cell.origin
    tcp_offset = np.array([0., size[1]/2 + .025, 0.])
    outfeed = b["place"].split(".")[0]
    surface = cell.surface(outfeed)
    place = cell.location(b["place"]) + np.array(surface["flow_axis"]) * (np.linalg.norm(size) + .02)
    place[1] = surface["candidate_support_height_m"] + size[1]/2 + .008
    lift = cell.arms[b["robot"]].lift
    pick = center + tcp_offset
    raised = pick.copy()
    raised[1] = max(center[1], place[1]) + lift + tcp_offset[1]
    above = place + tcp_offset
    above[1] = raised[1]
    return {"pick_tcp": pick, "approach_tcp": pick + [0, lift, 0],
            "lift_tcp": raised, "above_place_tcp": above,
            "release_tcp": place + tcp_offset, "place_center": place}

