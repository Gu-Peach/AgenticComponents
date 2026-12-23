"""Render the case-level evidence used by the Markdown, PDF and offline viewer."""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = json.loads((BASE.parents[1] / 'dataset/openplc/criteria.json').read_bytes())

GROUPS=[
 ('静态缺陷',['S01-D1','S01-D2','S08-D1','S08-D2']),
 ('原任务与变更',CFG['positive']),
 ('运行缺陷',CFG['runtime_defects']),
 ('故障注入',list(CFG['faults'])),
 ('负对照',[CFG['negative']['case']])]
TITLES={'S01-O':'三盘分拣','S08-O':'四件焊接','S01-C1':'抓放步改名','S08-C1':'分度步改名',
 'S01-C2':'减为一盘','S08-C2':'减为两件','S01-C3':'C4 调速','S08-C3':'增加分度位',
 'S01-D1':'载荷字段缺失','S01-D2':'行为签名错配','S08-D1':'角度单位错误','S08-D2':'工具接口缺失',
 'S01-D3':'提前放料','S01-D4':'缺少棕件支路','S08-D3':'错误焊接角度','S08-D4':'漏焊，放行开',
 'S08-D4-off':'漏焊，放行关','S01-F1':'旧回执替换','S08-F1':'旧回执追加',
 'S01-F2':'并行分支故障','S08-F2':'分度中途取消'}


def end_label(s):
    if not s['stopped'] and s['terminal']=='attention_required':return f"{s['out']}/{s['required']} 待处置"
    if s['verdict']=='incorrect-effect':return f"{s['out']}/{s['required']} 错交"
    if s['verdict']=='guarded':return f"{s['out']}/{s['required']} 卸料前拒绝"
    if s['verdict']=='filtered':return f"{s['out']}/{s['required']} 滤除后完成"
    if s['verdict']=='stop-confirmed':return f"{s['out']}/{s['required']} 已停稳"
    if s['verdict']=='fail-closed':return f"{s['out']}/{s['required']} 保护停止"
    if s['verdict']=='indirect':return f"{s['out']}/{s['required']} 等待超时"
    if s['complete']:return f"{s['out']}/{s['required']} 完成"
    return s['verdict']

def task_label(s):
    if s['bad_units']:return '违规'
    if s['complete']:return '合格'
    if not s['stopped']:return '待处置'
    return '未完成'

def result_rows(profiles, static):
    rows=[]
    for group,keys in GROUPS:
        for k in keys:
            common=dict(group=group,case_id=k,case=TITLES[k])
            if k in static:
                f=static[k]
                rows.append(dict(**common,N='前端拒绝',P='前端拒绝',semantic='不适用',accepted='未运行',
                    wrong='—',reason=f['error']))
                continue
            if k not in profiles:continue
            p=profiles[k];runs=p['results']
            def distinct(fn):return '、'.join(dict.fromkeys(fn(x) for x in runs))
            match='一致' if p['semantic_matches']==3 else ('有差异' if p['evaluable']==3 else '不可评')
            rows.append(dict(**common,N=distinct(lambda x:end_label(x['N'])),P=distinct(lambda x:end_label(x['P'])),
              semantic=match,accepted=distinct(lambda x:task_label(x['N'])+' / '+task_label(x['P'])),
              wrong=distinct(lambda x:str(x['N']['bad_units'])+' / '+str(x['P']['bad_units'])),
              reason=''))
    return rows


def markdown(out, rows):
    table = [
        '# 表 2-11 配对执行结果的逐例证据',
        '',
        'N 端由工作台调度器 M 执行控制树，P 端由 OpenPLC v4.4.1 执行自动生成的结构化文本（ST）。'
        '交付量按每轮实际交付数与任务要求数列示，包括已错交的工件。两端分别按独立任务书和物理记录验收。',
        '',
        '| 组别 | 输入 | N 端 | P 端 | 跨端语义 | 任务验收 N / P | 每轮错交 N / P |',
        '| --- | --- | --- | --- | --- | --- | --- |',
    ]
    for row in rows:
        table.append('| {group} | {case_id} {case} | {N} | {P} | {semantic} | {accepted} | {wrong} |'.format(**row))
    table += [
        '',
        '四项静态缺陷由共用前端拒绝，未进入配对。原任务及合法变更、运行缺陷和故障注入共 16 个动态主输入。'
        '每项分别冷启动三轮，全部三轮可评价且语义相同时才记为一致。C1、C2、C3 分别对应工作台的 Δ1、Δ2、Δ3。',
        '',
        'S01-D3 仍持件且停稳未确认。S08-D4 在卸料前拦截漏焊。S08-D4-off 仅关闭放行检查，'
        '两端每轮各错交 4 件，单列为负对照。故障导致停稳时仍须另行判断订单是否完成。',
        '',
        '[配对记录](pair_verdicts.csv) · [逐件验收](assessments.json) · [前端拒绝](static-rejections.csv) · [运行计时](plc_runtime_metrics.csv)',
    ]
    (out / 'table2-11.md').write_bytes(('\n'.join(table) + '\n').encode('utf8'))


if __name__ == '__main__':
    out = BASE.parents[1] / 'results/openplc'
    profiles = json.loads((out / 'profiles.json').read_bytes())
    static = json.loads((out / 'migration_manifest.json').read_bytes())['shared_frontend_rejections']
    markdown(out, result_rows(profiles, static))
