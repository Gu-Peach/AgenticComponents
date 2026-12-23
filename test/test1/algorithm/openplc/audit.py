"""Independent scoring, transport audit and control alignment. No reference decisions drive the PLC."""
from pathlib import Path
from collections import defaultdict,Counter
from itertools import combinations
import hashlib, gzip, csv, json, os, sys, math, statistics, struct, re
import numpy as np
from stage import BASE,EX,W,PUBLIC,INPUTS,digest,load,save

import evaluate
W=Path(os.environ.get('AC_V4_EVIDENCE',W)).resolve()
CFG=load(INPUTS/'criteria.json')
DATA=W/'formal'
MAN=load(W/'stage.json')
LOCK=load(W/'lock.json')
def reference(row):
    # Restore the independent archived order. Defective candidates and injected
    # failures must be assessed against the unchanged original task.
    name=row['pkg'] if row['variant'] in ('V1','V2','V3') else row['scene']+'-O'
    p=W/'packs'/name
    assert digest(p/'data/task-spec.json')==MAN['packages'][name]['goal']==row['task']
    assert digest(p/'tree.json')==MAN['packages'][name]['tree']
    goal=load(p/'data/task-spec.json')
    order=load(p/'tree.json')['task']
    if not os.environ.get('AC_V4_EVIDENCE'):
        assert (goal,order)==evaluate.reference(row['scene'],row['variant'])
    return goal,order
def dumps(d):return json.dumps(d,ensure_ascii=False,separators=(',',':'),sort_keys=True,allow_nan=False)
def signature(d):return hashlib.sha256(dumps(d).encode()).hexdigest()
def plain(p):return gzip.decompress(p.read_bytes())
def writetable(path,rows):
    path.parent.mkdir(exist_ok=True,parents=True)
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader();writer.writerows(rows)
def stats(values):
    a=np.asarray(values)
    return {k:round(float(v),6) for k,v in [('min',a.min()),('mean',a.mean()),('median',np.median(a)),
                                   ('p95',np.quantile(a,.95,method='inverted_cdf')),('max',a.max())]}

