"""Isolated, unprivileged local runtime process for each cold start."""
from runtime import HOME, CORE, ROOT, sha, sp, json, Path
from contextlib import contextmanager
import os, time, tempfile, socket, shutil, struct, statistics

def plugin():
    sp.run(['gcc','-O2','-Wall','-Werror','-Wextra','-pthread','-fPIC','-shared',
            '-I',CORE/'core/src/drivers',ROOT/'plc/loopback.c','-o',HOME/'loopback.so'],check=True)

def decode(p):return json.loads(p.read_text())

@contextmanager
def launch(pkg, iw=120, qw=48):
    code=sha(pkg/'program.st')
    badge=decode(pkg/'build.json')
    binary=HOME/'packages'/code/'build/new_libplc.so'
    assert badge['source_sha256']==code and badge['binary_sha256']==sha(binary)
    run=Path(tempfile.mkdtemp(prefix='cold-',dir=HOME))
    (run/'build').mkdir()
    os.link(binary,run/'build/libplc_v4.so')
    os.link(HOME/'loopback.so',run/'build/bridge.so')
    (run/'plugins.conf').write_text("acv4,./build/bridge.so,1,1,./bridge.json,\n")
    (run/'bridge.json').write_text('{}\n')
    with (run/'core.log').open('w') as log:
        p=sp.Popen([CORE/'build/plc_main','--print-logs'],cwd=run,stdout=log,stderr=sp.STDOUT,
                   env={**os.environ,'V4_IW':str(iw),'V4_QW':str(qw)})
        try:
            for _ in range(500):
                if p.poll() is not None: break
                if (run/'io.json').exists():
                    io=decode(run/'io.json')
                    assert io['program_md5'].lower()==badge['md5'],(io,badge['md5'])
                    yield run,io,p
                    return
                time.sleep(.01)
            raise RuntimeError('PLC startup failed '+str(run))
        except BaseException:
            print('Failed runtime directory',run)
            log.flush()
            print((run/'core.log').read_text(errors='replace')[-2400:])
            raise
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=8)
                except sp.TimeoutExpired:
                    p.kill()
                    p.wait()
                    raise
            if p.returncode:
                raise RuntimeError(f'plc_main returned {p.returncode} ({run})')

def transact(s, i, words, out):
    n=len(words)
    a=struct.pack('>HHHBBHHB'+'H'*n,i,0,7+2*n,1,16,0,n,2*n,*words)
    b=struct.pack('>HHHBBHH',i,0,6,1,3,256,out)
    s.sendall(a+b)
    data=b''
    while len(data)<21+2*out:
        block=s.recv(21+2*out-len(data))
        if not block: raise EOFError("Modbus TCP closed")
        data+=block
    assert data[:12]==a[:4]+b'\x00\x06'+a[6:12]
    assert data[12:21]==b[:4]+struct.pack('>HBBB',3+2*out,1,3,2*out),(i,data.hex(),b.hex())
    return struct.unpack('>'+'H'*out,data[21:])

if __name__=='__main__':
    plugin()
    with launch(ROOT/'.work/smoke',3,3) as (run,io,p):
        print(run,io)
        with socket.create_connection(('127.0.0.1',io['port']),timeout=2) as s:
            start=time.perf_counter()
            for i in range(1,1001):
                out=transact(s,i,[i,0,i*2],3)
                assert out==(i,0,i*2+1),(i,out)
            print('1000 ticks',time.perf_counter()-start)
    print(decode(run/'iostats.json'))
    print((run/'scan.bin').stat().st_size//40,'scans')
    print((run/'core.log').read_text()[-640:])
