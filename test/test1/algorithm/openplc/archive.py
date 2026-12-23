"""Preserve independent rescore inputs with one copy of each original trace."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED
import json,gzip,shutil,os,csv,tempfile,sys,subprocess,hashlib,re
from stage import W,BASE,PUBLIC,EX,load,save,digest
from collections import Counter

LEDGERS=['assessments.json','pair_verdicts.csv','profiles.json','plc_runtime_metrics.csv','trace_events_N.jsonl','trace_events_P.jsonl']
def build():
    dest=PUBLIC
    lock=load(W/'lock.json')
    source=W/'formal'
    assert len(load(source/'end.json')['records'])==102
    checks=dest/'checks'
    checks.mkdir(parents=True,exist_ok=True)
    for src,name in [(W/'bench1/bench.json','benchmark.json'),(W/'calibration/ca2/summary.json','calibration.json'),
           (W/'calibration/ca2/conditions.json','conditions.json'),(W/'calibration/ca2/protocol.json','protocol.json'),
           (W/'calibration/ca2/proofs.json','proofs.json'),(W/'calibration/ca2/micro.json','micro.json'),
           (W/'calibration/ca2/mutations.json','mutations.json'),(W/'regeneration.json','regeneration.json'),
           (W/'lock.json','lock.json'),(source/'start.json','start.json'),(source/'end.json','end.json')]:
        shutil.copyfile(src,checks/name)
    counts=Counter()
    for f in source.glob('*/P*/core.log'):
        for line in f.read_text('utf8',errors='replace').splitlines():
            if '[WARN]' in line or '[ERROR]' in line:
                counts[re.sub(r'^\[.*?\] ', '',line)]+=1
    save(checks/'runtime-notices.json',dict(counts))
    print('Core notices',len(counts))
    files=[W/'lock.json',W/'stage.json',W/'regeneration.json',W/'formal.log']
    files += sorted(f for f in source.rglob('*') if f.is_file())
    for d in (W/'packs').iterdir():
        files += sorted(f for f in d.rglob('*') if f.is_file() and 'generated' not in f.parts and 'ca1' not in f.parts)
    for p in [W/'bench1',W/'calibration']:
        files+=sorted(f for f in p.rglob('*') if f.is_file() and 'generated' not in f.parts and 'ca1' not in f.parts)
    files+=sorted((W/'inputs').glob('*'))
    files+=sorted((W/'pilot').glob('*/raw.json.gz'))
    files+=sorted((W/'bench').glob('*/program.st'))
    files+=sorted((W/'bench').glob('*/build.json'))
    archive=dest/'evidence.zip'
    with ZipFile(archive,'w',compression=ZIP_DEFLATED,compresslevel=6) as z:
        for f in files:
            comp=ZIP_STORED if f.suffix=='.gz' else ZIP_DEFLATED
            z.write(f,f.relative_to(W).as_posix(),compress_type=comp)
        for path in lock['files']:
            if not path.startswith('.work/'):z.write(BASE/path,'sources/'+path)
        for path in lock['oracle']:
            z.write(EX/path,'oracle/'+path)
    print('evidence.zip',archive.stat().st_size,'bytes')
    with ZipFile(archive) as z:
        assert z.testzip() is None and len(set(z.namelist()))==len(z.namelist())
    print('Archive verified')

def checksums():
    records=[digest(p)+'  '+p.relative_to(PUBLIC).as_posix() for p in sorted(PUBLIC.rglob('*'))
             if p.is_file() and p.name!='checksums.sha256']
    (PUBLIC/'checksums.sha256').write_bytes(('\n'.join(records)+'\n').encode())

def verify():
    for line in (PUBLIC/'checksums.sha256').read_text('utf8').splitlines():
        sha,name=line.split('  ',1)
        assert digest(PUBLIC/name)==sha,name
    with tempfile.TemporaryDirectory(prefix='v4-rescore-') as folder:
        tmp=Path(folder)
        with ZipFile(PUBLIC/'evidence.zip') as z:
            for info in z.infolist():
                path=(tmp/info.filename).resolve()
                if tmp.resolve() not in path.parents:raise ValueError('invalid path')
                z.extract(info,tmp)
        lock=load(tmp/'lock.json')
        for file,expected in lock['files'].items():
            if file=='.work/runner.mjs':continue  # derived JS; each trial records its actual digest
            path=tmp/file.removeprefix('.work/') if file.startswith('.work/') else tmp/'sources'/file
            assert digest(path)==expected,file
        for key,files in lock['packages'].items():
            pkg=tmp/'packs'/key
            for file,expected in files.items():assert digest(pkg/file)==expected,(key,file)
            compiled=load(pkg/'build.json')
            bundle=pkg/'data/.generated/scene.bundle.json'
            meta=load(tmp/'stage.json')['packages'][key]
            assert digest(bundle)==meta['bundle']
            for rel,sha in meta['source'].items():assert digest(pkg/'data'/rel)==sha,(key,rel)
            from generate import generate
            generate(pkg,lock['criteria']['period_ms'],True)
            assert digest(pkg/'program.st')==compiled['source_sha256']==digest(PUBLIC/'programs'/key/'program.st')
        # Only execute local source. Nothing inside the archive is run.
        subprocess.run([sys.executable,'-B','-X','utf8',str(BASE/'audit.py'),'--verify'],
                  env={**os.environ,'AC_V4_EVIDENCE':str(tmp)},cwd=BASE,check=True)
        for name in LEDGERS+(['overruns.csv'] if (PUBLIC/'overruns.csv').exists() else []):
            assert digest(tmp/'recheck'/name)==digest(PUBLIC/name),name
        print('PASS 102 raw runs rescored. Equal verdicts, traces and timing distributions.')
        timing=PUBLIC/'timing-replication.zip'
        if timing.exists():
            again=tmp/'passive'
            with ZipFile(timing) as z:
                for info in z.infolist():
                    if again.resolve() not in (again/info.filename).resolve().parents:raise ValueError('invalid path')
                    z.extract(info,again)
            subprocess.run([sys.executable,'-B','-X','utf8',str(BASE/'replication.py'),'--verify'],
              env={**os.environ,'AC_V4_EVIDENCE':str(tmp)},cwd=BASE,check=True)
            print('PASS all 51 timing replicas and register images checked')

if __name__=='__main__':
    if '--verify' in sys.argv:verify()
    elif '--hashes' in sys.argv:checksums()
    else:build()
