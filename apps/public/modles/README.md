# 场景搭建设备模型

[场景模型索引](./scene-models.json)收录从 S01–S18 中提取的 102 个独立 GLB。每个型号有一份可独立编辑、直接加载的 DeviceSpec，文件名与 GLB 主文件名一致。托盘、周转箱和工件归入 `workpiece`。已有三个[独立设备包](./index.json)保持原有目录结构。

| 型号契约目录 | 型号数 | 代表型号与标定内容 |
| --- | ---: | --- |
| [输送机](./conveyor/contracts/) | 10 | [平带的端点、接触面与观测区](./conveyor/contracts/flat-belt-1500x626.json)、[弯道切向](./conveyor/contracts/curved-pallet-roller-90.json) |
| [机械臂](./robot_arm/contracts/) | 16 | [UR10 关节链与 TCP](./robot_arm/contracts/ur10-pedestal.json)、[焊枪工具口](./robot_arm/contracts/fanuc-arc-2000i-weld-gun.json) |
| [直线轨道与推杆](./linear_rail/contracts/) | 6 | [单轨安装面、轴向与行程](./linear_rail/contracts/stacker-single-rail-5062.json) |
| [升降机构](./lift_table/contracts/) | 5 | [双叉平台、活动节点与支承基准](./lift_table/contracts/stacker-twin-fork-lift.json) |
| [转台](./rotary_table/contracts/) | 6 | [分度角与夹具基准](./rotary_table/contracts/five-station-wheel-indexer.json) |
| [机床与检测设备](./machine_tool/contracts/) | 4 | [车床主轴与卡盘](./machine_tool/contracts/prolathe-tending-centre.json) |
| [货架与料箱](./storage_rack/contracts/) | 6 | [货架 16 个库位及对应支承节点](./storage_rack/contracts/warehouse-rack-4x4.json) |
| [供料站](./material_source_station/contracts/) | 9 | [托架供料位置](./material_source_station/contracts/pallet-holder-magazine.json) |
| [移动搬运设备](./agv/contracts/) | 2 | [KMP 200 载货与上装安装面](./agv/contracts/kuka-kmp-200.json) |
| [操作员](./human_operator/contracts/) | 2 | [右手、肩、肘与抓取点](./human_operator/contracts/welding-cell-operator.json) |
| [物料与托盘](./workpiece/contracts/) | 36 | [瓶件头尾抓取帧](./workpiece/contracts/sleeved-bottle.json)、[托盘承载位](./workpiece/contracts/euro-pallet-with-plate.json) |

## 查看、装配与运行

单击资产可查看尺寸、空间接口、参数、行为、信号和仿真范围，也可以下载型号契约。拖入视口时模型底面中心对应落点。开启吸附后，两端角色须双向相容、未占用，距离不超过 0.15 m，相向角偏差不超过 30°。设备明细的「空间接口」显示已连接的实例和端点。

旧版场景保留原定义。选中仍使用空接口模板的设备，点击「加载本型号契约」，可一次更新同型号的所有实例。升级会核对模型摘要、参数覆盖和信号绑定，遇到冲突则保留原项目。确认后保存为新修订。

- **输送**　8 款水平输送面提供接触刚体与进出口观测区。窄幅导向带的护栏高约 0.800 m，承载面高 0.700 m。弯道、爬坡段有各自的端点、方向和路径几何，独立水平单带实验不接收这两款。
- **取放与加工**　16 款机械臂可检查关节链和工具位置。10 款支持虚拟抓放，6 款加工工具保留对应加工口与行为。关节链沿用代表场景的六节点运动学近似，包括四轴平行连杆和七轴机型的简化。36 款物料提供动态盒形碰撞代理，承载器还定义局部槽位。
- **挂载**　滑座 `carriage_mount` 对接子设备 `mount_base`。滑轨目标是相对静止位置的有符号位移，升降台目标是相对本机基座的绝对支承面高度。实际可用行程受装配净空约束。
- **配套场景**　AGV、人员、机床、供料、转台和库存服务仍需场景提供交接对象、任务、资源和互锁。空间对接不能替代整单验收。各型号的 `runtime_execution_contract.simulation_scope` 给出适用范围。

### 可复现的三设备工位

拖入以下三个普通资产，按表填写位置，旋转保持为零、缩放保持为一。选择「复位视角」，在订单面板用本地约束规划运行“输送这件工件至带尾，再抓取放回原带中心”。验收检查输送到位、机械臂持件与放回后的目标支承。

| 型号 | X（m） | Y（m） | Z（m） |
| --- | ---: | ---: | ---: |
| `ur10-pedestal` | 0 | 0 | 0 |
| `flat-belt-1500x626` | −0.27 | 0 | −0.56 |
| `stepped-bored-lathe-part` | −0.42 | 0.7 | −0.56 |

## 新增或修改型号

1. 将独立模型放在 `<类型>/<id>.glb`。在 `<类型>/contracts/<id>.json` 维护完整的 [DeviceSpec](../specs/device-contract.md)。文件中的 `schema_id` 和 `device_spec_id` 均为 `model.<类型>.<id>`，`asset.model_key` 为 `../<id>.glb`。更新修订、模型 SHA-256、根节点与节点绑定。
2. 在本机局部系标定接口，所有距离以米为单位。定位到活动部件时保存关节或随动节点与相对偏移。将原场景工位换算到独立资产坐标，避免把现场绝对位置带入其他布局。`calibration_source` 记录代表实例与取值依据。标注为仿真初值的质量、摩擦、速度和行程可按工况核对。
3. 在索引登记型号、类别、名称、GLB 路径、尺寸、摘要和来源。在 `apps/` 运行 `npm run catalog:models`。发布器校验独立文件并更新 `specId`、`revision`、`schemaUrl`、`schemaSha256`，保留每一份手写契约。前端按型号读取，规划端从发布目录核对同一份文件。缺失或校验失败时拒绝加载。
4. 类型文件 `default-template.json` 仅保留为编写新设备的逻辑参考。共享执行签名由[设备注册目录](../../src/devices/catalog.json)管理。变更行为或信号时同步检查对应型号与执行器的兼容性。

在 `apps/` 下执行以下命令可复查契约、装配与网页流程。

```powershell
python -B scripts/lib/model_contracts.py --check
npm test -- tests/model-contracts.test.ts tests/assembly/model-workcells.test.ts tests/public-catalog.test.ts
npm run build
npm run test:e2e -- e2e/model-contracts.spec.ts
```

## 模型与来源

左侧资产库可以搜索中文名称、型号 ID 或来源实例（如 `S03.C1`）。双击或点“添加到现场”创建实例。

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
