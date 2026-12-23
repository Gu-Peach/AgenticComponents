<p align="center"><img src="apps/public/assets/agentic-mark.svg" width="72" height="72" alt="Agentic Components 标识" /></p>

# Agentic Components

面向异构工业设备的建模、工艺规划与仿真实验工作台。项目通过结构化设备契约，将三维资产与设备能力、信号接口及执行条件关联起来，逐步形成从设备建模、场景搭建到工艺生成和运行时调度的开发环境。

## 开发目标

- **建立可复用的设备模型**：统一描述设备基础参数、几何节点、接口、行为、前置条件和完成依据，为后续路径规划和 DSL 生成提供设备能力与执行约束。
- **面向三维场景规划工艺路径**。结合订单、双视角图、设备能力和物理连接确定沿途设备，再根据上下游要求求解工艺点。[算法、数据集与 S01 结果](test/test2/README.md)
- **用 Agent 生成 DSL 并验证程序鲁棒性**。结合设备契约、路径与点位选择行为、绑定参数，生成可执行工艺，并用独立任务书和扰动回放验证生成程序。[研究点三任务基线](test/test3/docs/研究.md)

## 应用场景

设备供应方或开发者可以在工作台中导入 GLB、完善 DeviceSpec，检查参数和节点绑定，并通过统一预览接口接入设备动作。场景设计者可以搭建搬运、输送、分拣和仓储工作站，维护现场资产及接口映射。研究与教学场景可在同一工作站查看设备路径、工艺点、程序执行与回放证据。

## 当前实现

工作台已有十一类设备模板、DeviceSpec/GLB 导入、工艺编译和若干场景的物理回放。研究点二在 S01 上完成了设备路线规划与工艺点求解，名义停位和两次偏移停位均通过参考工艺的三盘交付验证。研究点三后续以 Agent 生成的程序开展验证。[项目进展](AGENTS.md)

## 界面预览

![Agentic Components 工作台](apps/public/assets/image.png)

界面截图：[apps/public/assets/image.png](apps/public/assets/image.png)。项目标识为自绘 AC 字母与连接节点，源文件位于 [agentic-mark.svg](apps/public/assets/agentic-mark.svg)。

## 快速启动

```powershell
cd apps
npm ci
npm run dev
```

打开 http://127.0.0.1:3000 。需要 Node.js 22 LTS 或更新的受支持版本。依赖已安装时直接运行 npm run dev。

技术栈：Next.js App Router、React、TypeScript、React Three Fiber / three.js、Zustand、Zod；测试使用 Vitest 与 Playwright。

## 目录与开发入口

| 位置                                     | 内容                                     |
| ---------------------------------------- | ---------------------------------------- |
| [apps/](apps/README.md)                  | 前端工作台、启动/检查命令及功能说明      |
| [工作台场景编号](apps/docs/scene-packages.md#工作台场景编号) | 工作台场景、原编号及导入方式 |
| [研究总览](test/README.md) | 三个研究点的进展与源码阅读入口 |
| [研究点一实验](test/test1/README.md)               | 契约与工艺 DSL 实验、数据集和复核入口   |
| [研究点二](test/test2/README.md) | 三维工艺路径规划的源码、数据集、运行方式与 S01 结果 |
| [研究点三](test/test3/docs/研究.md) | Agent 生成 DSL 与程序鲁棒性验证的任务基线 |
| [前端开发计划](apps/docs/前端开发计划.md) | 界面、模块、契约及实施阶段设计           |
| [动画接入指南](apps/docs/动画接入指南.md) | 执行器注册、节点变换、运行观测与完成条件 |

项目数据 JSON 与设备模型分别管理；浏览器保存包含本地导入模型，JSON 导出仅包含项目数据与资源引用。具体使用方式见 [前端 README](apps/README.md)。
