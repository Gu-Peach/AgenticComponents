# 第五章实现与证据索引

[模块拆解稿](README.md) · [排版稿](prototype-system.pdf) · [模块图源](figures/modules.svg) / [预览](figures/modules.png) · [部署图源](figures/architecture.svg) / [预览](figures/architecture.png) · [流程图源](figures/lifecycle.svg) / [预览](figures/lifecycle.png)

**使用口径。** 本索引对应工作台提交 `ca071a2` 及其后的本地无投影渲染调整。研究目标与标题按《自然语言驱动的数字孪生车间工艺规划与程序生成研究》第五章组织。M01–M20 是按职责作出的论文划分，不要求代码库中有 20 个同名文件或独立进程。表中链接指向现行实现和可核对的测试入口。017 的截图和数据沿用归档时的界面、作业版本及编号。

## 一、按模块查找实现

### 5.2.1 设备契约管理与三维场景构建

| 模块 | 实现入口及职责 | 输入、产物与复核 |
| --- | --- | --- |
| M01 资产目录 | [型号加载](../../src/services/PublicModelCatalog.ts) 的 `sceneModelDefinition` 继承类型模板，`fetchPublicDefinition` 另行读取设备包。[模型缓存](../../src/services/ModelRepository.ts) 创建独立实例材质 | [普通目录](../../public/modles/scene-models.json) 与 [设备包目录](../../public/modles/index.json) 分列。[目录校验](../../tests/public-catalog.test.ts) |
| M02 设备契约 | [类型与模板](../../src/devices/catalog.json)、[定义规范化](../../src/domain/normalizeDeviceSpec.ts)、[注册表](../../src/devices/registry.ts) 的 `resolveDeviceAction`、[行为脚本](../../src/devices/rotary_table/behavior.ts) | [设备契约规范](../../public/specs/device-contract.md)、[模板空接口测试](../../tests/model-type-templates.test.ts)、[行为绑定测试](../../tests/scheduler/device-behavior-binding.test.ts) |
| M03 实例编辑 | [实例化](../../src/domain/catalog.ts)、[拖放](../../src/renderer/CatalogDropTarget.tsx)、[操纵器](../../src/renderer/DeviceTransformControls.tsx)、[提交变换](../../src/editor/transformActions.ts) | 型号和落位位置生成实例。检查[拖动提交与撤销](../../e2e/model-transforms.spec.ts)、[独立装配](../../e2e/platform-pipeline.spec.ts) |
| M04 物理连接 | [局部接口解析](../../src/domain/resolveInterfaceFrame.ts)、[吸附求解](../../src/domain/spatial/snap.ts) 的 `interfaceWorld / findSnap`、[连接校验](../../src/domain/spatial/connections.ts)、[挂载关系](../../src/domain/spatial/mounts.ts) | [独立输送机契约](../../public/modles/Conveyor_aankws/schema.json)、[端点回归](../../tests/snap.test.ts)、[挂载回归](../../tests/mount-interfaces.test.ts) |
| M05 场景文档 | [工程定义](../../src/contracts/device.ts)、[场景封装](../../src/contracts/scene-document.ts)、[IndexedDB 事务](../../src/services/BrowserProjectRepository.ts)、[版本保存与导入](../../src/services/SceneLibraryRepository.ts) | [文档读写](../../tests/scene-document.test.ts)、[保存与恢复](../../e2e/scene-documents.spec.ts)、[补齐本地模型](../../e2e/scene-uploads.spec.ts) |
| M06 场景交互 | [工作台布局](../../src/features/workspace/WorkspaceClient.tsx)、[资产栏](../../src/features/catalog/AssetPanel.tsx)、[场景库](../../src/features/bom/SceneLibrary.tsx)、[当前 BOM](../../src/features/bom/ActiveSceneBom.tsx)、[成员映射](../../src/features/bom/model.ts)、[整场明细](../../src/features/inspector/SceneDetails.tsx)、[三维视口](../../src/renderer/SceneCanvas.tsx) | [拾取和布局](../../e2e/selection-layout.spec.ts)、[主题、全屏与仿真](../../e2e/workbench-display.spec.ts)。当前视口使用局部生成的环境反射，历史归档截图仍可能带阴影 |

### 5.2.2 工艺路线规划与工艺点求解

