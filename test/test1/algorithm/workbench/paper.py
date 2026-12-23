
"""Derive chapter 2 tables from the selected evidence. No simulation is started."""
from __future__ import annotations
import csv
import gzip
import io
import json
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from audit_challenges import run as challenge
from common import APPS, FOCUS, HERE, IDS, digest, load, sha
from inputs import DATA, PAIRED, materialize, validate_cases, require

RESULT = HERE.parents[1] / 'results/workbench'


def reuse_table(inventory):
    rows = []
    for omitted in [None, *IDS]:
        seen = [len(set(item["scenes"]) - {omitted}) for item in inventory["signatures"]]
        used = sum(n > 0 for n in seen)
        shared = sum(n > 1 for n in seen)
        rows.append(dict(omitted=omitted or "none", signature_count=used, reused=shared,
                         reuse_percent=round(100*shared/used, 1)))
    return rows


def findings(study):
    main = study["primary"]
    methods = ("M0", "M", "B1", "B1+", "B2", "B2+")
    out = []
    for method in methods:
        records = [x for x in main if x["method"]==method and x["case"].startswith("D")]
        require(len(records)==24, method)
        direct = [x for x in records if x["diagnosis"] in ("shape","binding","prepare","release-guard")]
        counts = Counter(x["case"] for x in direct)
        row = dict(method=method,**{f"D{i}":counts[f"D{i}"] for i in range(1,5)},direct=len(direct),
                   defects=len(records),incorrect=sum(x["bad_units"] for x in records))
        require(row["direct"]==study["totals"][method]["direct"], method)
        out.append(row)
    return out


def devices(inventory):
    library=APPS/"src/devices"
    result=[]
    for kind,meta in load(library/"catalog.json")["devices"].items():
        path=library/meta["template"]
        declarations=load(path)["transport_behaviors"]
        scheduled={b["behavior_id"] for b in declarations if b["schedulable"]}
        observed=[r for r in inventory["signatures"] if r["device"]==kind]
        used={r["behavior"] for r in observed}
        require(used <= scheduled, f"Behavior declaration changed for {kind}")
        result.append(dict(device_type=kind, declarations=len(declarations), schedulable=len(scheduled),
                      used=len(used), signatures=len(observed), behaviors=" | ".join(sorted(used)),
                      template=path.relative_to(APPS).as_posix(), sha256=digest(path)))
    return result


def tables(folder):
    inv=load(folder/"e1-inventory.json")
    study=load(folder/"summary.json")
    signatures=[dict(device=r["device"],behavior=r["behavior"],signature=r["signature"],
         scene_count=len(r["scenes"]),**{s:int(s in r["scenes"]) for s in IDS}) for r in inv["signatures"]]
    coverage=[dict(scene=s,static_calls=inv["scenes"][s]["controls"]["invoke"],
           requirements=len(inv["scenes"][s]["obligations"]),
           requirement_kinds=" | ".join(inv["scenes"][s]["obligations"]),
           **{k:inv["scenes"][s]["controls"].get(k,0) for k in ("seq","repeat","par")}) for s in IDS]
    return {"device-coverage.csv":devices(inv), "signature-reuse.csv":signatures, "leave-one-out.csv":reuse_table(inv),
            "order-coverage.csv":coverage, "defect-detection.csv":findings(study)}


def encoded(rows):
    stream=io.StringIO(newline="")
    writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


def export(folder=RESULT):
    for name,rows in tables(folder).items():
        (folder/name).write_bytes(encoded(rows))


