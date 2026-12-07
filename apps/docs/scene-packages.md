# 场景包开发入口

`public/scene/index.json`是生成目录。每个Sxx包由scene.json、process.py、device/*.json、task-spec.json和原始整场GLB组成。工艺为受限声明式数据，不执行Python源码。

## 工作台场景编号

| 当前编号 | 调整前编号 | 场景 |
| --- | --- | --- |
| [S01](../public/scene/S01/README.md) | S01 | 双臂分类拆垛 |
| [S02](../public/scene/S02/README.md) | S02 | 三工位分层装盘 |
| [S03](../public/scene/S03/README.md) | S04 | 双臂瓶体交接与倒置输送 |
| [S04](../public/scene/S04/README.md) | S05 | 三工位分层拆垛 |
| [S05](../public/scene/S05/README.md) | S06 | 九件逐件加工并返回原槽 |
| [S06](../public/scene/S06/README.md) | S07 | 轨道升降仓储 |
| [S07](../public/scene/S07/README.md) | S10 | 双输送线单托盘九件装载 |
| [S08](../public/scene/S08/README.md) | S11 | 人工搬运与转台分度焊接 |

新增 [S09 人机协作轮毂装配](../public/scene/S09/README.md)、[S10 料箱活塞抓取](../public/scene/S10/README.md)、[S11 四工位转台车门装配](../public/scene/S11/README.md)、[S12 五工位轮毂装配](../public/scene/S12/README.md)、[S13 成排横推装货](../public/scene/S13/README.md)、[S14 双车床上下料](../public/scene/S14/README.md)和 [S15 车顶架装配与双臂点焊](../public/scene/S15/README.md)。[S17 板料切割与 AGV 集运](../public/scene/S17/README.md)和 [S18 双线码垛装载](../public/scene/S18/README.md)已接入仿真。S16 已注册整场 GLB，用于浏览布局，清单标记为 `registration: model_only`，可在补齐任务后发布工艺。

早期研究原型和历史开发计划使用当时的编号。浏览器保存的导入实例绑定原场景包哈希。需要运行已改号的场景时，从场景库按名称和新编号重新导入。

## 构建与验证

```powershell
npm run catalog:scenes
python -B -m unittest discover -s scripts/tests -p test_scene_compiler.py
npm test
npm run typecheck
npm run lint
npm run build
```

构建脚本需要Python 3.10及以上，仅使用标准库。predev/prebuild会重建模型和场景目录；修改process或device之后也可单独执行catalog:scenes。浏览器会检查bundle、模型和输入文件哈希，过期IR不能静默运行。

首次迁移可使用scripts/build-scene-catalog.py的--migrate-from与--contracts参数；已有scene.json时不会覆盖包的作者输入。正常构建不读取batch.json/bindings.json。production声明有限订单/托盘，device保存契约、实例参数、位置、初始装载、配方与待标定信息。

左栏上半区「资产」按设备类型分文件夹，「全部资产」汇总可用型号。下半区「场景」列出当前项目和可导入的场景文件夹。展开可查看设备与物料清单，点击「导入整场景」才会载入模型并打开 PLC 面板。导入的场景与自建场景并列，展开后可选中已绑定的设备并显示或隐藏其模型。导入会在新包和模型校验通过后，清理当前放置的设备、场景、连接与 PLC 文本，再加载新场景。下载、校验或存储失败时保留当前场景。左侧「场景」标题栏的刷子按钮和文件菜单提供「清理场景」，运行前后可手动使用。清理保留资产目录中的设备定义与模型，以便再次添加；活动仿真须先停止并重置。

S01–S15 和 S17–S18 有候选仿真入口。场景包保留 `executable=false`；工作台在准备候选仿真时检查实际资产、契约、适配器与任务。各场景 README 说明回放范围及限制。

原有单设备机械臂与输送实验继续走现有RuntimeController，可作为后续场景化回归基线。原始DeviceSpec的signal_ports是信号来源；应用旧DeviceDefinition.interfaces是规范化信号列表的历史字段名，不能与原始空间interfaces混淆。
