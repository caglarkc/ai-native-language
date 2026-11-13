"""Fail closed unless live reviewed evidence or a scoped worker pipe is bound."""
def require_ready():
    from baseline.guard_context import authorized
    if not authorized():
        raise RuntimeError('generated-Java sandbox has not passed its canaries or independent review')
