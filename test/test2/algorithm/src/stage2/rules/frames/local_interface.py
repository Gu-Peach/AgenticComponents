"""提取设备工艺接口的局部位置和朝向。运行时结合所属部件的位姿使用。目录跳过底座与滑座安装接口。"""


def register_interfaces(name, contract, points):
    """把已给定 local_frame 的工艺接口登记到点目录，保留 forward、up 和来源接口。"""
    for port in contract.get("interfaces", []):
        key, frame = port["interface_id"], port.get("local_frame")
        if frame and key not in ("mount_base", "carriage_mount") and "position" in frame:
            points[f"{name}/interface/{key}"] = {
                "owner": name, "frame": "interface_local_to_owner_m", "position_m": frame["position"],
                "forward": frame["forward"], "up": frame["up"], "method": "local_interface",
                "source": f"{name}/contract/interfaces/{key}"}
