"""Pure readiness-gated initial prompt compilation; never invokes inference."""
import hashlib
import paired
from generator import MAX_CONTEXT, MAX_NEW

ARMS = ("baseline", "sft")
GATES = frozenset(("egt02", "egt07", "egt08", "egt17"))

def digest(value):
    return hashlib.sha256(paired.canonical(value).encode()).hexdigest()

def prepare(release, release_sha, summary, summary_sha, shot_rows, shot_ids, shot_sha,
            *, evidence, readiness_guard, prompt_counter):
    """Trusted caller supplies independent hashes and an authenticating guard.

    A mock guard/counter proves control shape only. Live use additionally needs
    the real PairedGenerator and independently authenticated proof/custody.
    """
    if not isinstance(evidence, dict) or set(evidence) != GATES:
        raise ValueError("readiness evidence")
    try:
        approved = readiness_guard.verify(evidence, release_sha, summary_sha, shot_sha)
    except Exception:
        raise ValueError("readiness rejected") from None
    if approved is not True:
        raise ValueError("readiness rejected")
    if (not isinstance(release, dict) or set(release) != {"schema", "panel_commitment", "tasks"} or
        type(release["schema"]) is not int or release["schema"] != 1 or digest(release) != release_sha):
        raise ValueError("release binding")
    if (not isinstance(summary, dict) or set(summary) != {"schema", "panel_commitment", "task_ids"} or
        type(summary["schema"]) is not int or summary["schema"] != 1 or digest(summary) != summary_sha or
        summary["panel_commitment"] != release["panel_commitment"]):
        raise ValueError("summary binding")
    commitment=release["panel_commitment"]
    if not isinstance(commitment,str) or len(commitment)!=64 or any(c not in "0123456789abcdef" for c in commitment):
        raise ValueError("panel commitment")
    tasks=release["tasks"]
    if not isinstance(tasks,list) or len(tasks)!=paired.N:
        raise ValueError("task count")
    for task in tasks: paired.validate_task(task)
    ids=[task["id"] for task in tasks]
    if len(set(ids)) != paired.N or not isinstance(summary["task_ids"],list) or len(summary["task_ids"])!=paired.N or set(summary["task_ids"])!=set(ids):
        raise ValueError("membership")
    shots=paired.bind_shots(shot_rows,shot_ids,shot_sha)
    result=[]
    for task in tasks:
        prompt=paired.canonical({"schema":"rust-action-v1", "task":task, "train_examples":shots.shots})
        try:
            count=prompt_counter.count_user_prompt(prompt)
            if type(count) is not int or count <= 0: raise ValueError("counter")
            status="context_overflow" if count+MAX_NEW>MAX_CONTEXT else "ready"
        except Exception as exc:
            status="context_overflow" if type(exc) is ValueError and str(exc)=="context_overflow" else "unavailable"
        for arm in ARMS:
            row={"task_id":task["id"],"arm":arm,"status":status}
            if status=="ready": row["prompt"]=prompt
            result.append(row)
    return result
