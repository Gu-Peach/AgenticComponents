"""A1 runs only in the offline experiment compiler.

Keep parsing, order consistency, field shape, units-as-strings and primitive types.
Drop only instance-specific compatibility at the binding sites observed in D1/D2.
Each transformation is guarded against changing source. The released checker,
runtime validation and all physical interlocks are unchanged.
"""
from __future__ import annotations

import ast
from pathlib import Path


def without_domain_binding(snapshot: Path):
    path=snapshot/"scripts/lib/scene_binding_check.py"
    src=path.read_text(encoding="utf-8-sig")
    edits=[
        ("isinstance(value,Quantity) and value.unit==unit",
         "isinstance(value,Quantity) and isinstance(value.unit,str)"),
        ("need(value in locations,'Invalid location reference')",
         "need(type(value)is str,'Location requires a string')"),
        ("need(record and record['instance']==id and record['behavior'] in allowed,'Payload redirects behavior')",
         "record = device['command_payloads'].get(id+'.'+n['behavior'],record)\n"
         "                need(record and isinstance(key,str),'Payload shape missing')"),
        ("need(len(matches)==1,'Unknown or ambiguous interface on '+str(owner.get('instance_id'))+': '+str(fields[key]))",
         "need(type(fields[key])is str,'Expected interface identifier')"),
        ("if 'tool_interface_ref' in record['fields'].values() and 'process_interface_ref' in record['fields'].values():",
         "if False:"),
        ("need(fields['giver_grasp']!=fields['receiver_grasp'],'Handoff requires distinct grasp frames')",
         "need(isinstance(fields['giver_grasp'],str) and isinstance(fields['receiver_grasp'],str),'Expected grasp identifiers')"),
        ("need(any(source in route['sources'] and target in route['targets'] for route in routes),'Transfer route is not declared for this lift')",
         "need(type(source)is str and type(target)is str,'Expected endpoint identifiers')"),
        ("need(value.value is None or value.value in stations,'Unknown indexing station at '+n['id'])",
         "pass"),
    ]
    for old,new in edits:
        if src.count(old)!=1:
            raise RuntimeError("Unexpected frozen compiler at "+old)
        src=src.replace(old,new)
    # This code comes exclusively from the hash-locked validation module, never from process.py.
    env={"__name__":"test1_typed_binding"}
    exec(compile(ast.parse(src),str(path)+"[A1]","exec"),env)
    return env["validate_inputs"]
