# S14 · 双车床交替上下料

在工作台从场景库导入 S14，选择 **PLC → 准备候选仿真 → 运行**。示例订单含六件毛坯。第一件送第二台车床，第二件送第一台，此后按来料顺序交替。两台车床可同时加工，共用一台上下料机械臂。[工艺程序](process.py) · [任务书](task-spec.json)

| 环节 | 模型绑定 | 回放中的动作 |
| --- | --- | --- |
| 供料与送料 | `Feeder_01an`、`Conveyor_01Yn` | F1 以 2 秒为供料周期。入口有空位、且进料线在制品少于 3 件时送入下一件。C1 将各件送到取料点。 |
| 第二台 MC2 | `Process_Machine_-_ProLathe_#2_00hn`、`Spindle_00rn` | 接收 M01、M03、M05。 |
| 第一台 MC1 | `Process_Machine_-_ProLathe_00zn`、`Spindle_019n` | 接收 M02、M04、M06。 |
| 上下料与出线 | `Generic_3-Jaw_Gripper_01Qn`、`Conveyor_#3_00fn` | R1 对准工件抓取点，沿主轴装夹及取出，再将成品直立放到 C2。输送带在末端逐件交付。 |

装夹后，主轴持有工件，机械臂退出卡盘口才允许开始加工。两台车床各有自己的加工计时和完工回执。机械臂空闲时先取已完工件，如果正在搬运，完成当前动作后先取等待最久的成品。某台提前完工就可先卸料，毛坯的装机次序保持交替。[第一台装夹点](device/MC1.json) · [第二台装夹点](device/MC2.json)

毛坯采用 `Lathe_Comp_1_01bn`，两台车床的成品都采用 `Lathe_Comp_2_#2_01dn`。工件保留原身份，到加工完成时切换外观。候选周期设为每件 20 秒，主轴在一个周期内旋转四圈。卡盘使用固定约束，抓放按导入模型的 TCP 和候选关节参数求解。回放验证装夹、旋转、交接及交付。切削力和机械臂全连杆避碰尚待标定。[成品原型](device/Finished.json) · [物理回放记录](evidence/tending-replay.json)

在 `apps` 目录运行下列命令可复现六件交付、两台加工时长不同时的卸料顺序，以及加工途中停止的测试。

```powershell
python -B scripts/build-scene-catalog.py --scene S14
npm test -- tests/assembly/s14-machine-tending.test.ts
```
