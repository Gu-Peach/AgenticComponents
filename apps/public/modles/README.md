# 场景搭建设备模型

[场景模型索引](./scene-models.json)收录 S01–S18 的 168 个独立 GLB。模型按工作台的十一类设备存放，文件名标识型号、机构或尺寸。托盘、周转箱和工件放在 [workpiece](./workpiece/)。

| 模型类别 | 型号数 | 模型类别 | 型号数 |
| --- | ---: | --- | ---: |
| [输送机](./conveyor/) | 64 | [物料与托盘](./workpiece/) | 38 |
| [机械臂](./robot_arm/) | 16 | [供料站](./material_source_station/) | 14 |
| [直线轨道与推杆](./linear_rail/) | 8 | [升降机构](./lift_table/) | 7 |
| [转台](./rotary_table/) | 6 | [货架与料箱](./storage_rack/) | 6 |
| [机床与检测设备](./machine_tool/) | 5 | [移动搬运设备](./agv/) | 2 |
| [操作员](./human_operator/) | 2 | | |

场景编辑器可按索引的 `deviceType` 分组，用 `name` 显示中文名称，用 `modelUrl` 加载模型。GLB 内嵌材质和贴图，采用米制、Y 轴向上。顶层节点的位置和旋转归零、缩放为一，静止几何的底面中心在原点。拖入时将顶层节点放到落点即可。`sizeM` 按 X、Y、Z 顺序给出外形尺寸，机械臂关节和随动部件保留代表实例的初始相对位姿。

| 来源示例 | 独立型号 |
| --- | --- |
| S01 的 C1、C2，即 Conveyor(1)、Conveyor(2) | [低位滚筒输送机](./conveyor/low-roller-2000x926.glb) |
| S01 的 C3、C4，即 Conveyor(3)、Conveyor(4) | [窄幅导向皮带输送机](./conveyor/guided-belt-1500x323.glb) |
| S01 的灰色件和棕色件 | [带孔阶梯车削件](./workpiece/stepped-bored-lathe-part.glb)，通过 GLB 的材质变体切换镀铬灰与铜棕 |
| S06 的仓储轴系 | [共用单轨](./linear_rail/stacker-single-rail-5062.glb)、[双叉升降机构](./lift_table/stacker-twin-fork-lift.glb)、[板式升降机构](./lift_table/stacker-platform-lift.glb) |

`reference` 指向导出所用的代表实例，`sources` 列出各场景共用该型号的来源。实例名对应场景的 `device/` 清单，`Pallet.slot3` 等名称对应托盘槽位，`@` 开头的名称直接对应场景 GLB 中的 CAD 节点。独立 CAD 节点涵盖布局里可复用的设备和物料，如凸焊机、三坐标测量机和交叉移载输送机。

在 `apps/` 下运行以下命令可复核来源、文件哈希和尺寸。移除 `--check` 会依照索引重新生成模型，需要 NumPy 和 Pillow。工作台已有的 DeviceSpec 设备包由[设备包索引](./index.json)发布。

```powershell
python -B scripts/extract-scene-models.py --check
```
