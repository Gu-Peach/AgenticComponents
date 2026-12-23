# 工作台、对照控制器与消融

[阶段说明](../../README.md) · [配对输入](../../dataset/workbench/实验用例矩阵.json) · [实测结果](../../results/workbench/README.md) · [图 2-20 补充对照](extensions/README.md)

## 只读复算

在仓库根目录执行。以下检查不需要 Node、框架安装或历史临时目录。

```powershell
python -B -X utf8 test/test1/algorithm/workbench/audit_release.py
python -B -X utf8 test/test1/algorithm/workbench/test_oracle.py -v
python -B -X utf8 test/test1/algorithm/workbench/paper.py
```

审计从 [evidence.zip](../../results/workbench/evidence.zip) 读取已封存记录。`paper.py` 另核对 18 个共享模型、输入文件与 60 个候选的改动，重算签名复用和负对照。`paper.py --export` 会重写五份汇总表。

## 新建实验工作目录

环境包括 Windows、Python 3.10、Node.js 22、项目的 `apps/node_modules`。原程序按 60 Hz 的固定步长驱动 Jolt。完整重跑还需 [依赖清单](../../dataset/workbench/dependencies.json) 中的 SMACH、py_trees、SkiROS2 与 Open-Industry。前两种外部控制器共用手写配方。SkiROS2 只加载离线核心。手写 ST 使用 Open-Industry 的软件解释器，默认寻找同级仓库，可用 `AC1_ST_HOME` 指定位置。

以下命令共享同一个新工作目录，使用同一 PowerShell 窗口。首次安装依赖需要网络。如果本地已有匹配的依赖，可在工作目录中放入已固定的 `deps` 和 `skiros`，再运行不带 `--install` 的 `dependencies.py`。

```powershell
Set-Location test/test1/algorithm/workbench
$env:AC1_WORK = Join-Path (Get-Location) ('.work/run-' + [guid]::NewGuid())
$env:AC1_DEPS = Join-Path $env:AC1_WORK 'deps'
python -B -X utf8 dependencies.py --install
python -B -X utf8 freeze.py
python -B -X utf8 candidates.py
python -B -X utf8 baseline.py
node build.mjs replay
python -B -X utf8 micro.py
python -B -X utf8 open_loop.py
python -B -X utf8 test_oracle.py -v
```

## 五个批次

```powershell
$focus = @('S01','S03','S05','S06','S08','S14')
$others = @('S02','S04','S07','S09','S10','S11','S12','S13','S15','S16','S17','S18')
$groups = @('B1','B2','M0','M','M-A1','M-A2','M-A3','B1+','B2+')
python -B -X utf8 run.py --batch confirmed --scenes $focus --methods $groups --workers 3
python -B -X utf8 run.py --batch all18 --scenes $others --methods M0 --cases O --workers 3
python -B -X utf8 run.py --batch completeM --scenes $others --methods M --cases O --workers 3
python -B -X utf8 audit_challenges.py
python -B -X utf8 transfer.py seal
python -B -X utf8 transfer.py run --workers 3
python -B -X utf8 transfer.py verify
node extensions/build.mjs
python -B -X utf8 extensions/run_extras.py --batch extra --workers 3
python -B -X utf8 publish.py
```

[发布脚本](publish.py) 默认写入 `AC1_WORK/published`，保留原始发布目录。生成图表需要 Matplotlib，制作 PDF 另用 ReportLab 和微软雅黑字体，可通过 `AC1_REPORT_PYTHON` 指定 PDF 解释器。重新运行使用当前工作台源码。原始批次程序代码的差异见归档中的 `snapshot/`、`harness/` 与各批次的摘要。

整理后重新执行过 S08 的 O、D4 与五种方法的 10 份记录，均与归档一致。图 2-20 的 70 条运行或拒绝记录也已核对。新版采集器对其中 27 份记录增加了 `firstFault` 字段。SkiROS2 的 S03-F2 原档将第 817 步的取消记为最早事件，新诊断字段在第 2,617 步记录停稳观察超时，间隔 1,800 步。原始反馈、资源、物理结果及独立验收均不变。论文表格保留原始记录。
