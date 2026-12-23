
"""Self-contained evidence navigator. No network, no app state and no writes from the browser."""
from pathlib import Path
import json,csv,re
BASE=Path(__file__).resolve().parent
R=BASE.parents[1]/'results/openplc'
def read(p):return json.loads((R/p).read_text('utf8'))
def records(p):
    with (R/p).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def summary():
    out=dict(summary=read('summary.json'),cases=records('case-summary.csv'),packages={},profiles={},
             timings=records('plc_runtime_metrics.csv'),pairs=records('pair_verdicts.csv'))
    mig=read('migration_manifest.json')
    for k in mig['packages']:
        name=k['case_id'];folder=Path('programs')/name
        p=read(folder/'ports.json');m=read(folder/'node-map.json')
        states=[dict(id=n['state'],name=n['source'],parent=n['parent'],cmd=n['command'],resource=n['resources'])
                for n in m['states']]
        tree=[]
        for s,meta in m['source'].items():
            occurrences=[t for t in states if t['name']==s]
            i=occurrences[0];depth=0
            while i['parent']:
                i=states[i['parent']-1];depth+=1
            cmd=p['commands'][occurrences[0]['cmd']]
            a=(cmd['device']+'.'+cmd['behavior']) if cmd else ''
            tree.append(dict(name=s,kind=meta['kind'],line=meta['source']['line'],depth=depth,instances=len(occurrences),
                 state=occurrences[0]['id'],call=a,command=cmd,resources=occurrences[0]['resource']))
        st=(R/folder/'program.st').read_text(encoding='utf8')
        out['packages'][name]=dict(tree=tree,st=st,gate=read(folder/'obligations.json'),pou=k['pou_count'],
             lines=k['lines'],roots=sum(k['roots'].values()),source=k['bundle'],image=k['linked_sha256'],
             expanded=k['expanded_nodes'],origins={n['state']:n['source']for n in m['states']})
    profiles=read('profiles.json')
    for name,cfg in profiles.items():
        rec=cfg['results'][0]
        out['profiles'][name]=dict(metrics={bk:[rec[bk][k]for k in ['out','required','submitted','release_checks','ticks','bad_units']]
                                              for bk in 'NP'},pkg=cfg['pkg'],stage=cfg['stage'],events=[])
    timeline={}
    for bk in 'NP':
        with (R/f'trace_events_{bk}.jsonl').open(encoding='utf8') as stream:
            for line in stream:
                e=json.loads(line)
                if e['rep']!=1:continue
                key=e.pop('case_id');tick=e.pop('tick');e.pop('backend');e.pop('rep')
                s=json.dumps(e,ensure_ascii=False,sort_keys=True)
                target=timeline.setdefault(key,{})
                if s not in target:target[s]=dict(N=[],P=[])
                target[s][bk].append(tick)
    for k,ev in timeline.items():
        rows=out['profiles'][k]['events']
        for e,t in ev.items():
            a=json.loads(e)
            for i in range(max(map(len,t.values()))):
                rr=[t[b][i] if i<len(t[b]) else None for b in 'NP']
                rows.append([*rr,a['event'],a.get('device'),a.get('subject_id'),a.get('request'),
                   a.get('behavior'),a.get('angle'),a.get('target'),a.get('activation'),
                   a.get('status') or a.get('reason') or a.get('rule') or a.get('node') or
                   (a.get('details') or {}).get('kind') or a.get('end_tick') or ''])
        rows.sort(key=lambda r:min(n for n in r[:2] if n!=None))
    return out
def build():
    data=json.dumps(summary(),ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('&','\\u0026')
    s=(BASE/'viewer.html').read_text(encoding='utf8')
    assert s.count('@@AC_DATA@@')==1
    (R/'index.html').write_bytes(s.replace('@@AC_DATA@@',data).encode())
if __name__=='__main__':build()
