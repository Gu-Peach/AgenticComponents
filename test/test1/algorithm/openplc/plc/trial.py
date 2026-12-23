"""One fresh Node process per simulation. One fresh OpenPLC process and image per P run."""
from core import launch,plugin,decode,ROOT,HOME,CORE,sha,sp,Path,json
from contextlib import nullcontext
from datetime import datetime, timezone
import sys,os,time,shutil,gzip,struct,uuid,platform,traceback,concurrent.futures as cf,argparse

W=ROOT/'.work'
def save(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
def now():return datetime.now(timezone.utc).isoformat(timespec='milliseconds')

def execute(row,backend,out,round_no,timeout=1800):
    pkg=Path(row.get('package_dir',W/'packs'/row['pkg']))
    out.mkdir(parents=True,exist_ok=False)
    proc=None
    m=dict(key=row['key'],backend=backend,replicate=round_no,started=now(),
           id=uuid.uuid4().hex,bundle=row['digest'],tree=sha(pkg/'tree.json'),obligations=sha(pkg/'obligations.json'),
           runner=sha(W/'runner.mjs'),plan=sha(pkg/'plan.json'),node=sp.check_output(['node','-v'],text=True).strip())
    t=time.perf_counter()
    try:
        with (launch(pkg) if backend=='P' else nullcontext()) as ctrl:
            job=dict(**row,backend=backend,folder=str(W/'packs'/row['pkg']/'data'),pack=str(pkg),work=str(W),
                     sourceDir=str(W/'models'/row['scene']),sink=str(out/'raw.json.gz'))
            if ctrl:
                run,io,p=ctrl
                job.update(port=io['port'],wire=str(out/'wire.gz'))
                m.update(plc_pid=p.pid,plc_main=sha(CORE/'build/plc_main'),image=io,plugin=sha(run/'build/bridge.so'),
                         program_sha256=sha(pkg/'program.st'),binary=sha(run/'build/libplc_v4.so'))
            save(out/'job.json',job)
            with (out/'node.log').open('w') as log:
                proc=sp.Popen(['node',W/'runner.mjs',out/'job.json'],stdout=log,stderr=sp.STDOUT)
                m['node_pid']=proc.pid
                try:proc.wait(timeout=timeout)
                except BaseException:
                    proc.kill();proc.wait();raise
            if proc.returncode:raise RuntimeError((out/'node.log').read_text()[-1000:])
        if ctrl:
            m.update(io=decode(run/'iostats.json'),plc_returncode=p.returncode)
            shutil.copyfile(run/'core.log',out/'core.log')
            (out/'scan.gz').write_bytes(gzip.compress((run/'scan.bin').read_bytes(),compresslevel=3,mtime=0))
        raw=json.loads(gzip.decompress((out/'raw.json.gz').read_bytes()))
        fail=raw.get('control',{}).get('plc',{}).get('channelError')
        print(row['key'],backend,round_no,raw['stage'],raw['status'],raw['ticks'],raw.get('error',''),
              fail or '',round(time.perf_counter()-t,2),m.get('io',''),flush=True)
        assert not fail and not raw.get('closeError') and raw['stage']=='finished',raw.get('detail')
        assert (raw['status']=='budget')==bool(row.get('benchmark')),raw.get('error')
        if ctrl:
            f=raw['control']['plc']['frames']
            assert m['io']==dict(writes=f,reads=f,published=f,read_timeouts=0,errors=0)
        m['complete']=True
    except BaseException as exc:
        m['failure']=str(exc)
        raise
    finally:
        m.update(ended=now(),duration_s=time.perf_counter()-t,
                 files={f.name:sha(f) for f in sorted(out.iterdir()) if f.is_file()})
        save(out/'record.json',m)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('batch')
    ap.add_argument('cases',nargs='*')
    ap.add_argument('--backend',default='P',choices=['N','P','NP'])
    ap.add_argument('--reps',type=int,default=1)
    ap.add_argument('--workers',type=int,default=1)
    args=ap.parse_args()
    todo=[]
    for r in range(1,args.reps+1):
        for row in decode(W/'stage.json')['cases']:
            if row['stage']=='static' or (args.cases and row['key'] not in args.cases):continue
            for backend in args.backend:
                todo.append((row,backend,W/args.batch/row['key']/(backend+str(r)),r))
    assert todo
    with cf.ThreadPoolExecutor(args.workers) as pool:
        results=[pool.submit(execute,*t) for t in todo]
        for res in results:res.result()
