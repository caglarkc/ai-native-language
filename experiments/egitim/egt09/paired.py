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

def validate_task(task):
    keys = {"id", "before", "instruction", "revision", "path", "start", "end", "kind", "base_sha256"}
    if not isinstance(task, dict) or set(task) != keys:
        raise ValueError("task schema")
    if any(not isinstance(task[k], str) or not task[k] for k in ("id", "before", "instruction", "revision", "path")):
        raise ValueError("task fields")
    path = task["path"]
    if path != "src/lib.rs":
        raise ValueError("task path")
    raw = task["before"].encode("utf-8")
    start, end = task["start"], task["end"]
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(raw):
        raise ValueError("task span")
    try:
        raw[:start].decode("utf-8"); raw[start:end].decode("utf-8"); raw[end:].decode("utf-8")
    except UnicodeError as exc:
        raise ValueError("non UTF-8 boundary") from exc
    if task["kind"] not in ("replace_expr", "replace_fn_body") or task["base_sha256"] != hashlib.sha256(raw).hexdigest():
        raise ValueError("task kind or base")

def validate_bound_action(action, task):
    if not isinstance(action, dict) or set(action) != {"schema_version", "fixture_id", "revision", "base_sha256", "operations"}:
        raise ValueError("action schema")
    if type(action["schema_version"]) is not int or action["schema_version"] != 1 or action["fixture_id"] != task["id"] or action["revision"] != task["revision"] or action["base_sha256"] != task["base_sha256"]:
        raise ValueError("action binding")
    ops = action["operations"]
    if not isinstance(ops, list) or len(ops) != 1 or not isinstance(ops[0], dict) or set(ops[0]) != {"kind", "path", "start", "end", "replacement"}:
        raise ValueError("one action required")
    op = ops[0]
    if any(op[k] != task[k] or type(op[k]) is not type(task[k]) for k in ("kind", "path", "start", "end")) or not isinstance(op["replacement"], str):
        raise ValueError("action outside allowed span")
    op["replacement"].encode("utf-8")
    return action

def bridge_manifest(action, task):
    validate_bound_action(action, task)
    op = action["operations"][0]
    return {**{k: action[k] for k in ("schema_version", "fixture_id", "revision", "base_sha256")},
            "operations": [{k: op[k] for k in ("path", "start", "end", "replacement")}]}

def evaluate(task, shots, generator, validate_action, check, tokenizer, adapter):
    """The trusted task is bound to the original snapshot for both turns."""
    validate_task(task)
    if adapter not in ("baseline", "sft") or not isinstance(shots, BoundShots):
        raise ValueError("task or arm")
    # Freeze caller data across both calls; check receives fresh detached copies.
    public = json.loads(canonical(task))
    prompt = canonical({"schema":"rust-action-v1", "task":public, "train_examples":shots.shots})
    for turn in range(2):
        try:
            if tokenizer.count_user_prompt(prompt) + 384 > 2048:
                return {"task_id":public["id"], "arm":adapter, "status":"context_overflow", "turns":turn}
            response = generator.generate(prompt, arm=adapter, do_sample=False, max_new_tokens=384)
            action = validate_bound_action(validate_action(response, json.loads(canonical(public))), public)
            action = json.loads(canonical(bridge_manifest(action, public)))
            state = check(json.loads(canonical(action)), json.loads(canonical(public)))
            if state == ("PASS", "NOT_RUN"):
                return {"task_id":public["id"], "arm":adapter, "status":"check_pass", "turns":turn+1, "private_action":action, "kind":public["kind"]}
            if state != ("FAIL", "NOT_RUN"):
                raise ValueError("invalid check-only status")
            if turn == 0:
                prompt += "\ncargo check failed"
        except Exception:
            return {"task_id":public["id"], "arm":adapter, "status":"runtime_failure", "turns":turn+1}
    return {"task_id":public["id"], "arm":adapter, "status":"check_fail", "turns":2}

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
