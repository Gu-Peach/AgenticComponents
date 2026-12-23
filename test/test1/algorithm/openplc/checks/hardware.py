"""Run all calibration vectors in an actual isolated OpenPLC process. No test double for P."""
from pathlib import Path
import sys,socket,struct,contextlib,json,collections,hashlib,time
BASE=Path(__file__).resolve().parents[1];sys.path.insert(0,str(BASE/'plc'))
from core import launch,decode,transact,sha,ROOT
from contextlib import contextmanager
C=BASE/'.work/calibration'
STATE=['idle','running','finalizing','stopping','succeeded','failed','cancelled','attention_required']
def save(p,data):p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
def write(rx,i):
    rx[0]=rx[118]=i
    rx[1]=rx[119]=0
    rx[4]=1
    return rx
@contextmanager
def test(name,protocol=False):
    with launch(C/name) as (run,io,p):
        with socket.create_connection(('127.0.0.1',io['port']),timeout=3) as s:
            def xchg(rx,i,exact=True):
                out=transact(s,i,[w & 65535 for w in rx],48)
                if exact:assert out[:2]==tuple(rx[:2]),(name,i,out[:2])
                return [v-65536 if v>32767 else v for v in out]
            yield xchg
    stats=decode(run/'iostats.json')
    assert not stats['errors'] and (protocol or stats['read_timeouts']==0),stats

def micro(sc,native,mutant=None):
    plan=sc['plan'];ports=decode(C/sc['package']/'ports.json')
    names=ports['symbols']
    def sym(x):return names.index(x) if x in names else -1
    actual=[];witness=[]
    with test(mutant or sc['package']) as xchg:
        previous=[0]*48
        for row,feedback in zip(sc['frames'],native['feedback']):
            tick=row['tick']
            rx=write([0]*120,tick+1)
            rx[2]=int(row['cancel']);rx[3]=1;rx[5]=len(feedback);rx[6]=1
            for j,f in enumerate(feedback):
                _,name,act=f['activationId'].split('/')
                i=8+8*j
                rx[i:i+8]=[int(f['requestId']),int(act),sym(name),sym(f['device']),sym(f.get('subjectId')),
                           sym(f.get('payload',{}).get('fields',{}).get('material')),1,
                           ['','accepted','succeeded','failed','stopped'].index(f['status'])]
            for lane in range(2):
                pos=previous[12+18*lane]
                if not pos:continue
                offset=40+28*lane;n=plan['nodes'][pos];d=n['request']['device']
                rx[offset]=pos;rx[offset+1]=int(d in row['still'])
                for k,v in ports['condition_inputs'][n['action']].items():
                    base=offset+v['offset']; short=k.split('.')[-1]
                    if v['kind']=='number':rx[base:base+5]=[1,0,-32768,-32768,-32768]
                    elif v['kind']=='string':rx[base]=sym('continuous')
                    elif short=='source_pickable':rx[base]=row['ready'][d]
                    elif short=='phase_integrity':rx[base]=int(row['lost']!=d)
                    else:
                        value=0 if short in ['busy_run','error_run','holding_material_run','holding_material_request_subject'] else 1
                        rx[base:base+v['size']]=[value]*v['size']
            rx[96]=len(row['events'])
            for j,e in enumerate(row['events']):
                i=97+j*6
                rx[i:i+6]=[e['sequence'],1 if e['kind']=='material_delivered' else 2,1,sym(e['subjectId']),
                           sym(e.get('handler')),sym(e.get('target'))]
            rx[109:115]=[1]*6
            tx=xchg(rx,tick+1)
            effects=[];owners=[]
            for base in (12,30):
                if tx[base+3]:owners.append(plan['nodes'][tx[base]]['request']['device'])
                pulse=tx[base+9]
                for flag,effect in [(1,'submit'),(2,'cancel')]:
                    if pulse & flag:effects.append([effect,names[tx[base+10]],tx[base+8]])
            checks=[]
            if tx[6]:checks=[[m['material'],tx[7]==1 or ix+1<tx[8]] for ix,m in enumerate(sc['rules']['pallets']['P01'][:tx[8]])]
            observation=dict(tick=tick,status=STATE[tx[2]],effects=effects,owners=sorted(owners),checks=checks)
            actual.append(observation)
            witness.append(dict(tick=tick,join=tx[9],fault=tx[3],pulses=[tx[21],tx[39]],intents=[tx[12],tx[30]]))
            previous=tx
    diff=next((i for i,(x,y) in enumerate(zip(native['trace'],actual)) if x!=y),None)
    return dict(name=mutant or sc['name'],fixture=sc['name'],first_diff=diff,N=native['trace'],P=actual,plc=witness)

