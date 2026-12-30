"""Run the same process on two versions of a rule in one private station."""
import json
from pathlib import Path

ROOT = Path(__file__).parent
RULE = "deadline/meets.rule.json"
PROCESS = "deadline/assess.process.json"
STEP = PROCESS + "#test"
NODES = (RULE, STEP, PROCESS)
INPUTS = {"elapsed_ms": 4000}


def require(value, message):
    if not value:
        raise RuntimeError(message)


def qualification(k, expected):
    records = {path: k.verification(None, path) for path in NODES}
    for path, r in records.items():
        require(r["counts"] is expected, f"Unexpected verification for {path}: {r['reason']}")
    return records


def run_version(s, k, root):
    versions = qualification(k, True)
    task = s.start_task(k, PROCESS, INPUTS)
    result = k.outputs(task)
    for path in (RULE, PROCESS):
        require(k.read(task, path) == (root / "definitions" / path).read_bytes(),
                f"Wrong pinned definition: {path}")
    require(result["state"] == "ended" and result["exit"] == "done", "Run did not finish")
    step, = result["steps"]
    require(step["state"] == "closed" and step["step"] == "test"
            and step["outputs"]["passed"] is result["outputs"]["passed"], "Bad step receipt")
    return {"verification": versions, "result": result, "publication": k.published()["commit_oid"]}


def publish(k, task):
    k.publish(task, head=k.candidate_head(task)[0], base=k.candidate_base(task),
              actor="person:publisher")


def run(s):
    old, new = ROOT / "v1", ROOT / "v2"
    s.seed(old)
    with s.open() as k:
        first = run_version(s, k, old)

    # Retain the same station. Only the indexed method and case sources change here.
    s.set_project(new)
    with s.open() as k:
        task = k.start("Change the time limit", publication=first["publication"],
                       actor="agent:editor").task
        rule = (new / "definitions" / RULE).read_text(encoding="utf-8")
        k.write(task, RULE, rule, head=k.candidate_head(task)[0], actor="agent:editor")
        publish(k, task)
        stale = qualification(k, False)

        # Reattach on the new publication. Verify the rule before the bound step.
        task = k.start("Check the new version", publication=k.published()["commit_oid"],
                       actor="agent:installer").task
        for path in NODES:
            if path != STEP:
                k.attach(task, path, head=k.candidate_head(task)[0], actor="agent:installer")
            k.verify(task, path, head=k.candidate_head(task)[0], actor="agent:checker")
            require(k.verification(task, path)["counts"], f"Verification failed: {path}")
        publish(k, task)
        second = run_version(s, k, new)
        require(first["publication"] != second["publication"], "Expected a new publication")
        require(k.outputs(first["result"]["task"]) == first["result"], "Old result changed")
        earlier = first["result"]["outputs"]["passed"]
        later = second["result"]["outputs"]["passed"]
        require(earlier is True and later is False, "The example did not distinguish the limits")
        for path in NODES:
            require(second["verification"][path]["record_seq"] >
                    first["verification"][path]["record_seq"], f"No fresh evidence: {path}")
        audit = k.audit()
        require(audit["ok"] and not audit["differences"], "Replay did not match")

    report = {"inputs": INPUTS, "v1": first, "after_rule_edit": stale, "v2": second,
              "audit": audit}
    with (s.folder / "rule-change.json").open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"Same 4000 ms input. Passed under v1: {earlier}. Passed under v2: {later}.")
    print("Old verification stopped counting for the rule, step and process.")
    print("All three verified again. Replayed", audit["replayed"], "events.")
    return report
