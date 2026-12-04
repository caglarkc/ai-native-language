"""Validated 0.1 package operations layered over the byte-preserving codec."""
from .codec import canonical, decode, encode, fail, parse
from .bundle import validate_package
from .provenance import validate_r, validate_trace

def read_package(data, core, artifacts):
    sections=decode(data); records={kind:payload for kind,flags,payload in sections}
    if any(kind>5 for kind in records): fail('UNSUPPORTED_FEATURE','opaque section blocks semantic use')
    if 5 in records: fail('UNSUPPORTED_FEATURE','debug section validation not implemented')
    manifest=parse(records[1]); program=parse(records[2]); validate_package(program,manifest,core,artifacts)
    provenance=parse(records[3]) if 3 in records else None
    trace=parse(records[4]) if 4 in records else None
    sources=validate_r(program,provenance) if provenance is not None else None
    if trace is not None:
        if sources is None: fail('UNSUPPORTED_FEATURE','trace source bytes unavailable')
        validate_trace(program,trace,sources)
    return {'manifest':manifest,'program':program,'provenance':provenance,'trace':trace}

def write_package(program, manifest, core, artifacts, *, provenance=None, trace=None):
    validate_package(program,manifest,core,artifacts)
    sections=[(1,1,canonical(manifest)),(2,1,canonical(program))]
    sources=None
    if provenance is not None:
        sources=validate_r(program,provenance); sections.append((3,0,canonical(provenance)))
    if trace is not None:
        if sources is None: fail('UNSUPPORTED_FEATURE','trace source bytes unavailable')
        validate_trace(program,trace,sources); sections.append((4,0,canonical(trace)))
    return encode(sections)
