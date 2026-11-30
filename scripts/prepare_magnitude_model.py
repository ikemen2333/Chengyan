"""Create an isolated GGUF copy with a smaller declared context; preserve all tensor bytes.

Magnitude 0.2.15 assesses the full GGUF context and exposes no context-size override.
The original Ollama files are never edited or hard-linked to the writable target.
"""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import struct

ROOT=Path(__file__).resolve().parent.parent
SCALARS={0:('B',1),1:('b',1),2:('H',2),3:('h',2),4:('I',4),5:('i',4),
         6:('f',4),7:('?',1),10:('Q',8),11:('q',8),12:('d',8)}


def inspect(path):
    with path.open('rb') as f:
        def read(fmt):
            size=struct.calcsize('<'+fmt); blob=f.read(size)
            if len(blob)!=size: raise ValueError('Truncated GGUF')
            return struct.unpack('<'+fmt,blob)[0]
        def string():
            count=read('Q')
            if count>100_000_000: raise ValueError('GGUF string too large')
            blob=f.read(count)
            if len(blob)!=count: raise ValueError('Truncated GGUF string')
            return blob.decode('utf-8')
        def value(kind):
            if kind in SCALARS: return read(SCALARS[kind][0])
            if kind==8: return string()
            if kind==9:
                item=read('I'); count=read('Q')
                if item in SCALARS: f.seek(count*SCALARS[item][1],1)
                else:
                    for _ in range(count): value(item)
                return None
            raise ValueError('Unknown GGUF metadata type')
        if f.read(4)!=b'GGUF' or read('I') not in (2,3): raise ValueError('Unsupported GGUF')
        tensors=read('Q'); count=read('Q'); found=None; alignment=32
        for _ in range(count):
            key=string(); kind=read('I'); offset=f.tell(); val=value(kind)
            if key=='general.alignment': alignment=int(val)
            if key.endswith('.context_length'):
                if found: raise ValueError('Ambiguous context metadata')
                if kind not in (4,10): raise ValueError('Unsupported context type')
                found={'key':key,'offset':offset,'kind':kind,'value':val}
        for _ in range(tensors):
            string(); dimensions=read('I'); f.seek(dimensions*8+4+8,1)
        offset=(f.tell()+alignment-1)//alignment*alignment
        if not found or offset>=path.stat().st_size: raise ValueError('Incomplete GGUF')
        return found,offset


def tensor_digest(path,offset):
    h=hashlib.sha256()
    with path.open('rb') as f:
        f.seek(offset)
        while data:=f.read(8*1024*1024): h.update(data)
    return h.hexdigest()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--size',choices=['4b','9b'],default='9b')
    args=parser.parse_args()
    store=ROOT/'app/data/models'
    manifest=json.loads((store/f'manifests/registry.ollama.ai/library/qwen3.5/{args.size}-q4_K_M').read_text())
    paths={layer['mediaType']:store/'blobs'/layer['digest'].replace(':','-') for layer in manifest['layers']}
    source=paths['application/vnd.ollama.image.model']; projector=paths['application/vnd.ollama.image.projector']
    target_dir=ROOT/f'.tools/magnitude/qwen-{args.size}-4096'; target_dir.mkdir(parents=True,exist_ok=True)
    target=target_dir/f'Qwen3.5-{args.size.upper()}-Q4_K_M-ctx4096.gguf'
    original,offset=inspect(source)
    if not target.exists():
        partial=target.with_suffix('.partial'); shutil.copyfile(source,partial)
        with partial.open('r+b') as f:
            f.seek(original['offset']); f.write(struct.pack('<'+SCALARS[original['kind']][0],4096))
        partial.replace(target)
    changed,new_offset=inspect(target)
    assert changed['value']==4096 and new_offset==offset
    with source.open('rb') as a,target.open('rb') as b:
        before=a.read(offset); after=bytearray(b.read(offset))
    start=original['offset']; size=SCALARS[original['kind']][1]
    after[start:start+size]=before[start:start+size]
    assert bytes(after)==before,'Additional metadata changed'
    digest=tensor_digest(source,offset)
    assert tensor_digest(target,offset)==digest,'Tensor bytes changed'
    projected=target_dir/f'mmproj-Qwen3.5-{args.size.upper()}.gguf'
    if not projected.exists(): shutil.copyfile(projector,projected)
    with projector.open('rb') as a,projected.open('rb') as b:
        assert hashlib.file_digest(a,'sha256').digest()==hashlib.file_digest(b,'sha256').digest()
    report={'original_context':original['value'],'declared_context':4096,'changed_metadata_key':original['key'],
            'tensor_sha256':digest,'tensor_bytes_identical':True,'original_files_modified':False,
            'projector_bytes_identical':True}
    (target_dir/'verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__': main()
