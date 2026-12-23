"""Generate tables and an evidence manifest from verified cold-start records."""
from audit import (BASE,EX,DATA,PUBLIC,W,load,save,MAN,LOCK,CFG,stats,plain,digest,signature,analyze,
                   writetable,dumps,evaluate,reference)
from generate import generate
from pathlib import Path
from collections import Counter,defaultdict
import statistics,sys,shutil,csv,re,json,gzip,hashlib,numpy as np

GROUPS=[
 ('静态缺陷',['S01-D1','S01-D2','S08-D1','S08-D2']),
 ('原任务与变更',CFG['positive']),
 ('运行缺陷',CFG['runtime_defects']),
 ('负对照',['S08-D4-off']),
 ('故障注入',list(CFG['faults']))]
TITLES={'S01-O':'三盘分拣','S08-O':'四件焊接','S01-C1':'抓放步改名','S08-C1':'分度步改名',
 'S01-C2':'减为一盘','S08-C2':'减为两件','S01-C3':'C4 调速','S08-C3':'增加分度位',
 'S01-D1':'载荷字段缺失','S01-D2':'行为签名错配','S08-D1':'角度单位错误','S08-D2':'工具接口缺失',
 'S01-D3':'提前放料','S01-D4':'缺少棕件支路','S08-D3':'错误焊接角度','S08-D4':'漏焊，放行开',
 'S08-D4-off':'漏焊，放行关','S01-F1':'旧回执替换','S08-F1':'旧回执追加',
 'S01-F2':'并行分支故障','S08-F2':'分度中途取消'}
