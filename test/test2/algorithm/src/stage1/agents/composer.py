"""工步编排接收已筛选的转移和真实图片；修复请求额外附上一轮工步及可定位的错误。"""

import base64
import json
from hashlib import sha256

from stage1.planner import OPTIONS


def compose_request(model, system, data, dataset, scene, *, images=True):
    parts = [{"type": "text", "text": json.dumps(data, ensure_ascii=False, separators=(",", ":"))}]
    if images:
        for view in scene["views"]:
            png = (dataset / view["image"]).read_bytes()
            if sha256(png).hexdigest() != view["sha256"]:
                raise ValueError("编排视图与冻结输入的哈希不符")
            parts.extend(
                [
                    {"type": "text", "text": view["view"]},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": "data:image/png;base64," + base64.b64encode(png).decode("ascii")
                        },
                    },
                ]
            )
    parts.append({"type": "text", "text": "按约定输出一个 JSON 对象。"})
    return {
        "model": model,
        **OPTIONS,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": parts}],
    }
