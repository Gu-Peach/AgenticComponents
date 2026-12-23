"""Prespecified measurement-only replication. Same 51 P inputs and binaries; post-stop file I/O."""
import runtime
runtime.CORE=runtime.HOME/'runtime-memory'
from runtime import ROOT,HOME,CORE,sha
from trial import W,execute,decode,save,now
import sys, json, subprocess as sp, tarfile, concurrent.futures as cf
SOURCE=CORE/'core/src/plc_app'
BUFFER='''
/* Single task. Retain its end-hook samples in a bounded RAM array until after join. */
enum { AC_MAX_SAMPLES = 200000 };
static int64_t acv4_samples[AC_MAX_SAMPLES][5];
static size_t acv4_count;
void acv4_flush(long misses) {
    fprintf(stderr,"ACV4_FINAL scans=%zu dispatcher_skips=%ld\\n",acv4_count,misses);
    if (acv4_count > AC_MAX_SAMPLES) return;
    FILE *f = fopen("scan.bin","wb");
    if (!f) return;
    if (fwrite(acv4_samples,sizeof(acv4_samples[0]),acv4_count,f)!=acv4_count) perror("scan.bin");
    fclose(f);
}
'''
SAMPLE='''
    if (acv4_count<AC_MAX_SAMPLES) {
        int64_t row[] = { s->scan_count, tracker->last_start_ns, now_ns,
            tracker->last_stamps_valid ? tracker->last_scheduled_ns : 0,
            tracker->interval_ns };
        memcpy(acv4_samples[acv4_count],row,sizeof(row));
    }
    acv4_count++;
'''
def build():
    origin=decode(HOME/'runtime.json')
    tar=ROOT/'.work/runtime.tar'
    assert sha(tar)==origin['archive']
    CORE.mkdir(exist_ok=True,parents=True)
    with tarfile.open(tar) as archive:archive.extractall(CORE,filter='data')
    changes={}
    for name in ['unix_socket.h','utils/log.h','task_policy.h','scan_cycle_manager.c','plc_state_manager.cpp']:
        f=SOURCE/name
        before=sha(f)
        src=f.read_text()
        if name.endswith('.h'):
            src=src.replace('"/run/runtime/','"./')
        elif name=='scan_cycle_manager.c':
            fn='void scan_cycle_tracker_end_at('
            assert src.count(fn)==1
            src=src.replace(fn,BUFFER+'\n'+fn)
            anchor='    if (s->scan_count >= 2)\n    {\n        record_sample((now_ns - tracker->last_start_ns)'
            assert src.count(anchor)==1
            src=src.replace(anchor,SAMPLE+anchor)
        else:
            anchor='    reap_task_threads();\n    plc_outputs_off();'
            assert src.count(anchor)==1
            src='extern "C" void acv4_flush(long);\n'+src.replace(anchor,'''    const long ac_missed = plc_task_count == 1 ? plc_tasks[0].overrun_count.load() : -1;
    reap_task_threads();
    acv4_flush(ac_missed);
    plc_outputs_off();''')
        f.write_text(src)
        changes[name]=dict(before=before,after=sha(f))
        if name.endswith('.h'):assert changes[name]==origin['edits'][name]
    sp.run(['cmake','-S','.', '-B','build','-DCMAKE_POLICY_VERSION_MINIMUM=3.10'],cwd=CORE,check=True)
    sp.run(['cmake','--build','build','-j','6'],cwd=CORE,check=True)
    save(HOME/'memory.json',dict(commit=origin['commit'],archive=origin['archive'],edits=changes,plc_main=sha(CORE/'build/plc_main')))

def main():
    plan=decode(W/'lock.json')
    original=decode(W/'formal/start.json')
    records=decode(W/'formal/end.json')['records']
    meta=decode(HOME/'memory.json')
    assert sha(CORE/'build/plc_main')==meta['plc_main']
    assert sha(HOME/'loopback.so')==original['native_plugin']
    assert all(sha(ROOT/path)==h for path,h in plan['files'].items())
    groups=plan['criteria']['tiers']
    rows={r['key']:r for r in decode(W/'stage.json')['cases']}
    keys=[key for block in groups.values() for key in block]
    out=W/'passive'
    out.mkdir(exist_ok=False)
    save(out/'start.json',dict(started=now(),primary_lock=sha(W/'lock.json'),runtime=meta,plugin=original['native_plugin'],
         control='same 51 P cases, 3 workers per case, same order/port map/library, no live scan file writes',
         count_rule='check planned timestamp gaps against native dispatcher counter, preserve all outcomes',
         groups=groups,source=sha(runtime.Path(__file__))))
    failed=[]
    with cf.ThreadPoolExecutor(3) as pool:
        for key in keys:
            r=rows[key]
            for name,value in plan['packages'][r['pkg']].items():assert sha(W/'packs'/r['pkg']/name)==value
            jobs={i:pool.submit(execute,r,'P',out/key/f'P{i}',i) for i in [1,2,3]}
            for i,future in jobs.items():
                try:
                    future.result()
                    rel=f'{key}/P{i}/record.json'
                    old=W/'formal'/rel
                    assert sha(old)==records[rel]
                    for label in ['binary','program_sha256','runner','plugin','bundle','tree','plan','obligations']:
                        assert decode(old)[label]==decode(out/rel)[label],(rel,label)
                except Exception as e:
                    failed.append([key,i,str(e)])
                    print('ERROR',key,i,repr(e),flush=True)
    hashes={p.relative_to(out).as_posix():sha(p) for p in sorted(out.glob('*/*/record.json'))}
    save(out/'end.json',dict(ended=now(),records=hashes,failures=failed))
    assert len(hashes)==51 and not failed,failed
    print('DONE 51 P telemetry runs',now())
if __name__=='__main__':
    if '--build' in sys.argv:build()
    else:main()