| 模块 | 实现入口及职责 | 输入、产物与复核 |
| --- | --- | --- |
| M07 作业编排 | [订单面板](../../src/features/agent/AgentPanel.tsx)、[前端任务状态](../../src/stores/jobs.ts) 的 `requestScene / submitOrder`、[服务端任务](../../src/server/jobs.ts)、[编排主函数](../../algorithms/harness/runner.py) 的 `run` | [接口类型](../../src/contracts/jobs.ts)、[作业生命周期](../../e2e/job-lifecycle.spec.ts)、[产物缺失与过期](../../algorithms/tests/test_boundaries.py) |
| M08 场景知识 | [静态装配](../../algorithms/scene/assembly.py) 的 `builtin / composed`、[固定观察相机](../../algorithms/scene/views.py)、[观测与映射](../../algorithms/scene/observe.py)、[可供性图](../../algorithms/planning/routes/__init__.py) 的 `build_graph` | `observation/scene.json`、`id-map.json`、`top.png`、`oblique.png` 及 `sag.json`。[布局检查](../../algorithms/tests/test_layouts.py) |
| M09 订单语义 | [订单解析](../../algorithms/planning/order.py) 的 `classify / parse` 识别工艺族、计量单位与约束 | [示例订单](../../algorithms/resources/orders.json)、`tasks.json`、[目标约束测试](../../algorithms/tests/test_order_targets.py) |
| M10 工步与提案 | [路线构造](../../algorithms/planning/routes/__init__.py) 的 `plan_routes / Network.freeze`、[分配与分组核验](../../algorithms/harness/agents.py) 的 `proposal / check_waves` | `proposal.json`、`stage1/steps.json`、`execution.json`、`status.json`。[路由回归](../../algorithms/tests/test_planning.py) |
| M11 几何求解 | [问题构造与求解](../../algorithms/planning/points/__init__.py) 的 `problem / solve / sort / weld / storage`、[工作空间](../../algorithms/planning/points/kinematics.py) 的 `Workspace.solve` | `problem.json`、`points.json`、`trajectory.json`。失败保留位置和错误字段。[变更订单记录](../development-plans/evidence/017/alternate-orders.json) |
| M12 点线图层 | [几何与关联检查](../../src/domain/spatial/processOverlay.ts)、[工艺图层](../../src/renderer/ProcessOverlay.tsx)、[设备接口标记](../../src/renderer/InterfaceMarkers.tsx) | [点段校验](../../tests/process-overlay.test.ts)、[S01 标注记录](../development-plans/evidence/017/s01-overlay.json)、[规划交互](../../e2e/planning.spec.ts) |

### 5.2.3 工艺程序生成、编译与仿真回放

| 模块 | 实现入口及职责 | 输入、产物与复核 |
| --- | --- | --- |
| M13 任务书与生成 | [验收目标](../../algorithms/verification/__init__.py) 的 `task_spec`、[生成入口](../../algorithms/generation/__init__.py) 的 `generate`、[单元工艺](../../algorithms/generation/cells.py)、[生产线工艺](../../algorithms/generation/lines.py)、[源码输出](../../algorithms/generation/tree.py) | `task-spec.json`、`process.py`、`call-map.json`、`schedule.json`。[生成回归](../../algorithms/tests/test_generation.py) |
| M14 编译准入 | [语言规范](../../public/specs/dsl.md)、[声明式编译器](../../scripts/build-scene-catalog.py) 的 `SceneParser`、[重编译](../../algorithms/generation/__init__.py) 的 `compile_program / validate_transfer` | `tree.json`、`compiled.json`。整场生成 `scene.bundle.json`，独立单元使用角色及参数选择。[生成产物验证](../../src/services/jobArtifacts.ts) |
| M15 运行装配 | [整场准备](../../src/services/prepareScenePackage.ts)、[运行配置](../../src/domain/runtime/compileSceneRuntime.ts)、[装配器](../../src/runtime/assembly/SceneRuntimeAssembler.ts)、[独立工位](../../src/domain/runtime/compileTransferWorkcell.ts)、[会话控制](../../src/services/SceneRuntimeController.ts) | [装配校验](../../tests/assembly/preparation.test.ts)、[仿真时钟](../../tests/scene-playback-clock.test.ts)、[独立单元控制](../../src/services/RuntimeController.ts) |
| M16 调度放行 | [控制树调度器](../../src/runtime/scheduler/ProcessScheduler.ts)、[资源仲裁](../../src/runtime/scheduler/ResourceArbiter.ts)、[请求记录](../../src/runtime/scheduler/RequestBook.ts) | [调度测试](../../tests/scheduler/process-scheduler.test.ts)、[持续条件](../../tests/scheduler/continuous-and-conditions.test.ts) |
| M17 物理执行 | [仿真步入口](../../src/runtime/engine/SceneRuntimeProgram.ts) 的 `advance`、[共享世界推进](../../src/runtime/engine/SceneWorldStepper.ts)、[转台与工装](../../src/runtime/assembly/indexedFixtureBindings.ts)、[姿态显示](../../src/renderer/ScenePhysicsBridge.tsx) | [S08 实际测角与交接](../../tests/assembly/s08-indexed-runtime.test.ts)、[物理后端](../../src/runtime/physics/createPhysicsBackend.ts) |
| M18 验收与停止 | [转台装配与终判](../../src/runtime/assembly/IndexedProcessingRuntimeAssembler.ts)、[仓储装配](../../src/runtime/assembly/WarehouseRuntimeAssembler.ts)、[独立审计](../../algorithms/verification/assess.py) | [停止规约](../../tests/assembly/controlled-stop.test.ts)、[转台故障](../../tests/assembly/platform-incidents.test.ts)、[仓储失败现场](../../tests/warehouse-runtime.test.ts) |
| M19 程序追溯 | [源码管理](../../src/services/programSources.ts)、[双树界面](../../src/features/program/ProgramPane.tsx)、[ST 展开与来源核对](../../algorithms/verification/st.py)、[条件梯形图](../../src/features/plc/ladder/SceneLadderPanel.tsx) | [已有程序状态映射](../development-plans/evidence/017/st-coverage.json)、[行号与迭代测试](../../e2e/program-trees.spec.ts)、[ST 结构测试](../../algorithms/tests/test_st.py) |
| M20 诊断归档 | [运行日志](../../src/services/runtimeJournal.ts) 的 `watchProgram / deliveredSubjects`、[故障定位](../../src/features/agent/RunFeedback.tsx)、[终端](../../src/features/terminal/TerminalPanel.tsx) | [日志回归](../../tests/runtime-journal.test.ts)、[现场故障](../../e2e/incidents.spec.ts)、[故障与恢复归档](../development-plans/evidence/017/s08-incidents.json) |

