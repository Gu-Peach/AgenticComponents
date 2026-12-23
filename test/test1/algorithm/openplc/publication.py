"""Generate tables and an evidence manifest from verified cold-start records."""
from collections import Counter
import re
import shutil
import sys

import numpy as np

from audit import DATA, PUBLIC, W, load, save, MAN, LOCK, CFG, stats, plain, digest, analyze, writetable
from generate import generate
from readout import markdown, result_rows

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
                  backend_input_changes={'program':0,'contract':0,'task':0,'device_files':0})
        packages.append(packs)
    save(out/'migration_manifest.json',dict(schema="acv4-migration/1",profile='OpenPLC v4.4.1, local native core',
        lock=digest(W/'lock.json'),versions=LOCK['tools'],runtime=load(DATA/'start.json'),
        shared_frontend_rejections=MAN['static'],packages=packages))
    writetable(out/'deployment.csv',[dict(case_id=p['case_id'],bundle=p['bundle'],lines=p['lines'],pou=p['pou_count'],
              fb=p['function_blocks'],**{k:p['tree_nodes'].get(k,0) for k in ['seq','par','repeat','invoke']},
              expanded_nodes=p['expanded_nodes'],structured=p['roots'].get('structured',0),opaque=p['roots'].get('opaque',0),
              manual_business_edits=p['manual_st_business_changes'],loaded=p['loaded_repetitions'],
              st=p['st_sha256'],binary=p['linked_sha256']) for p in packages])
    return {p['case_id']:p for p in packages}

def rollup(out,profiles,pairs,rates,packs):
    ss=[];rts=[];full=[]
    for r in rates:
        p=DATA/r['case_id']/('P'+str(r['rep']))
        scans=np.frombuffer(plain(p/'scan.gz'),'<i8').reshape(-1,5)
        ss.append((scans[:,2]-scans[:,1])/1e3)
        rts.append(np.frombuffer(plain(p/'wire.gz'),'<u4').reshape(-1,86)[:,1]/1e6)
        full.append(np.frombuffer(plain(p/'steps.gz'),'<u4')/1e6)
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

def mapping(out):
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


def publish(out=PUBLIC, partial=False):
    profiles,pairs,rates=analyze(out,partial)
    packs=manifest(out,profiles,not partial)
    mapping(out)
    writetable(out/'static-rejections.csv',[dict(case_id=k,**{a:v[a] for a in ['stage','error','generated','loaded']})for k,v in MAN['static'].items()])
    m=rollup(out,profiles,pairs,rates,packs)
    if not partial:
        markdown(out, result_rows(profiles, MAN["static"]))
    print('summary',m['semantic_pairs'],m['pairs'],m['ticks'],m['overruns'],m['scans'])
if __name__ == '__main__':
    if '--verify' in sys.argv:
        publish(W / 'recheck')
    elif '--partial' in sys.argv:
        publish(W / 'readout', partial=True)
    else:
        publish()
