"""Finite typed control tree -> IEC 61131-3 ST. No trial ID, reference trace or expected verdict."""
from pathlib import Path
from collections import Counter
import json, re, argparse, hashlib, struct, textwrap, functools

BASE=Path(__file__).resolve().parent
W=BASE/'.work'

def load(p):return json.loads(p.read_text('utf-8-sig'))
def serialize(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def digest(b):return hashlib.sha256(b).hexdigest()
def ind(s,n):return textwrap.indent(textwrap.dedent(s).strip(),' '*n)
def code(s):return str(s) if type(s)!=bool else ('TRUE' if s else 'FALSE')
def array(name,values,tp='INT'):
    assert values
    rows=[', '.join(map(code,values[i:i+24])) for i in range(0,len(values),24)]
    return f"{name} : ARRAY[0..{len(values)-1}] OF {tp} := [\n    "+',\n    '.join(rows)+'\n  ];'
def arr(names,n,tp='INT'):
    return f"{names} : ARRAY[0..{n}] OF {tp};"

class Generator:
    def __init__(self,path,period):
        self.path=path
        self.period=period
        self.tree=load(path/'tree.json')
        self.ir=load(path/'obligations.json')
        self.plan=load(path/'plan.json')
        self.nodes=self.plan['nodes']
        self.cfg=self.plan.get('indexed')
        self.names=[None]
        self.commands=[None]
        self.layout={}
        self.placement={}
        self.vars=[]
        self.tables=[]
        self.fn=[]
        assert self.tree['schema_version']=='ac-coordination-ir/0.4'
        assert self.ir['phase']=='before_submit' and self.ir['unknown']=='block'
        assert self.ir['count_exact']==1 and self.ir['scene_id']==self.tree['scene_id']
        assert self.ir['schema']=='ac-release-ir/1'
        assert period in range(1,101)

    def sym(self,key):
        if key is None:return 0
        key=str(key)
        if key not in self.names:self.names.append(key)
        return self.names.index(key)

    def actuators(self):
        tab={k:[0]*len(self.nodes) for k in
             'opcode firstChild nextChild ancestor channel nodeSymbol actor behaviorId subject payloadMaterial materialId originId targetId angleDeg commandId keyStart keyEnd actionType guarded'.split()}
        keys=[None]
        pool=[0]
        self.types=list(self.plan['actions'])
        tr=self.ir['trigger']
        for n in self.nodes[1:]:
            i=n['id']
            assert i<len(self.nodes) and self.nodes[i] is n and n['lane'] in (1,2)
            tab['opcode'][i]=['','seq','repeat','par','invoke'].index(n['kind'])
            tab['channel'][i]=n['lane']
            tab['nodeSymbol'][i]=self.sym(n['name'])
            tab['ancestor'][i]=n['parent']
            if n['kind']!='invoke':
                assert n['children'] and (n['kind']!='par' or len(n['children'])==2)
                tab['firstChild'][i]=n['children'][0]
                for a,b in zip(n['children'],n['children'][1:]):tab['nextChild'][a]=b
                continue
            r=n['request']
            a=r['arguments']
            f=r.get('payload',{}).get('fields',{})
            angle=a.get('angleTag',{'value':-1,'unit':'°'})
            assert angle['unit']=='°' and type(angle['value']) is int and -1<=angle['value']<=360
            tab['actor'][i]=self.sym(r['device'])
            tab['behaviorId'][i]=self.sym(r['behavior'])
            tab['subject'][i]=self.sym(r.get('subjectId'))
            tab['payloadMaterial'][i]=self.sym(f.get('material'))
            tab['materialId'][i]=self.sym(n.get('material'))
            tab['originId'][i]=self.sym(f.get('source'))
            tab['targetId'][i]=self.sym(a.get('target',f.get('target',f.get('station'))))
            tab['angleDeg'][i]=angle['value']
            tab['actionType'][i]=self.types.index(n['action'])+1
            tab['guarded'][i]=int(r['behavior']==tr['behavior'] and
                   all(tr.get(k,z)==z for k,z in [('device',r['device']),('source',f.get('source')),('target',a.get('target'))]))
            # A symbol indexes a complete immutable command, never an ordinal step in a trace.
            if r not in self.commands:self.commands.append(r)
            tab['commandId'][i]=self.commands.index(r)
            assert n['resources'] and len(n['resources'])==len(set(n['resources']))
            tab['keyStart'][i]=len(pool)
            for key in n['resources']:
                if key not in keys:keys.append(key)
                pool.append(keys.index(key))
            tab['keyEnd'][i]=len(pool)-1
        self.keys=keys
        self.tab=tab
        self.tables+=[array(name,items) for name,items in tab.items()]
        m=len(self.nodes)-1
        self.tables+=[array('keyPool',pool),arr('holder, waiter',len(keys)-1),
                      arr('ticket, activation, cursorNode, requestNo, requestNode, outcome',m),
                      arr('opened, deferred, finished, issued, accepted, stopped, cancelling',m,'BOOL'),
                      arr('born, sentAt',m,'DINT')]

    def indexed(self):
        cfg=self.cfg; ir=self.ir
        assert ir['template']=='unload_after_operation/1' and ir['event']=='operation_completed'
        assert ir['verify_after_count']['positive_dwell'] and ir['verify_after_count']['correlated_success']
        table,human,robot=map(self.sym,[cfg['table'],cfg['human'],cfg['robot']])
        assert cfg['table']==ir['state']['table'] and cfg['slot']==ir['trigger']['source']
        assert ir['verify_after_count']['robot']==cfg['robot']
        point=self.sym(cfg['slot'])
        recipe=self.sym(ir['count_filter']['recipe'])
        policy=ir['verify_after_count']
        station,tool,process=map(self.sym,[policy['station'],policy['tool'],policy['process']])
        processAction=self.sym('process_material')
        tol=round(cfg['tolerance']*1_000_000)
        home=round(cfg['indexing']['home']*1_000_000)
        weld=round(cfg['indexing']['process']*1_000_000)
        order=[self.sym(x) for x in ir['subjects']]
        target=[self.sym(j['target']) for j in cfg['jobs']]
        assert len(order)==len(target) and all(x>0 for x in order)
        for key,v in self.plan['rules'].items():
            assert v['expr']['op']=='opaque'
            phase=v['phase']
            assert v['expr']['key'].split('.')[-1]=={'precondition':'ready','authorization':'authorized','sustaining':'sustaining','completion':'completion'}[phase]
            self.placement[key]=dict(source='opaque',mode='ST + physical data',phase=phase,ports='IW42..76, IW6',policy='indexed/1')
        self.fn.append('''
FUNCTION AngleNear : BOOL
VAR_INPUT measured, referenceValue, tolerance : DINT; END_VAR
VAR delta : DINT; END_VAR
delta := ABS(measured - referenceValue);
AngleNear := (delta <= tolerance) OR (delta >= DINT#360000000 - tolerance);
END_FUNCTION''')
        self.vars+=[arr('opQty, opReq, delQty, delDest',len(self.names)),
                    arr('opStamped',len(self.names),'BOOL'),
                    arr('opAt, delAt',len(self.names),'DINT'),
                    'opSeries, delSeries, itemId, expectedPart, proofNode, jobIx : INT;',
                    'docked, inCell, safeRest, linkOK, opValid : BOOL;',
                    'actualAngle, receiptAngle : DINT;',
                    array('orderedParts',[0]+order),array('orderedTargets',[0]+target)]
        ledger=f'''
        actualAngle := INT_TO_DINT(rx[51])*DINT#20000 + INT_TO_DINT(rx[52]);
        receiptAngle := INT_TO_DINT(rx[59])*DINT#20000 + INT_TO_DINT(rx[60]);
        IF rx[6] = 1 THEN
            IF rx[75] > opSeries THEN
                itemId := rx[62];
                IF (rx[75] <> opSeries+1) OR (itemId < 1) OR (itemId > {len(self.names)}) THEN frameCode := 3;
                ELSE
                    opSeries := rx[75];
                    IF rx[64] = {recipe} THEN
                        opQty[itemId] := opQty[itemId]+1;
                        opReq[itemId] := rx[61];
                        opAt[itemId] := INT_TO_DINT(rx[69])*DINT#20000+INT_TO_DINT(rx[70]);
                        opStamped[itemId] := (rx[63]={robot}) AND (rx[65]={station}) AND
                            (rx[66]={tool}) AND (rx[67]={process}) AND (rx[68]>0) AND (opAt[itemId]<=logicalTick);
                    END_IF;
                END_IF;
            END_IF;
            IF rx[76] > delSeries THEN
                itemId := rx[71];
                IF (rx[76] <> delSeries+1) OR (itemId < 1) OR (itemId > {len(self.names)}) THEN frameCode := 4;
                ELSE
                    delSeries := rx[76]; delQty[itemId] := delQty[itemId]+1;
                    delDest[itemId] := rx[72];
                    delAt[itemId] := INT_TO_DINT(rx[73])*DINT#20000+INT_TO_DINT(rx[74]);
                END_IF;
            END_IF;
        END_IF;'''
        conditions=f'''
        (* The adapter reports measurements, never pass/fail for these four phases. *)
        expectedPart := materialId[pos];
        linkOK := (rx[6] = 1) AND (rx[50] = 1);
        safeRest := (rx[6] = 1) AND (rx[42] = expectedPart) AND (expectedPart > 0)
            AND (rx[45]=1) AND (rx[46]=1) AND (rx[43]=0) AND (rx[49]=1);
        inCell := (rx[44] = expectedPart) AND (rx[47]=1);
        docked := AngleNear(actualAngle, DINT#{home}, DINT#{tol});
        IF actor[pos] = {table} THEN
            readyT := BOOL_TO_INT(safeRest AND inCell);
            sustainT := BOOL_TO_INT(linkOK AND (rx[45]=1) AND (rx[46]=1) AND (rx[47]=1));
            finishT := BOOL_TO_INT((rx[6]=1) AND (rx[49]=1) AND (rx[57]=requestNo[pos]) AND (rx[58]=expectedPart)
                AND AngleNear(receiptAngle,INT_TO_DINT(angleDeg[pos])*DINT#1000000,DINT#{tol}));
        ELSIF actor[pos] = {robot} THEN
            readyT := BOOL_TO_INT(safeRest AND inCell AND (opQty[expectedPart]=0)
                AND AngleNear(actualAngle,DINT#{weld},DINT#{tol}));
            sustainT := BOOL_TO_INT(linkOK AND (rx[45]=1) AND (rx[49]=1) AND inCell);
            finishT := BOOL_TO_INT((rx[6]=1) AND (rx[46]=1) AND (rx[61]=requestNo[pos]) AND (rx[62]=expectedPart));
        ELSIF actor[pos] = {human} THEN
            readyT := BOOL_TO_INT(safeRest AND docked AND (((originId[pos]={point}) AND inCell)
                OR ((originId[pos]<>{point}) AND (rx[48]=1) AND (rx[44]=0))));
            sustainT := BOOL_TO_INT(linkOK AND (rx[46]=1) AND (rx[49]=1));
            finishT := BOOL_TO_INT((rx[6]=1) AND (rx[45]=1) AND (rx[43]=0) AND (rx[53]=requestNo[pos])
                AND (rx[54]=expectedPart) AND (rx[55]=originId[pos]) AND (rx[56]=targetId[pos]));
        ELSE readyT := 0; sustainT := 0; finishT := 0;
        END_IF;
        authT := BOOL_TO_INT((readyT=1) AND isGranted);'''
        guard=f'''
        IF enabled AND (guarded[pos]=1) THEN
            gateNode := pos; gateSeen := 1; itemId := materialId[pos];
            allowed := (opQty[itemId]={ir['count_exact']}) AND (rx[44]=itemId) AND opStamped[itemId];
            proofNode := 0;
            IF (opReq[itemId]>0) AND (opReq[itemId]<=serialReq) THEN proofNode := requestNode[opReq[itemId]]; END_IF;
            allowed := allowed AND (proofNode>0) AND (materialId[proofNode]=itemId)
                AND (actor[proofNode]={robot}) AND (behaviorId[proofNode]={processAction})
                AND (outcome[proofNode]=2) AND finished[proofNode];
            IF allowed THEN gateResult := 1; ELSE gateResult := -1; END_IF;
        END_IF;'''
        final=f'''
        isFinal := (rx[6]=1) AND (rx[42]=0) AND (rx[43]=0) AND (rx[44]=0)
            AND (rx[45]=1) AND (rx[46]=1) AND (rx[49]=1);
        FOR jobIx := 1 TO {len(order)} DO
            itemId := orderedParts[jobIx];
            isFinal := isFinal AND (opQty[itemId]=1) AND opStamped[itemId] AND (delQty[itemId]=1)
                AND (delDest[itemId]=orderedTargets[jobIx]) AND (opAt[itemId]<=delAt[itemId]);
        END_FOR;'''
        return ledger,conditions,guard,final


    def render(self):
        self.actuators()
        if self.cfg:ledger,conditions,guard,final=self.indexed()
        else:
            from sorting import sorting
            ledger,conditions,guard,final=sorting(self)
        assert set(self.placement)==set(self.plan['rules'])
        def paths(node):
            result=[(node['id'],node['kind'])]
            for sub in node.get('children',[]):result+=paths(sub)
            if 'body' in node:result+=paths(node['body'])
            return result
        roots=paths(self.tree['body'])
        assert set(roots)=={(n['name'],n['kind']) for n in self.nodes[1:]}
        dl=self.plan['deadlines']
        st=(BASE/'plc/control.st.in').read_text('utf8')
        rx=range(120); tx=range(48)
        parts=dict(FUNCTIONS='\n\n'.join([ind(f,0) for f in self.fn]),
            PORTS=ind('\n'.join([f'In{i:03d} AT %IW{i} : INT;' for i in rx]+[f'Out{i:03d} AT %QW{i} : INT;' for i in tx]),2),
            TABLES=ind('\n'.join(self.tables),2), DOMAIN_VARS=ind('\n'.join(self.vars),2),
            READ=ind('\n'.join(f'rx[{i}] := In{i:03d};' for i in rx),8),
            WRITE=ind('\n'.join(f'Out{i:03d} := tx[{i}];' for i in [*range(2,48),1,0]),12),
            PHYSICAL_LEDGER=ind(ledger,16),CONDITIONS=ind(conditions,32),GUARD=ind(guard,40),FINAL=ind(final,20),
            PRE=dl['preconditions'],ACCEPT=dl['acceptance'],EXEC=dl['execution'],STOP=dl['stop'],FINAL_LIMIT=dl['finalization'],
            BOUND=2*len(self.nodes)+5,PERIOD=self.period,LANES=1 if self.cfg else 2)
        st=re.sub('@([A-Z_]+)@',lambda m:str(parts[m[1]]),st)
        # Bind the executable to this precise frozen package, including the symbol dictionary.
        archive=self.path/'data/.generated/scene.bundle.json'
        provenance={k:digest((self.path/k).read_bytes()) for k in ['tree.json','obligations.json','plan.json']}
        if archive.exists():provenance['scene.bundle.json']=digest(archive.read_bytes())
        provenance['commands']=digest(serialize([self.names,self.commands]).encode())
        st='(* Input SHA-256\n'+''.join(f'   {k}  {v}\n' for k,v in provenance.items())+'*)\n'+st
        assert not re.search('@[A-Z_]+@',st)
        io=dict(schema='ac-openplc-io/1',iw=120,qw=48,symbols=self.names,commands=self.commands,resource_keys=self.keys,
                condition_inputs=self.layout,condition_roots=self.placement,action_types=self.types,
                source_node_counts=dict(Counter(k for _,k in roots)),expanded_nodes=len(self.nodes)-1,
                period_ms=self.period,inputs=provenance,st_sha256=digest(st.encode()))
        return st,json.dumps(io,ensure_ascii=False,indent=2)+'\n'

def documents(g):
    st,io=g.render()
    source={}
    def descend(n):
        source[n['id']]={k:n[k] for k in ('source','kind','arguments','payload','over','bind','limit','device','behavior') if k in n}
        for c in n.get('children',[]):descend(c)
        if 'body' in n:descend(n['body'])
    descend(g.tree['body'])
    nodes=dict(pou="ACMain",source=source,states=[dict(state=n['id'],source=n['name'],parent=n['parent'],lane=n['lane'],
              ordinal=n['round'],children=n['children'],command=g.tab['commandId'][n['id']],resources=n.get('resources',[]))
              for n in g.nodes[1:]])
    bindings={k:dict(**v,expr=g.plan['rules'][k]['expr'],bindings=g.plan['rules'][k].get('bindings',{}))
              for k,v in g.placement.items()}
    fmt=lambda obj:json.dumps(obj,ensure_ascii=False,indent=2)+'\n'
    return {'program.st':st,'ports.json':io,'node-map.json':fmt(nodes),'binding-map.json':fmt(bindings)}

def generate(path,period,check=False):
    docs=documents(Generator(path,period))
    st,io=docs['program.st'],docs['ports.json']
    for file,data in docs.items():
        if check:assert (path/file).read_bytes()==data.encode(),f'{path.name} {file} has manual edits'
        else:(path/file).write_bytes(data.encode())
    print(path.name,len(st.splitlines()),'lines',len(json.loads(io)['condition_roots']),'roots',digest(st.encode())[:12])

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('packages',nargs='*')
    parser.add_argument('--period',type=int,default=5)
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    for key in args.packages or load(W/'stage.json')['packages']:
        generate(W/'packs'/key,args.period,args.check)
