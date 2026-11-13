"""Fail closed until remote preregistration and independent review are verified."""

def require_reviewed():
    raise RuntimeError('remote preregistration and independent review are not yet verified')
