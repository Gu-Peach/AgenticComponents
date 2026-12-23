"""Build the isolated OpenPLC v4 core. Only local paths and passive timing are instrumented."""
from pathlib import Path
import os, subprocess as sp, tarfile, hashlib, json

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get('LAB', Path.home() / 'acv4-lab-1222')).resolve()
CORE = HOME / 'runtime'
VERSION = 'fe0ccceb95406c3ad35ad9aa6490966b8cd09be7'

def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()

def prepare():
    tar = ROOT / '.work/runtime.tar'
    CORE.mkdir(exist_ok=True, parents=True)
    with tarfile.open(tar) as archive:
        archive.extractall(CORE, filter='data')
    par = CORE / 'core/src/plc_app'
    edits = {}
    for name in ('unix_socket.h','utils/log.h','task_policy.h','scan_cycle_manager.c'):
        f = par / name
        before = sha(f)
        s = f.read_text()
        if name.endswith('.h'):
            assert s.count('"/run/runtime/') == 1
            s = s.replace('"/run/runtime/', '"./')
        else:
            # One periodic task in the experiment. Observe the timestamps already
            # captured by the runtime at its end hook, before the average is folded.
            anchor = '    if (s->scan_count >= 2)\n    {\n        record_sample((now_ns - tracker->last_start_ns)'
            assert s.count(anchor) == 1
            s = s.replace(anchor, '''    static _Thread_local FILE *v4_samples = NULL;
    if (!v4_samples) v4_samples = fopen("scan.bin", "ab");
    if (v4_samples) {
        int64_t row[] = { s->scan_count, tracker->last_start_ns, now_ns,
            tracker->last_stamps_valid ? tracker->last_scheduled_ns : 0,
            tracker->interval_ns };
        if (fwrite(row, sizeof(row), 1, v4_samples) != 1) perror("scan.bin");
    }
''' + anchor)
        f.write_text(s)
        edits[name] = dict(before=before, after=sha(f))
    sp.run(['cmake','-S','.', '-B','build','-DCMAKE_POLICY_VERSION_MINIMUM=3.10'],cwd=CORE,check=True)
    sp.run(['cmake','--build','build','-j','6'],cwd=CORE,check=True)
    manifest = dict(commit=VERSION, archive=sha(tar), edits=edits,
                    plc_main=sha(CORE/'build/plc_main'),
                    platform=os.uname().release, compiler=sp.check_output(['g++','--version'],text=True).splitlines()[0])
    (HOME / 'runtime.json').write_text(json.dumps(manifest, indent=2)+'\n')

if __name__ == '__main__':
    prepare()
