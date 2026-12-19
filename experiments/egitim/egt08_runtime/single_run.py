"""Manager-only single SFT state machine. Dependencies are trusted adapters, not proofs."""
import fcntl
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Protocol

HEX = re.compile(r"^[0-9a-f]{64}$")
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
GATES = frozenset(("egt02", "egt03", "egt04", "egt06", "egt07", "egt17", "egt18", "f00"))
IDENTITY = frozenset(("code", "dataset", "environment", "model", "tokenizer", "profile"))

class VerifiedRuntime(Protocol):
    def verify_authorization(self, run_id: str, gates: dict, identity: dict) -> None: ...
    def verify_dataset(self, identity: dict) -> tuple[int, int]: ...
    def verify_checkpoint(self, checkpoint: dict, identity: dict) -> None: ...
    def execute_owned_phase(self, run_id: str, identity: dict, checkpoint: dict | None) -> dict: ...

class EnvironmentalInterruption(Exception):
    """Only a trusted runtime may raise this after preserving a complete checkpoint."""

class SingleRun:
    def __init__(self, root, run_id):
        self.root = Path(root)
        if not ID.fullmatch(run_id) or not self.root.is_absolute() or self.root.is_symlink() or self.root.resolve()!=self.root or not self.root.is_dir():
            raise ValueError("unsafe root or run ID")
        self.run_id = run_id
        self.claim = self.root / (run_id + ".claim")

    def _write(self, state):
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.claim, prefix=".state-", delete=False) as f:
                tmp = f.name
                json.dump(state, f, sort_keys=True, separators=(",", ":"))
                f.flush(); os.fsync(f.fileno())
            os.replace(tmp, self.claim / "state.json")
            fd = os.open(self.claim, os.O_RDONLY)
            try: os.fsync(fd)
            finally: os.close(fd)
        finally:
            if tmp and os.path.exists(tmp): os.unlink(tmp)

    def _lock(self):
        path = self.claim / "lock"
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        return os.fdopen(fd, "a+")

    def begin(self, gates, identity, runtime: VerifiedRuntime):
        if not isinstance(gates, dict) or set(gates) != GATES or any(not isinstance(x, str) or not HEX.fullmatch(x) for x in gates.values()):
            raise ValueError("missing evidence fingerprints")
        if not isinstance(identity, dict) or set(identity) != IDENTITY or any(not isinstance(x, str) or not HEX.fullmatch(x) for x in identity.values()):
            raise ValueError("identity")
        request_sha = getattr(runtime, "request_sha", None)
        if not isinstance(request_sha, str) or not HEX.fullmatch(request_sha):
            raise ValueError("start request fingerprint")
        runtime.verify_authorization(self.run_id, gates, identity)
        if runtime.verify_dataset(identity) != (128, 16):
            raise ValueError("dataset counts")
        # A permanent claim per approved ledger root prevents a second run ID.
        global_path = self.root / "single-sft.claim"
        fd = os.open(global_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as global_claim:
            json.dump({"schema":1,"run_id":self.run_id},global_claim,sort_keys=True)
            global_claim.flush(); os.fsync(global_claim.fileno())
        fd = os.open(self.root, os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
        os.mkdir(self.claim, 0o700)
        fd = os.open(self.root, os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
        self._write({"schema":1, "run_id":self.run_id, "identity":identity, "gates":gates,
                     "status":"ready", "retries":0, "checkpoint":None, "start_request_sha256":request_sha})

    def execute(self, runtime: VerifiedRuntime):
        if self.claim.is_symlink() or not self.claim.is_dir():
            raise ValueError("run not claimed")
        with self._lock() as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            state = json.loads((self.claim / "state.json").read_text())
            if state.get("run_id") != self.run_id or state.get("status") not in ("ready", "resumable"):
                raise ValueError("run unavailable or uncertain")
            runtime.verify_authorization(self.run_id, state["gates"], state["identity"])
            if runtime.verify_dataset(state["identity"]) != (128, 16):
                raise ValueError("dataset mismatch")
            checkpoint = state["checkpoint"]
            if checkpoint is not None:
                self._checkpoint(checkpoint, state["identity"], runtime)
            state["status"] = "running"
            self._write(state)  # crash leaves an uncertain claim; no automatic restart
            try:
                result = runtime.execute_owned_phase(self.run_id, state["identity"], checkpoint)
            except EnvironmentalInterruption as exc:
                candidate = getattr(exc, "checkpoint", None)
                if state["retries"] != 0:
                    state["status"] = "failed"; self._write(state); raise
                try:
                    self._checkpoint(candidate, state["identity"], runtime)
                except Exception:
                    state["status"] = "failed"; self._write(state); raise
                state.update(status="resumable", retries=1, checkpoint=candidate)
                self._write(state)
                return "resumable"
            except BaseException:
                state["status"] = "failed"; self._write(state); raise
            if not isinstance(result, dict) or set(result) != {"status", "step", "checkpoint"} or result["status"] != "complete" or result["step"] != 32:
                state["status"] = "failed"; self._write(state); raise ValueError("incomplete SFT")
            try:
                self._checkpoint(result["checkpoint"], state["identity"], runtime)
                if result["checkpoint"]["step"] != 32: raise ValueError("final step")
            except Exception:
                state["status"] = "failed"; self._write(state); raise
            state.update(status="complete", checkpoint=result["checkpoint"])
            self._write(state)
            return "complete"

    def accept_interruption(self, witness, runtime):
        """Manager-classified, separately approved same-run recovery; never automatic."""
        if self.claim.is_symlink() or not self.claim.is_dir():
            raise ValueError("run not claimed")
        with self._lock() as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            state = json.loads((self.claim / "state.json").read_text())
            if state.get("run_id") != self.run_id or state.get("status") not in ("failed", "running") or state.get("retries") != 0:
                raise ValueError("interruption unavailable")
            runtime.verify_authorization(self.run_id, state["gates"], state["identity"])
            candidate = runtime.verify_interruption(witness, self.run_id, state["identity"], state.get("start_request_sha256"))
            self._checkpoint(candidate, state["identity"], runtime)
            if candidate["step"] != 16:
                raise ValueError("only the last full step16 may resume")
            state.update(status="resumable", retries=1, checkpoint=candidate)
            self._write(state)
            return "resumable"

    def _checkpoint(self, item, identity, runtime):
        keys = {"run_id", "step", "manifest_sha256", "dataset_sha256", "sampler_sha256", "rng_sha256", "kind"}
        if not isinstance(item, dict) or set(item) != keys or item["run_id"] != self.run_id or item["kind"] != "sft" or type(item["step"]) is not int or not 1 <= item["step"] <= 32:
            raise ValueError("invalid full checkpoint")
        if item["dataset_sha256"] != identity["dataset"] or any(not isinstance(item[k], str) or not HEX.fullmatch(item[k]) for k in ("manifest_sha256", "sampler_sha256", "rng_sha256")):
            raise ValueError("checkpoint identity")
        runtime.verify_checkpoint(item, identity)