## 二、跨模块接口和数据寿命

| 接口 | 调用方与用途 | 关键字段与核验 |
| --- | --- | --- |
| [POST、PUT /api/scene-snapshots](../../src/app/api/scene-snapshots/route.ts) | 浏览器提交当前装配并按需补传 GLB | POST 返回 `snapshotHash` 和 `missing`。PUT 带 `X-AC-Snapshot` 与 `X-AC-Model` |
| [POST /api/jobs](../../src/app/api/jobs/route.ts) | 新建规划、连续生成、复用计划或登记已有程序 | `clientRequestId`、`sceneId`、`revision`、`snapshotHash`、`order`、`mode`、`provider`。服务端返回 `jobId` |
| [GET /api/jobs/{id}/events](../../src/app/api/jobs/%5Bid%5D/events/route.ts) | 订阅后台阶段事件 | `seq`、`stage`、`level`、`message`。支持按 `Last-Event-ID` 或 `after` 续读 |
| [POST /api/jobs/{id}/actions](../../src/app/api/jobs/%5Bid%5D/actions/route.ts) | 取消、重试、澄清或根据原计划生成 | 继续生成时检查原计划与本次输入。需新建作业的操作通过 `parentJobId` 保留来源 |
| [GET /api/jobs/{id}/artifacts/{key}](../../src/app/api/jobs/%5Bid%5D/artifacts/%5Bkey%5D/route.ts) | 读取指定作业的结果、源文件及程序映射 | 按允许的产物键读取。浏览器再次核对装配、版本及摘要 |
| [POST /api/jobs/{id}/runtime-events](../../src/app/api/jobs/%5Bid%5D/runtime-events/route.ts) | 浏览器分批回传运行记录 | 每批至多 500 条，核对作业与程序摘要，按 `eventId` 去重，保留 `runId` 与 `tick` |
| [GET /api/programs/{id}](../../src/app/api/programs/%5Bid%5D/route.ts) | 取已有工艺版本的结构信息 | 按内置场景标识与程序摘要指定版本 |
| [GET /api/sources/{type}](../../src/app/api/sources/%5Btype%5D/route.ts) | 查看设备类型行为源码 | 类型脚本与实例参数分别管理 |

**同名文件区分。** [发布场景清单](../../public/scene/S08/scene.json) 描述已发布的模型、设备文件、程序入口和任务目标。浏览器导出的是 `agentic-scene/1` 设计文档。算法生成的 `observation/scene.json` 是带编号、能力与视图的规划输入。编译得到的 `scene.bundle.json` 是整场运行包。四者的读者和版本要求不同。

**作业与会话分离。** `planned` 表示点表可用，`ready` 表示编译准入或已有程序登记完成。计划可重用，程序可多次回放。执行会话另外报告成功、失败、取消或待处理。后台作业的 `events.jsonl` 与浏览器回传的 `runtime.jsonl` 通过作业关联，不能用最后一条编译消息代表物料已经交付。

