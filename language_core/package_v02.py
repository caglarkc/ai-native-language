"""Experimental AIPRG01 codec transport for the separate P 0.2 schema."""
from .codec import canonical, decode, encode, fail, parse
from .bundle import resolve
from .schema_v02 import validate

def write_package(program,manifest,core,artifacts):
    resolve(manifest,core,artifacts,supported_semantic=('0.2',));validate(program)
    return encode([(1,1,canonical(manifest)),(2,1,canonical(program))])

def read_package(data,core,artifacts):
    sections=decode(data)
    if len(sections)!=2: fail('UNSUPPORTED_FEATURE','0.2 auxiliary sections not implemented')
    manifest=parse(sections[0][2]);program=parse(sections[1][2]);resolve(manifest,core,artifacts,supported_semantic=('0.2',));validate(program)
    return {'manifest':manifest,'program':program}
