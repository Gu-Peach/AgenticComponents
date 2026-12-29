# 用现有设备搭建的五个工业场景

这组案例用于检查工作台能否从**无工艺的装配**出发，完成订单解析、工步规划、几何求点、DSL 生成和物理交付。[打开交互式验收报告](../docs/development-plans/evidence/017/index.html) 可切换每个工位的装配、规划、运行与验收画面。工业案例提供工序和布局参考，本项目使用自己的 GLB、标定值和工件，仿真节拍不代表厂商产能。

可直接下载[五份工作台 JSON、示例 DSL 和回执](../docs/development-plans/evidence/017/workcells.zip)。通过「文件 → 导入项目 JSON / 场景 JSON」选择对应的 `.scene.json`。工作台按摘要读取同一版 GLB。示例工艺单独存放，可用于对照重新生成的结果。

## 如何重建

在 `apps` 运行 `npm run build` 或 `npm run dev`。前置脚本先构建设备和内置场景目录，再运行 [build-workcells.py](../scripts/build-workcells.py)。仅修改本目录的配方时，可以单独运行 `npm run catalog:workcells`。在左下选 W01–W05 中任意一行，右侧核对订单，依次点击「仅规划」「生成并运行」。重置后可以改订单复验。

- W01 用三个已标定的独立型号建四个实例。两条带之间由机械臂搬运，因而没有伪造输送带接缝。
- W02–W05 以发布包作为已有设备组。构建器从静态几何及设备契约出发，移动指定 GLB 节点，更新定位、任务边界或参数，在 `public/workcells/` 发布新 ID 的独立装配。四组均不加载原场景的 `process.py`。工艺从各自的订单、点表和行动约束生成。
- 修改配方请改 [W01](W01.json)、[W02](W02.json)、[W03](W03.json)、[W04](W04.json)、[W05](W05.json)。派生目录可重建。重新标定后需要重新规划，不能沿用旧程序的验收值。

## 仿真结果

| 场景及装配实例数 | 工步 | 逻辑落点 | 路径段 | 物理步数 | 核验结果 |
| --- | ---: | ---: | ---: | ---: | --- |
| [W01 直角跨带 · 4](../docs/development-plans/evidence/017/screens/W01-plan.png) | 2 | 4 | 2 | 1,685 | 1 件，已释放且目标稳定支承 |
| [W02 分度焊接 · 5](../docs/development-plans/evidence/017/screens/W02-plan.png) | 5 | 10 | 5 | 6,740 | 3 件加工后送回供料小车 |
| [W03 跨列存取 · 9](../docs/development-plans/evidence/017/screens/W03-plan.png) | 4 | 16 | 8 | 14,596 | 3 箱先入后出，库存、预留清空 |
| [W04 交替车削 · 8](../docs/development-plans/evidence/017/screens/W04-plan.png) | 9 | 18 | 9 | 11,259 | 4 件，两机加工重叠 921 步 |
| [W05 混料拆分 · 9](../docs/development-plans/evidence/017/screens/W05-plan.png) | 6 | 23 | 17 | 29,578 | 24 件逐件交付，2 个空盘退出，双臂重叠 20,890 步 |

物理步长为 1/60 秒，工步数按有限循环展开前的计划计。相同位置的多个逻辑点可在工作台逐项查看。对照[模型组程序、点表、任务书与回执](../docs/development-plans/evidence/017/llm-evidence.zip)和[网页运行事件](../docs/development-plans/evidence/017/browser-evidence.zip)时，请以各组的程序摘要和运行 ID 区分会话。

### 更改订单后重新执行

[复验记录](../docs/development-plans/evidence/017/alternate-orders.json)保留了各次订单、修订、目标和结果。下列三份有效订单也已放入压缩包相应工位的 `alternate-order.json`，可在右栏使用「导入订单」复算。

| 工位 | 改动 | 实测 |
| --- | --- | --- |
| W01 | 出料带移至 X = 4 m | 求点报告机械臂不可达，未调用生成器 |
| W02 | 焊接任务减少为 1 件 | 2,248 步交付 1 件 |
| W03 | 仅用自然语言指定第二列第三至第一层 | 顺序变为 slot7、slot6、slot5，15,216 步完成三箱存取 |
| W04 | 订单指定第一台优先，装配仍规定第二台优先 | 要求澄清派工顺序，未生成新程序 |
| W05 | 减至 1 盘 | 14,719 步交付 12 件及 1 个空盘 |

## 调研依据与改编

### W01 直角跨带转运

[ABB 与 BMW Steyr 发动机厂的连杆转运案例](https://new.abb.com/news/detail/97634/cstmr-engine-plant-uses-abbs-collaborative-robot-to-improve-quality-and-avoid-stoppages)描述了加工站之间的机械臂转运。这里用 UR10、两条 Conveyor_aankws 和 1 kg 的发动机缸体。出料带相对进料带旋转 90°，目标位于出料带中心。[九种候选位置的回放](../docs/development-plans/evidence/017/adjustments.json)中，有两种布局通过了完整取放。选用 X06，工作台在第 112 步看见带尾到位，第 478 步确认抓持，第 1,296 步确认释放和稳定支承，随后退回并完成验收。

### W02 侧向分度焊接

[KUKA 与 ENKO Staudinger 的焊接单元](https://www.kuka.com/en-hu/industries/loesungsdatenbank/2016/07/solution-robotics-enko-staudinger)采用人工上件和机器人焊接。本例保留人员撤离、工装持件、分度和焊枪退回等互锁，用现有单臂代替双臂。供料车与工件沿 X、Z 各平移 −0.18、+0.16 m，转台工位为 0°、30°、90°，加工位置为 90°。三件分别核对加工工具、工件接口及回到 F1.work 的回执。

### W03 跨列周转箱存取

[Daifuku 的 MPM 零件自动仓储案例](https://www.daifuku.com/solution/casestudy/case020/)将零件周转箱、自动存取和输送衔接起来。工作台沿 X 将货架移出 0.14 m，订单指定 STORE.slot1、slot6、slot11。入库机构依次存入，出库机构再按原顺序取出。原 S06 四层订单仍保留为净空不足的反例。

### W04 双车床短批上下料

[Universal Robots 与 RCM Industries 的机床上下料案例](https://www.universal-robots.com/case-stories/rcm-industries/)采用单臂照料两台车床。本例调整两台机床位姿，把 MC1、MC2 加工周期设为 24 秒和 22 秒。[三轮工况调整](../docs/development-plans/evidence/017/adjustments.json)中，先给 MC1 上件时，M02 在第 2,194 步失去加工互锁。单独调整周期后仍在第 2,554 步触发同一故障。最终把首件改派 MC2，再交替装卸，保留原互锁判据，四件全部交付。仿真只覆盖上下料与加工占用，未建模实厂清洗和双主轴过程。

### W05 双出口混料拆分

[FANUC 与 GNC 的自动拆垛案例](https://www.fanucamerica.com/case-studies/unpacking-efficiency-gncs-automated-depalletization-success)提供双机器人处理托盘物料的参考。这里使用两台现有机械臂和两条分类输出带，向外移动 C3、C4 并把带速设为 0.24 m/s。每盘处理 6 件 A、6 件 B，A 送 C4.exit，B 送 C3.exit，空盘从 C2.exit 退出。验证包含物料身份、出口、实际搬运者、每盘单次停靠与末态资源释放。
