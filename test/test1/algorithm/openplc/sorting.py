"""Compile Boolean/unknown condition roots and the carrier obligations to ST."""
from generate import array,arr,ind
from functools import reduce
import struct
TO_ST={
    'preconditions':'readyT','authorization':'authT','sustaining':'sustainT',
    'completion':'finishT','release':'finishT'}
TRUTH='''
FUNCTION TBoth : INT
VAR_INPUT a, b : INT; END_VAR
IF (a=0) OR (b=0) THEN TBoth:=0;
ELSIF (a<0) OR (b<0) THEN TBoth:=-1;
ELSE TBoth:=1;
END_IF;
END_FUNCTION

FUNCTION TEither : INT
VAR_INPUT a, b : INT; END_VAR
IF (a=1) OR (b=1) THEN TEither:=1;
ELSIF (a<0) OR (b<0) THEN TEither:=-1;
ELSE TEither:=0;
END_IF;
END_FUNCTION

FUNCTION TNeg : INT
VAR_INPUT a : INT; END_VAR
IF a<0 THEN TNeg:=-1; ELSE TNeg:=1-a; END_IF;
END_FUNCTION

FUNCTION TSelect : INT
VAR_INPUT flag : BOOL; a,b : INT; END_VAR
IF flag THEN TSelect:=b; ELSE TSelect:=a; END_IF;
END_FUNCTION

(* Compare sortable binary64 words exactly, including equality at the tolerance. *)
FUNCTION TCompare : INT
VAR_INPUT rel,qa,a0,a1,a2,a3,qb,b0,b1,b2,b3 : INT; END_VAR
VAR above, equalValue : BOOL; END_VAR
above := (a0>b0) OR ((a0=b0) AND ((a1>b1) OR ((a1=b1) AND ((a2>b2) OR ((a2=b2) AND (a3>b3))))));
equalValue := (a0=b0) AND (a1=b1) AND (a2=b2) AND (a3=b3);
IF (qa<>1) OR (qb<>1) THEN TCompare:=-1;
ELSE
    CASE rel OF
        1: TCompare:=BOOL_TO_INT(equalValue);
        2: TCompare:=BOOL_TO_INT(NOT equalValue);
        3: TCompare:=BOOL_TO_INT(NOT above AND NOT equalValue);
        4: TCompare:=BOOL_TO_INT(NOT above);
        5: TCompare:=BOOL_TO_INT(above);
        6: TCompare:=BOOL_TO_INT(above OR equalValue);
        ELSE TCompare:=-1;
    END_CASE;
END_IF;
END_FUNCTION
'''

def words(value):
    raw=struct.unpack('>Q',struct.pack('>d',float(value) if value else 0.0))[0]
    sortable=raw^(0xffffffffffffffff if raw>>63 else 1<<63)
    return [1]+[((sortable>>i)&65535)-32768 for i in (48,32,16,0)]

def compile_conditions(g):
    g.fn.append(TRUTH)
    rows=['CASE actionType[pos] OF']
    for j,action in enumerate(g.types,1):
        block=[f'    {j}: (* {action} *)']
        layout={}
        start=2
        def ref(name):
            nonlocal start
            binding=rule['bindings'][name]
            if binding['kind']=='authorization':
                assert binding['provider']=='scheduler.resources_granted@1'
                return 'BOOL_TO_INT(isGranted)'
            if binding['kind']=='request':
                return {'matching_accepted':'BOOL_TO_INT(accepted[pos])',
                    'matching_success':'BOOL_TO_INT(accepted[pos] AND (outcome[pos]=2))'}[binding['field']]
            kind=binding['value_type']
            provider=binding.get('provider','')
            split=provider.endswith('.transport_integrity@1')
            lease=provider.endswith('.handoff_ownership_valid@1')
            if name not in layout:
                size=5 if kind=='number' else 2 if split else 1
                layout[name]=dict(offset=start,size=size,rule=key,phases=[phase],kind=kind,
                                  split_success=split,split_lease=lease)
                start+=size
            elif phase not in layout[name]['phases']:layout[name]['phases'].append(phase)
            i=layout[name]['offset']
            port=lambda k:f'rx[leafBase+{i+k}]'
            if split:return f'TSelect(outcome[pos]=2,{port(0)},{port(1)})'
            if lease:return f'TBoth(BOOL_TO_INT(isGranted AND accepted[pos]),{port(0)})'
            if kind=='number':return [port(k) for k in range(5)]
            if kind=='string':return [f'BOOL_TO_INT({port(0)}>0)',port(0),'0','0','0']
            assert kind=='boolean'
            return port(0)
        def expr(e):
            op=e['op']
            if op=='ref':return ref(e['binding'])
            if op=='literal':
                v=e['value']
                if type(v)==bool:return str(int(v))
                if type(v)==str:return ['1',str(g.sym(v)),'0','0','0']
                return [str(w) for w in words(v)]
            if op in ('all','any'):
                fn={'all':'TBoth','any':'TEither'}[op]
                return reduce(lambda a,b:f'{fn}({a},{b})',map(expr,e['args']))
            if op=='not':return 'TNeg('+expr(e['arg'])+')'
            if op=='compare':
                rel=['','eq','ne','lt','le','gt','ge'].index(e['operator'])
                a,b=expr(e['left']),expr(e['right'])
                assert len(a)==len(b)==5 and isinstance(a,list) and isinstance(b,list)
                return f'TCompare({rel},'+','.join(a+b)+')'
            raise ValueError(op)
        for phase,keys in g.plan['actions'][action].items():
            if phase=='stopped':continue
            for key in keys:
                rule=g.plan['rules'][key]
                dst=TO_ST[phase]
                result=expr(rule['expr'])
                block.extend([f'        (* {key} *)',f'        {dst} := TBoth({dst}, {result});'])
                g.placement[key]=dict(source='structured',mode='ST',phase=phase,expression=result)
        assert start<=28,(action,start)
        g.layout[action]=layout
        rows+=block
    rows+=['    ELSE readyT:=0; authT:=0; sustainT:=0; finishT:=0;', 'END_CASE;']
    return '\n'.join(rows)


