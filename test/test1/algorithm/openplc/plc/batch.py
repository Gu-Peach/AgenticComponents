"""Frozen paired execution. One isolated OS process set per run, no retry on a bad outcome."""
from trial import W,ROOT,CORE,HOME,execute,decode,save,sha,now,cf,Path,sp,sys
import os,traceback

def verify(lock):
    for rel,value in lock['files'].items():assert sha(ROOT/rel)==value,rel
    for key,files in lock['packages'].items():
        pkg=W/'packs'/key
        for rel,value in files.items():assert sha(pkg/rel)==value,(key,rel)
        linked=decode(pkg/'build.json')
        lib=HOME/'packages'/linked['source_sha256']/'build/new_libplc.so'
        assert sha(lib)==linked['binary_sha256']
    assert sha(CORE/'build/plc_main')==decode(HOME/'runtime.json')['plc_main']

def batch(folder):
    lock=decode(W/'lock.json');verify(lock)
    config=lock['criteria']
    rows={r['key']:r for r in decode(W/'stage.json')['cases'] if r['stage']!='static'}
    assert len(rows)==17 and set(rows)=={x for k in config['tiers'].values() for x in k}
    workers=config['settings']['workers_per_stage']
    folder.mkdir(parents=True,exist_ok=True)
    metadata=dict(started=now(),lock=sha(W/'lock.json'),runtime=decode(HOME/'runtime.json'),
        native_plugin=sha(HOME/'loopback.so'),affinity=len(os.sched_getaffinity(0)),workers=workers,
        process_model='separate processes, one fresh runtime per P repetition, loopback only')
    if not (folder/'start.json').exists():save(folder/'start.json',metadata)
    old=decode(folder/'start.json')
    assert all(metadata[k]==old[k] for k in ['lock','runtime','native_plugin','workers'])
    failures={}
    with cf.ThreadPoolExecutor(workers) as pool:
        for tier,keys in config['tiers'].items():
            verify(lock)
            for key in keys:
                row=rows[key]
                assert row['stage']==tier
                for backend in ('N','P'):
                    pending=[]
                    for r in range(1,4):
                        dest=folder/key/(backend+str(r))
                        if dest.exists():
                            assert (dest/'record.json').exists(),f'incomplete execution {dest}'
                            rec=decode(dest/'record.json')
                            if not rec.get('complete'):failures[str(dest.relative_to(folder))]=rec.get('failure','incomplete')
                            continue
                        pending.append((dest,pool.submit(execute,row,backend,dest,r)))
                    for dest,f in pending:
                        try:f.result()
                        except Exception as ex:
                            failures[str(dest.relative_to(folder))]=str(ex)
                            traceback.print_exc()
            tier_count=sum(1 for k in keys for f in (folder/k).glob('*/record.json') if decode(f).get('complete'))
            print('STAGE',tier,'valid runs',tier_count,'at',now(),flush=True)
    verify(lock)
    records={str(p.relative_to(folder).as_posix()):sha(p) for p in sorted(folder.glob('*/*/record.json'))}
    save(folder/'end.json',dict(ended=now(),records=records,failures=failures))
    assert not failures and len(records)==102,failures
    print('DONE 102 cold executions',now(),flush=True)
if __name__=='__main__':batch(W/sys.argv[1])
