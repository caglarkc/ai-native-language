"""Fail closed unless live reviewed evidence or a scoped worker pipe is bound."""
def require_reviewed():
    from baseline.guard_context import authorized
    if not authorized():
        raise RuntimeError('remote preregistration and independent review are not yet verified')
