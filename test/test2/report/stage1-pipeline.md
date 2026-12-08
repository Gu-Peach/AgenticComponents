# Stage 1 · 从订单到设备路线

![双输入实验的阶段一处理流程](stage1-pipeline.png)

[打开 PNG 原图](stage1-pipeline.png) · [SVG 矢量图](stage1-pipeline.svg)

## 代码调用链

[算法主入口 main.py](../algorithm/main.py) 选择场景、输入类型和运行阶段，调用 [Stage 1 的 plan_case](../algorithm/src/stage1/planner.py#L166)。

| 环节 | 处理 | 源码 |
| --- | --- | --- |
| 离线准备观测 | 从场景清单找到 GLB、实例与契约，把设备 ID 绑定到模型节点，渲染同一初态的两张带标签图片。实验运行时直接读取数据集。 | [prepare_scene.py · collect_scene / prepare](../algorithm/src/stage1/prepare_scene.py#L37) · [capture_views.py · render_views](../algorithm/src/stage1/capture_views.py#L219) |
| 启动一组实验 | 选择场景和输入类型，读取对应订单，将本次订单存为 `input.json`。确定性组和模糊组分别调用模型。 | [paired_experiment.py · run_case](../algorithm/src/paired_experiment.py#L111) |
| 构造请求 | `observed_scene` 选择可见字段，`make_request` 将订单、实例、能力、初态、槽位、物理连接、联动组与两张 PNG 装入同一请求。确定性组保留原约束；模糊组移除预设分工和复合场景的预排路线。 | [planner.py · observed_scene / make_request](../algorithm/src/stage1/planner.py#L46) |
| 模型推理 | 千问按提示从交付目标反推载荷经过的设备，合并共用工段，并用 `after` 表达分支和汇合依赖。归档的 `request.json` 用文件引用及哈希记录图片，发给模型的是实际图片字节。 | [paired_experiment.py · model_call](../algorithm/src/paired_experiment.py#L77) · [model_client.py · send_request](../algorithm/src/model_client.py#L61) |
| 校验与交付 | 解析 JSON，检查路线 ID、设备合法性、前序段存在性和依赖无环。配对入口还要求有路线、设备列表不含工件。通过后写入 `Sxx-route.json`，供第二阶段读取。失败则归档错误并阻塞下游。物理可达性和实际交付另需验证。 | [planner.py · validate_device_route](../algorithm/src/stage1/planner.py#L155) · [paired_experiment.py · 状态与路线落盘](../algorithm/src/paired_experiment.py#L140) |
| 绘制设备路线图 | 从已保存的 `routes[]` 绘制每段的设备顺序和前序编号。 | [paired_views.py · render_case](../algorithm/src/paired_views.py#L76) · [route_view.py · write_route](../algorithm/src/stage1/route_view.py#L7) |

## S12 实际文件

原始配置见[工作台场景清单](../../../apps/public/scene/S12/scene.json)与[验收任务书](../../../apps/public/scene/S12/task-spec.json)。两组共用[场景观测](../dataset/S12/scene.json)、[俯视图](../dataset/S12/top.png)和[斜视图](../dataset/S12/oblique.png)。

| 文件 | 确定性输入 | 模糊输入 |
| --- | --- | --- |
| 订单 | [tasks.json](../dataset/S12/tasks.json) | [tasks.vague.json](../dataset/S12/tasks.vague.json) |
| 实际请求 | [request.json](../algorithm/results-input-comparison/S12/deterministic/stage1/request.json) | [request.json](../algorithm/results-input-comparison/S12/vague/stage1/request.json) |
| 模型原文 | [response.txt](../algorithm/results-input-comparison/S12/deterministic/stage1/attempt-1/response.txt) | [response.txt，内容为 `[]`](../algorithm/results-input-comparison/S12/vague/stage1/attempt-1/response.txt) |
| 服务回执 | [receipt.json](../algorithm/results-input-comparison/S12/deterministic/stage1/attempt-1/receipt.json) | [receipt.json](../algorithm/results-input-comparison/S12/vague/stage1/attempt-1/receipt.json) |
| 阶段一结果 | [10 段设备路线](../algorithm/results-input-comparison/S12/deterministic/stage1/S12-route.json) · [设备路线图](S12/deterministic/stage1/device-route.png) | [校验失败记录](../algorithm/results-input-comparison/S12/vague/stage1/status.json) |
| 第二阶段接续 | [读取路线后生成的点表](../algorithm/results-input-comparison/S12/deterministic/stage2/result.json) | [上游阻塞记录](../algorithm/results-input-comparison/S12/vague/stage2/status.json) |

确定性组的 `S12-r07` 为 `C3 → R1 → T1`，前序段为 `S12-r03` 和 `S12-r06`。原订单已指定轮毂的取件者和取放工位，解读这条结果时应将该分工计为已知约束。
