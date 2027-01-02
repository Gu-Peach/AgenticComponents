# Agentic Components 工作台

[020 联网搜索](docs/workbench-assistant.md#020-联网搜索) 支持单轮按需检索、本轮必搜和会话内按需检索。助手会复核需要公开依据的答复，并在对话中显示实际检索状态、来源和工具记录。[联调记录](docs/development-plans/020-2027-01-02-assistant-web-search.md)

[019 普通对话订单与故障修订](docs/development-plans/019-2026-12-30-autonomous-order-dialogue-and-recovery.md) 支持从「发送」直接下单。可只给生产目标，让助手查询现场并选设备。补充数量、修改订单和故障修订均在同一会话内进行，每次启动仿真单独确认。见[使用示例](docs/workbench-assistant.md)和[逐场验收](docs/development-plans/evidence/019/index.html)。

[018 工作台助手](docs/workbench-assistant.md) 支持多轮流式问答、场景与设备查询、工艺工具、程序编译、启动确认和按物理回执更新的任务进度。可查看[全场景验收报告](docs/development-plans/evidence/018/agent018-llm-20261230/index.html)和[逐项输入](docs/development-plans/fixtures/018/cases.json)。

工作台把设备 GLB、行为契约与订单组合成可回放的三维生产现场。项目入口是 `AgenticComponents/apps`。可先看 [017 实施记录](docs/development-plans/017-2026-12-28-web-scene-planning-and-agent-simulation.md) 和[离线验收报告](docs/development-plans/evidence/017/index.html)。

[24 场景双模型对比](docs/model-evaluations/2026-12-29/index.html)提供无序工步规划、模型直写 DSL、一次修复与平台工具生成的独立结果，可按场景并排查看模型源码与诊断。[查看评测口径](docs/model-evaluations/2026-12-29/README.md)。

## 开发目标

Agentic Components 面向工业设备的结构化建模、三维场景搭建和动作契约验证，目标是把模型几何、设备参数、信号接口、行为及执行条件组织为可复用的设备定义，为设备路径规划、工艺 DSL 生成和仿真验证提供数据基础。

1. **设备建模与契约验证**　用 [DeviceSpec](public/specs/device-contract.md) 描述设备参数、空间接口、信号和行为。在工作台核对模型节点与当前实例。
2. **三维工艺规划**　[平台规划器](algorithms/planning/) 按订单、几何、双视图和设备能力确定工步依赖，求出停位、抓放点、交接位置与路径。
3. **工艺代码与仿真**　[生成器](algorithms/generation/) 绑定行为与参数并输出 [DSL](public/specs/dsl.md)。编译器重新解析源码，Jolt 物理世界和任务书核对交付，终端记录每个执行会话。

## 应用场景

| 场景                 | 工作台的作用                                                                                 |
| -------------------- | -------------------------------------------------------------------------------------------- |
| 单设备建模与标定     | 导入 GLB 和 DeviceSpec，检查参数、模型节点、信号接口及行为契约，为迁入 IK 或运动驱动做准备。 |
| 小型产线与工作站搭建 | 组合传送带、机械臂、升降台、旋转台和仓储等资产，编辑实例布局并查看现场 BOM。                 |
| 工艺与控制原型开发   | 检查行为控制树、ST 结构、源码行和迭代状态的对应关系，编辑独立的 ST 草稿。                    |
| 仿真研究与教学演示   | 展示设备结构与物理连接，回放工艺并检查物料交付、设备停稳和资源状态。                         |

## 界面预览

![S01 生成版与中央任务进度](docs/development-plans/evidence/018/agent018-llm-20261230/previews/S01-accepted.png)

三维区域用 React Three Fiber 和 Three.js 渲染已绑定的 GLB。可以选择设备，在「文件」菜单中关联模型。

## 启动

使用 Node.js 22 LTS 或更高的兼容版本、Python 3.10 或更高版本。请在同一个 Python 环境中安装依赖并启动工作台。

```powershell
cd E:\project\AgenticComponents\apps
npm ci
python -B -X utf8 -m pip install -r algorithms/requirements.txt
npm run dev
```

打开 `http://127.0.0.1:3000`。已有依赖时直接 `npm run dev`。

生产环境先执行 `npm run build`，随后执行 `npm start`。本地数据按浏览器和地址（包括端口）隔离，`localhost` 与 `127.0.0.1` 不共用存储。

构建和开发启动前自动更新型号、整场包和五个工业场景。场景包需要本地的完整 GLB 源文件。任务工作进程默认使用 `python`，可用 `AC_PYTHON` 指定解释器路径。Node 服务需要在本地 `.agentic/` 中写入快照和任务产物。工作台默认监听回环地址，适用于单机开发和演示。

## 从场景到交付

1. 初次打开时，在左下「可导入场景」单击 W01。可在左上「场景 BOM」核对机械臂、两台输送带和缸体。W02 至 W05 依次对应分度焊接、周转箱存取、双车床和双出口分拣。[工业案例、装配调整与实测](workcells/README.md)。
2. 在「订单与 Agent」中可以直接提问，也可用「填入订单」选择样例，再点「仅规划」。橙色圆点代表工艺点，实线代表带载路径，虚线和点线分别用于空载与示意。勾选「透视」可查被遮挡的点。青色空心标记对应选中设备的空间接口。
3. 选「仅生成代码」查看程序，或「生成并运行」复用当前点表。也可直接「规划并运行」。新版助手生成程序后会要求确认启动。点击 `process.py` 查看源码，切换中央页签查看行为控制树、PLC ST 树和所选迭代。中央进度条与终端显示实测交付，故障可定位到设备和源码。
4. S01–S18 自带参考程序，加载后可以直接播放。检查生成版时，先重置当前运行再下单。S06 原四件订单的第四层净空不足，预期在求点时阻断，直接播放参考程序会受控停止。
5. 自搭场景从空白现场开始，拖入资产后用数值或三维操纵器调整位置和旋转，在「文件」中保存、另存或导出。顶栏可以切换明暗主题或进入只显示三维现场的全局模式，按 Esc 恢复原布局。

新助手使用服务端 `LLM_*` 配置，对话和工具摘要会发给已选服务，可能产生费用。现场规划、生成和编译由本地工具完成。没有外部模型时可打开右上角「工单」，默认使用本地约束规划。原工单的远程提案会发送订单、候选工步或双视图，见[平台算法与旧版额度](algorithms/README.md)。

## 可用功能

- 明暗主题、资产与当前场景 BOM、三维视口、右侧设备明细与订单、底部 PLC 和终端。
- 可拖动的分隔条、折叠与底部最大化。全局模式优先请求原生全屏，浏览器拒绝时铺满窗口。
- 首次打开和新建项目时从空白场景开始。可从[资产库](public/modles/README.md)添加设备，或从场景库导入现有工艺场景。
- 添加、删除、重命名、显隐、搜索、三维/BOM 联动选择和相机定位。
- 实例位姿、类型化参数表单、默认值与覆盖值、范围/条件必填/参数引用等校验。
- 实际四份旧 DeviceSpec 的导入样例；保留原始定义并呈现迁移诊断。
- DeviceSpec JSON 与自包含 GLB 2.0 导入（GLB 最大 100 MB）；同定义实例共享模型，节点列表可查看。
- IndexedDB 项目保存与模型 Blob 持久化；`Ctrl+S` 保存；JSON 导入/导出。
- ST 文本编辑、导入/导出及 I/O 绑定查看；PLC 编译和执行服务尚未接入。
- 应用日志、过滤、复制/导出和白名单命令（`help`、`clear`、`inspect <instanceId>`、`save`、`export`、`focus`）。终端不运行系统命令。
- 动作预览生命周期：准备、运行、暂停、继续、停止、恢复基线、错误诊断。固定 1/60 秒逻辑步长，标签页隐藏后暂停。

## 预览与动画边界

独立设备包 `robot_UR10`、`Conveyor_aankws` 和 `engine_block` 有取放单元标定，示例见 W01 和 [A 组自搭测试](e2e/platform-pipeline.spec.ts)。其余目录外形可拖入建模。能否单独执行取决于设备签名、节点校准、装配器和行为契约。整套工位内可执行的动作，拆成单个外形后仍需校准。缺项、结构冲突和不可达目标会显示具体原因。

工作台同一时刻允许一个活动仿真会话。运行时锁定装配，仍可切换面板、选择实体和定位工步。设备预览的适配说明见[动画接入指南](docs/动画接入指南.md)。双树以查看和核对为目的，平台未连接实体 PLC，仿真通过不能替代现场安全评估。

## 文件与模型

「保存到浏览器」将场景修订和模型引用写入 IndexedDB。场景 JSON 按 `agentic-scene/1` 保存项目、资源索引、实例位姿、连接、规划元数据和工艺版本引用，不嵌入模型二进制。跨浏览器导入时，可同时选择 JSON 和同摘要的 GLB。导入需要资源内嵌的 GLB，外部纹理和 buffer 路径会被拒绝。已生成工艺的引用依赖原服务端任务文件，迁移服务时需要保留配套的任务目录或重新规划。

十一类设备的默认契约由 `npm run catalog:models` 发布。四份旧 DeviceSpec 导入样例来自 `public/docs/scene1/device_specs/`，可用 `npm run catalog:sync` 同步。

坐标约定：右手系、Y 向上、米；项目旋转存弧度，属性输入显示度。旧设备定义完整保留在 `source`；其 process port、关节/TCP 原始坐标不进行猜测式转换。真实模型需要显式校准。

## 结构

```text
src/app/                 Next 服务端外壳、客户端入口、主题
src/features/            工作台、BOM、资产、明细、预览、PLC、终端
src/components/ui/       参数输入与设备图标
src/contracts/           设备、参数、行为、场景、预览 TypeScript 契约
src/domain/              设备规范化和模板/实例构建
src/validation/          结构与跨引用校验
src/runtime/             控制器、时钟、条件、执行器注册、观测源
src/runtime/adapters/    Mock 与后续 agent 迁入入口
src/renderer/            R3F 视口、GLB 模型渲染、节点注册与变换桥
src/stores/              文档与 UI 状态；不持有 three 对象
src/services/            浏览器项目/资源存储
src/commands/            文件操作、应用命令
tests/                   契约、预览生命周期回归
e2e/                     生产服务上的 Edge 浏览器回归
src/server/              本地任务管理、事件流与受控产物读取
algorithms/              观测、规划、生成、校验和基准测试
workcells/               工业案例的装配与订单源数据
docs/                    开发计划、验收证据与动画接入说明
```

## 检查

```powershell
npm run typecheck
npm run lint
npm run build
python -B -X utf8 -m unittest discover -s scripts/tests
python -B -X utf8 -m unittest discover -s algorithms/tests
npm test
npm run test:e2e
```

E2E 默认使用本机 Microsoft Edge，在 `127.0.0.1:3011` 启动生产服务；运行前需完成 build。其他平台可将 `playwright.config.ts` 的 channel 改为已安装浏览器。浏览器回归覆盖新增/导入资产、参数拦截、预览暂停和取消、底部切换、本地保存恢复、GLB 持久化、错误导入及桌面布局。测试生成的截图与 trace 位于忽略提交的 `test-results/`。

框架边界参考：[Next.js 客户端与服务端组件](https://nextjs.org/docs/app/getting-started/server-and-client-components)、[R3F 安装与 React 版本匹配](https://r3f.docs.pmnd.rs/getting-started/installation)。
