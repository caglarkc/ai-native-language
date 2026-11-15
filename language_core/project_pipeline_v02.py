"""Bound P/0.2 package, revision-checked in-memory editing and target export.

This object is process-local: reopening a package does not restore the edit
ledger, history, source provenance, or crash guarantees.
"""
import copy
from .package_v02 import read_package, write_package
from .transactions_v02 import MemoryProject
from .targets_v02 import emit_bound


class BoundProject:
    def __init__(self,package,core,artifacts):
        self._core=copy.deepcopy(core)
        self._artifacts=copy.deepcopy(artifacts)
        loaded=read_package(package,self._core,self._artifacts)
        self._manifest=copy.deepcopy(loaded['manifest'])
        self._project=MemoryProject(loaded['program'])

    def snapshot(self): return self._project.snapshot()

    def apply(self,transaction_id,expected_revision,edits):
        return self._project.apply(transaction_id,expected_revision,edits)

    def rollback(self,transaction_id,expected_revision,target_revision):
        return self._project.rollback(transaction_id,expected_revision,target_revision)

    def package(self):
        return write_package(self.snapshot(),self._manifest,self._core,self._artifacts)

    def emit(self,target,*,runtime_artifact=None):
        return emit_bound(self.snapshot(),target,self._manifest,self._core,self._artifacts,runtime_artifact=runtime_artifact)
