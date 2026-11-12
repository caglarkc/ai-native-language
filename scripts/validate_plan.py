#!/usr/bin/env python3
"""Validate planning references and evidence presence, not product correctness."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "docs/plan"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def indexed(items, label):
    result = {item["id"]: item for item in items}
    require(len(result) == len(items), f"Duplicate {label} IDs")
    return result


def acyclic(graph, label):
    done, visiting = set(), set()

    def visit(node):
        require(node in graph, f"Unknown {label} dependency: {node}")
        require(node not in visiting, f"Cyclic {label} dependency: {node}")
        if node in done:
            return
        visiting.add(node)
        for dependency in graph[node]:
            visit(dependency)
        visiting.remove(node)
        done.add(node)

    for node in graph:
        visit(node)


def main():
    data = json.loads((PLAN / "ortak-dil-gorev-takibi.json").read_text())
    text = (PLAN / data["primary_plan"]).read_text()
    phases = indexed(data["phases"], "phase")
    tasks = indexed(data["tasks"], "task")
    gates = indexed([phase["gate"] for phase in phases.values()], "gate")
    states = {"planned", "ready", "in_progress", "in_review", "blocked", "rework", "completed"}
    for phase in phases.values():
        require(phase["status"] in states, f"Invalid phase status: {phase['id']}")
    acyclic({key: item["depends_on"] for key, item in phases.items()}, "phase")
    acyclic({key: item["depends_on_tasks"] for key, item in tasks.items()}, "task")
    for key, item in tasks.items():
        require(item["phase"] in phases, f"Unknown phase: {key}")
        require(item["status"] in states, f"Invalid task status: {key}")
        require(item["depends_on_phase_gate"] is None or item["depends_on_phase_gate"] in gates,
                f"Unknown gate dependency: {key}")
        require(item["status"] != "completed" or bool(item["evidence"]), f"Missing completion evidence: {key}")
        for field in ("deliverables", "acceptance", "fallback"):
            require(bool(item[field]), f"Missing {field}: {key}")
    for key, gate in gates.items():
        require(gate["status"] in {"not_run", "passed", "failed", "blocked"}, f"Invalid gate status: {key}")
        require(gate["status"] != "passed" or bool(gate["evidence"]), f"Missing gate evidence: {key}")
    require(set(re.findall(r"\bF\d{2}-T\d{2}\b", text)) == set(tasks), "Plan/task ID mismatch")
    for group in (list(phases), list(gates), data["decision_ids"], data["test_group_ids"], data["fallback_ids"]):
        require(len(group) == len(set(group)), "Duplicate reference IDs")
        for key in group:
            require(re.search(r"(?<![\w-])" + re.escape(key) + r"(?![\w-])", text), f"Missing plan reference: {key}")
    require(len(data["targets"]) == len(set(data["targets"])), "Duplicate language targets")
    for path in ("AGENTS.md", "prompts/MANAGER_START.md", "prompts/SUBAGENT_TASK.md",
                 "docs/operations/STATUS.md", "docs/operations/WORKFLOW.md", "docs/operations/agent-policy.json"):
        require((ROOT / path).is_file(), f"Missing handoff file: {path}")
    provenance = json.loads((ROOT / "docs/research/provenance.json").read_text())
    for item in provenance["files"]:
        content = (ROOT / item["path"]).read_bytes()
        require(len(content) == item["bytes"] and hashlib.sha256(content).hexdigest() == item["sha256"],
                f"Research archive changed: {item['path']}")
    print(f"PASS: {len(phases)} phases, {len(tasks)} tasks, {len(gates)} gates, {len(data['targets'])} targets; planning integrity only.")


if __name__ == "__main__":
    main()
