"""Link automatic Editor output with the pinned runtime's native makefile."""
from runtime import ROOT, CORE, HOME, sha, sp, Path, json
import sys, shutil, os

def link(path):
    manifest = json.loads((path/'compile.json').read_text())
    code = sha(path/'program.st')
    assert code == manifest['source_sha256']
    folder = HOME / 'packages' / code
    out = folder/'core/generated'
    out.mkdir(parents=True,exist_ok=True)
    for rel in ['core/src','core/strucpp_runtime','scripts']:
        if not (folder/rel).exists():
            (folder/rel).symlink_to(CORE/rel, target_is_directory=True)
    for name in [*manifest['files'],'defines.h']:
        shutil.copy2(path/'generated'/name, out/name)
    shutil.copytree(ROOT/'.work/upstream/compiler/src/runtime/include', out/'strucpp_runtime/include',dirs_exist_ok=True)
    with (path/'link.log').open('w') as log:
        rc=sp.run(['make','-f','scripts/Makefile.strucpp','-j',os.getenv('JOBS','4')],cwd=folder,stdout=log,stderr=sp.STDOUT)
    if rc.returncode:
        print((path/'link.log').read_text()[-1800:])
        rc.check_returncode()
    lib=folder/'build/new_libplc.so'
    assert manifest['md5'].encode() in lib.read_bytes()
    manifest.update(binary_sha256=sha(lib), binary_bytes=lib.stat().st_size,
                    generated={p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()})
    (folder/'build.json').write_text(json.dumps(manifest,indent=2)+'\n')
    shutil.copyfile(folder/'build.json',path/'build.json')
    print(path.name, code[:12],manifest['binary_sha256'][:12],manifest['binary_bytes'],flush=True)

if __name__=='__main__':
    for arg in sys.argv[1:]:
        link(Path(arg).resolve())
