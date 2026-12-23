"""Rebuild frozen packages with the common validator, then export a typed finite control tree."""
from pathlib import Path
import csv, hashlib, json, subprocess, shutil, sys, os
from obligations import project

BASE=Path(__file__).resolve().parent
W=BASE/'.work'
LAB=BASE.parents[1]
EX=BASE.parent/'workbench'
PUBLIC=LAB/'results/openplc'
INPUTS=LAB/'dataset/openplc'
# An isolated source snapshot avoids colliding with a fresh workbench run.
NATIVE=W/'workbench'
os.environ['AC1_WORK']=str(NATIVE)
sys.path.insert(0,str(EX))
import candidates as cases

def load(file):return json.loads(Path(file).read_text('utf-8-sig'))
def save(file,doc):
    file.parent.mkdir(exist_ok=True,parents=True)
    file.write_text(json.dumps(doc,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8',newline='\n')
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def inputs():
    with (INPUTS/'cases.csv').open(encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            sid,v=r['case_id'].split('-')
            paper=sid+'-'+v.replace('V','C')
            yield dict(key=paper+('-off' if r['profile']=='M-A3' else ''),scene=sid,
                variant=v,method=r['profile'],stage=r['stage'],cohort=r['cohort'],
                digest=r['bundle_sha256'],task=r['task_sha256'],budget=90000 if sid=='S01' else 72000,
                pkg=sid+'-O' if v.startswith('F') else paper)

def stage():
    W.mkdir(exist_ok=True)
    # Copy the frozen input manifest into each new run's integrity boundary.
    for name in ('cases.csv','criteria.json','changes-ppr.csv','inventory.json'):
        (W/'inputs').mkdir(exist_ok=True)
        shutil.copyfile(INPUTS/name,W/'inputs'/name)
    compiler=cases.compiler()
    static={}
    packages={}
    subprocess.run(['node','assemble.mjs'],cwd=BASE,check=True)
    for row in inputs():
        sid,v,key=row['scene'],row['variant'],row['pkg']
        if key in packages:
            assert packages[key]['bundle']==row['digest']
            continue
        source=cases.SCENES if v=='O' else cases.PACK/(sid+'-'+v)/'src'
        target=W/'frontend'/key
        case=source/sid
        pre=cases.resolve(sid,v,'M')
        try:
            compiler.SceneParser((case/'process.py').read_text('utf-8-sig'),'process.py').compile()
            compiler.build(source,sid,target)
        except (SyntaxError,ValueError) as err:
            assert row['stage']=='static' and str(err)==pre['rejection']['error'], (row,err)
            assert not (W/'packs'/key).exists()
            static[key]=dict(**pre['rejection'],source={str(p.relative_to(case).as_posix()):digest(p)
                  for p in sorted(case.rglob('*')) if p.is_file()},generated=False,loaded=False)
            continue
        assert row['stage']!='static'
        raw=target/sid/'.generated/scene.bundle.json'
        assert digest(raw)==row['digest']==pre['digest'],(key,digest(raw),row['digest'])
        b=load(raw)
        assert b['process']['schema_version']=='ac-coordination-ir/0.4'
        assert digest(case/'task-spec.json')==row['task']
        folder=W/'packs'/key
        data=folder/'data'
        (data/'.generated').mkdir(exist_ok=True,parents=True)
        shutil.copyfile(raw,data/'.generated/scene.bundle.json')
        for name,d in b['source_hashes'].items():
            assert digest(case/name)==d
            (data/name).parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(case/name,data/name)
        # Shared, read-only model per scene. Every replay rechecks the GLB hash.
        name=load(case/'scene.json')['model']
        model=W/'models'/sid/name
        assert digest(case/name)==b['model_sha256']
        if not model.exists():
            model.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(case/name,model)
        assert digest(model)==b['model_sha256']
        goal=load(case/'task-spec.json')
        rules=project(goal,b['process']['task'])
        reference=INPUTS/'examples'/(sid+('-V2' if v=='V2' else ''))/'obligations.json'
        assert rules==load(reference)
        save(folder/'obligations.json',rules)
        assert digest(folder/'obligations.json')==digest(reference)
        save(folder/'tree.json',b['process'])
        job=dict(**row,inspect=True,work=str(W),folder=str(data),sourceDir=str(model.parents[1]),
                 pack=str(folder),sink=str(W/'inspection-error.gz'))
        save(W/'inspect.json',job)
        proc=subprocess.run(['node',W/'runner.mjs',W/'inspect.json'],cwd=BASE,capture_output=True,text=True,encoding='utf-8')
        if proc.returncode or 'extracted' not in proc.stdout:raise RuntimeError((proc.stdout+proc.stderr)[-1900:])
        packages[key]=dict(scene=sid,bundle=digest(raw),tree=digest(folder/'tree.json'),goal=row['task'],
            source=b['source_hashes'],model=b['model_sha256'],order_contract=digest(folder/'obligations.json'),
            plan=digest(folder/'plan.json'))
        print(key,row['digest'][:12],proc.stdout.strip(),flush=True)
    assert len(static)==4 and len(packages)==len(set(p['bundle'] for p in packages.values()))==12
    save(W/'stage.json',dict(static=static,packages=packages,cases=list(inputs())))

if __name__=='__main__':stage()
