# 工作台整单仿真、六方法比较与三项消融

[实验设置](../../README.md) · [配对输入](../../dataset/workbench/README.md) · [工作台结果](../../results/workbench/README.md) · [自动生成 ST 与 OpenPLC 执行](../openplc/复现.md)

## 离线复核

在仓库根目录执行。需要 Python 3.10 或更高版本和项目现有的 18 个场景模型。下列命令只读已发布数据，不会启动仿真或安装依赖。

```powershell
python -B -X utf8 test/test1/algorithm/workbench/audit_release.py
python -B -X utf8 test/test1/algorithm/workbench/paper.py
```

- [audit_release.py](audit_release.py) 核对文件清单和 ZIP 成员，校验三个批次的源码锁、1,288 条运行记录与 480 份去重轨迹。按独立任务书重新评分，逐场比较 M0 与 M 的原始回执。
- [paper.py](paper.py) 核对表 2-10 的编译产物与 18 场原任务明细、配对输入差异和 456 个方法与输入组合，再从逐例判定重算表 2-12 和表 2-13。`--export` 只重写后两张表的 CSV。
- [claims.py](claims.py) 从轨迹提取放行、交付和故障时刻，核验 S05、S08 删除加工后的物理结果。图 2-16 的时序可追溯到 [case-evidence.json](../../results/workbench/case-evidence.json)。

## 重新运行仿真

在 Windows 上使用 Python 3.10 及以上版本、Node.js 22 和项目的 `apps/node_modules`。外部方法需要 [SMACH 与 py_trees](../../dataset/workbench/dependencies.json)。生成结果册需要 ReportLab 和微软雅黑字体。可将 `AC1_REPORT_PYTHON` 设为装有 ReportLab 的 Python 解释器路径。

从仓库根目录开始，在同一 PowerShell 窗口执行。首次安装需要网络。若已有匹配的本地依赖，可将 `deps` 放入新工作目录并去掉 `--install`。

```powershell
Set-Location test/test1/algorithm/workbench
$env:AC1_WORK = Join-Path (Get-Location) ('.work/run-' + [guid]::NewGuid())
$env:AC1_DEPS = Join-Path $env:AC1_WORK 'deps'
python -B -X utf8 dependencies.py --install
python -B -X utf8 freeze.py
python -B -X utf8 candidates.py
python -B -X utf8 baseline.py
node build.mjs replay

$focus = @('S01','S03','S05','S06','S08','S14')
$others = @('S02','S04','S07','S09','S10','S11','S12','S13','S15','S16','S17','S18')
$groups = @('B1','B2','B1+','B2+','M0','M','M-A1','M-A2','M-A3')
$cases = @('O','V1','V2','V3','D1','D2','D3','D4','F1','F2')
python -B -X utf8 run.py --batch confirmed --scenes $focus --methods $groups --cases $cases --workers 3
python -B -X utf8 run.py --batch all18 --scenes $others --methods M0 --cases O --workers 3
python -B -X utf8 run.py --batch completeM --scenes $others --methods M --cases O --workers 3
python -B -X utf8 publish.py
```

[run.py](run.py) 默认只执行 O，六场配对须显式传入十个用例键。程序按 `SCOPE` 缩小三个消融的受测输入。[publish.py](publish.py) 将新结果写入 `AC1_WORK/published`。归档保留原批次使用的工作台快照差异与各自的控制器版本。新仿真使用当前工作台源码，批次变化需分别报告。

可选回归测试包括 [手写验收单测](test_oracle.py)、[语义短例](micro.py)、[固定反馈测试](open_loop.py)和[验收反例生成器](audit_challenges.py)。除手写单测可单独运行外，其余使用上述工作目录中的源码或运行记录。它们不参与三批正式统计。
