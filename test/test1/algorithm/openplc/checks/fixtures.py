"""Open-loop calibration programs. Never used as inputs to a production run."""
from pathlib import Path
import sys,copy,json,subprocess as sp,math
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
from generate import Generator,W,load,generate,ind
from sorting import words,TRUTH
from stage import save
C=W/'calibration'

def program(folder,functions,variables,logic):
    # All register addresses and the exact same Editor build pipeline as the cells.
    text='\n'.join([functions,'PROGRAM ACMain','VAR',
      *(f'In{i:03d} AT %IW{i} : INT;' for i in range(120)),
      *(f'Out{i:03d} AT %QW{i} : INT;' for i in range(48)),
      'rx : ARRAY[0..119] OF INT;', 'tx : ARRAY[0..47] OF INT;',variables,'END_VAR',
      'IF (In000<>Out000) AND (In000=In118) AND (In000>0) THEN',
      *(f'rx[{i}]:=In{i:03d};' for i in range(120)),logic,
      *(f'Out{i:03d}:=tx[{i}];' for i in range(2,48)),
      'Out001:=In001; Out000:=In000; END_IF; END_PROGRAM',
      'CONFIGURATION Config0 RESOURCE Res0 ON PLC',
      'TASK Control(INTERVAL:=T#2ms, PRIORITY:=1); PROGRAM MainInst WITH Control : ACMain;',
      'END_RESOURCE END_CONFIGURATION',''])
    folder.mkdir(parents=True,exist_ok=True)
    (folder/'program.st').write_bytes(text.encode())

def encode(value,slot,sym):
    if slot['kind']=='number':return words(value) if value is not None else [-1,0,0,0,0]
    x=(-1 if value is None else int(value)) if slot['kind']=='boolean' else (-1 if value is None else sym(value))
    if slot['kind']=='string' and value is not None and x<0:x=32767
    return [x]*slot['size']

def root_cases():
    source=W/'packs/S01-O'
    plan=load(source/'plan.json'); ports=load(source/'ports.json')
    def sym(v):return ports['symbols'].index(v) if v in ports['symbols'] else -1
    logic=['pos:=1; leafBase:=40; accepted[1]:=rx[9]=1; outcome[1]:=rx[10]; isGranted:=rx[11]=1;',
           'CASE rx[8] OF']
    truth=[]
    for ji,action in enumerate(ports['action_types'],1):
        roots=[k for group,ids in plan['actions'][action].items() if group!='stopped' for k in ids]
        layout=ports['condition_inputs'][action]
        b={n:v for k in roots for n,v in plan['rules'][k]['bindings'].items()}
        logic.append(f'{ji}:')
        for i,key in enumerate(roots,2):
            logic.append(f"tx[{i}]:={ports['condition_roots'][key]['expression']};")
        initial={k:('continuous' if v['value_type']=='string' else 0.25 if v['value_type']=='number' else
                    k.split('.')[-1] not in ['busy_run','error_run','holding_material_run',
                           'holding_material_request_subject','subject_on_device','release_history_exists']) for k,v in b.items()}
        vectors=[('nominal',initial),('all-low',{k:False if v['value_type']=='boolean' else initial[k] for k,v in b.items()}),
                 ('unknown',{k:(initial[k] if v['kind'] in ('request','authorization') else None) for k,v in b.items()})]
        for k,v in b.items():
            if v['value_type']=='number':vals=[None,-1.0,0.0,math.nextafter(.25,0),.25,math.nextafter(.25,1)]
            elif v['value_type']=='string':vals=[None,'continuous','different']
            elif v['kind'] in ('request','authorization'):vals=[False,True]
            else:vals=[False,True,None]
            for value in vals:vectors.append((k+'='+str(value),{**initial,k:value}))
        # Exercise short-circuit identity in both OR expressions.
        if action.endswith('.release_material'):
            for z in (None,False,True):
                for num in (None,.24,.26):vectors.append(('history x gap',{**initial,'release_material.release_history_exists':z,
                                                                       'release_material.elapsed_since_release_s':num}))
        if action.endswith('.stop_conveying'):
            for l in (None,False,True):
                for r in (None,False,True):vectors.append(('OR',{**initial,'stop_conveying.already_stationary':l,
                                                              'stop_conveying.controlled_stop_supported':r}))
        for name,vals in vectors:
            rx=[0]*120;rx[8]=ji
            val=dict(vals)
            beh=action.split('.')[-1]
            match=beh+'.matching_accepted';success=beh+'.matching_success'
            rx[9]=int(bool(val[match]));rx[10]=2 if val[success] and rx[9] else 0
            rx[11]=int(bool(val.get(beh+'.resources_granted',True)))
            val[success]=bool(rx[10])
            for k,s in layout.items():
                start=40+s['offset']
                rx[start:start+s['size']]=encode(val[k],s,sym)
                if s['split_lease'] and not(rx[9] and rx[11]):val[k]=False
            truth.append(dict(probe=name,keys=roots,values=val,rx=rx))
    logic.append('ELSE tx[2]:=-9; END_CASE;')
    program(C/'truth',TRUTH,'''accepted:ARRAY[0..1] OF BOOL; outcome:ARRAY[0..1] OF INT;
pos,leafBase:INT; isGranted:BOOL;''','\n'.join(logic))
    return truth,plan['rules']