def main(out):
    out.mkdir(parents=True,exist_ok=True)
    probes=decode(C/'probes.json');native=decode(C/'native.json')
    stats={};truth=[];roots=collections.defaultdict(set);bad=[]
    with test('truth') as xchg:
        for i,(rec,n) in enumerate(zip(probes['truth'],native['truth']),1):
            ans=xchg(write(rec['rx'],i),i)
            for j,k in enumerate(rec['keys']):
                a=ans[2+j]
                r=[i,k,rec['probe'],n[j],a]
                truth.append(r);roots[k].add(a)
                if a!=n[j]:bad.append(r)
    save(out/'conditions.json',truth)
    print('truth',len(roots),len(truth),len(bad),bad[:3],flush=True)
    proofs=[]
    for obs,n in zip(probes['proofs'],native['proofs']):
        with test('proof') as xchg:
            for i,f in enumerate(obs['frames'],1):ans=xchg(write(f,i),i)
            proofs.append(dict(name=obs['name'],expected=obs['expect'],N=n,P=ans[2]==1,physical_count=ans[3]))
    save(out/'proofs.json',proofs)
    print('proof cases',len(proofs),[r for r in proofs if not r['N']==r['P']==r['expected']],flush=True)
    by_name={x['name']:x for x in probes['micro']}
    tiny=[micro(r,native[r['name']]) for r in by_name.values()]
    mutations=[micro(by_name['join-skewed'],native['join-skewed'],'early-join'),
               micro(by_name['wrong-subject'],native['wrong-subject'],'no-identity')]
    save(out/'micro.json',tiny);save(out/'mutations.json',mutations)
    print('micro',len(tiny),'unexpected',[(x['name'],x['first_diff']) for x in tiny if x['first_diff']!=None],flush=True)
    print('mutations',[(r['name'],r['first_diff']) for r in mutations],flush=True)
    check=[]
    with test('parallel',True) as xchg:
        def pack(i):
            rx=write([0]*120,i);rx[3]=rx[6]=1
            return rx
        first=xchg(pack(1),1)
        again=xchg(pack(1),2)
        check.append(['repeat',again==first])
        for i,(label,index,val) in enumerate([('torn',118,9),('foreign',4,2),('gap',0,3),('overflow',5,5),('guard-changed',3,0)],3):
            frame=pack(2);frame[index]=val
            if label=='gap':frame[118]=val
            check.append([label,xchg(frame,i,False)==first])
        resumed=xchg(pack(2),8)
        check.append(['resume',resumed[0]==2 and resumed[12]==3 and resumed[30]==4])
    save(out/'protocol.json',check)
    print('frames',check,flush=True)
    stats=dict(conditions=len(roots),truth_tests=len(truth),truth_mismatches=len(bad),
               all_truths=sum(len(v)==3 for v in roots.values()),proofs=len(proofs),micro=len(tiny),
               protocol=len(check),mutants=len(mutations),source={p.parent.name:decode(p)['binary_sha256'] for p in C.glob('*/build.json')})
    save(out/'summary.json',stats)
    assert not bad and len(roots)==stats['all_truths']==40
    assert all(x['P']==x['N']==x['expected'] for x in proofs)
    assert all(x['first_diff'] is None for x in tiny)
    assert all(x['first_diff'] is not None for x in mutations)
    assert all(ok for name,ok in check)
if __name__=='__main__':main(C/sys.argv[1])
