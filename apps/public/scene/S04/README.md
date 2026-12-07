# S04 三工位分层拆垛

场景使用 `PM Assembly Palletizing.glb` 中供料台上的一只满托盘。第一类物料 A 在上层，第二类物料 B 在下层，每层 3 排 × 4 件，中间夹一块盖板。最底部的薄板属于托盘，随空盘离开。

| 主线停位 | 机械臂 | 拆垛与交付 |
| --- | --- | --- |
| C2 上的 `C5.station1` | R1 | 逐件取走上层 12 件 A，经 S1A、S1B 送至 `S1B.exit` |
| C3 上的 `C5.station2` | R2 | 提起盖板并绕竖轴转 90°，长边对齐中间辊道，经 S2A、S2B 送至 `S2B.exit` |
| C4 上的 `C5.station3` | R3 | 逐件取走下层 12 件 B，经 S3A、S3B 送至 `S3B.exit` |

F1 提供满盘，C1–C5 联动，C5 接收主线定位请求。三个停位取自 GLB 对应的过程节点，并投影到主线支承面。每件物料以独立 ID 记录抓放和出口接收。上一层全部交付、机械臂回位后，托盘进入下一站。25 件全部交付后，主线将空盘送至 `C5.exit`。[场景清单](scene.json) · [工艺程序](process.py) · [独立任务书](task-spec.json)

托盘的槽位绑定各件自身的几何子节点。盖板和上下层件分别拥有独立刚体；槽位的 `support_layer` 声明支承关系，运行时检查上层是否仍随盘承载。仿真采用 GLB 运动链、候选关节轴、虚拟夹具、托盘随动约束和输送面碰撞代理。验收核对实际回执中的物料 ID、处理机械臂、交付出口、逐层顺序及空盘退出。[托盘与槽位](device/Pallet.json) · [整盘物理回执](evidence/unloading-replay.json)

在工作台场景库导入 S04 后，进入 **PLC → 准备候选仿真** 并运行。可在 `apps` 目录复现同一任务：

```powershell
python -B scripts/build-scene-catalog.py --scene S04
npm test -- tests/assembly/s04-unloading.test.ts
```
