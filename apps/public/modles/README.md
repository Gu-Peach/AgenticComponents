# 场景搭建设备模型

[场景模型索引](./scene-models.json)收录从 S01–S18 中保留的 102 个独立 GLB。模型按十一类设备存放，同类模型共用一份默认模板。托盘、周转箱和工件归入 `workpiece`。

| 模型类别 | 型号数 | 类型默认模板 |
| --- | ---: | --- |
| [输送机](./conveyor/) | 10 | [conveyor](./conveyor/default-template.json) |
| [机械臂](./robot_arm/) | 16 | [robot_arm](./robot_arm/default-template.json) |
| [直线轨道与推杆](./linear_rail/) | 6 | [linear_rail](./linear_rail/default-template.json) |
| [升降机构](./lift_table/) | 5 | [lift_table](./lift_table/default-template.json) |
| [转台](./rotary_table/) | 6 | [rotary_table](./rotary_table/default-template.json) |
| [机床与检测设备](./machine_tool/) | 4 | [machine_tool](./machine_tool/default-template.json) |
| [货架与料箱](./storage_rack/) | 6 | [storage_rack](./storage_rack/default-template.json) |
| [供料站](./material_source_station/) | 9 | [material_source_station](./material_source_station/default-template.json) |
| [移动搬运设备](./agv/) | 2 | [agv](./agv/default-template.json) |
| [操作员](./human_operator/) | 2 | [human_operator](./human_operator/default-template.json) |
| [物料与托盘](./workpiece/) | 36 | [workpiece](./workpiece/default-template.json) |

## 使用类型默认模板

读取所选模型的 `deviceType`，即可从索引的 `defaultTemplates[deviceType]` 取得模板 URL。模板采用 DeviceSpec 1.1。`params_schema` 定义参数的类型、单位、默认值和修改时机。`signal_ports` 定义逻辑信号的方向、PLC 类型及保持方式。`transport_behaviors` 定义可选行为、请求参数、输入输出信号以及前置、持续和完成条件。条件引用的观测、授权及结构化请求载荷随模板提供。[设备契约](../../../test/test1/docs/设备契约.md) · [参数契约](../../../test/test1/docs/参数契约.md)

型号配置时选用适合的行为和信号，核实类型默认参数。默认模板的 `interfaces` 和 `type_specific_contract` 均留空。安装口、进出料端点、TCP、抓取点、关节轴和槽位等物理信息由型号作者在对应 GLB 局部坐标系中定义。

公共参数、行为和信号统一维护在 `apps/src/devices/<类型>/contract.json`。在 `apps/` 下运行 `npm run catalog:models` 会同步上表的模板文件。[类型源文件目录](../../src/devices/catalog.json)

## 模型与来源

左侧资产库按类型列出模型，可以搜索中文名称、型号 ID 或来源实例（如 `S03.C1`）。单击查看尺寸与类型默认参数，双击或点“添加到现场”创建实例。也可拖入三维视口，模型底面中心会放在鼠标对应的地面位置。“独立设备包”和“项目定义”分别提供已发布的型号契约和当前项目中的其他定义。

GLB 内嵌材质和贴图，采用米制、Y 轴向上。顶层节点的位置和旋转归零、缩放为一。`sizeM` 按 X、Y、Z 顺序给出外形尺寸，机械臂关节和随动部件保留代表实例的初始相对位姿。

| 来源示例 | 独立型号 |
| --- | --- |
| S01 的 C3、C4，即 Conveyor(3)、Conveyor(4) | [窄幅导向皮带输送机](./conveyor/guided-belt-1500x323.glb) |
| S01 的灰色件和棕色件 | [带孔阶梯车削件](./workpiece/stepped-bored-lathe-part.glb)，通过 GLB 的材质变体切换镀铬灰与铜棕 |
| S06 的仓储轴系 | [共用单轨](./linear_rail/stacker-single-rail-5062.glb)、[双叉升降机构](./lift_table/stacker-twin-fork-lift.glb)、[板式升降机构](./lift_table/stacker-platform-lift.glb) |

`reference` 指向导出所用的代表实例，`sources` 列出各场景共用该型号的来源。实例名对应场景的 `device/` 清单，`Pallet.slot3` 等名称对应托盘槽位，`@` 开头的名称直接对应场景 GLB 中的 CAD 节点，例如三坐标测量机。

在 `apps/` 下运行以下命令可复核来源、文件哈希和尺寸。移除 `--check` 会依照索引重新生成模型，需要 NumPy 和 Pillow。工作台已有的 DeviceSpec 设备包由[设备包索引](./index.json)发布。

```powershell
python -B scripts/extract-scene-models.py --check
```
