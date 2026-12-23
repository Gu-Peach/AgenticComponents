"""Regenerate from input-only folders independently. Compile only if all four artifacts agree."""
from generate import BASE,W,load,generate,digest
import subprocess as sp, tempfile, shutil, json, os, sys

def main():
    paths=[W/'packs'/k for k in load(W/'stage.json')['packages']]
    reruns={}
    with tempfile.TemporaryDirectory(dir=W) as fresh:
        for path in paths:
            generate(path,5)
            copy=__import__('pathlib').Path(fresh)/path.name
            for rel in ('data/.generated/scene.bundle.json','data/task-spec.json','tree.json','plan.json','obligations.json'):
                (copy/rel).parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(path/rel,copy/rel)
        # New interpreter, independent output paths and a different Python hash seed.
        code="import sys,pathlib,generate;[generate.generate(pathlib.Path(p),5) for p in sys.argv[1:]]"
        sp.run([sys.executable,'-B','-X','utf8','-c',code,*[str(__import__('pathlib').Path(fresh)/p.name) for p in paths]],
               env={**os.environ,'PYTHONHASHSEED':'9407'},cwd=BASE,check=True)
        for path in paths:
            hashes={}
            for rel in ('program.st','ports.json','node-map.json','binding-map.json'):
                first=(path/rel).read_bytes()
                second=(__import__('pathlib').Path(fresh)/path.name/rel).read_bytes()
                assert first==second,(path.name,rel)
                hashes[rel]=[digest(first),digest(second)]
            reruns[path.name]=hashes
    (W/'regeneration.json').write_bytes((json.dumps(reruns,indent=2)+'\n').encode())
    sp.run(['node','plc/compile.mjs',*paths],cwd=BASE,check=True)

if __name__=='__main__':main()
