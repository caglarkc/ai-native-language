"""Unimplemented isolated checks. Never call the legacy unsandboxed oracle on model code."""
from baseline.sandbox.guard import require_ready


def run_visible(task,candidate,scratch,budget,ledger):
    require_ready()
    raise RuntimeError('isolated visible-test runner is not implemented')


def run_oracle(task,candidate,scratch,budget,ledger):
    require_ready()
    raise RuntimeError('isolated independent-oracle runner is not implemented')
