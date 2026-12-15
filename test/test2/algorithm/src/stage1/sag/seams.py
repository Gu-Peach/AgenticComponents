"""从发布带面或具名两端恢复带面中心线，区分声明的连接与几何候选。"""

import math

import numpy as np


def belt_surface(device):
    """带面统一到世界米制；缺少长度、朝向或两端时保留未知。"""
    surface = device["contract"]["type_specific_contract"].get("surface", {})
    proxy = surface.get("collision_proxy", {})
    loc = device["locations"]
    key = device["instance_id"]
    start = loc.get(key + ".entry", {}).get("position")
    end = loc.get(key + ".exit", {}).get("position")
    if proxy.get("center_world_m") is not None and surface.get("flow_axis") and proxy.get("length_m"):
        center = np.asarray(proxy["center_world_m"], float)
        axis = np.asarray(surface["flow_axis"], float)
        norm = np.linalg.norm(axis)
        if norm < 1e-8:
            return None
        delta = axis / norm * proxy["length_m"] / 2
        start, end = center - delta, center + delta
    if start is None or end is None or math.dist(start, end) < 1e-6:
        return None
    return {
        "entry": list(start),
        "exit": list(end),
        "width": float(proxy.get("width_m") or device["parameters"].get("width_m") or 0.5),
    }


def seam_distance(up, down, margin=0.25):
    """出口投影到接收带面，检查横向、前后、接触高度及相反/并排带面的误配。"""
    a, b = np.array(up["entry"]), np.array(up["exit"])
    c, d = np.array(down["entry"]), np.array(down["exit"])
    axis, other = (b - a)[[0, 2]], (d - c)[[0, 2]]
    length = np.linalg.norm(other)
    if min(np.linalg.norm(axis), length) < 1e-6:
        return None
    axis, other = axis / np.linalg.norm(axis), other / length
    cosine = float(axis @ other)
    offset = (b - c)[[0, 2]]
    along = float(offset @ other)
    lateral = abs(float(offset @ np.array([-other[1], other[0]])))
    if cosine < -0.35 or not -margin <= along <= length + margin or lateral > down["width"] / 2 + margin:
        return None
    if cosine > 0.7 and (lateral > min(up["width"], down["width"]) * 0.5 + 0.04 or along > length * 0.5):
        return None
    closest = c + (d - c) * float(np.clip(along / length, 0, 1))
    if abs(b[1] - closest[1]) > margin:
        return None
    return float(np.linalg.norm(b - closest))
