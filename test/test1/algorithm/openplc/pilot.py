"""Short pre-freeze regression. Keeps pilot observations out of the release."""
from pathlib import Path
import sys, json, subprocess as sp, concurrent.futures as cf, gzip, time
BASE=Path(__file__).resolve().parent
W=BASE/'.work'
def pilot(row):
    folder=W/'packs'/row['pkg']
    out=W/'pilot'/row['key']
    out.mkdir(parents=True,exist_ok=True)
    sink=out/'raw.json.gz'
    job=dict(**row,backend='N',folder=str(folder/'data'),pack=str(folder),work=str(W),
             sourceDir=str(W/'models'/row['scene']),sink=str(sink))
    (out/'job.json').write_text(json.dumps(job))
    t=time.perf_counter()
    proc=sp.run(['node',W/'runner.mjs',out/'job.json'],capture_output=True,text=True,timeout=600)
    if proc.returncode: raise RuntimeError(proc.stderr[-900:])
    d=json.loads(gzip.decompress(sink.read_bytes()))
    print(row['key'],d['stage'],d['status'],d['ticks'],d.get('error',''),round(time.perf_counter()-t,2),flush=True)
if __name__=='__main__':
    cases=json.loads((W/'stage.json').read_text())['cases']
    with cf.ThreadPoolExecutor(4) as pool:
        list(pool.map(pilot,[r for r in sorted(cases,key=lambda r:r['key'],reverse=True)
                            if r['stage']!='static' and (len(sys.argv)==1 or r['key'] in sys.argv[1:])]))