def sorting(g):
    ir=g.ir
    assert ir['template']=='exit_after_deliveries/1' and ir['event']=='material_delivered'
    assert ir['scope']=='each_member_of_requested_pallet'
    assert ir['verify_after_count']=={'handler':'$member.handler','target':'$member.target'}
    goal=__import__('json').loads((g.path/'data/task-spec.json').read_text(encoding='utf-8-sig'))
    assert all('category_order' not in r for r in goal['all'])
    conditions=compile_conditions(g)
    pallets=[0];items=[0];targets=[0];handlers=[0]
    first={};last={}
    for key,members in ir['pallets'].items():
        pid=g.sym(key);pallets.append(pid)
        first[pid]=len(items)
        for m in members:
            items.append(g.sym(m['material']));targets.append(g.sym(m['target']));handlers.append(g.sym(m['handler']))
        last[pid]=len(items)-1
    size=len(g.names)
    g.vars+=[array('carrierOrder',pallets),array('memberId',items),
             array('requiredDest',targets),array('requiredHandler',handlers),
             array('memberFirst',[first.get(i,0) for i in range(size+1)]),
             array('memberLast',[last.get(i,0) for i in range(size+1)]),
             arr('landed, routedBy, routedTo, departed',size),
             'receiptSeq, partNo, memberIx, palletCode, eventWord, eventNo, checkIx : INT;']
    ledger=f'''
    IF rx[6]=1 THEN
        IF (rx[96]<0) OR (rx[96]>2) THEN frameCode:=3;
        ELSE
            FOR eventNo:=1 TO rx[96] DO
                eventWord:=97+(eventNo-1)*6;
                IF rx[eventWord]>receiptSeq THEN
                    IF (rx[eventWord]<>receiptSeq+1) OR (rx[eventWord+2]<>runTag) THEN frameCode:=4;
                    ELSE
                        receiptSeq:=rx[eventWord];
                        partNo:=rx[eventWord+3];
                        IF (partNo<1) OR (partNo>{size}) THEN frameCode:=5;
                        ELSIF rx[eventWord+1]=1 THEN
                            landed[partNo]:=landed[partNo]+1;
                            routedBy[partNo]:=rx[eventWord+4]; routedTo[partNo]:=rx[eventWord+5];
                        ELSIF rx[eventWord+1]=2 THEN departed[partNo]:=departed[partNo]+1;
                        END_IF;
                    END_IF;
                END_IF;
            END_FOR;
        END_IF;
    END_IF;'''
    guard=f'''
    IF enabled AND (guarded[pos]=1) THEN
        gateNode:=pos; palletCode:=materialId[pos];
        allowed:=(rx[6]=1) AND (memberFirst[palletCode]>0);
        FOR memberIx:=memberFirst[palletCode] TO memberLast[palletCode] DO
            IF allowed THEN
                gateSeen:=gateSeen+1; partNo:=memberId[memberIx];
                allowed:=(landed[partNo]={ir['count_exact']}) AND (routedBy[partNo]=requiredHandler[memberIx])
                    AND (routedTo[partNo]=requiredDest[memberIx]);
            END_IF;
        END_FOR;
        IF allowed THEN gateResult:=1; ELSE gateResult:=-1; END_IF;
    END_IF;'''
    final=f'''
    isFinal:=(rx[6]=1);
    FOR checkIx:=109 TO 114 DO isFinal:=isFinal AND (rx[checkIx]=1); END_FOR;
    FOR checkIx:=1 TO {len(items)-1} DO
        partNo:=memberId[checkIx];
        isFinal:=isFinal AND (landed[partNo]=1) AND (routedBy[partNo]=requiredHandler[checkIx])
            AND (routedTo[partNo]=requiredDest[checkIx]);
    END_FOR;
    FOR checkIx:=1 TO {len(pallets)-1} DO
        isFinal:=isFinal AND (departed[carrierOrder[checkIx]]=1);
    END_FOR;'''
    return ledger,conditions,guard,final
