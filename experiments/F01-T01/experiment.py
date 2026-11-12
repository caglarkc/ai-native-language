#!/usr/bin/env python3
"""Small representation experiment; not a production compiler or benchmark."""
import collections
import hashlib
import json
import random
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OPS = {'const': 1, 'add': 2, 'emit': 3}
REVERSE = {v: k for k, v in OPS.items()}
SEED = 42
SCHEMAS = {
    'bpe': {'name':'byte-bpe-v1','framing':'sha256 schema+book, uint32 count, uint16 token IDs','book':'256 bytes plus learned vocabulary entries and merge pairs; uint32 lengths'},
    'atomic16': {'name':'atomic16-v1','framing':'sha256 schema, uint16 count and opcode; uint32 IDs/lengths as two uint16; literal bytes each uint16','ops':OPS},
    'conditional': {'name':'conditional-v1','framing':'sha256 schema, uint32 count, uint8 opcode, uint32 IDs/lengths; raw UTF-8 literal bytes','ops':OPS},
}
def schema_bytes(name):
    return json.dumps(SCHEMAS[name],sort_keys=True,separators=(',',':')).encode()

def validate(program):
    env={}
    for op, ident, value in program:
        if type(ident) is not int or not 0 <= ident <= 0xffffffff: raise ValueError('invalid id')
        if op in ('const','add') and ident in env: raise ValueError('duplicate id')
        if op=='const':
            if type(value) not in (int,str): raise ValueError('invalid const type')
            env[ident]=type(value)
        elif op=='add':
            if not isinstance(value,list) or len(value)!=2 or any(type(x) is not int or env.get(x) is not int for x in value): raise ValueError('invalid add references or types')
            env[ident]=int
        elif op=='emit':
            if value is not None or ident not in env: raise ValueError('invalid emit reference')
        else: raise ValueError('unknown opcode')
    return program

# A tiny independent oracle for this intentionally limited typed fixture language.
def evaluate(program):
    validate(program)
    env, trace = {}, []
    for op, ident, value in program:
        if op == 'const': env[ident] = value
        elif op == 'add': env[ident] = env[value[0]] + env[value[1]]
        elif op == 'emit': trace.append(env[ident])
        else: raise ValueError('unknown op')
    return trace

def canonical(program):
    return json.dumps(program, ensure_ascii=False, separators=(',', ':')).encode('utf-8')

def train_bpe(payloads, steps=32):
    vocab = [bytes([i]) for i in range(256)]
    sequences = [list(p) for p in payloads]
    merges = []
    for _ in range(steps):
        counts = collections.Counter(pair for seq in sequences for pair in zip(seq, seq[1:]))
        if not counts: break
        best = min(counts, key=lambda pair: (-counts[pair], pair))
        if counts[best] < 2: break
        index = len(vocab); vocab.append(vocab[best[0]] + vocab[best[1]]); merges.append(best)
        sequences = [merge(seq, best, index) for seq in sequences]
    return vocab, merges

def encode_bpe(payload, merges):
    seq = list(payload)
    for index, pair in enumerate(merges, start=256): seq = merge(seq, pair, index)
    return seq

def merge(seq, pair, index):
    out=[]; i=0
    while i < len(seq):
        if i+1 < len(seq) and (seq[i], seq[i+1]) == pair:
            out.append(index); i += 2
        else: out.append(seq[i]); i += 1
    return out

def pack_bpe(seq, vocab):
    return struct.pack('>I', len(seq)) + b''.join(struct.pack('>H', i) for i in seq)

def unpack_bpe(data, vocab):
    if len(data) < 4: raise ValueError('truncated')
    n = struct.unpack_from('>I', data)[0]
    if len(data) != 4 + n * 2: raise ValueError('length')
    ids = struct.unpack_from('>' + 'H'*n, data, 4)
    if any(i >= len(vocab) for i in ids): raise ValueError('unknown BPE id')
    return b''.join(vocab[i] for i in ids)

def pack_fields(program, wide):
    validate(program)
    out=bytearray(struct.pack('>I',len(program)))
    for op, ident, value in program:
        if op not in OPS or not 0 <= ident <= 0xffffffff: raise ValueError('invalid operation/id')
        out.extend(struct.pack('>H' if wide else '>B', OPS[op]))
        out.extend(struct.pack('>I', ident))
        if op == 'const':
            raw = json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf8')
            out.extend(struct.pack('>I', len(raw))); out.extend(raw)
        elif op == 'add': out.extend(struct.pack('>II', *value))
    return bytes(out)

def unpack_fields(data, wide):
    pos=0
    def take(fmt):
        nonlocal pos
        size=struct.calcsize(fmt)
        if pos+size > len(data): raise ValueError('truncated')
        result=struct.unpack_from(fmt,data,pos); pos+=size
        return result
    n,=take('>I'); result=[]
    if n > 10000: raise ValueError('resource limit')
    for _ in range(n):
        opcode,=take('>H' if wide else '>B')
        if opcode not in REVERSE: raise ValueError('unknown opcode')
        op=REVERSE[opcode]; ident,=take('>I'); value=None
        if op == 'const':
            size,=take('>I')
            if pos+size > len(data): raise ValueError('truncated literal')
            try: value=json.loads(data[pos:pos+size].decode('utf8'))
            except (UnicodeDecodeError, json.JSONDecodeError) as e: raise ValueError('invalid literal') from e
            pos+=size
        elif op == 'add': value=list(take('>II'))
        result.append([op,ident,value])
    if pos != len(data): raise ValueError('trailing')
    return validate(result)

def frame(body, book):
    return hashlib.sha256(book).digest() + body

def unframe(blob, book):
    if len(blob) < 32 or blob[:32] != hashlib.sha256(book).digest():
        raise ValueError('codebook mismatch or truncated header')
    return blob[32:]

