"""Build 1/2/5 ms configurations outside of the 102 production runs."""
from generate import BASE,W,generate
import subprocess as sp, shutil

if __name__=='__main__':
    folders=[]
    for interval in (1,2,5):
        for model in ('S08-O','S01-C2'):
            target=W/'bench'/f'{model}-{interval}ms'
            target.mkdir(parents=True,exist_ok=True)
            for file in ('tree.json','plan.json','obligations.json','data/.generated/scene.bundle.json','data/task-spec.json'):
                (target/file).parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(W/'packs'/model/file,target/file)
            generate(target,interval)
            folders.append(target)
    sp.run(['node','plc/compile.mjs',*folders],cwd=BASE,check=True)
