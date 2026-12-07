# S10 料箱活塞逐件抓取与输送

本单清空一个固定料箱。GLB 中有 12 个独立活塞节点，从 `_BINPICK_piston_#2_00Xn` 到 `_BINPICK_piston_#13_00in`，相邻位置相距 40 mm。从箱口一侧的 #13 开始，按排布顺序取到 #2。每件从原始网格和初始姿态展开一次，运行身份为 M01_01–M01_12。[料箱与节点清单](device/Bin.json) · [独立任务书](task-spec.json)

| 环节 | 模型和工艺 |
| --- | --- |
| 取料 | R1 绑定 KUKA KR 6 R900 sixx 的 A1–A6 和随法兰运动的 `SingleGripper_#12_00On`。从活塞大端朝上的实测表面取件，抓点 `grip` 用零件局部米制坐标声明。 |
| 放置 | R1 提起活塞，转为宽面朝下，放在短带的 `C1.place`，确认松夹并取得带面支承，然后回位。 |
| 输送和收尾 | C1（`Conveyor_00jn`）与 C2（`Conveyor_#2_000n`）联动。C2 将同一件送到出口，接收方按身份接走。12 件各交付一次后记录 `bin_emptied`，保留原位空箱。 |

候选仿真按 GLB 标定关节枢轴、具名抓点和两段带面，采用无界关节、虚拟吸附和每件 0.25 kg 的假定质量。料箱使用固定承载物料与初始定位约束，待取件时释放。模型吸头端面距法兰 155 mm；抓放驱动的控制参考点设在 130 mm 处，其 25 mm 抓取间距使吸头端面对齐活塞抓点。此批次复用已有的 `pick_and_place`、`move_to_pose`、`transport_to_exit`、`release_material`、`stop_conveying`。[工艺 DSL](process.py) · [逐件抓取、放置与交付回执](evidence/bin-picking-replay.json)

工作台中导入 S10，选择 **PLC → 准备候选仿真** 后运行。也可在 `apps` 目录复现：

```powershell
python -B scripts/build-scene-catalog.py --scene S10
npm test -- tests/assembly/s10-bin.test.ts
```
