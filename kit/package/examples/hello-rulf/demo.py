"""Run one system step and compare its receipt with the process output."""
import json
from pathlib import Path

RULE = "hello/greet.rule.json"
PROCESS = "hello/welcome.process.json"
STEP = PROCESS + "#say"


def run(s):
    s.seed(Path(__file__).parent)
    with s.open() as k:
        verified = {path: k.verification(None, path) for path in (RULE, STEP, PROCESS)}
        if not all(v["counts"] for v in verified.values()):
            raise RuntimeError("The rule, step and process must all be Verified")
        inputs = {"name": "Rulf"}
        task = s.start_task(k, PROCESS, inputs)
        result = k.outputs(task)
        if (result["state"], result["exit"], len(result["steps"])) != ("ended", "done", 1):
            raise RuntimeError("Expected one completed step")
        step = result["steps"][0]
        if (step["step"] != "say" or step["state"] != "closed"
                or step["outputs"]["greeting"] != result["outputs"]["greeting"]):
            raise RuntimeError("Greeting does not match the step receipt")
        audit = k.audit()
        if not audit["ok"] or audit["differences"]:
            raise RuntimeError("Replay did not match")

    report = {"inputs": inputs, "verification": verified, "result": result, "audit": audit}
    with (s.folder / "hello.json").open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(result["outputs"]["greeting"])
    print("Verified rule, step and process. Replayed", audit["replayed"], "events.")
    return report