def proof_cases():
    g=Generator(W/'packs/S08-O',5);g.actuators()
    ledger,_,guard,_=g.indexed()
    unload=next(n['id'] for n in g.nodes[1:] if g.tab['guarded'][n['id']])
    weld=next(n['id'] for n in g.nodes[1:] if n.get('action')=='R1.process_material')
    ctl=f'''logicalTick:=13; runTag:=1; serialReq:=4; enabled:=TRUE;
pos:={unload}; requestNode[3]:={weld}; outcome[{weld}]:=rx[8]; finished[{weld}]:=rx[8]=2;
{ledger}
allowed:=TRUE;
{guard}
tx[2]:=gateResult;tx[3]:=opQty[materialId[pos]];'''
    variables='\n'.join(g.tables+g.vars+['''logicalTick:DINT; runTag,serialReq,frameCode,pos,gateNode,gateSeen,gateResult:INT;
enabled,allowed:BOOL;'''])
    program(C/'proof', '\n'.join(g.fn),variables,ctl)
    good=dict(material='M01',robot='R1',recipe='welding',station='T1.slot1',tool='torch',process='weld',
              tick=11,dwellTicks=3,request='3')
    rows=[]
    def add(name,ops,expect,ack=True,held='M01',repeat=False):
        frames=[]
        for i,op in enumerate(ops or [None],1):
            rx=[0]*120;rx[6]=1;rx[8]=2 if ack else 0;rx[44]=g.sym(held)
            if op:
                rx[61:71]=[int(op['request']),*(g.sym(op[k]) if op[k] in g.names else -1
                            for k in ['material','robot','recipe','station','tool','process']),op['dwellTicks'],0,op['tick']]
                rx[75]=i
            frames.append(rx)
        if repeat:frames+=frames[:1]
        rows.append(dict(name=name,events=ops,held=held,ack=ack,expect=expect,frames=frames))
    add('zero',[],False)
    add('one',[good],True)
    add('same-sequence-retransmitted',[good],True,repeat=True)
    add('two-one-invalid-tool',[good,{**good,'tool':'wrong'}],False)
    for k,v in dict(tool='wrong',material='M02',station='F1.work',process='wrong',robot='H1',
                    tick=14,request='1',dwellTicks=0,recipe='wrong').items():
        add('wrong-'+k,[{**good,k:v}],False)
    add('no-correlated-success',[good],False,ack=False)
    add('workpiece-left',[good],False,held=None)
    return rows,g.ir


def tiny_tree(conflict):
    pack=W/'packs/S01-C2'
    base=load(pack/'plan.json')
    folder=C/('competition' if conflict else 'parallel')
    plan={**base,'deadlines':dict(preconditions=4,acceptance=4,execution=9,stop=3,collection=4,finalization=3)}
    plan['nodes']=[None,dict(id=1,name='batch',kind='seq',parent=0,lane=1,children=[2,5],round=0),
                         dict(id=2,name='split',kind='par',parent=1,lane=1,children=[3,4],round=0)]
    keys={}
    for id_,name in enumerate(['R1_pick_place','R2_pick_place','mainline_to_exit'],3):
        n=next(n.copy() for n in base['nodes'][1:] if n['name']==name)
        n.update(id=id_,parent=2 if id_<5 else 1,resources=['device/'+n['request']['device']])
        if conflict and id_<5:n['resources'].append('shared/fixture')
        plan['nodes'].append(n)
        keys[n['action']]=base['actions'][n['action']]
    plan['actions']=keys
    plan['rules']={k:base['rules'][k] for v in keys.values() for group,ks in v.items() if group!='stopped' for k in ks}
    def subtree(i):
        n=plan['nodes'][i]
        return dict(kind=n['kind'],id=n['name'],children=[subtree(c) for c in n['children']])
    tree={**load(pack/'tree.json'),'body':subtree(1)}
    rule=load(pack/'obligations.json')
    save(folder/'plan.json',plan);save(folder/'tree.json',tree);save(folder/'obligations.json',rule)
    save(folder/'data/task-spec.json',load(pack/'data/task-spec.json'))
    generate(folder,2)
    if not conflict:
        # These two isolated copies are deliberately faulty; never deploy them in the study.
        old=(folder/'program.st').read_text('utf8')
        for lab,a,b in [('early-join','finished[firstChild[pos]] AND finished[nextChild[firstChild[pos]]]','finished[firstChild[pos]] OR finished[nextChild[firstChild[pos]]]'),
                        ('no-identity','IF NOT matchOk THEN','IF FALSE THEN')]:
            assert old.count(a)==1
            (C/lab).mkdir(exist_ok=True)
            (C/lab/'program.st').write_bytes(old.replace(a,b).encode())
    return folder,plan,rule

