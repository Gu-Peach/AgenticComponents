"""Restore only the S01/S08 research snapshot in a fresh checkout. Never replace another batch."""
from pathlib import Path
import argparse,hashlib,importlib.util,json,shutil,sys,zipfile,csv,os
from stage import BASE,W,NATIVE,INPUTS,LAB,load,save,digest
def populate(out):
    assert not out.exists(),f"snapshot already exists: {out}"
    prior=LAB/'results/workbench/evidence.zip'
    assert digest(prior)==load(INPUTS/'inventory.json')['evidence_sha256']
    app=out/'apps';scenes=app/'public/scene'
    def dump(p,data):
        if out.resolve() not in p.resolve().parents:raise ValueError(p)
        p.parent.mkdir(exist_ok=True,parents=True)
        p.write_bytes(data)
    with zipfile.ZipFile(prior) as archive:
        dump(out/'freeze.json',archive.read('freeze.json'))
        manifest=load(out/'freeze.json')
        for name,h in manifest['inputs'].items():
            if not (name.startswith(('src/','scripts/','public/catalog/','public/scene/S01/','public/scene/S08/','public/specs/'))
                    or name.endswith('/contract-overrides.json') or name in ('package.json','tsconfig.json','package-lock.json')):continue
            file=LAB.parents[1]/'apps'/name
            b=archive.read('snapshot/'+name) if 'snapshot/'+name in archive.namelist() else file.read_bytes()
            if hashlib.sha256(b).hexdigest()!=h:
                b=b.replace(b'\r\n',b'\n')
                if hashlib.sha256(b).hexdigest()!=h:b=b.replace(b'\n',b'\r\n')
            assert hashlib.sha256(b).hexdigest()==h,f"historical source unavailable: {name}"
            dump(app/name,b)
        for line in archive.read('runs.jsonl').splitlines():
            v=json.loads(line)
            if (v['batch']=='confirmed' and v['repeat']==1 and v['method'] in ['M','M-A3']
                and v['case'][:3] in ['S01','S08']):
                target=out/'runs/confirmed'/f"{v['case']}.{v['method']}.1.json.gz"
                dump(target,archive.read(v['path']))
                assert digest(target)==v['sha256']
        spec=importlib.util.spec_from_file_location('catalog',app/'scripts/build-scene-catalog.py')
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        generated={}
        with (INPUTS/'cases.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
        for row in rows:
            case=row['case_id'];sid,v=case.split('-')
            if v in ['F1','F2'] or row['profile']!='M':continue
            root=scenes
            dest=out/'41'
            if v!='O':
                root=out/'cases'/case/'src'
                dest=root.parent/'full/41'
                shutil.copytree(scenes/sid,root/sid,ignore=shutil.ignore_patterns('.generated'))
                prefix='inputs/edits/'+case+'/'
                for key in archive.namelist():
                    if key.startswith(prefix):dump(root/sid/key[len(prefix):],archive.read(key))
            try:
                mod.build(root,sid,dest)
            except (ValueError,SyntaxError) as e:
                assert row['stage']=='static',(case,e)
                stage='shape' if str(e) in ('Payload fields differ','Behavior arguments differ') else 'binding'
                generated[case+'.full']={'rejection':dict(error=str(e),stage=stage)}
                continue
            sha=digest(dest/sid/'.generated/scene.bundle.json')
            assert sha==row['bundle_sha256'],case
            if v!='O':generated[case+'.full']=dict(sha256=sha)
        save(out/'cases/build-41.json',generated)
    print('Restored two original packages, ten valid variants and four shared rejections')
if __name__=='__main__':
    options=argparse.ArgumentParser()
    options.add_argument('--test',action='store_true',help='test a fresh snapshot under the isolated workspace')
    args=options.parse_args()
    if args.test:
        from tempfile import TemporaryDirectory
        W.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=W) as here:populate(Path(here)/'snapshot')
    else:populate(NATIVE)
