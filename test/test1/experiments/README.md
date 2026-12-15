# 研究点一实验运行与复核

[实验报告](../results/2026-12-14/README.md) · [交互式结果](../results/2026-12-14/report.html) · [设计与验收口径](../研究点一实验设计.md) · [候选输入](../实验用例矩阵.json)

本目录只用于研究点一的离线实验。工作台运行代码、设备模型和发布场景保持原样。M 与三种消融在实验入口接入，打开工作台运行仍使用原实现 M0。

## 先从证据包复核

从仓库根目录运行以下命令。复核仅需 Python 3.10 及以上的标准库，不启动物理引擎，不需要 ROS、浏览器、ST 解释器或原始 GLB。

```powershell
python -B -X utf8 test/test1/experiments/audit_release.py
```

脚本校验文件摘要、归档完整性、批次和重复索引，然后用 ZIP 内的任务书、订单和测量账本重算每个组合的独立判据及配对关系。它不会导入或运行压缩包中的程序。复核评测脚本改动时，请使用对应版本。

从 [runs.csv](../results/2026-12-14/runs.csv) 选定批次、用例、方法和轮次，按 path 找到压缩包中的原始 JSON。例如解读 S08-D4 的完整方法 M，可在项目根目录执行下面的 Python 片段。

```python
import csv, gzip, json, zipfile
from pathlib import Path

root = Path("test/test1/results/2026-12-14")
with (root / "runs.csv").open(encoding="utf-8-sig", newline="") as src:
    row = next(x for x in csv.DictReader(src)
               if (x["batch"], x["case"], x["method"], x["repeat"]) == ("confirmed", "S08-D4", "M", "1"))
with zipfile.ZipFile(root / "evidence.zip") as z:
    run = json.loads(gzip.decompress(z.read(row["path"])))
print(run["control"]["guards"], run["world"]["tableMaterial"], run["world"]["delivered"])
```

### 批次含义

| 名称 | 纳入何种统计 |
| --- | --- |
| `confirmed` | 修订后 60 个输入的主方法、消融共 336 个组合，B1+ 和 B2+ 增强对照另 120 个。静态拒绝按一个构建结论记，其余每个输入三次独立尝试 |
| `all18` 与 `completeM` | 六个配对场景以外的 12 个原任务，分别运行 M0 和 M。配对六场直接使用 confirmed 中的 O |
| `extra` | B3-core 的两个场景与 ST 子任务，以及 S08 单件的四个配对控制器 |
| `transfer` | 控制器冻结后单独封存的四项新输入，无调参回填 |
| `post` | 变更任务结束后恢复原输入的 24 个回归试验 |
| `followup` | S16 运行期间两个模块发生改动，单独复核新版本。主结论沿用冻结版本 |
| `main` | 第一批 456 个组合，用于对照修订前后差异。其结果不重复进入主表 |
| 其他名称 | 开发、先导或仪器检查。特别是 survey 中的 18 场原始轨迹，用于核验接入边界是否改变控制行为 |

### 记录含义

- `events` 是按帧排序的三元组。physical 是物理驱动的原始反馈，injected 是控制器在该帧看到的完整替代反馈。没有替换时，控制器看到 physical 的原值。submit、cancel、state 记录请求及终态。帧内先读取物理回执再生成本帧请求。
- `frameHash` 在每次决策时累计帧号、反馈、注入、请求、资源和状态。leases 只保存资源状态变化。工作台会在停止时执行清理帧，不能直接把程序最后 tick 当成首个诊断时刻。
- `world`、`auxiliary`、`points` 记录世界末态、逐件物理回执和动作边界采样。S03 额外保留出带阶段各件的姿态采样数和最小朝下投影，S15 保留离站关节与持件，S16 保留到达时的膜体和成员坐标。
- `control` 保存放行依据、错配动作、控制器转换和注入信息。独立核验不会把控制器自报成功当作通过。原始记录没有保存所有 60 Hz 几何帧的完整副本。
- 检验阻断是否有效须同时看发出请求、设备实际效果和保持状态。仅因终验超时、设备报错或后继等待，不计为具名放行拦截。等待人工处置与全部驱动已确认停稳分别统计。

## 从工作台重新运行

发布时使用 Windows、Python 3.10.8、Node 22.14.0 和已有 apps/node_modules。具体包、时钟、版本与每场步数预算见[环境清单](../results/2026-12-14/environment.json)。机器上的 Open-Industry 为相邻仓库，只读使用其 ST 编译器。完整仿真耗时明显长于离线复核。绘制结果图另用 Matplotlib 和微软雅黑字体。生成六页结果册用 ReportLab。可通过 `AC1_CJK_FONT` 改用其他中文字体文件，通过 `AC1_REPORT_PYTHON` 指定装有 ReportLab 的解释器。

以下命令在仓库根目录执行，使用新工作目录。复现实验请固定依赖版本。若直接使用改动后的工作台，所得数据属于新批次。原批次的 `freeze.json` 保存输入摘要，`snapshot/` 保存当时的 AGV 模块及两个 S16 模块。对照历史版本时在独立签出中复原它们，不覆盖当前开发树。

