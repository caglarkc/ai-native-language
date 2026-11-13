"""Fail closed: hosted provider GPU-time budget cannot currently be enforced.

This is deliberately not configurable by environment, request, or review
comment. A different evidenced budget protocol requires reviewed code changes.
"""

def require_supported():
    raise RuntimeError('hosted GPU-seconds limit is not enforceable with the available provider evidence')
