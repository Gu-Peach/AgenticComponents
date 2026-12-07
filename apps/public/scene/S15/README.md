# S15 · 车顶架装配与双臂点焊

在工作台从场景库导入 S15，选择 **PLC → 准备候选仿真 → 运行**。示例订单使用进料轨道上的一副车身和料架最上层的一件车顶架。[工艺脚本](process.py) · [任务书](task-spec.json)

| 工步 | 设备和模型 | 完成判据 |
| --- | --- | --- |
| 车身停靠 | 轨道将带滑橇的车身 `sledge_00Jn` 送到 `Inline_Process_02an` 的绿色标记。 | 滑橇原点到达 `C2.dock`，车身停稳并保持轨道支承。 |
| 装车顶架 | R1 用 `SuctionGripper_03Un` 从 `RoofRack_#5_00bn` 上抓起 `Roof_00Gn`，转到车身的装配朝向并落座。 | 配合点对齐，车顶架释放后停稳且获得车身支承。两件合为一个刚体，R1 退回原位。 |
| 双臂点焊 | R2 对准靠进料端的 `infeed_seam`，R3 对准靠出料端的 `outfeed_seam`。 | 两台焊钳各自在指定焊点对准并停留 3 秒，记录实测位置和角度误差，随后各自退回。 |
| 总成出线 | 输送线将带车顶架的车身送到 `Sink_Process_00On`。 | 两处加工均有回执、三臂均已回位，整车才离开加工位。到出口停稳后交付一套总成。 |

车身和车顶架的配合位姿取自同一 GLB 中已经对齐的 `sledge_00cn` 和 `Roof_00Hn` 参考件。吸盘 TCP 取自 `TcpLink_03Vn`，两个候选焊点取自顶架靠机器人一侧的边缘，并与参考车身的接缝几何核对。仿真采用简化支承面和虚拟吸附，按电极到位与停留验收点焊。实际焊接质量和全连杆避碰尚待标定。[车身装配属性](device/Shell.json) · [车顶架与焊钳接口](contract-overrides.json)

原始导出的两把焊钳各含两个变换矩阵无效的火花特效节点。场景清单保存原始模型与仿真模型的哈希。工作台加载 `.generated/Spotwelding BiW.glb`，该副本排除这四个装饰子树，保留设备、工件和工具的节点编号。需要复现时，在 `apps` 目录运行以下命令。[场景清单](scene.json)

```powershell
python -B scripts/prepare-door-model.py 'public/scene/S15/Spotwelding BiW/Spotwelding BiW.glb' --output 'public/scene/S15/.generated/Spotwelding BiW.glb'
python -B scripts/build-scene-catalog.py --scene S15
npm test -- tests/assembly/s15-roof.test.ts
```

逐步回执记录了每把焊钳的到位误差、两臂同时处在焊点的时间，以及总成输送期间的配合误差。回归测试另覆盖漏做一处点焊时禁止出线，以及 R1 吸住车顶架后中途停止。[物理回放记录](evidence/roof-replay.json)
