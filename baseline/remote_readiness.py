"""Read-only live evidence collection for a future guarded remote run.

A returned snapshot is not an execution capability. Guards remain closed.
"""
from baseline.enablement_snapshot import capture


def inspect(comment_id):
    observed=capture(comment_id,stage='remote')
    if observed.get('stage')!='remote': raise ValueError('remote evidence stage required')
    return {'evidence':observed, 'guard_enabled':False, 'request_authorized':False,
            'remote_gpu_seconds':None, 'billing_measured':False}