def csvload(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def fmt(b):return '是' if b else '否'
def name(k):return k.replace('S08-D4-off','S08-D4')

def manifest(out,profiles,complete=True):
    packages=[]
    examples=load(W/'regeneration.json')
    for k,meta in MAN['packages'].items():
        pkg=W/'packs'/k;generate(pkg,5,True)
        ports=load(pkg/'ports.json');code=(pkg/'program.st').read_text('utf8')
        rel=out/'programs'/k
        rel.mkdir(exist_ok=True,parents=True)
        for filename in ['program.st','ports.json','obligations.json','node-map.json','binding-map.json']:
            shutil.copyfile(pkg/filename,rel/filename)
        kinds=Counter(re.findall(r'^(PROGRAM|FUNCTION|FUNCTION_BLOCK)\s+',code,re.M))
        build=load(pkg/'build.json')
        st=digest(pkg/'program.st')
        assert ports['st_sha256']==build['source_sha256']==st
        assert all(digest(pkg/f)==v[0]==v[1] for f,v in examples[k].items())
        measured=[r for key,profile in profiles.items() if profile['pkg']==k
                  for r in sorted((DATA/key).glob('P*/record.json'))]
        assert all(load(r)['binary']==build['binary_sha256'] and load(r)['program_sha256']==st for r in measured)
        expected=sum(3 for c in MAN['cases'] if c['pkg']==k)
        if complete:assert len(measured)==expected
        ref=MAN['packages'][k[:3]+'-O']['source']
        changed=[f for f,d in meta['source'].items() if ref.get(f)!=d]
        packs=dict(case_id=k,**meta,changed_from_original=changed,st_sha256=st,program_md5=build['md5'],
                  linked_sha256=build['binary_sha256'],binary_bytes=build['binary_bytes'],compiled=not build['warnings'],
                  loaded=len(measured)>0,loaded_repetitions=len(measured),expected_repetitions=expected,
                  lines=len(code.splitlines()),pou_count=sum(kinds.values()),function_blocks=kinds['FUNCTION_BLOCK'],
                  functions=kinds['FUNCTION'],programs=kinds['PROGRAM'],tree_nodes=ports['source_node_counts'],
                  expanded_nodes=ports['expanded_nodes'],roots=dict(Counter(p['source'] for p in ports['condition_roots'].values())),
                  bindings=dict(Counter(p['mode'] for p in ports['condition_roots'].values())),
                  manual_st_business_changes=0,independent_generation_sha256=examples[k],
                  backend_input_changes={'program':0,'contract':0,'task':0,'device_files':0},
                  source_code_and_setup='see implementation-cost.csv')
        packages.append(packs)
    save(out/'migration_manifest.json',dict(schema="acv4-migration/1",profile='OpenPLC v4.4.1, local native core',
        lock=digest(W/'lock.json'),versions=LOCK['tools'],runtime=load(DATA/'start.json'),
        shared_frontend_rejections=MAN['static'],packages=packages))
    writetable(out/'deployment.csv',[dict(case_id=p['case_id'],bundle=p['bundle'],lines=p['lines'],pou=p['pou_count'],
              fb=p['function_blocks'],**{k:p['tree_nodes'].get(k,0) for k in ['seq','par','repeat','invoke']},
              expanded_nodes=p['expanded_nodes'],structured=p['roots'].get('structured',0),opaque=p['roots'].get('opaque',0),
              manual_business_edits=p['manual_st_business_changes'],loaded=p['loaded_repetitions'],
              st=p['st_sha256'],binary=p['linked_sha256']) for p in packages])
    groups={'共用前端与规约':['stage.py','obligations.py','controllers.ts','assemble.mjs'],
            'N 端规约求值':['native.ts'],
            'ST 通用控制与条件编译':['generate.py','sorting.py','plc/control.st.in'],
            '信号适配与本机通信':['observations.ts','bridge.ts','plc/socket.mjs','plc/loopback.c'],
            'PLC 编译、部署与试验管理':['prepare.py','plc/compile.mjs','plc/runtime.py','plc/link.py','plc/core.py','plc/trial.py','plc/batch.py'],
            '前测与校准':['benchmark.py','plc/bench.py','pilot.py','freeze.py','checks/fixtures.py','checks/native.ts','checks/hardware.py']}
    writetable(out/'implementation-cost.csv',[dict(component=g,file=f,
         nonblank_lines=sum(bool(t.strip()) for t in (BASE/f).read_text(encoding='utf8').splitlines()),sha256=digest(BASE/f))
         for g,files in groups.items() for f in files])
    return {p['case_id']:p for p in packages}

def ppr(out,packs,profiles,complete):
    details=csvload(BASE.parents[1]/'dataset/openplc/changes-ppr.csv')
    archive=BASE.parents[1]/'results/workbench'
    base={r['id']:r for r in csvload(archive/'changes.csv')}
    extra=csvload(archive/'transfer.csv')
    assert sum(int(r['ok']) for r in base.values())==72 and len(extra)==16 and all(r['consistent']=='True' for r in extra)
    assert len(details)==22
    bycategory=defaultdict(list)
    for r in details:
        files=[p.split('/',1)[-1] for p in r['files'].split(' | ')]
        key=r['paper_case_id']
        tested=key in packs
        if tested:assert sorted(packs[key]['changed_from_original'])==sorted(files),(key,files,packs[key]['changed_from_original'])
        r.update(devices=sum(f.startswith('device/') for f in files),contracts=sum(f.startswith('contracts/') for f in files),
                 process=int('process.py'in files),task=int('task-spec.json'in files),plc_covered=tested,
                 st_manual_edits=0 if tested else '',prior_ok=int(base[r['case_id']]['ok']) if r['batch']=='E4'
                      else sum(1 for z in extra if z['scene']==key[:3] and z['consistent']=='True'))
        assert r['prior_ok']==4
        if tested and key in profiles:
            r.update(paired_legal=sum(x['N']['complete'] and x['P']['complete'] for x in profiles[key]['results']))
        else:r.update(paired_legal='')
        bycategory[r['category']].append(r)
    writetable(out/'ppr-details.csv',details)
    all_paths=set(f for r in details for f in r['files'].split(' | '))
    assert sum(int(r['file_touches']) for r in details)==31 and len(all_paths)==17
    assert all(sum(r[f] for r in details)==v for f,v in [('devices',7),('process',16),('task',8),('contracts',0)])
    grouped=[]
    for cat in ['资源','标识对照','工艺','产品侧订单','工艺与资源']:
        records=bycategory[cat]
        tested=[r for r in records if r['plc_covered']]
        grouped.append(dict(category=cat,count=len(records),cases='、'.join(r['paper_case_id'] for r in records),
           devices=sum(r['devices'] for r in records),contracts=0,adapter=0,process=sum(r['process'] for r in records),
           task=sum(r['task'] for r in records),st_manual_edits=0 if tested else '',old_ok=sum(r['prior_ok'] for r in records),
           plc_inputs=len(tested),plc_cases='、'.join(r['paper_case_id'] for r in tested),
           paired_legal=sum(int(r['paired_legal'] or 0)for r in tested)))
    writetable(out/'ppr-groups.csv',grouped)
    return grouped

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

def result_rows(profiles):
    rows=[]
    for group,keys in GROUPS:
        for k in keys:
            common=dict(group=group,case_id=k,case=TITLES[k])
            if k in MAN['static']:
                f=MAN['static'][k]
                rows.append(dict(**common,deployed='无下发',N='前端拒绝',P='前端拒绝',semantic='不适用',accepted='未运行',
                    wrong='—',repeats='—',reason=f['error']))
                continue
            if k not in profiles:continue
            p=profiles[k];runs=p['results'];r=runs[0]
            def distinct(fn):return '、'.join(dict.fromkeys(fn(x) for x in runs))
            match='一致' if p['semantic_matches']==3 else ('有差异' if p['evaluable']==3 else '不可评')
            rows.append(dict(**common,deployed='自动',N=distinct(lambda x:end_label(x['N'])),P=distinct(lambda x:end_label(x['P'])),
              semantic=match,accepted=distinct(lambda x:task_label(x['N'])+' / '+task_label(x['P'])),
              wrong=distinct(lambda x:str(x['N']['bad_units'])+' / '+str(x['P']['bad_units'])),
              repeats=str(p['repeat_pairs']['N'])+' / '+str(p['repeat_pairs']['P']),reason=str(r['N'].get('reason',''))))
    return rows


def rollup(out,profiles,pairs,rates,packs):
    ss=[];rts=[];full=[];fits=[];maxLag=0
    for r in rates:
        p=DATA/r['case_id']/('P'+str(r['rep']))
        scans=np.frombuffer(plain(p/'scan.gz'),'<i8').reshape(-1,5)
        ss.append((scans[:,2]-scans[:,1])/1e3)
        rts.append(np.frombuffer(plain(p/'wire.gz'),'<u4').reshape(-1,86)[:,1]/1e6)
        full.append(np.frombuffer(plain(p/'steps.gz'),'<u4')/1e6)
        fits.append((scans[1:,2]-scans[1:,3])/1e6)
    m=dict(scans=sum(len(a) for a in ss),frames=sum(map(len,rts)),ticks=sum(map(len,full)),
           cleanup_frames=sum(r['cleanup_frames'] for r in rates),valid_deadlines=sum(r['valid_deadlines'] for r in rates),
           overruns=sum(r['overruns'] for r in rates),scan_exceeds_period=sum(r['scan_exceeds_period'] for r in rates),
           dispatch_gaps=sum(r['dispatch_gaps'] for r in rates),runs_with_skips=sum(r['dispatcher_warning'] for r in rates),
           response_overruns=sum(r['response_overruns'] for r in rates),
           runtime_errors=sum(r['protocol_errors']+r['roundtrip_timeouts'] for r in rates),
           scan_us=stats(np.concatenate(ss)),frame_rtt_ms=stats(np.concatenate(rts)),step_ms=stats(np.concatenate(full)),
           p_wall_s=sum(r['wall_seconds'] for r in rates))
    valid=[k for k in profiles if profiles[k]['evaluable']==3]
    main=[k for k in profiles if profiles[k]['cohort']=='paired']
    legal=[k for k in CFG['positive'] if k in profiles]
    def every(k,fn):return all(fn(p[b]) for p in profiles[k]['results'] for b in 'NP')
    m.update(main_inputs=len(main),main_equal=sum(profiles[k]['semantic_matches']==3 for k in main),
        complete_cases=sum(every(k,lambda x:x['complete'] and x['bad_units']==0) for k in legal),
        valid_profiles=len(valid),strict_pairs=sum(x['strict_match'] for x in pairs),pairs=len(pairs),
        repeated={b:sum(p['repeat_pairs'][b] for p in profiles.values()) for b in 'NP'},
        n_ticks=sum(r['N_ticks'] for r in pairs),p_ticks=sum(r['P_ticks'] for r in pairs),
        semantic_pairs=sum(x['semantic_match'] for x in pairs),loaded_packages=sum(p['loaded'] for p in packs.values()),
        generated_lines=sum(p['lines'] for p in packs.values()),calls=sum(p['tree_nodes']['invoke'] for p in packs.values()),
        source_nodes=sum(sum(p['tree_nodes'].values()) for p in packs.values()),expanded_nodes=sum(p['expanded_nodes'] for p in packs.values()),
        incorrect_main=sum(v[b]['bad_units'] for k in main for v in profiles[k]['results'] for b in 'NP'),
        negative_wrong=sum(v[b]['bad_units'] for k in profiles if k not in main for v in profiles[k]['results'] for b in 'NP'),
        fault_consistent=sum(every(k,lambda x:x['injection_count']==1 and x['verdict']==CFG['faults'][k] and x['bad_units']==0)
                            for k in CFG['faults'] if k in profiles),
        stages={t:dict(inputs=sum(p['stage']==t for p in profiles.values()),runs=2*sum(r['stage']==t for r in pairs),
             pairs=sum(r['stage']==t and r['semantic_match'] for r in pairs),
             ticks_P=sum(r['P_ticks'] for r in pairs if r['stage']==t),
             scans=sum(r['scans'] for r in rates if profiles[r['case_id']]['stage']==t)) for t in CFG['tiers']})
    save(out/'summary.json',m)
    return m

def mapping(out,packs):
    # Pose- and contract-specific ownership is reported separately from the generated control tree.
    details=[]
    for key in ['S01-O','S08-O']:
        bindings=load(out/'programs'/key/'binding-map.json')
        for root,b in bindings.items():
            kinds=Counter(k['kind'] for k in b['bindings'].values())
            details.append(dict(package=key,condition=root,phase=b['phase'],origin=b['source'],placement=b['mode'],
                reference_count=len(b['bindings']),control=sum(kinds[k] for k in ['request','authorization']),
                observations=kinds['observation'],signals=kinds['signal'],parameters=kinds['profile']+kinds['parameter'],
                st=b.get('expression',b.get('policy',''))))
    writetable(out/'condition-ownership.csv',details)
    summary=[]
    for k in ['S01-C1','S01-C2','S01-C3','S08-C1','S08-C2','S08-C3']:
        p=packs[k];base=packs[k[:3]+'-O']
        summary.append(dict(case_id=k,changed_files=' | '.join(p['changed_from_original']),
            changed_tree=base['tree']!=p['tree'],changed_obligations=base['order_contract']!=p['order_contract'],
            identical_contracts=all(h==base['source'].get(f) for f,h in p['source'].items() if f.startswith('contracts/')),
            hand_edits=p['manual_st_business_changes'],source_model_changes_on_backend_swap=sum(p['backend_input_changes'].values())))
    writetable(out/'variant-delta.csv',summary)

def markdown(out,rows,groups,profiles,packs,m):
    def table(headers,values):
        return '\n'.join('| '+' | '.join(str(z) for z in row)+' |' for row in [headers,['---']*len(headers),*values])
    # Source file touches and total complete sub-tasks are distinct dimensions.
    labels={'工艺':'工艺逻辑','资源':'资源参数','产品侧订单':'产品订单','标识对照':'工步改名','工艺与资源':'工艺与资源'}
    x=[]
    for r in groups:
        tested=r['plc_inputs']
        x.append([labels[r['category']],r['count'],r['plc_cases'] or 'S05-C3（仅 E4）',
                  f"{r['devices']} / 0 / 0",r['process'],r['task'],'0' if tested else '未测',
                  f"{r['old_ok']}/{r['count']*4}", f"{r['paired_legal']}/{tested*3}" if tested else '未测'])
    x.append(['后端切换','12 包','N 与 P 复用相同输入','0 / 0 / 0',0,0,0,'—',
              f"{m['semantic_pairs']}/{m['pairs']} 语义一致"])
    doc='# 表 2-14　PPR 变更与切换执行后端的影响范围\n\n'
    doc+=table(['变更类别','项数','本次涉及用例','设备参数 / 契约 / 适配器','工艺源码','任务书','ST 人工业务修改','原闭环通过','本次双端均完成（对）'],x)
    doc+="""

设备、程序与任务书列按文件修改次数统计。E4 的 18 项加冻结后 4 项合计 22 项，触及文件 31 次，涉及 17 个相对路径。原有 88 次核验来自四种方法。8 次缩减订单都同时调整了工艺文件中的订单头和任务书。标识对照只改名。S08-C3 增加中间工位并修改转台配置，归入混合类。

本轮 S01 与 S08 的 C1–C3 是这 22 项中的 6 项，各在两端重复三轮。其余 16 项的 ST 修改量没有实测。后端切换行按 12 个可执行包做文件摘要和重新生成检查，配对分母包含负对照。公共代码、通信与适配器的首次开发成本另见[接入清单](implementation-cost.csv)。

[逐项证据](ppr-details.csv) · [六项变更的摘要差异](variant-delta.csv) · [编译与部署清单](deployment.csv)
"""
    (out/'table2-14.md').write_bytes((doc.strip()+'\n').encode())
    y=[]
    for r in rows:y.append([r['group'],name(r['case_id'])+' '+r['case'],r['deployed'],r['N'],r['P'],
                            r['semantic'],r['accepted'],r['wrong'],r['repeats']])
    doc='# 表 2-15　工作台与 OpenPLC 逐例配对及独立验收\n\n'
    doc+=table(['组别','输入','部署','N 端','P 端','语义','任务验收 N / P','每轮错交 N / P','重复一致 N / P'],y)
    doc+="""

N 为工作台原生调度器 M，P 为工艺树自动生成 ST 后在 OpenPLC v4.4.1 上运行。4 项静态拒绝各由共用前端核验一次。每个动态配置每端独立冷启动三轮。重复一致列分别给出每端三组两两比较中一致的组数。交付数包含已发生的错误交付，合格与否由离线裁判独立核验。

- S01 原包 40 个结构化条件根由 ST 组合求值。S08 原包 12 个原生复合条件拆为带质量信息的物理观测与 PLC 控制判断。删支路或删工步后按实际引用数统计。
- S01-D3 的等待超时阻止了后续动作，物理停稳未获确认。S01-D4 的阻断来自本地前置条件。S08-D3 在错误角度等待超时。S08-D4 开启放行时在第一件卸料请求发出前主动阻断。
- S08-D4 关闭放行后，两端每轮各错交 4 件并被拒收。该组只作负对照，不并入 16 项主输入。F2 的处置目标是确认停稳，完整交付要求仍独立显示。

[三轮明细](pair_verdicts.csv) · [逐件判断](assessments.json) · [静态拒绝](static-rejections.csv) · [运行指标](plc_runtime_metrics.csv)
"""
    (out/'table2-15.md').write_bytes((doc.strip()+'\n').encode())

def publish(partial=False):
    out=W/'readout' if partial else PUBLIC
    profiles,pairs,rates=analyze(out,partial)
    packs=manifest(out,profiles,not partial)
    groups=ppr(out,packs,profiles,not partial)
    mapping(out,packs)
    rows=result_rows(profiles)
    writetable(out/'case-summary.csv',rows)
    writetable(out/'static-rejections.csv',[dict(case_id=k,**{a:v[a] for a in ['stage','error','generated','loaded']})for k,v in MAN['static'].items()])
    m=rollup(out,profiles,pairs,rates,packs)
    markdown(out,rows,groups,profiles,packs,m)
    print('summary',m['semantic_pairs'],m['pairs'],m['ticks'],m['overruns'],m['scans'])
if __name__=='__main__':publish('--partial'in sys.argv)
