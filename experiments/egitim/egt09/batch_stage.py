"""First offline batch stage. No inference or checker is run here."""
import json
import os
import paired
import file_handoff as fh

ARMS = ("baseline", "sft")

def _open(exchange):
    if os.path.exists(os.path.join(exchange.directory, exchange.run + ".closed.json")):
        raise ValueError("batch closed")

def plan(exchange, shots):
    _open(exchange)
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
    if len(items) != 80: raise ValueError("batch size")
    for item in items: fh.encoded(item)
    batch = {"schema":1, "requests":items}
    fh.create(os.path.join(exchange.directory, exchange.run + ".initial.json"), batch, limit=fh.BATCH_LIMIT)
    return batch

def submit(exchange, batch, task_id, arm, response, validate_action):
    _open(exchange)
    # Caller must supply the persisted, locally trusted plan; never trust a model
    # response to select its own task, arm, or turn.
    stored = fh.read(os.path.join(exchange.directory, exchange.run + ".initial.json"), limit=fh.BATCH_LIMIT)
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


def _request(exchange, task_id, arm, turn):
    if task_id not in exchange.tasks or arm not in ARMS or type(turn) is not int or turn not in (0, 1):
        raise ValueError("request identity")
    request = fh.read(exchange.path(task_id, arm, turn, "request"))
    keys = {"schema", "release_sha256", "summary_release_sha256", "run", "task_id", "arm", "turn", "action_sha256", "action"}
    if (not isinstance(request, dict) or set(request) != keys or type(request["schema"]) is not int or request["schema"] != 1 or
        request["release_sha256"] != exchange.trusted_sha or request["summary_release_sha256"] != exchange.summary_sha or
        request["run"] != exchange.run or request["task_id"] != task_id or request["arm"] != arm or
        type(request["turn"]) is not int or request["turn"] != turn or fh.digest(request["action"]) != request["action_sha256"]):
        raise ValueError("request binding")
    action = json.loads(paired.canonical(request["action"]))
    if not isinstance(action, dict) or not isinstance(action.get("operations"), list) or len(action["operations"]) != 1 or not isinstance(action["operations"][0], dict):
        raise ValueError("action schema")
    action["operations"][0]["kind"] = exchange.tasks[task_id]["kind"]
    if paired.bridge_manifest(action, exchange.tasks[task_id]) != request["action"]:
        raise ValueError("action binding")
    return request

def accept_reply(exchange, task_id, arm, turn, reply_path, *, trusted_sha256=None):
    _open(exchange)
    req = _request(exchange, task_id, arm, turn)
    # Reserve before reading: absent, malformed and duplicated replies fail closed.
    decision_path = exchange.path(task_id, arm, turn, "decision")
    reservation = exchange.path(task_id, arm, turn, "reply-consumed")
    fh.create(reservation, {"request_sha256":fh.digest(req)})
    status = "INVALID"
    try:
        reply = (fh.read_authenticated(reply_path, trusted_sha256) if trusted_sha256 is not None
                 else fh.read(reply_path))
        expected = {"schema":1, "run":exchange.run, "release_sha256":exchange.trusted_sha,
                    "summary_release_sha256":exchange.summary_sha, "task_id":task_id, "arm":arm,
                    "turn":turn, "request_sha256":fh.digest(req), "action_sha256":req["action_sha256"]}
        if not isinstance(reply, dict) or set(reply) != set(expected) | {"status"} or any(type(reply[k]) is not type(v) or reply[k] != v for k,v in expected.items()) or reply["status"] not in ("PASS", "FAIL"):
            raise ValueError("reply binding")
        status = reply["status"]
    except Exception:
        pass
    fh.create(decision_path, {"request_sha256":fh.digest(req), "status":status})
    return status

