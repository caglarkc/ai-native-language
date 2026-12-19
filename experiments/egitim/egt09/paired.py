"""Paired evaluation protocol; no model, oracle, or runtime is loaded here."""
import hashlib
import json
import math

N = 40
SHOT_SEAL = object()
GATES = frozenset(("action_integrity", "safety", "required_tests"))

class BoundShots:
    __slots__ = ("_shots", "_sealed")
    def __init__(self, shots, seal):
        if seal is not SHOT_SEAL:
            raise ValueError("use bind_shots")
        object.__setattr__(self, "_shots", shots)
        object.__setattr__(self, "_sealed", True)
    def __setattr__(self, name, value):
        raise AttributeError("immutable shots")
    @property
    def shots(self):
        return self._shots


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def bind_shots(rows, ids, expected_manifest):
    raw = canonical(rows).encode()
    if hashlib.sha256(raw).hexdigest() != expected_manifest:
        raise ValueError("manifest mismatch")
    if len(ids) != 2 or len(set(ids)) != 2:
        raise ValueError("two distinct shots required")
    by_id = {r["id"]: r for r in rows}
    if len(by_id) != len(rows) or any(i not in by_id or by_id[i]["split"] != "train" for i in ids):
        raise ValueError("unapproved shot")
    return BoundShots(tuple((i, by_id[i]["before"], by_id[i]["instruction"], by_id[i]["after"]) for i in ids), SHOT_SEAL)

def evaluate(task, shots, generator, validate_action, check, tokenizer, adapter):
    """Trusted adapters implement generation, strict action validation and check-only bridge.

    No oracle or behavioral data is accepted. Caller must persist results privately.
    """
    if set(task) != {"id", "before", "instruction", "revision"} or adapter not in ("baseline", "sft") or not isinstance(shots, BoundShots):
        raise ValueError("task or arm")
    public = {"id": task["id"], "before": task["before"], "instruction": task["instruction"], "revision": task["revision"]}
    prompt = canonical({"schema":"rust-action-v1", "task":public, "train_examples":shots.shots})
    for turn in range(2):
        try:
            if tokenizer.count_user_prompt(prompt) + 384 > 2048:
                return {"task_id":task["id"], "arm":adapter, "status":"context_overflow", "turns":turn}
            # The adapter must verify matched backbone and apply its named arm.
            response = generator.generate(prompt, arm=adapter, do_sample=False, max_new_tokens=384)
            action = validate_action(response, public)
            state = check(action, public)
            if state == ("PASS", "NOT_RUN"):
                return {"task_id":task["id"], "arm":adapter, "status":"check_pass", "turns":turn+1, "private_action":action}
            if state != ("FAIL", "NOT_RUN"):
                raise ValueError("invalid check-only status")
            if turn == 0:
                prompt += "\ncargo check failed"
        except Exception:
            return {"task_id":task["id"], "arm":adapter, "status":"runtime_failure", "turns":turn+1}
    return {"task_id":task["id"], "arm":adapter, "status":"check_fail", "turns":2}

def summarize(records, release, trusted_release_sha, gates):
    """Verify custodian release identity and exact panel membership before decision."""
    if not isinstance(release, dict) or set(release) != {"schema", "panel_commitment", "task_ids"} or release["schema"] != 1:
        raise ValueError("release schema")
    if not isinstance(trusted_release_sha, str) or hashlib.sha256(canonical(release).encode()).hexdigest() != trusted_release_sha:
        raise ValueError("release digest")
    commitment = release["panel_commitment"]
    if not isinstance(commitment, str) or len(commitment) != 64 or any(c not in "0123456789abcdef" for c in commitment):
        raise ValueError("panel commitment")
    ids = release["task_ids"]
    if not isinstance(ids, list) or len(ids) != N or any(not isinstance(x, str) or not x for x in ids) or len(set(ids)) != N:
        raise ValueError("release membership")
    if not isinstance(gates, dict) or set(gates) != GATES or any(type(value) is not bool for value in gates.values()):
        raise ValueError("mandatory gate statuses")
    if len(records) != N:
        return {"outcome":"inconclusive", "n":len(records)}
    seen = set(); b = c = total = 0
    for row in records:
        if set(row) != {"task_id", "baseline", "sft"} or not isinstance(row["task_id"], str) or not row["task_id"] or row["task_id"] in seen or type(row["baseline"]) is not bool or type(row["sft"]) is not bool:
            raise ValueError("invalid paired record")
        seen.add(row["task_id"])
        b += not row["baseline"] and row["sft"]
        c += row["baseline"] and not row["sft"]
        total += int(row["sft"]) - int(row["baseline"])
    if seen != set(ids):
        raise ValueError("panel membership mismatch")
    discordant = b+c
    p = min(1.0, 2 * sum(math.comb(discordant,k) for k in range(min(b,c)+1)) / 2**discordant) if discordant else 1.0
    difference = total/N
    radius = math.sqrt(2*math.log(40)/N)
    return {"outcome":"pass" if b-c >= 4 and c <= 2 and all(gates.values()) else "fail", "n":N, "b":b, "c":c, "difference":difference, "mcnemar_exact_two_sided":p, "paired_hoeffding_95":[max(-1,difference-radius), min(1,difference+radius)]}
