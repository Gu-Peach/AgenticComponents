# S10 双输送线九件装盘

一只空托盘从 F2 进入辊道，在 R1 前停靠。F1 逐件供应方料，R1 从窄带的取料点抓取同一件物料并装入托盘。九个槽位全部装满后，辊道把满盘送至出口交付。

| 用途 | GLB 绑定与工艺点 |
| --- | --- |
| 物料线 | `Feeder(1)` → `Conveyor(1)` → `Conveyor(2)`。C2 接收定位请求，将方料送至 `C2.pick` 并停稳。 |
| 托盘线 | `Feeder(2)` → `Conveyor(5)` → `Conveyor(4)` → `Conveyor(3)`。C3 统一驱动三段辊道。装载点 `C3.load` 位于 C4 的支承面，整盘交付点为 `C3.exit`。 |
| 机械臂 | R1 绑定 `robot(center)` 的六级关节链及法兰。每次从上方抓取，放置时将方料长边转到托盘长边方向，释放后回到初始关节姿态。 |
| 托盘与方料 | `Pallet` 的板面约 1.20 × 0.80 m，`Block` 的底面约 0.25 × 0.20 m。九个槽位按单层 3 × 3 布置并随盘移动，两个方向的中心距分别为 0.35 m 和 0.26 m。 |

[工艺程序](process.py)声明一盘九件。[托盘实例](device/Pallet.json)给出槽位和局部坐标。[独立任务书](task-spec.json)要求将九个指定物料身份随 P01 满盘交付。候选仿真使用实测 GLB 几何、输送支承代理和虚拟夹具；每次放置均检查物料支承、位姿及停稳反馈，出线交付时复核整盘。

[物理回放记录](evidence/loading-replay.json)包含停靠时间、逐件抓取和入槽时间、满盘出线回执以及源文件哈希。可在工作台场景库中导入 S10，进入 **PLC → 准备候选仿真** 后运行。也可在 `apps` 下复现：

```powershell
python -B scripts/build-scene-catalog.py --scene S10
npm test -- tests/assembly/s10-loading.test.ts
```

旧版三盘各四件任务的清单和未标定实例保存在 [legacy/three-pallet-four-item](legacy/three-pallet-four-item/)。