def repair_request(exchange, batch, task_id, arm):
    _open(exchange)
    if fh.read(os.path.join(exchange.directory, exchange.run + ".initial.json"), limit=fh.BATCH_LIMIT) != batch:
        raise ValueError("batch mismatch")
    req = _request(exchange, task_id, arm, 0)
    if fh.read(exchange.path(task_id, arm, 0, "decision")) != {"request_sha256":fh.digest(req), "status":"FAIL"}:
        raise ValueError("repair requires check FAIL")
    rows = [r for r in batch["requests"] if r["task_id"] == task_id and r["arm"] == arm]
    if len(rows) != 1:
        raise ValueError("membership")
    initial = rows[0]
    repair = {**initial, "turn":1, "prompt":initial["prompt"] + "\ncargo check failed", "initial_sha256":fh.digest(initial)}
    fh.create(exchange.path(task_id, arm, 1, "generation"), repair)
    return repair

def submit_repair(exchange, task_id, arm, response, validate_action):
    _open(exchange)
    first = _request(exchange, task_id, arm, 0)
    if fh.read(exchange.path(task_id, arm, 0, "decision")) != {"request_sha256":fh.digest(first), "status":"FAIL"}:
        raise ValueError("repair requires check FAIL")
    repair = fh.read(exchange.path(task_id, arm, 1, "generation"))
    batch = fh.read(os.path.join(exchange.directory, exchange.run + ".initial.json"), limit=fh.BATCH_LIMIT)
    rows = [r for r in batch["requests"] if r["task_id"] == task_id and r["arm"] == arm]
    if len(rows) != 1 or repair != {**rows[0], "turn":1, "prompt":rows[0]["prompt"] + "\ncargo check failed", "initial_sha256":fh.digest(rows[0])}:
        raise ValueError("repair binding")
    fh.create(exchange.path(task_id, arm, 1, "submission"), {"generation_sha256":fh.digest(repair)})
    try:
        if not isinstance(response, str) or len(response.encode()) > fh.LIMIT:
            raise ValueError("response bound")
        task = exchange.tasks[task_id]
        parsed = validate_action(response, json.loads(paired.canonical(task)))
        action = paired.bridge_manifest(paired.validate_bound_action(parsed, task), task)
        req = {"schema":1, "release_sha256":exchange.trusted_sha, "run":exchange.run,
               "summary_release_sha256":exchange.summary_sha, "task_id":task_id, "arm":arm,
               "turn":1, "action_sha256":fh.digest(action), "action":action}
        fh.create(exchange.path(task_id, arm, 1, "request"), req)
        return req
    except Exception:
        return None

def finish(exchange, *, authorized=None):
    # A single trusted operator owns this directory; no parallel writers.
    _open(exchange)
    results = []
    for task_id in exchange.tasks:
        for arm in ARMS:
            result = {"task_id":task_id, "arm":arm, "status":"missing_or_failed"}
            for turn in (0, 1):
                try:
                    req = _request(exchange, task_id, arm, turn)
                    if turn == 1:
                        prev = _request(exchange, task_id, arm, 0)
                        first = {"request_sha256":fh.digest(prev), "status":"FAIL"}
                        if (fh.read(exchange.path(task_id, arm, 0, "decision")) != first or
                            (authorized is not None and authorized.get((task_id, arm, 0)) != first)):
                            continue
                    decision = fh.read(exchange.path(task_id, arm, turn, "decision"))
                    if (decision == {"request_sha256":fh.digest(req), "status":"PASS"} and
                        (authorized is None or authorized.get((task_id, arm, turn)) == decision)):
                        result = {"task_id":task_id, "arm":arm, "status":"checked", "request":req}
                        break
                except (OSError, ValueError, KeyError, TypeError):
                    continue
            results.append(result)
    if len(results) != 80: raise ValueError("batch size")
    for result in results: fh.encoded(result)
    bundle = {"schema":1, "run":exchange.run, "release_sha256":exchange.trusted_sha,
              "summary_release_sha256":exchange.summary_sha, "results":results}
    fh.encoded(bundle, limit=fh.BATCH_LIMIT)
    fh.create(os.path.join(exchange.directory, exchange.run + ".closed.json"),
              {"run":exchange.run, "release_sha256":exchange.trusted_sha})
    fh.create(os.path.join(exchange.directory, exchange.run + ".custodian.json"), bundle, limit=fh.BATCH_LIMIT)
    return results