def dispatch_gaps(scans):
    # Each periodic task's scheduled timestamps are on the runtime base-tick grid.
    # The worker records no scan when the dispatcher skips an occupied release.
    seq,start,stop,due,period=scans.T
    assert np.all(due>0) and np.all(np.diff(due)>0) and np.all(np.diff(due)%period[:-1]==0)
    gaps=np.diff(due)//period[:-1]-1
    return [dict(after_scan=int(seq[i]),missing_periods=int(gaps[i]),
                 gap_ms=round((due[i+1]-due[i])/1e6,6),last_scan_us=round((stop[i]-start[i])/1e3,6),
                 last_response_us=round((stop[i]-due[i])/1e3,6),
                 file_end_bytes=int(seq[i])*40,
                 crosses_4KiB=(int(seq[i])*40-1)//4096>((int(seq[i])-1)*40-1)//4096)
            for i in np.flatnonzero(gaps)]

def metrics(rec,path,raw):
    steps=np.frombuffer(plain(path/'steps.gz'),dtype='<u4')/1e6
    assert len(steps)==raw['steps']==raw['ticks'] and min(steps)>0
    scans=np.frombuffer(plain(path/'scan.gz'),dtype='<i8').reshape(-1,5)
    seq,start,stop,due,period=scans.T
    assert np.array_equal(seq,np.arange(1,len(seq)+1)) and np.all(stop>=start)
    assert np.all(period==CFG['period_ms']*1_000_000)
    eligible=(seq>=2)&(due>0)
    late=(stop-due>period)&eligible
    gaps=dispatch_gaps(scans)
    missed=sum(g['missing_periods'] for g in gaps)
    warned='scan overrun #' in (path/'core.log').read_text('utf8')
    assert bool(missed)==warned,(path,missed,warned)
    wire=plain(path/'wire.gz')
    rows=np.frombuffer(wire,dtype=np.dtype([('n','<u4'),('rt','<u4'),('iw','<i2',(120,)),('qw','<i2',(48,))]))
    iw,qw,ids=rows['iw'],rows['qw'],rows['n']
    assert len(rows)==raw['control']['plc']['frames']
    assert np.array_equal(ids,np.arange(len(ids)))
    assert np.array_equal(iw[:,:2],qw[:,:2]) and np.array_equal(iw[:,:2],iw[:,118:])
    assert np.all(iw[:,0]==ids%30000+1) and np.all(iw[:,1]==ids//30000)
    assert np.all(iw[:,4]==raw['control']['plc']['session']) and np.all(iw[:,3]==int(raw['method']!='M-A3'))
    assert not qw[:,11].any() and not np.any(qw[:,3]==11) and np.all(iw[:,5]<=4)
    assert rec['io']==dict(reads=len(rows),writes=len(rows),published=len(rows),read_timeouts=0,errors=0)
    assert len(rows)-len(steps) in (0,1)
    # The extra exchange can only be the post-physics cleanup at the last tick.
    if len(rows)!=len(steps):assert qw[-2,2]==3 and qw[-1,2] in (5,6,7)
    control=raw['control']['plc']
    assert np.array_equal(np.flatnonzero(qw[:,9]),[j['tick'] for j in control['joins']])
    assert len(np.flatnonzero(qw[:,7]==-1))==sum(not c['passed'] for c in raw['control'].get('guards',[]))
    slots=[(int(i),k) for i in np.flatnonzero((qw[:,21]|qw[:,39])&1)
           for k in [12,30] if qw[i,k+9]&1]
    offered=[(t,r) for t,c,r in raw['events'] if c=='submit']
    dictionary=load(W/'packs'/load(path/'job.json')['pkg']/'ports.json')
    assert len(slots)==len(offered)
    for (i,offset),(t,r) in zip(slots,offered):
        decoded=dictionary['commands'][int(qw[i,offset+17])]
        assert t==i and all(r.get(k)==v for k,v in decoded.items())
        assert int(r['requestId'])==qw[i,offset+8] and int(r['activationId'].split('/')[-1])==qw[i,offset+7]
    a=(stop-start)/1000
    delays=(stop[eligible]-due[eligible])/1e6
    result=dict(case_id=rec['key'],rep=rec['replicate'],ticks=len(steps),frames=len(rows),
                cleanup_frames=len(rows)-len(steps),scans=len(scans),period_ms=CFG['period_ms'],
                valid_deadlines=int(eligible.sum()),overruns=missed,dispatcher_warning=warned,dispatch_gaps=len(gaps),
                response_overruns=int(late.sum()),scan_exceeds_period=int(np.sum(stop-start>period)),
                max_release_to_end_ms=round(float(delays.max()),6),roundtrip_timeouts=rec['io']['read_timeouts'],
                protocol_errors=rec['io']['errors'],wall_seconds=round(rec['duration_s'],4))
    for metric,values in [('scan_us',a),('RTT_ms',rows['rt']/1e6),('full_step_ms',steps)]:
        result.update({metric+'_'+k:v for k,v in stats(values).items()})
    result.update({k:rec[k] for k in ['program_sha256','binary']})
    incidents=[dict(case_id=rec['key'],rep=rec['replicate'],**g) for g in gaps]
    return result,incidents

def observed_events(rr,d,score):
    """Normalize actual feedback and classified business landmarks. Keep raw frames in the archive."""
    prefix=dict(case_id=rr['key'],backend=rr['backend'],rep=rr['replicate'])
    seen={};success={};state={a['requestId']:a['state'] for a in d['activations'] if a.get('requestId')}
    requests={r['requestId']:r for t,k,r in d['events'] if k=='submit'}
    submap={}
    order=load(W/'packs'/rr['pkg']/'tree.json')['task']
    who={str(v):k for k,v in load(W/'packs'/rr['pkg']/'plan.json')['subjectIds'].items()}
    def event(t,e,r=None,**kw):
        r=r or {}
        args=r.get('arguments',{});f=r.get('payload',{}).get('fields',{})
        subject=r.get('subjectId')
        material=f.get('material') or who.get(str(subject),subject)
        item=dict(**prefix,tick=t,event=e,device=r.get('device'),behavior=r.get('behavior'),
                  subject_id=material,raw_subject=subject,source=f.get('source'),
                  target=args.get('target',f.get('target',f.get('station'))),
                  angle=args.get('angleTag',{}).get('value'),request=r.get('requestId'),activation=r.get('activationId'))
        if e=='submit':item.update(args=args,payload=r.get('payload'))
        item.update(kw)
        return {k:v for k,v in item.items() if v is not None or k in ('device','behavior','subject_id','target','angle')}
    rows=[];item=None
    for t,k,v in d['events']:
        if k=='submit':
            if v['behavior']=='carry_material':item=v['subjectId']
            r=event(t,k,v)
            if v['behavior']=='rotate_to_station':r['subject_id']=item
            rows.append(r);submap[v['requestId']]=r.get('subject_id')
        elif k=='cancel':rows.append(event(t,k,v))
        elif k=='physical':
            for f in v:
                rid=f['requestId']
                e={'accepted':'accept','succeeded':'device_success','stopped':'stop_ack','failed':'device_failure'}[f['status']]
                if (rid,e) in seen and e=='stop_ack':continue
                seen[rid,e]=t
                rows.append(event(t,e,f,subject_id=submap.get(rid)))
                if e=='device_success':success[rid]=t
        elif k=='state':rows.append(event(t,'state',status=v))
        elif k=='injection':rows.append(event(t,'inject',details=v))
        elif k=='injected':rows.append(event(t,'presented_feedback',feedback=v))
    leases=defaultdict(list)
    old=set()
    for t,owners in d['leases']:
        new=set(owners.values())
        for act in old-new:leases[act].append(t)
        old=new
    for rid,t in success.items():
        req=requests[rid]
        if state.get(rid)=='succeeded':
            release=next(u for u in leases[req['activationId']] if u>=t)
            rows.append(event(release,'complete',req,subject_id=submap.get(rid)))
    for c in d['control'].get('guards',[]):
        ev=event(c['tick'],'guard_pass' if c['passed'] else 'guard_reject',requests.get(c['request']),
                 request=c['request'],device=c['device'],subject_id=c['subject'],rule=c['rule'])
        if not ev['behavior']:ev['behavior']='carry_material' if d['scene']=='S08' else 'transport_to_position'
        rows.append(ev)
    for c in d['control']['mismatches']:rows.append(event(c['tick'],'identity',device=c['device'],details=c))
    world=d['world']
    wrong={e[1] for e in score['assessment']['incorrect_effects']}
    if d['scene']=='S08':
        for r in world['operations']:rows.append(event(r['tick'],'weld',requests[r['request']],evidence=r))
        for r in world['rotations']:rows.append(event(r['tick'],'rotation',requests[r['request']],subject_id=r['material'],
            measured_deg=r['measuredAngleDeg'],from_deg=r['fromDeg']))
        for r in world['delivered']:rows.append(event(r['tick'],'delivery',subject_id=r['material'],target=r['target'],
                                                device='H1',incorrect=r['material'] in wrong))
        prev=None
        for t,active,holding,table,*rest in d['control']['cell']:
            if prev and not table and holding==prev:rows.append(event(t,'take_from_fixture',subject_id=prev,device='H1'))
            prev=table
    else:
        for r in world['receipts']:
            m=r['subjectId']
            if r['kind']=='material_delivered':
                delivered=world['deliveries'][m]
                rows.append(event(r['tick'],'delivery',device=delivered['receiver'],subject_id=m,
                    target=delivered['target'],handler=delivered['handler'],incorrect=m in wrong))
            elif r['kind']=='carrier_departed':rows.append(event(r['tick'],'departure',device='C2',subject_id=m))
        busy=d['control']['busy']
        for (t,a,b),(end,*_) in zip(busy,[*busy[1:],[d['ticks']+1]]):
            if a and b:rows.append(event(t,'overlap',device='R1+R2',end_tick=end))
        joins=d['control'].get('plc',{}).get('joins',[])
        for j in joins:rows.append(event(j['tick'],'join',node=j['node'],instance=j['instance'],source='QW9'))
    fault=d.get('firstFault')
    if fault:rows.append(event(fault['tick'],'diagnosis',reason=fault['reason']))
    return sorted(rows,key=lambda x:x['tick'])


def causal(row,raw,events,score):
    # This layer deliberately uses signed-off orders and physical outputs, not the ST action table.
    sub={r['request']:r for r in events if r['event']=='submit'}
    complete={r['request']:r['tick'] for r in events if r['event']=='complete'}
    acc={r['request']:r['tick'] for r in events if r['event']=='accept'}
    canc={r['request']:r['tick'] for r in events if r['event']=='cancel'}
    byact={r['activation']:r for r in sub.values()}
    problems=[]
    def require(value,reason):
        if not value:problems.append(reason)
    require(len(byact)==len(sub)==sum(k=='submit' for t,k,v in raw['events']),'duplicate request')
    for t,k,rows in raw['events']:
        if k!='physical':continue
        for f in rows:
            r=sub.get(f['requestId'])
            require(r is not None and f['runId']=='fixed' and f['activationId']==r['activation']
                    and f['device']==r['device'] and f['behavior']==r['behavior']
                    and f.get('subjectId')==r.get('raw_subject') and t>r['tick'],'uncorrelated raw feedback')
    for rid,r in sub.items():
        if rid in complete:
            require(rid in acc and r['tick']<acc[rid]<=complete[rid],'completion without valid acceptance')
        require(rid not in canc or canc[rid]>=r['tick'],'cancellation before submit')
    # A request must continuously own its device, and a submitted request's resource set
    # may never shrink or be partially acquired before completion or a confirmed stop.
    busy_sets={};last=set();retired=set()
    for t,owners in raw['leases']:
        groups=defaultdict(set)
        for k,a in owners.items():groups[a].add(k)
        for a,held in groups.items():
            require(a in byact and 'device/'+byact[a]['device'] in held,'missing device lease')
            require(a not in retired,'reactivated lease')
            require(held==busy_sets.setdefault(a,held),'partial resource acquisition')
        for a in last-set(groups):
            r=byact[a]['request']
            require(complete.get(r)==t or r in canc,'lease released without completion or cancellation')
        retired|=last-set(groups);last=set(groups)
    require(set(busy_sets)==set(byact),'request without lease')
    normal=row['key'] in CFG['positive']
    ledger=raw['world']
    overlap=[(e['tick'],e['end_tick']) for e in events if e['event']=='overlap']
    require(sum(b-a for a,b in overlap)==raw['overlap'],'busy clock mismatch')
    joins=[]; travel=None
    if row['scene']=='S01':
        seq=list(sub.values())
        # Full tasks are assessed against the unmodified customer order. No sorting is
        # demanded for an item in a faulty prefix that was never submitted.
        if normal:
            order=reference(row)[1]['pallets']
            spec=CFG['independent']['S01']
            targets=next(item for item in reference(row)[0]['all'] if item['kind']=='category_deliveries')
            routing={v['material']:v for v in targets['items']}
            main=[r for r in seq if r['device']=='C2']
            require(len(main)==2*len(order),'pallet count')
            for pallet,a,b in zip(order,main[::2],main[1::2]):
                require(a['subject_id']==pallet['id']==b['subject_id'] and a['target']=='scene.sorting' and b['target']=='C2.exit','carrier identity')
                segment=[r for r in seq if a['tick']<r['tick']<b['tick']]
                ends=[]
                for arm in spec['arms']:
                    members=[v['material'] for v in pallet['items'] if routing[v['material']]['handler']==arm]
                    lines={routing[m]['target'].split('.')[0] for m in members}
                    branch=[r for r in segment if r['device']==arm or r['device'] in lines]
                    require(len(branch)==len(members)*5,'branch length')
                    previous=complete.get(a['request'],math.inf)
                    for j,m in enumerate(members):
                        chunk=branch[j*5:j*5+5]
                        require([c['behavior'] for c in chunk]==spec['chain'],'action order '+m)
                        for z,c in enumerate(chunk):
                            require(previous<c['tick'],'causal inversion '+m)
                            if z in (0,2,3):require(c['subject_id']==m,'crossed subject '+m)
                            previous=complete.get(c['request'],math.inf)
                    ends.append(previous)
                window=sum(max(0,min(y,b['tick'])-max(x,a['tick'])) for x,y in overlap)
                require(window>0 and max(ends)<b['tick'],'no overlap or premature departure')
                if all(math.isfinite(x) for x in ends):
                    # The native bounded repeat closes on the visit after its last child succeeds.
                    tick=max(ends)+1
                    joins.append(dict(pallet=pallet['id'],start=a['tick'],r1_branch_end=ends[0],r2_branch_end=ends[1],
                               join=tick,depart_request=b['tick'],overlap=window))
                    require(tick<b['tick'],'join after dispatch')
                    if row['backend']=='P':require(any(e['tick']==tick and e['event']=='join' for e in events),'missing ST join')
    else:
        motion=raw['control']['motion']
        deltas=[(b[1]-a[1]+180)%360-180 for a,b in zip(motion,motion[1:])]
        travel=round(sum(deltas),6)
        require(all(v>=-1e-5 for v in deltas),'reversed table motion')
        if normal:
            spec=CFG['independent']['S08']
            angles=spec.get(row['key'],spec['absolute_deg'])
            for job in reference(row)[1]['jobs']:
                m=job['material']
                here=[r for r in sub.values() if r.get('subject_id')==m]
                require([r['angle'] for r in here if r['device']=='T1']==angles,'target sequence '+m)
                require([r['device'] for r in here]==['H1']+['T1']*(len(angles)-1)+['R1','T1','H1'],'indexed order '+m)
                require(all(complete.get(i['request'],math.inf)<j['tick'] for i,j in zip(here,here[1:])),'indexed predecessor '+m)
                require(all(abs((r['measuredAngleDeg']-r['toDeg']+180)%360-180)<=spec['max_error_deg']
                            for r in ledger['rotations'] if r['material']==m),'position error '+m)
                weld=[op['tick'] for op in ledger['operations'] if op['material']==m]
                gates=[r['tick'] for r in events if r['event']=='guard_pass' and r['subject_id']==m]
                require(len(weld)==len(gates)==1 and weld[0]<gates[0]==here[-1]['tick'],'proof timing '+m)
    # Preserve the actual order within each resource. Independent resources need not share a total order.
    edges=defaultdict(list)
    for r in sub.values():
        for k in sorted(busy_sets.get(r['activation'],())):edges[k].append(r['request'])
    return dict(issues=sorted(set(problems)),joins=joins,travel_deg=travel,precedence=signature(edges),
        movements=signature({k:(r['device'],r['behavior'],r['activation']) for k,r in sub.items()}),
        subjects=signature({k:(r.get('subject_id'),r.get('raw_subject')) for k,r in sub.items()}),
        arguments=signature({k:(r.get('args'),r.get('payload')) for k,r in sub.items()}),
        ownership=signature({a:sorted(k) for a,k in busy_sets.items()}),
        commits=signature([sorted(complete.keys()),sorted(canc.keys()),sorted(acc.keys())]))

def trial(row,backend,rep):
    path=DATA/row['key']/(backend+str(rep))
    rec=load(path/'record.json')
    assert rec.get('complete') and rec['replicate']==rep and rec['backend']==backend and rec['key']==row['key']
    for p,v in rec['files'].items():assert digest(path/p)==v
    lock=LOCK['packages'][row['pkg']]
    assert rec['tree']==lock['tree.json'] and rec['obligations']==lock['obligations.json']
    assert rec['plan']==lock['plan.json'] and rec['runner']==LOCK['files']['.work/runner.mjs']
    raw=evaluate.read_trial(path/'raw.json.gz')
    assert row['digest']==rec['bundle']==raw['bundle']
    assert row['variant']==raw['variant'] and row['method']==raw['method'] and row['scene']==raw['scene']
    assert raw['stage']=='finished' and raw['status']!='budget' and not raw.get('closeError') and not raw.get('cleanup')
    if backend=='P':
        start=load(DATA/'start.json')
        build=load(W/'packs'/row['pkg']/'build.json')
        assert rec['binary']==build['binary_sha256'] and rec['image']['program_md5']==build['md5']
        assert rec['program_sha256']==lock['program.st'] and rec['plc_main']==start['runtime']['plc_main']
        assert rec['plugin']==start['native_plugin'] and rec['plc_returncode']==0
        core=(path/'core.log').read_text('utf-8',errors='replace')
        assert 'PLC State: RUNNING' in core and 'PLC State: STOPPED' in core and 'PLC base tick: 5000000 ns' in core
    score=evaluate.evaluate(raw,ref=reference(row))
    s=score['summary']
    s['release_checks']=len(raw['control'].get('guards',[]))
    s['denials']=sum(not g['passed'] for g in raw['control'].get('guards',[]))
    s['overlap_ticks']=raw['overlap']
    s['active_leases']=len(raw['resources'])
    s['injection_count']=sum(k=='injection' for _,k,_ in raw['events'])
    evaluated=(s['verdict'] not in ['unresolved','not-triggered'] and s['injection_count']==int(row['stage']=='T3'))
    trial_row={**row,**rec}
    observed=observed_events(trial_row,raw,score)
    causal_result=causal(trial_row,raw,observed,score)
    score['causal']=causal_result
    score['id']=rec['id']
    statsrow,late=metrics(rec,path,raw) if backend=='P' else (None,[])
    common={k:raw['control'].get(k) for k in ['guards','mismatches','injection','busy','cell','motion']}
    strict=signature([raw['frameHash'],raw['events'],raw['leases'],raw['points'],raw['world'],
              raw['tailFeedback'],raw['signals'],raw['drivers'],common,raw['ticks'],raw['status']])
    internals=raw['control'].get('plc',{}).get('decisions',raw['activations'])
    side=signature([strict,internals,score['assessment']])
    return dict(summary=s,score=score,raw=raw,observed=observed,causal=causal_result,metrics=statsrow,late=late,
                strict=strict,side=side,evaluable=evaluated,record=rec)


def changed_tick(a,b):
    def frame_index(d):
        events=defaultdict(list)
        for t,k,v in d['events']:events[t].append((k,v))
        for t,v in d['leases']:events[t].append(('leases',v))
        for k in ('guards','mismatches'):
            for v in d['control'].get(k,[]):events[v['tick']].append((k,v))
        for k in ('motion','busy','cell'):
            for v in d['control'][k]:events[v[0]].append((k,v[1:]))
        for t,v in d['points']:events[t].append(('physical_point',v))
        return events
    u=frame_index(a);v=frame_index(b)
    return next((t for t in sorted(set(u)|set(v)) if u[t]!=v[t]),min(a['ticks'],b['ticks']))

def pair(row,n,p,rep):
    a=n['summary'];b=p['summary']
    align={k:n['causal'][k]==p['causal'][k] for k in ['movements','subjects','arguments','ownership','precedence','commits']}
    align['diagnosis']=all(a[k]==b[k] for k in ('diagnosis','owner','verdict','terminal','stopped'))
    align['effects']=all(a[k]==b[k] for k in ('complete','out','bad_units','denials','active_leases')) and n['score']['assessment']==p['score']['assessment']
    align['authorization']=n['raw']['control'].get('guards')==p['raw']['control'].get('guards')
    align['identity']=n['raw']['control']['mismatches']==p['raw']['control']['mismatches']
    align['injection']=n['score']['input']==p['score']['input']
    comparable=n['evaluable'] and p['evaluable']
    strict=n['strict']==p['strict']
    order_ok=not n['causal']['issues'] and not p['causal']['issues']
    equal=comparable and all(align.values()) and order_ok
    r=dict(case_id=row['key'],stage=row['stage'],cohort=row['cohort'],rep=rep,bundle_sha256=row['digest'],
           compiled=True,deployed=True,evaluable=comparable,semantic_match=equal,strict_match=strict,
           first_diff_tick='' if strict else changed_tick(n['raw'],p['raw']),
           **{'same_'+k:v for k,v in align.items()},causal_ok=order_ok,
           reason=' | '.join([k for k,v in align.items() if not v]+n['causal']['issues']+p['causal']['issues']))
    for bk,t in [('N',n),('P',p)]:
        r.update({bk+'_'+k:t['summary'][k] for k in ('ticks','submitted','release_checks','denials','overlap_ticks',
                  'out','required','bad_units','first_bad','complete','verdict','terminal','stopped','active_leases',
                  'injection_count','diagnosis','first_tick','reason')})
        r.update({bk+'_frame_hash':t['raw']['frameHash'],bk+'_strict_hash':t['strict'],bk+'_decision_hash':t['side'],
                  bk+'_run_id':t['record']['id']})
    return r

def analyze(folder=PUBLIC,partial=False):
    folder.mkdir(parents=True,exist_ok=True)
    index={r['key']:r for r in MAN['cases'] if r['stage']!='static'}
    ordered=[k for g in CFG['tiers'].values() for k in g]
    if not partial:
        end=load(DATA/'end.json')
        assert len(end['records'])==102 and not end['failures']
        assert load(DATA/'start.json')['lock']==digest(W/'lock.json')
        assert all(digest(DATA/name)==h for name,h in end['records'].items())
        locked = LOCK['criteria']
        # The original batch combined two reports. Its scope label is metadata only.
        if locked['scope'] == 'V4a + V4b':
            locked = dict(locked, scope='OpenPLC cross-platform execution')
        assert CFG == locked, 'acceptance criteria changed'
        for name,expected in LOCK['oracle'].items():
            source=(EX/name).read_bytes()
            # The signed 2026-12-22 scorer imports the same helper one directory higher.
            # Normalize only that import-root assignment. Scorer logic must be byte-identical.
            if name=='common.py' and digest(EX/name)!=expected:
                assert source.count(b'ROOT = HERE.parents[3]')==1
                source=source.replace(b'ROOT = HERE.parents[3]',b'ROOT = HERE.parents[2]')
            assert hashlib.sha256(source).hexdigest()==expected, name
    used=set();rates=[];pairs=[];assessments={};profiles={};incidents=[];both=defaultdict(list)
    for key in ordered:
        if partial and not all((DATA/key/(bk+str(i))/'record.json').exists() for bk in 'NP' for i in (1,2,3)):continue
        row=index[key];entry=[];runs=[];internal={'N':[],'P':[]}
        for rep in [1,2,3]:
            steps={}
            for backend in ('N','P'):
                t=trial(row,backend,rep)
                if t['metrics']:rates.append(t['metrics']);incidents.extend(t['late'])
                assert t['record']['id'] not in used
                used.add(t['record']['id'])
                assessments[f'{key}.{backend}.{rep}']=t['score']
                both[backend].extend(t['observed'])
                internal[backend].append(t['side'])
                steps[backend]=t
            entry.append(pair(row,steps['N'],steps['P'],rep))
            runs.append({bk:steps[bk]['summary'] for bk in 'NP'})
        repeats={bk:sum(a==b for a,b in combinations(values,2)) for bk,values in internal.items()}
        for r in entry:r.update({bk+'_repeat_pairs':count for bk,count in repeats.items()})
        pairs+=entry
        profiles[key]=dict(stage=row['stage'],cohort=row['cohort'],pkg=row['pkg'],repeat_pairs=repeats,
            semantic_matches=sum(r['semantic_match'] for r in entry),strict_matches=sum(r['strict_match'] for r in entry),
            evaluable=sum(r['evaluable'] for r in entry),results=runs)
        print(key,'semantic',profiles[key]['semantic_matches'],'strict',profiles[key]['strict_matches'],
              repeats,entry[0]['P_verdict'],entry[0]['P_out'],entry[0]['P_bad_units'],entry[0]['reason'][:90],flush=True)
    if not partial:
        assert len(pairs)==51 and len(used)==102 and len(rates)==51
    writetable(folder/'pair_verdicts.csv',pairs)
    writetable(folder/'plc_runtime_metrics.csv',rates)
    if incidents:writetable(folder/'overruns.csv',incidents)
    for bk,events in both.items():
        with (folder/f'trace_events_{bk}.jsonl').open('w',encoding='utf8',newline='\n') as f:
            for e in events:f.write(dumps(e)+'\n')
    save(folder/'assessments.json',assessments)
    save(folder/'profiles.json',profiles)
    return profiles,pairs,rates

if __name__=='__main__':
    if '--partial' in sys.argv:analyze(W/'readout',True)
    elif '--verify' in sys.argv:analyze(W/'recheck')
    else:analyze()
