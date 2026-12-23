"""Record and verify pre-execution decisions. This lock never contains a PLC result."""
from stage import BASE,W,EX,INPUTS,load,save,digest,cases
from generate import generate
import sys,csv,subprocess as sp,gzip,json,datetime

FILES=['criteria.json','preflight.py','obligations.py','cases.csv','changes-ppr.csv','inventory.json',
       'controllers.ts','native.ts','observations.ts','bridge.ts','assemble.mjs','generate.py','sorting.py',
       'stage.py','prepare.py','benchmark.py','freeze.py','pilot.py','plc/compile.mjs','plc/control.st.in',
       'plc/loopback.c','plc/socket.mjs','plc/core.py','plc/link.py','plc/runtime.py','plc/trial.py',
       'plc/bench.py','plc/batch.py','checks/native.ts','checks/fixtures.py','checks/hardware.py']
CAL_FILES=['summary.json','protocol.json','proofs.json','micro.json','mutations.json','conditions.json']
def run():
    sp.run([sys.executable,'-B','-X','utf8','preflight.py','--check'],cwd=BASE,check=True)
    cfg=load(INPUTS/'criteria.json')
    stage=load(W/'stage.json')
    for name in ('cases.csv','criteria.json','changes-ppr.csv','inventory.json'):
        assert digest(W/'inputs'/name)==digest(INPUTS/name),name
    relative=[('.work/inputs/'+k if (INPUTS/k).is_file() else k) for k in FILES]+['.work/runner.mjs','.work/stage.json','.work/regeneration.json',
                   '.work/bench1/bench.json','.work/calibration/native.json','.work/calibration/probes.json']
    relative+=['.work/calibration/ca2/'+s for s in CAL_FILES]
    data=dict(files={f:digest(BASE/f) for f in relative},oracle={f:digest(EX/f) for f in
              ['common.py','oracle.py','evaluate.py','replay.ts','trace.ts','faults.ts','guard.ts']},
              spec=digest(INPUTS/'criteria.json'),packages={},regression={},tools={})
    for label,ref in [('editor','e19af21059cb45d5ef822ce8d7f97ee81fb23cd4'),('runtime','fe0ccceb95406c3ad35ad9aa6490966b8cd09be7'),
                      ('compiler','5bc4bc3ff6e1fae24abfcec039225a9782b1412a')]:
        current=sp.check_output(['git','-C',W/'upstream'/label,'rev-parse','HEAD'],text=True).strip()
        assert current==ref,(label,current)
        data['tools'][label]=current
    data['tools']['build_env']={name:digest(W/'upstream/compiler'/name) for name in ['package-lock.json','dist/index.js']}
    cal=W/'calibration/ca2'
    summary=load(cal/'summary.json')
    assert not summary['truth_mismatches'] and summary['all_truths']==40
    assert all(x['N']==x['P']==x['expected'] for x in load(cal/'proofs.json'))
    assert all(not x['first_diff'] and x['N']==x['P'] for x in load(cal/'micro.json'))
    assert all(x['first_diff']!=None for x in load(cal/'mutations.json'))
    assert all(x[-1] for x in load(cal/'protocol.json'))
    assert len(load(W/'bench1/bench.json'))==6
    reg=load(W/'regeneration.json')
    for key,meta in stage['packages'].items():
        folder=W/'packs'/key
        generate(folder,cfg['period_ms'],True)
        build=load(folder/'build.json')
        assert not build['warnings'] and build['source_sha256']==digest(folder/'program.st')
        assert all(h[0]==h[1]==digest(folder/f) for f,h in reg[key].items())
        assert all(digest(folder/'generated'/f)==h for f,h in build['generated'].items())
        assert meta['bundle']==digest(folder/'data/.generated/scene.bundle.json')
        assert meta['plan']==digest(folder/'plan.json') and meta['order_contract']==digest(folder/'obligations.json')
        rel=['tree.json','plan.json','obligations.json','build.json','compile.json',*reg[key]]
        data['packages'][key]={k:digest(folder/k) for k in rel}
    assert len(reg)==12
    assert len(stage['static'])==4 and all(not (W/'packs'/key).exists() for key in stage['static'])
    with (INPUTS/'cases.csv').open(encoding='utf-8-sig') as f:
        prior={(x['case_id'],x['profile']):x for x in csv.DictReader(f)}
    for row in stage['cases']:
        if row['stage']=='static':continue
        key=row['key'];case=row['scene']+'-'+row['variant']
        assert key in cfg['tiers'][row['stage']]
        ref=prior[(case,row['method'])]
        oldfile=cases.WORK/'runs/confirmed'/f"{case}.{row['method']}.1.json.gz"
        newfile=W/'pilot'/key/'raw.json.gz'
        assert digest(oldfile)==ref['prior_native_gzip_sha256']
        a,b=[json.loads(gzip.decompress(p.read_bytes())) for p in (oldfile,newfile)]
        names=['events','ticks','leases','world','drivers','frameHash','firstFault','status','overlap','points','resources']
        differences=[k for k in names if a.get(k)!=b.get(k)]+[k for k in a['control'] if a['control'][k]!=b['control'].get(k)]
        assert not differences,(key,differences)
        data['regression'][key]=dict(prior=digest(oldfile),pilot=digest(newfile),fields=names+list(a['control']),
            frameHash=b['frameHash'],checks=len(b['control'].get('guards',[])),differences=differences)
    assert len(data['regression'])==17
    data['criteria']=cfg
    path=W/'lock.json'
    if '--check' in sys.argv:
        old=load(path);old.pop('utc');assert old==data,'locked files changed'
    else:
        assert not path.exists(),'Specify --check for an existing lock'
        data['utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
        save(path,data)
    print('PASS',digest(path),len(data['regression']),'regression profiles')
if __name__=='__main__':run()
