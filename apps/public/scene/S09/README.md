# S09 人机协作轮毂装配与加固

本批次生产一套轮毂总成。场景采用模型中实际位于料盘和供料口上的零件，料盘内的其余零件保留在原位。

| 工步 | 绑定与完成依据 |
| --- | --- |
| 并行备料 | H1 从 `__Model___016v` 下取 `VC_Motorcycle_Wheel_Spacer_35mm_017n` 放上工作台，再将竖放的 `Motorcycle_Brake_Disc_00Sn` 翻平叠在隔套上。同时 C1 将供料口的 `VC_Motorcycle_Wheel_02cn` 送至过渡段绿色标记 `Mesh_09Zg` 的中心。C1 与 Transfer 联动，到位以轮毂下端工艺点和实际停稳反馈确认。回放统计人工持料和轮毂实际运动重叠的仿真步数。 |
| 叠放 | R1 等两条分支完成，取轮毂放在制动盘上并撤回。H1 从料架取 `Motorcycle_Drive_Gear_003n` 放到轮毂上方。每一层都检查接触支承、中心、方向和停稳。 |
| 加固与装配吸附 | R1 到工具架抓取 `wheel_fastener_tool_02Jn`，用现有 `process_material` 对准齿轮上端中心的 `grip` 工艺点。停留达标后，物理引擎核对轮毂 `assembly` 属性声明的三个成员，并将四个碰撞形状合并到一个 Jolt 动态刚体。候选仿真采用包围盒、虚拟夹持和加工端对准；验收不测量实际螺栓扭矩。 |
| 出料 | R1 将同一工具放回原架并释放，再将 TCP 对准最上层齿轮的 `Gear.grip`，吸起整个总成，放入 C2。C2 将整件输送至出口并停稳。工具和料盘均独立于总成。 |

## 四类零件的配合点与抓取点

四件的工艺点均在各自 GLB 节点的局部轴线上（X = Y = 0），下端 `mate` 用于配合，上端 `grip` 用于抓取和接收上一层来件。下表列出从模型顶点量得的局部 Z 坐标。位姿变换随零件实际运动；制动盘从竖放翻平后，上端抓取点朝上。

| 零件 | mate 局部 Z（mm） | grip 局部 Z（mm） | 放置时对准 |
| --- | ---: | ---: | --- |
| [隔套](device/Spacer.json) | −0.077 | 34.886 | 工作台装配轴心 |
| [制动盘](device/Disc.json) | 0.000 | 5.000 | 隔套上端 |
| [轮毂](device/Wheel.json) | 0.323 | 199.677 | 制动盘上端 |
| [齿轮](device/Gear.json) | −0.100 | 40.100 | 轮毂上端 |

进料取件使用 `Wheel.grip`。加固和成品取件共用 `Gear.grip`。TCP 的接近动作有抬升距离，吸附瞬间直接匹配工艺点。虚拟夹具的端面位于 TCP，其碰撞体向后延伸。装配成员的相对位置由配合点对编译得到。

## 停靠与姿态验证

绿色标记位于 `Inline_Process_02en` 下，中心约为 **(−2.191547, 0.700000, 3.540397) m**。进料线和过渡段按同一速度驱动，接缝采用共同的 0.50 m 宽支承带。停靠位置容差为 1 mm，速度容差为 2 mm/s。

R1 的六轴均采用候选无界配置。可在[回放记录](evidence/assembly-replay.json)中查看绿点停靠误差、两次实际吸附的 TCP 和各层配合误差。`pickup_ik` 对同一进料抓取位姿使用两个不同关节初值独立求解，记录收敛误差和肘部世界坐标；该诊断不参与运动控制。

轮毂是装配基件，隔套、制动盘、齿轮各保留自己的 ID 和网格，随基件一起运动。各零件质量为候选仿真取值，合计 3.8 kg。[轮毂装配属性](device/Wheel.json) · [工步](process.py) · [独立任务书](task-spec.json) · [实际回执](evidence/assembly-replay.json)

在工作台场景库导入 S09，进入 **PLC → 准备候选仿真** 后运行。可从 `apps` 目录复现：

```powershell
python -B scripts/build-scene-catalog.py --scene S09
npm test -- tests/assembly/s09-wheel.test.ts tests/workpiece-assembly.test.ts
```
