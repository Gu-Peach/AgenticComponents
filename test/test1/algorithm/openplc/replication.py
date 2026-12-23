"""Audit measurement-only runs against the pre-existing, locked 51 P runs."""
from audit import W,BASE,PUBLIC,DATA,LOCK,CFG,plain,load,digest,save,writetable,metrics,evaluate,signature,stats
from pathlib import Path
import re,json,csv,sys,os,numpy as np
from zipfile import ZipFile,ZIP_STORED,ZIP_DEFLATED

def wire_image(path):
    b=np.frombuffer(plain(path/'wire.gz'),'<i2').reshape(-1,172)[:,4:].copy()
    # Session nonces occur in the header and in identified feedback and physical receipts.
    nonce=b[:,4].copy()
    assert np.array_equal(nonce,np.full(len(b),nonce[0])) and nonce[0]>0
    b[:,4]=1
    for i in range(4):
        t=b[:,5]>i
        assert np.array_equal(b[t,14+8*i],nonce[t])
        b[t,14+8*i]=1
    if path.parents[0].name.startswith('S01'):
        for i in range(2):
            t=b[:,96]>i
            assert np.array_equal(b[t,99+6*i],nonce[t])
            b[t,99+6*i]=1
    return b

def summarize(second,output,partial=False):
    primary=load(DATA/'start.json')
    meta=load(second/'start.json')
    assert meta['primary_lock']==primary['lock']==digest(W/'lock.json')
    assert meta['source']==digest(BASE/'plc/passive.py')
    if not partial:
        ended=load(second/'end.json')
        assert not ended['failures'] and len(ended['records'])==51
    records=[];incidents=[];ret=[];rtts=[];steps=[]
    for f in sorted(second.glob('*/*/record.json')):
        if not partial:assert ended['records'][f.relative_to(second).as_posix()]==digest(f)
        r=load(f);p=f.parent;ref=DATA/p.parent.name/p.name
        original=load(ref/'record.json')
        assert all(r[k]==original[k] for k in ['binary','program_sha256','plugin','tree','plan','runner','bundle','obligations','key','replicate','backend','node'])
        assert r['plc_returncode']==0 and r['plc_main']==meta['runtime']['plc_main']
        assert r['image']['program_md5']==original['image']['program_md5']
        assert all(digest(p/name)==h for name,h in r['files'].items())
        d=evaluate.read_trial(p/'raw.json.gz')
        old=evaluate.read_trial(ref/'raw.json.gz')
        summary,late=metrics(r,p,d)
        incident=(p/'core.log').read_text('utf-8',errors='replace')
        native=re.findall(r'ACV4_FINAL scans=(\d+) dispatcher_skips=(\d+)',incident)
        assert len(native)==1,(p,native)
        scans,missed=map(int,native[0])
        assert summary['scans']==scans
        original_image=wire_image(ref);new_image=wire_image(p)
        same_input=np.array_equal(original_image[:,:120],new_image[:,:120])
        same_output=np.array_equal(original_image[:,120:],new_image[:,120:])
        # Raw measurements retain the firmware hash in record.json; the random nonce is normalized only here.
        for inst in [old,d]:inst['control']['plc'].pop('session')
        same_decisions=old['frameHash']==d['frameHash']
        same_raw=old==d
        records.append(dict(**summary,native_skip_counter=missed,confirmed_count=summary['overruns']==missed,
                             identical_inputs=same_input,identical_outputs=same_output,identical_decisions=same_decisions,
                             identical_trace=same_raw,measurement_core=meta['runtime']['plc_main']))
        incidents.extend(late)
        samples=np.frombuffer(plain(p/'scan.gz'),'<i8').reshape(-1,5)
        ret.append((samples[:,2]-samples[:,1])/1e3)
        rtts.append(np.frombuffer(plain(p/'wire.gz'),'<u4').reshape(-1,86)[:,1]/1e6)
        steps.append(np.frombuffer(plain(p/'steps.gz'),'<u4')/1e6)
    common={k:sum(x[k] for x in records) for k in ['ticks','frames','scans','overruns','native_skip_counter','dispatch_gaps',
                                 'response_overruns','scan_exceeds_period','confirmed_count','identical_inputs',
                                 'identical_outputs','identical_decisions','identical_trace']}
    common.update(runs=len(records),runs_with_skips=sum(r['native_skip_counter']>0 for r in records),
        scan_us=stats(np.concatenate(ret)),rtt_ms=stats(np.concatenate(rtts)),step_ms=stats(np.concatenate(steps)))
    output.mkdir(exist_ok=True,parents=True)
    writetable(output/'replication.csv',records)
    if incidents:writetable(output/'replication-gaps.csv',incidents)
    save(output/'replication.json',common)
    print('memory',str(common)[:460])
    return common

def pack(source):
    with ZipFile(PUBLIC/'timing-replication.zip','w',compression=ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(source.rglob('*')):
            if p.is_file():
                z.write(p,p.relative_to(source).as_posix(),compress_type=ZIP_STORED if p.suffix=='.gz' else ZIP_DEFLATED)
        z.write(BASE/'plc/passive.py','source/passive.py')
        z.write(W/'passive.log','run.log')

if __name__=='__main__':
    root=W/'passive'
    if '--partial' in sys.argv:summarize(root,W/'readout',True)
    elif '--verify' in sys.argv:
        summarize(root,W/'v4-repeat-verification')
        for f in ['replication.csv','replication.json','replication-gaps.csv']:
            assert digest(W/'v4-repeat-verification'/f)==digest(PUBLIC/'checks'/f)
    else:
        summarize(root,PUBLIC/'checks')
        pack(root)