def micro_cases():
    samples=[]
    for conflict in (False,True):
        folder,p,ir=tiny_tree(conflict)
        def sample(name,complete=(5,7),delay=0,abort=None,wrong=False,failure=False,still=True,drop=False,never_ack=False):
            a,b=complete
            st=5 if conflict else 2
            receipt=ir['pallets']['P01']
            frames=[]
            for tick in range(16):
                row=dict(tick=tick,feedback=[],events=[],ready=dict(R1=1 if tick>=2+delay else -1,R2=1),
                         still=['R1','R2','C2'] if still else [],cancel=abort==tick,lost='R1' if drop and tick==4 else '')
                # Pre-seeded delivery evidence, independent of the branch motion predicates.
                for j in range(2*tick,min(len(receipt),2*tick+2)):
                    item=receipt[j]
                    row['events'].append(dict(sequence=j+1,kind="material_delivered",subjectId=item['material'],
                                              handler=item['handler'],target=item['target']))
                def tell(device,status,is_wrong=False):
                    row['feedback'].append(dict(device=device,status=status,wrong=is_wrong))
                if delay<=3 and tick==3+delay and not never_ack:tell('R1','accepted')
                if tick==st+1:tell('R2','accepted')
                if failure and tick==4:tell('R1','failed')
                if wrong and tick==4:tell('R1','succeeded',True)
                if (abort is not None or failure or wrong or drop or delay>3 or never_ack):
                    stop=abort or (5 if delay>3 else 6 if never_ack else 4)
                    if tick==stop+1 and still:
                        if delay<4:tell('R1','stopped')
                        tell('R2','stopped')
                else:
                    if tick==a:tell('R1','succeeded')
                    if tick==b:tell('R2','succeeded')
                    if tick==max(a,b)+2:tell('C2','accepted')
                    if tick==max(a,b)+3:
                        tell('C2','succeeded')
                        row['events'].append(dict(sequence=13,kind='carrier_departed',subjectId='P01'))
                frames.append(row)
            samples.append(dict(name=name,plan=p,package=folder.name,rules=ir,frames=frames))
        if conflict:sample('resource-arbitration',complete=(5,8))
        else:
            sample('join-same',complete=(6,6))
            sample('join-skewed')
            sample('join-reversed',complete=(7,5))
            sample('unknown-then-true',complete=(7,8),delay=2)
            sample('deadline-last-ready',complete=(8,8),delay=3)
            sample('deadline-expired',delay=4)
            sample('accept-missing',never_ack=True)
            sample('branch-fault',failure=True)
            sample('sustaining-lost',drop=True)
            sample('stop-confirmed',abort=4)
            sample('stop-missing',abort=4,still=False)
            sample('wrong-subject',wrong=True)
    return samples

def build():
    truth,roots=root_cases()
    proofs,weld=proof_cases()
    micro=micro_cases()
    save(C/'probes.json',dict(micro=micro,truth=truth,roots=roots,proofs=proofs,weld=weld))
    sp.run(['node','assemble.mjs','--checks'],cwd=BASE,check=True)
    sp.run(['node',W/'check-native.mjs',C/'probes.json',C/'native.json'],cwd=BASE,check=True)
    sp.run(['node','plc/compile.mjs',*[p.parent for p in sorted(C.glob('*/program.st'))]],cwd=BASE,check=True)
    print(len(micro),'micro tests',len(truth),'input vectors',len(proofs),'proof tests')
if __name__=='__main__':build()