**在线与离线分离。** 网页的 [Harness](../../algorithms/harness/runner.py) 调用受约束的提案和生成工具。批量回放由 [replay-platform.ts](../../scripts/replay-platform.ts) 记录 `acceptance.json`，再核对 `audit.json`。[模型直写评测](../../algorithms/comparison/) 使用单独的输入、预算与评价流程，见[两模型报告](../model-evaluations/2026-12-29/README.md)。模型是否产生原始程序、程序是否经过平台重排、是否实际进入回放，需按每个版本单独判断。

## 三、案例取数与引用边界

下列路径以 [017 平台生成归档](../development-plans/evidence/017/dashscope-evidence.zip) 内的场景目录为起点。[逐场索引](../development-plans/evidence/017/dashscope-cases.csv) 可核对工步数、点段数、程序摘要及交付量。这里按单次回放解释模块交互，不作模型性能排名。

| 案例 | 核对路径与口径 | 可用结论 |
| --- | --- | --- |
| S01 | `S01/stage1/steps.json` 的 roles、after 与 `points.json` 的 bindings。读取 `acceptance.json` 的 `proof["world/state"].receipts`，按 kind 区分交付与空盘，`overlap` 由批量回放器同时采得两臂 busy 时递增 | C2 入口至停位的距离按米保留四位小数。36 次物料交付、3 次空盘离场。忙信号重叠不等于同一时刻两件均完成交付 |
| S08 | `S08/call-map.json` 核对生成行号和工步。以运行标识 `177dc133-ae04-49a8-8592-8c3e0c2d2b30` 关联 `runtime.jsonl` 的请求 1–5 与 `acceptance.json` 的 `proof["indexing/state"]` | 第一件转台调用在第 434 步接单，764 步完成。第二次回转累计 360°，实测归一化角为 0°。位置用世界坐标，米制保留三位小数 |
| S06 | `S06/points.json` 的 error，`required_m − available_m`，按米保留三位小数 | 设备 L1、对象 M04、目标 STORE.slot4。求点终止时的部分点表不能作为完整可行解 |
| W01 | `W01/points.json` 的绑定值和 `acceptance.json` 的 arrived、held、released、ticks | 指定该次回放的步号。工位由独立资产构成，另见[工位配方](../../workcells/W01.json)及[其余四个场景](../../workcells/README.md) |

**独立来源。** [S01 标注](../development-plans/evidence/017/s01-overlay.json) 坐标按 10⁻⁵ m 量化后分组，23 个逻辑点对应 20 处位置。该记录来自浏览器，单独核对显示语义。S08 的[已有源码](../../public/scene/S08/process.py)和[原任务书](../../public/scene/S08/task-spec.json)用于说明术语及程序版本，[生成版反馈扰动](../development-plans/evidence/017/generated-feedback.json)按 `id=S08` 和 `variant` 区分。漏焊正反对照沿用第二章的[实验说明](../../../test/test1/results/openplc/README.md)和[逐对判断](../../../test/test1/results/openplc/pair_verdicts.csv)，按 S08-D4 与 S08-D4-off 分组。S06 不同箱高沿用学位论文第三章已有的“工艺点求解实验”与箱高分档表，本轮未访问实验算法或重新跑该组。正式定稿时沿用第三章表号及统计口径。

## 四、插图与复核入口

- 图 5-1 根据浏览器、Node.js、Python 和可选外部模型的实际调用关系绘制。图 5-2 表达阶段推进与分支，图 5-3 依据第一节的职责映射形成模块树。三个 SVG 均保留可编辑文字、矩形和路径。
- 图 5-4 引用[归档原图](../development-plans/evidence/017/screens/s01-plan-dark-1440.png)。如需单独说明人机交互，还可选用 [S01 场景 BOM](../development-plans/evidence/017/screens/s01-bom-light-1440.png)、[S08 控制树](../development-plans/evidence/017/screens/tree-S08.png)、[S08 ST 映射](../development-plans/evidence/017/screens/st-S08.png) 和 [S08 故障定位](../development-plans/evidence/017/screens/s08-fault-workspace.png)。
- [017 总体方案与验证](../development-plans/017-2026-12-28-web-scene-planning-and-agent-simulation.md)给出工作台的设计目标及验收记录。复核平台的结构与回放证据时优先看对应版本的文件和测试。

在 `apps` 目录运行以下命令可离线检查本文数值及关键行为。首条命令只读取已归档文件。其余测试需要项目已安装依赖并具备对应的本地场景资源，均不需要模型密钥。

```powershell
python -B -X utf8 docs/prototype-system/verify_examples.py
python -B -X utf8 -m unittest discover -s algorithms/tests
node node_modules/vitest/vitest.mjs run tests/snap.test.ts tests/process-overlay.test.ts tests/assembly/s01-integration.test.ts tests/assembly/s08-indexed-runtime.test.ts tests/assembly/platform-incidents.test.ts tests/warehouse-runtime.test.ts
```
