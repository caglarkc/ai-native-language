"""Trusted, bounded file check exchange for the paired EGT-09 operator."""
import hashlib
import json
import os
import re
import stat
import paired

LIMIT = 262144
# At most 80 individually bounded records plus JSON framing.
BATCH_LIMIT = 80 * (LIMIT + 1) + 1024
NAME = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
SHA = re.compile(r"^[0-9a-f]{64}$")


def digest(value):
    return hashlib.sha256(paired.canonical(value).encode()).hexdigest()


def _unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("duplicate JSON key")
        result[k] = v
    return result


def read(path, *, limit=LIMIT):
    with os.fdopen(os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)), "rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError("oversized JSON")
    return json.loads(data.decode(), object_pairs_hook=_unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("constant")))


def read_authenticated(path, trusted_sha):
    """Read and authenticate the same bounded regular-file bytes exactly once."""
    if not isinstance(trusted_sha, str) or not SHA.fullmatch(trusted_sha):
        raise ValueError("independent reply digest")
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(stream.fileno())
        if (not stat.S_ISREG(st.st_mode) or st.st_size > LIMIT or st.st_uid != os.getuid() or
            st.st_nlink != 1 or st.st_mode & 0o022):
            raise ValueError("reply file")
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT or hashlib.sha256(data).hexdigest() != trusted_sha:
        raise ValueError("reply digest")
    return json.loads(data.decode(), object_pairs_hook=_unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("constant")))

def encoded(value, *, limit=LIMIT):
    data = paired.canonical(value).encode()
    if len(data) > limit:
        raise ValueError("oversized JSON")
    return data

def create(path, value, *, limit=LIMIT):
    data = encoded(value, limit=limit)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags, 0o600), "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


class Exchange:
    def __init__(self, directory, run, release, trusted_sha, summary_release, trusted_summary_sha):
        if not isinstance(run, str) or not NAME.fullmatch(run) or not isinstance(trusted_sha, str) or not SHA.fullmatch(trusted_sha):
            raise ValueError("run or digest")
        if not isinstance(release, dict) or set(release) != {"schema", "panel_commitment", "tasks"} or type(release["schema"]) is not int or release["schema"] != 1:
            raise ValueError("release schema")
        if not isinstance(release["panel_commitment"], str) or not SHA.fullmatch(release["panel_commitment"]) or digest(release) != trusted_sha or len(paired.canonical(release).encode()) > LIMIT:
            raise ValueError("release digest")
        tasks = release["tasks"]
        if not isinstance(tasks, list) or len(tasks) != paired.N:
            raise ValueError("requires 40 tasks")
        for task in tasks:
            paired.validate_task(task)
            if not NAME.fullmatch(task["id"]):
                raise ValueError("task id")
        self.tasks = {t["id"]: json.loads(paired.canonical(t)) for t in tasks}
        if len(self.tasks) != paired.N:
            raise ValueError("duplicate task")
        if not isinstance(trusted_summary_sha, str) or not SHA.fullmatch(trusted_summary_sha) or digest(summary_release) != trusted_summary_sha:
            raise ValueError("summary release digest")
        if not isinstance(summary_release, dict) or set(summary_release) != {"schema", "panel_commitment", "task_ids"} or type(summary_release["schema"]) is not int or summary_release["schema"] != 1:
            raise ValueError("summary release schema")
        ids = summary_release["task_ids"]
        if not isinstance(ids, list) or len(ids) != paired.N or any(not isinstance(i, str) for i in ids) or len(set(ids)) != paired.N or set(ids) != set(self.tasks) or summary_release["panel_commitment"] != release["panel_commitment"]:
            raise ValueError("release membership or commitment mismatch")
        self.summary_sha = trusted_summary_sha
        self.directory, self.run, self.trusted_sha = directory, run, trusted_sha
        binding = {"run": run, "release_sha256": trusted_sha, "summary_release_sha256": trusted_summary_sha}
        p = os.path.join(directory, run + ".binding.json")
        try:
            create(p, binding)
        except FileExistsError:
            if read(p) != binding:
                raise ValueError("run already bound")

    def path(self, task, arm, turn, kind):
        return os.path.join(self.directory, ".".join((self.run, task, arm, str(turn), kind, "json")))

    def checker(self, task_id, arm, await_reply):
        if task_id not in self.tasks or arm not in ("baseline", "sft"):
            raise ValueError("task or arm")
        task = self.tasks[task_id]
        turn = [0]

        def check(action, public):
            n = turn[0]
            if n >= 2 or public != task:
                raise ValueError("task or turn")
            if n and read(self.path(task_id, arm, 0, "decision")).get("status") != "FAIL":
                raise ValueError("retry requires FAIL")
            full = json.loads(paired.canonical(action))
            if not isinstance(full, dict) or not isinstance(full.get("operations"), list) or len(full["operations"]) != 1 or not isinstance(full["operations"][0], dict):
                raise ValueError("action schema")
            full["operations"][0]["kind"] = task["kind"]
            paired.validate_bound_action(full, task)
            if paired.bridge_manifest(full, task) != action:
                raise ValueError("action binding")
            request = {"schema": 1, "release_sha256": self.trusted_sha, "run": self.run,
                       "summary_release_sha256": self.summary_sha, "task_id": task_id, "arm": arm, "turn": n,
                       "action_sha256": digest(action), "action": action}
            request_path = self.path(task_id, arm, n, "request")
            reply_path = self.path(task_id, arm, n, "reply")
            create(request_path, request)
            await_reply(request_path, reply_path)
            reply = read(reply_path)
            if not isinstance(reply, dict) or set(reply) != {"schema", "request_sha256", "status"} or type(reply["schema"]) is not int or reply["schema"] != 1 or reply["request_sha256"] != digest(request) or reply["status"] not in ("PASS", "FAIL"):
                raise ValueError("invalid reply")
            create(self.path(task_id, arm, n, "decision"),
                   {"request_sha256": digest(request), "status": reply["status"]})
            turn[0] += 1
            return reply["status"], "NOT_RUN"
        return check

    def export_checked(self, task_id, arm, turn):
        if task_id not in self.tasks or arm not in ("baseline", "sft") or type(turn) is not int or turn not in (0, 1):
            raise ValueError("export identity")
        request = read(self.path(task_id, arm, turn, "request"))
        decision = read(self.path(task_id, arm, turn, "decision"))
        if decision != {"request_sha256": digest(request), "status": "PASS"}:
            raise ValueError("only checked actions")
        handoff = {"request": request, "decision": decision}
        create(self.path(task_id, arm, turn, "handoff"), handoff)
        return handoff
