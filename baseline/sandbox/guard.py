"""Fail-closed until the local sandbox passes independent canary review."""

def require_ready():
    raise RuntimeError('generated-Java sandbox has not passed its canaries or independent review')