def verify(folder=RESULT):
    for name,rows in tables(folder).items():
        require((folder/name).read_bytes()==encoded(rows), name)
    expected=materialize()
    require(validate_cases()==60, "Matrix")
    study=load(folder/"summary.json")
    profiles=load(folder/'e1-inventory.json')
    require(study['design']==load(PAIRED/'cards.json'), 'candidate mapping')
    require(sum(len(x['obligations']) for x in profiles['scenes'].values())==86,'goal count')
    require(len({x for y in profiles['scenes'].values() for x in y['obligations']})==35,'goal types')
    require(sum(x['controls']['invoke'] for x in profiles['scenes'].values())==659,'static calls')
    require(Counter(x['stage'] for x in study['primary'])=={'shape':28,'binding':48,'prepare':2,'finished':378},'stage populations')
    require(all(x['replays']==3 and x['identical'] for x in study['primary'] if x['stage']=='finished'),'repeats')
    require(len(study['renames'])==54 and all(x['identical'] for x in study['renames']),'renames')
    require(sum(len(r['checks']) for r in study['open_loop'])==44,'controller frames')
    require(len(study['open_loop'])==10 and len(study['micro'])==39,'semantic probes')
    require(all(s['ok']==4 and s['checked']==4 for s in study['forms']),'legal changes')
    require(len(study['forms'])==18 and len(study['transfer'])==16,'PPR input populations')
    for method in ("M0","M"):
        orders=[x for x in study['scenes'] if x['method']==method]
        require(len(orders)==18 and sum(x['requests']for x in orders)==1759,method)
        require([x['scene'] for x in orders if not x['complete']]==['S06'],method)
    with ZipFile(folder/'evidence.zip') as z:
        get=lambda name:json.loads(z.read(name))
        frozen=get("freeze.json")
        templates=devices(profiles)
        require(len(templates)==11 and sum(t['schedulable'] for t in templates)==54,'template counts')
        require(sum(t['used'] for t in templates)==20 and sum(bool(t['used']) for t in templates)==8,'active declarations')
        for t in templates:
            require(t['sha256']==frozen['inputs'][t['template']], t['template'])
        require(load(PAIRED/'实验用例矩阵.json')==get('inputs/cases/reviewed.json'),'paired design')
        require(load(PAIRED/'protocol.json')==get('harness/protocol.json'),'protocol')
        require(len(get("inputs/micro/handwritten.json")["passed"])==13,'handwritten tests')
        for branch in ('external','edits','single','transfer'):
            for f in (PAIRED/branch).rglob('*'):
                if f.is_file():
                    rel=f.relative_to(PAIRED).as_posix()
                    require(digest(f)==sha(z.read('inputs/'+rel)),rel)
        for stem,name in [('cards.json','cases/cards.json'),('dependencies.json','dependencies.json')]:
            require(digest(PAIRED/stem)==sha(z.read('inputs/'+name)),stem)
        for k in IDS:
            require(expected[k]==frozen['builds'][k]['41']==frozen['builds'][k]['73']==frozen['builds'][k]['published'],k)
            src=DATA/'scenes'/k
            for f in src.rglob('*'):
                if f.is_file():
                    key='public/scene/'+k+'/'+f.relative_to(src).as_posix()
                    require(digest(f)==frozen['inputs'][key],key)
            require(load(src/'task-spec.json')==get('reference/'+k+'/O.json')['goal'],k)
        inputs={};refs={}
        for k in IDS:
            batch='confirmed' if k in FOCUS else 'all18'
            v='V3' if k=='S06' else 'O'
            item=study['evidence'][f'{batch}:{k}:{v}:M0']['summary']
            ref=get(f'reference/{k}/{v}.json')
            raw=json.loads(gzip.decompress(z.read('raw/'+item['sha256']+'.json.gz')))
            inputs[k]=(raw,ref['goal'])
            refs[k]=(ref['goal'],ref['order'])
        # The order of JSON object keys is immaterial to failure lists.
        def norm(rows):
            return [dict(r,failed_units=sorted(r['failed_units']),failed_checks=sorted(r['failed_checks'])) for r in rows]
        changes=challenge(inputs,refs)
        require(len(changes)==86 and norm(changes)==norm(study['challenges']),'tampering outcomes')
    print('PASS workbench: 18 scenes, 60 inputs, 456 combinations, 86 changed ledgers, 22 changes.')


if __name__=='__main__':
    if '--export' in sys.argv:export()
    verify()
