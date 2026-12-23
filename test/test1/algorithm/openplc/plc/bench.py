from trial import W,execute,save,decode,sha,Path,gzip,struct,cf
from link import link
import sys,statistics,math

def stats(seq):
    x=sorted(seq)
    assert x
    return {k:round(v,6) for k,v in dict(n=len(x),min=x[0],median=statistics.median(x),
            mean=statistics.mean(x),p95=x[math.ceil(.95*len(x))-1],max=x[-1]).items()}

def bench(output):
    stages=decode(W/'stage.json')['cases']
    result=[]
    candidates=sorted((W/'bench').glob('S*-*ms'),key=lambda p:p.name[-3:])
    with cf.ThreadPoolExecutor(2) as pool:list(pool.map(link,candidates))
    for pkg in candidates:
        key,period=pkg.name.rsplit('-',1)
        row=next(i for i in stages if i['key']==key)
        offset=1250 if row['scene']=='S01' else 240
        start,end=offset,offset+1000
        out=output/pkg.name
        execute({**row,'package_dir':str(pkg),'benchmark':True,'budget':end},'P',out,0)
        raw=__import__('json').loads(gzip.decompress((out/'raw.json.gz').read_bytes()))
        meta=decode(out/'record.json')
        samples=list(struct.iter_unpack('<5q',gzip.decompress((out/'scan.gz').read_bytes())))
        steps=[x[0]/1e6 for x in struct.iter_unpack('<I',gzip.decompress((out/'steps.gz').read_bytes()))]
        rt=[struct.unpack_from('<I',b,4)[0]/1e6 for b, in struct.iter_unpack('<344s',gzip.decompress((out/'wire.gz').read_bytes()))]
        assert len(steps)>=end and len(rt)>=end and all(r[4]==int(period[:-2])*1000000 for r in samples)
        overlap=0
        flags=[*raw['control']['busy'],[end+5,0,0]]
        for (t,a,b),(n,*_) in zip(flags,flags[1:]):
            if a and b:overlap+=max(0,min(end,n)-max(start,t))
        assert key.startswith('S08') or overlap>0
        count=sum(i>=2 and d>0 and e-d>h for i,s,e,d,h in samples)
        result.append(dict(package=key,period_ms=int(period[:-2]),warmup_ticks=start,network=meta['io'],
            full_step_ms=stats(steps[start:end]),rtt_ms=stats(rt[start:end]),dual_busy_ticks=overlap,
            cold_scans_us=stats([(e-s)/1e3 for _,s,e,_,_ in samples]),cold_overruns=count,
            program=meta['program_sha256'],binary=meta['binary'],record=sha(out/'record.json')))
        save(output/'bench.json',result)
        print('complete-step',pkg.name,result[-1]['full_step_ms'],'overruns',count,flush=True)

if __name__=='__main__':bench(W/sys.argv[1])
