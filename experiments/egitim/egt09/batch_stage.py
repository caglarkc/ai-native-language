"""First offline batch stage. No inference or checker is run here."""
import json
import os
import paired
import file_handoff as fh

ARMS = ("baseline", "sft")

def plan(exchange, shots):
    if not isinstance(shots, paired.BoundShots):
        raise ValueError("bound shots required")
    items = []
    for task in exchange.tasks.values():
        public = json.loads(paired.canonical(task))
        prompt = paired.canonical({"schema":"rust-action-v1", "task":public,
                                   "train_examples":shots.shots})
        for arm in ARMS:
            item = {"schema":1, "run":exchange.run, "release_sha256":exchange.trusted_sha,
                    "summary_release_sha256":exchange.summary_sha, "task_id":public["id"],
                    "arm":arm, "turn":0, "prompt":prompt}
            items.append(item)
    batch = {"schema":1, "requests":items}
    fh.create(os.path.join(exchange.directory, exchange.run + ".initial.json"), batch)
    return batch

def submit(exchange, batch, task_id, arm, response, validate_action):
    # Caller must supply the persisted, locally trusted plan; never trust a model
    # response to select its own task, arm, or turn.
    stored = fh.read(os.path.join(exchange.directory, exchange.run + ".initial.json"))
    if stored != batch or not isinstance(batch, dict) or set(batch) != {"schema", "requests"}:
        raise ValueError("initial batch mismatch")
    if task_id not in exchange.tasks or arm not in ARMS:
        raise ValueError("task or arm")
    matches = [r for r in batch["requests"] if r.get("task_id") == task_id and r.get("arm") == arm]
    if len(matches) != 1:
        raise ValueError("initial membership")
    request = matches[0]
    task = exchange.tasks[task_id]
    if (request.get("schema") != 1 or request.get("run") != exchange.run or
        request.get("release_sha256") != exchange.trusted_sha or
        request.get("summary_release_sha256") != exchange.summary_sha or request.get("turn") != 0):
        raise ValueError("initial request binding")
    # Reserve the turn before parsing. A crash or invalid answer cannot retry it.
    fh.create(exchange.path(task_id, arm, 0, "submission"),
              {"initial_sha256":fh.digest(request)})
    try:
        if not isinstance(response, str) or len(response.encode()) > fh.LIMIT:
            raise ValueError("response bound")
        parsed = validate_action(response, json.loads(paired.canonical(task)))
        action = paired.bridge_manifest(paired.validate_bound_action(parsed, task), task)
        check = {"schema":1, "release_sha256":exchange.trusted_sha, "run":exchange.run,
                 "summary_release_sha256":exchange.summary_sha, "task_id":task_id,
                 "arm":arm, "turn":0, "action_sha256":fh.digest(action), "action":action}
        fh.create(exchange.path(task_id, arm, 0, "request"), check)
        return check
    except Exception:
        # No generated text, action, or exception details go to logs or status.
        return None
