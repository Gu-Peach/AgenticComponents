# Stage 1 · 从订单到工步

默认入口接入目标解析和工步编排两份技能。图册显示实际进入校验的载荷、执行者、工步前序、启动条件、完成效果与逐批物料记录。[18 场结果](../algorithm/results/stage1-process-steps-v10/index.html) · [实验复盘](../algorithm/results/stage1-process-steps-v10/实验复盘.md)

```mermaid
flowchart LR
    A["订单、物料与载具初态"] --> G["千问解析目标"]
    D["现场契约、几何、初态"] --> S["场景可供性图"]
    G --> K["从目标反查候选转移"]
    S --> K
    K -->|多工步或多种分配| C["千问结合双图编排工步"]
    K -->|单步且唯一| V["程序推导依赖并校验"]
    C --> V
    V -->|条件未满足且有修复预算| C
    V --> R["steps.json 及逐步校验记录"]
    V -->|通过| E["按周期执行各批次并核对实物身份"]
    E --> P["导出设备路线及 execution.json"]
```

运行时由 `main.py stage1` 冻结输入、源码、两份技能与场景图。编排器从兼容路径中选择，程序按依赖展开、核对工步和逐批库存。参考工艺 IR 在实验产出工步之后参与评测。[算法主入口](../algorithm/main.py) · [实验归档](../algorithm/src/stage1/process_experiment.py) · [场景构图](../algorithm/src/stage1/sag/build.py) · [目标解析](../algorithm/src/stage1/agents/order_intent.py) · [反向搜索](../algorithm/src/stage1/routing.py) · [联合编排](../algorithm/src/stage1/joint_plan.py) · [符号校验](../algorithm/src/stage1/symbolic.py) · [逐批核对](../algorithm/src/stage1/batch_execution.py) · [参考评测](../algorithm/src/stage1/reference_steps.py)

## 历史双输入实验

![双输入实验的阶段一处理流程](stage1-pipeline.png)

[打开 PNG 原图](stage1-pipeline.png) · [SVG 矢量图](stage1-pipeline.svg)

### 代码调用链

[算法主入口 main.py](../algorithm/main.py) 选择场景、输入类型和运行阶段，调用 [Stage 1 的 plan_case](../algorithm/src/stage1/planner.py#L166)。

| 环节 | 处理 | 源码 |
| --- | --- | --- |
| 离线准备观测 | 从场景清单找到 GLB、实例与契约，把设备 ID 绑定到模型节点，渲染同一初态的两张带标签图片。实验运行时直接读取数据集。 | [prepare_scene.py · collect_scene / prepare](../algorithm/src/stage1/prepare_scene.py#L37) · [capture_views.py · render_views](../algorithm/src/stage1/capture_views.py#L219) |
| 启动一组实验 | 选择场景和输入类型，读取对应订单，将本次订单存为 `input.json`。确定性组和模糊组分别调用模型。 | [paired_experiment.py · run_case](../algorithm/src/paired_experiment.py#L111) |
| 构造请求 | `observed_scene` 选择可见字段，`make_request` 将订单、实例、能力、初态、槽位、物理连接、联动组与两张 PNG 装入同一请求。确定性组保留原约束；模糊组移除预设分工和复合场景的预排路线。 | [planner.py · observed_scene / make_request](../algorithm/src/stage1/planner.py#L46) |
| 模型推理 | 千问按提示从交付目标反推载荷经过的设备，合并共用工段，并用 `after` 表达分支和汇合依赖。归档的 `request.json` 用文件引用及哈希记录图片，发给模型的是实际图片字节。 | [paired_experiment.py · model_call](../algorithm/src/paired_experiment.py#L77) · [model_client.py · send_request](../algorithm/src/model_client.py#L61) |
| 校验与交付 | 解析 JSON，检查路线 ID、设备合法性、前序段存在性和依赖无环。配对入口还要求有路线、设备列表不含工件。通过后写入 `Sxx-route.json`，供第二阶段读取。失败则归档错误并阻塞下游。物理可达性和实际交付另需验证。 | [planner.py · validate_device_route](../algorithm/src/stage1/planner.py#L155) · [paired_experiment.py · 状态与路线落盘](../algorithm/src/paired_experiment.py#L140) |
| 绘制设备路线图 | 从已保存的 `routes[]` 绘制每段的设备顺序和前序编号。 | [paired_views.py · render_case](../algorithm/src/paired_views.py#L76) · [route_view.py · write_route](../algorithm/src/stage1/route_view.py#L7) |

## S12 当前实验文件

[订单](../algorithm/results/stage1-process-steps-v10/S12/deterministic/input.json) → [工步 DAG](../algorithm/results/stage1-process-steps-v10/S12/deterministic/stage1/steps.json) → [逐批记录](../algorithm/results/stage1-process-steps-v10/S12/deterministic/stage1/execution.json) → [工艺落点与执行核验](../algorithm/results/stage2-geometry-v3/S12/index.html)
