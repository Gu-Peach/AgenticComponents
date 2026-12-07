"""Prepare a distributable GLB from a Visual Components export. Preserve node and accessor IDs."""
import argparse
import hashlib
import json
import math
import struct
from pathlib import Path
from tempfile import NamedTemporaryFile

FOLDER = Path(__file__).resolve().parents[1] / 'public/scene/S11/Door assembly'
PUBLISHED_MODEL = FOLDER / 'Door assembly.glb'

def build(source: Path, target: Path):
    raw = source.read_bytes()
    if len(raw) < 28 or struct.unpack_from('<4sII', raw) != (b'glTF', 2, len(raw)) or raw[16:20] != b'JSON':
        raise ValueError('Expected an embedded GLB 2.0 source')
    json_size = struct.unpack_from('<I', raw, 12)[0]
    if raw[24+json_size:28+json_size] != b'BIN\0':
        raise ValueError('Missing GLB binary chunk')
    doc = json.loads(raw[20:20+json_size])
    nodes = doc['nodes']
    parents = {child: i for i, node in enumerate(nodes) for child in node.get('children', [])}
    invalid = {i for i, node in enumerate(nodes) if any(
        not isinstance(v, (int, float)) or not math.isfinite(v) for v in node.get('matrix', []))}
    for i in invalid:
        ancestry = []
        j = i
        while j in parents:
            ancestry.append(nodes[j].get('name', ''))
            j = parents[j]
        if not (ancestry[0].startswith(('spark1_', 'spark2_')) or any(n.startswith('FenceBuilder') for n in ancestry)):
            raise ValueError('Unexpected invalid transform on ' + ancestry[0])
        nodes[parents[i]]['children'].remove(i)
        nodes[i].pop('matrix')
    # VC repeats geometry in independent views. Share identical bytes without
    # changing the valid meshes, hierarchy, texture content or animation frames.
    source = memoryview(raw)[28+json_size:]
    binary = bytearray()
    offsets = {}
    for view in doc['bufferViews']:
        assert view['buffer'] == 0
        start = view.get('byteOffset', 0)
        data = source[start:start+view['byteLength']]
        key = (len(data), hashlib.sha256(data).digest())
        if key not in offsets:
            binary.extend(b'\0' * (-len(binary) % 4))
            offsets[key] = len(binary)
            binary.extend(data)
        view['byteOffset'] = offsets[key]
    doc['buffers'][0]['byteLength'] = len(binary)
    binary.extend(b'\0' * (-len(binary) % 4))
    meta = json.dumps(doc, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
    meta += b' ' * (-len(meta) % 4)
    result = struct.pack('<4sIIII', b'glTF', 2, 28+len(meta)+len(binary), len(meta), 0x4e4f534a) + meta + struct.pack('<II',len(binary),0x004e4942) + binary
    if not target.exists() or target.read_bytes() != result:
        tmp = None
        try:
            with NamedTemporaryFile(dir=target.parent, prefix=target.name+'.', suffix='.tmp', delete=False) as out:
                tmp = Path(out.name)
                out.write(result)
            tmp.replace(target)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
    print(f'{len(invalid)} invalid decorative nodes excluded; model SHA-256 {hashlib.sha256(result).hexdigest()}')

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Original Visual Components export')
    parser.add_argument('--output', type=Path, default=PUBLISHED_MODEL, help='Destination GLB (default: the S11 scene model)')
    args = parser.parse_args()
    build(args.source, args.output)