```powershell
$lab = Join-Path (Get-Location) 'test/test1/experiments'
$env:AC1_WORK = Join-Path $lab ('.work/replay-' + [guid]::NewGuid())
$env:AC1_DEPS = Join-Path $env:AC1_WORK 'deps'
python -B -X utf8 "$lab/dependencies.py" --install
python -B -X utf8 "$lab/freeze.py"
python -B -X utf8 "$lab/candidates.py"
python -B -X utf8 "$lab/baseline.py"
node "$lab/build.mjs" replay2
python -B -X utf8 "$lab/test_oracle.py" -v
python -B -X utf8 "$lab/micro.py"
python -B -X utf8 "$lab/open_loop.py"
```

先以 S08 做短回放。命令可以重复执行，已有且哈希一致的记录会跳过。修改控制器后使用新的批次名。每个进程创建一个独立物理世界，避免通过节点状态和请求号串扰。

```powershell
python -B -X utf8 "$lab/run.py" --bundle replay2 --batch smoke --scenes S08 --methods B1 B2 M0 M M-A3 --cases O D4 --repetitions 1 --workers 2
```

执行完整矩阵时，框架、消融和配对范围由 [run.py](run.py) 限制。原始批次按变体类型分成两次命令并共用同一把锁。合并传参不会改变各单元输入，只会改变作业次序。建议按内存和可用算力设置并发。

```powershell
$focus = @('S01','S03','S05','S06','S08','S14')
$others = @('S02','S04','S07','S09','S10','S11','S12','S13','S15','S16','S17','S18')
$groups = @('B1','B2','M0','M','M-A1','M-A2','M-A3','B1+','B2+')
python -B -X utf8 "$lab/run.py" --bundle replay2 --batch all18 --scenes $others --workers 3
python -B -X utf8 "$lab/validation.py" whole --workers 3
python -B -X utf8 "$lab/run.py" --bundle replay2 --batch confirmed --scenes $focus --methods $groups --cases D1 D2 D3 D4 F1 F2 --workers 4
python -B -X utf8 "$lab/run.py" --bundle replay2 --batch confirmed --scenes $focus --methods $groups --cases O V1 V2 V3 --workers 4
python -B -X utf8 "$lab/validation.py" restore --workers 4
python -B -X utf8 "$lab/audit_challenges.py"
python -B -X utf8 "$lab/transfer.py" seal
python -B -X utf8 "$lab/transfer.py" run --workers 3
python -B -X utf8 "$lab/transfer.py" verify
```

补充试验使用 [SkiROS2 离线核心、手写 ST 与运行映射](extensions/README.md)。若相邻仓库位置不同，通过 `AC1_ST_HOME` 指到 Open-Industry 根目录。

```powershell
node "$lab/extensions/build.mjs"
python -B -X utf8 "$lab/extensions/run_extras.py" --batch extra --workers 2
python -B -X utf8 "$lab/summary_run.py"
```

`summary_run.py` 仅对本次实际完成的批次评分，不以旧结果填补空位。初次调试可运行 `collect.py` 生成临时表，产物写入工作目录，不能取代严格汇总。发布工具 [publish.py](publish.py) 专用于同时拥有首轮、修订、补采、回归及 S16 版本核验数据的原试验归档。它会检查全部预期条目，防止误发半成品。

## 对照边界

1. [候选生成](candidates.py)只在工作副本上按定位到的工步做编辑。O 和 V 的受理标准在运行前确定，D 与 F 锁定父任务书。A1 仅在实验进程中从冻结校验器派生[削弱版检查](binding.py)，保留基础类型和字段结构。
2. [回放入口](replay.ts)使用实际编译包检查、运行时编译器、装配器、驱动和 Jolt。B1、B2 用[手写配方](recipes.py)、[原始 Python 框架](actors.py)决定下一叶及汇合，不执行 M 的控制树。SMACH 并发结果在同步屏障处按车道顺序送入适配器，避免操作系统线程到达次序影响裁决。
3. [外部端口](external.ts)和原生调度器共用设备侧条件、资源仲裁类和最终互锁。命令生命周期和过程推进由各自实现。B1、B2 均有[显式字段与接口校验](baseline.py)。B1+、B2+ 再使用[独立手写放行逻辑](handguard.ts)。M 的[逐件义务与请求核对](guard.ts)不读取候选编号。
4. [故障注入](faults.ts)只替换输入反馈或发出取消，物理账本保持原样。四件 S06 的注入安排在常规净空失败之前。第一轮发现的外部控制器重复帧问题和 S14 故障触发偏早已经修复，初始文件放在证据包的 `initial-controller/` 中。
5. [独立验收](oracle.py)、[装配与批量判据](assemblies.py)、[诊断归属](evaluate.py)依次核验结果。E4 的维护项见 [analysis_tables.py](analysis_tables.py)。用例中的外部框架共享动作模板，各方法使用同一任务数据。未进行参与者计时，不以生成状态数或单次进程耗时替代工程人时。