def pack_atomic(program):
    # Atomic 16-bit opcodes, 32-bit IDs/lengths as two 16-bit fields, and UTF-8 literal byte tokens.
    validate(program)
    tokens = [len(program)]
    def u32(n):
        if not 0 <= n <= 0xffffffff: raise ValueError('invalid id')
        return [n >> 16, n & 65535]
    for op, ident, value in program:
        if op not in OPS: raise ValueError('unknown opcode')
        tokens += [OPS[op]] + u32(ident)
        if op == 'const':
            raw=json.dumps(value,ensure_ascii=False,separators=(',', ':')).encode()
            tokens += u32(len(raw)) + list(raw)
        elif op == 'add': tokens += u32(value[0]) + u32(value[1])
    return b''.join(struct.pack('>H', t) for t in tokens)

def unpack_atomic(data):
    if len(data)%2: raise ValueError('truncated token')
    tokens=struct.unpack('>'+'H'*(len(data)//2),data); pos=0
    def take():
        nonlocal pos
        if pos>=len(tokens): raise ValueError('truncated')
        value=tokens[pos]; pos+=1; return value
    def u32(): return (take()<<16)|take()
    count=take()
    if count>10000: raise ValueError('resource limit')
    result=[]
    for _ in range(count):
        opcode=take()
        if opcode not in REVERSE: raise ValueError('unknown opcode')
        op=REVERSE[opcode]; ident=u32(); value=None
        if op=='const':
            length=u32(); raw=[]
            if length>len(tokens)-pos: raise ValueError('truncated literal')
            for _ in range(length):
                byte=take()
                if byte>255: raise ValueError('unknown literal token')
                raw.append(byte)
            try: value=json.loads(bytes(raw).decode('utf8'))
            except (UnicodeDecodeError,json.JSONDecodeError) as exc: raise ValueError('invalid literal') from exc
        elif op=='add': value=[u32(),u32()]
        result.append([op,ident,value])
    if pos!=len(tokens): raise ValueError('trailing tokens')
    return validate(result)

def field_breakdown(program):
    return {'count':4, 'opcode':len(program), 'id':4*len(program), 'length':4*sum(op=='const' for op,_,_ in program), 'literal':sum(len(json.dumps(v,ensure_ascii=False,separators=(',',':')).encode()) for op,_,v in program if op=='const'), 'references':8*sum(op=='add' for op,_,_ in program), 'fingerprint':32}

def field_counts(program):
    consts=sum(op=='const' for op,_,_ in program)
    return {'program_count':1, 'opcode':len(program), 'id':len(program), 'length':consts, 'literal_payload':consts, 'references':2*sum(op=='add' for op,_,_ in program), 'literal_byte_count':field_breakdown(program)['literal']}

def main():
    random.seed(SEED)
    fixtures=json.loads((ROOT/'fixtures.json').read_text())
    training=json.loads((ROOT/'training.json').read_text())
    payloads=[canonical(f['program']) for f in fixtures]
    vocab, merges=train_bpe([canonical(f) for f in training])
    sequences=[encode_bpe(payload,merges) for payload in payloads]
    # Store every variable-length byte sequence, not only merged IDs.
    book=schema_bytes('bpe') + b''.join(struct.pack('>I',len(x))+x for x in vocab) + b''.join(struct.pack('>HH',*pair) for pair in merges)
    book_hash=hashlib.sha256(book).hexdigest()
    results=[]
    for f, payload, seq in zip(fixtures,payloads,sequences):
        program=f['program']; assert evaluate(program)==f['expected_trace']
        bpe=frame(pack_bpe(seq,vocab), book); assert unpack_bpe(unframe(bpe,book),vocab)==payload
        sizes={}
        field_book=schema_bytes('conditional')
        atomic_book=schema_bytes('atomic16')
        for name in ('atomic16','conditional'):
            schema=atomic_book if name == 'atomic16' else field_book
            body=pack_atomic(program) if name == 'atomic16' else pack_fields(program,False
            )
            blob=frame(body,schema)
            decoded=unpack_atomic(unframe(blob,schema)) if name == 'atomic16' else unpack_fields(unframe(blob,schema),False)
            assert decoded == program and evaluate(decoded)==f['expected_trace']
            sizes[name]=len(blob)
        assert evaluate(json.loads(unpack_bpe(unframe(bpe,book),vocab)))==f['expected_trace']
        results.append({'fixture':f['name'],'canonical_bytes':len(payload),'bpe_payload_with_length':len(bpe),'bpe_serialized_token_count':len(seq),'atomic16_serialized_token_count':(sizes['atomic16']-32)//2,'conditional_field_bytes':field_breakdown(program),'conditional_field_counts':field_counts(program),**sizes})
    report={'seed':SEED,'fixtures':results,'bpe_codebook_bytes':len(book),'bpe_merge_count':len(merges),'bpe_codebook_sha256':book_hash,'bpe_shared_codebook_amortization':'one complete codebook charged once for held-out corpus','atomic16_codebook_bytes':len(schema_bytes('atomic16')),'conditional_codebook_bytes':len(schema_bytes('conditional')),'model_positions_and_head_predictions':'not_measured; no model used','shared_decoder_implementation_bytes':'excluded equally for all arms','scope':'Toy BPE trained on separate synthetic programs and evaluated on held-out programs; atomic16 uses opcode tokens and typed fields, not tuned vocabulary. Literal bytes and all framing counted; no speed, learning or product claim.'}
    for name in ('bpe','atomic16','conditional'):
        report[name+'_total_bytes']=sum(row['bpe_payload_with_length' if name=='bpe' else name] for row in results)+report[name+'_codebook_bytes']
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__ == '__main__': main()
