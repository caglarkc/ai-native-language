"""Worker entrypoint for the manager-owned bounded preflight child."""
import json
import sys
from pathlib import Path
import runtime_safety

def main():
    raw = sys.stdin.buffer.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("worker request too large")
    config = json.loads(raw)
    repo_root = Path(__file__).resolve().parents[3]
    runtime_safety.verify_bundle(repo_root, config["bundle_path"], config["bundle_sha256"])
    import preflight
    preflight._run_phase(**config)

if __name__ == "__main__":
    try:
        main()
    except BaseException:
        # Suppress exception text and traceback. The parent accepts only known stages.
        module = sys.modules.get("preflight")
        stage = getattr(module, "_current_stage", "admission")
        allowed = {"admission", "build", "training", "consumed_stream",
                   "probe", "publish", "final_receipt"}
        if stage not in allowed:
            stage = "admission"
        sys.stderr.write("EGT07_STAGE=" + stage + "\\n")
        sys.exit(1)

