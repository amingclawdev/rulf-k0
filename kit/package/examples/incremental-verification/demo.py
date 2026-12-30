"""Supply observations and votes to two real K0 tasks. The contract chooses the checks."""
import csv
import json
from pathlib import Path

from rf_kernel import canonical, member_ports, review_reads
from station import Station, require, save
import check_results

HERE = Path(__file__).parent
PROCESS = "clock_review/track.process.json"
METER, CUSTODIAN = "agent:meter", "agent:custodian"


def exercise(s, k, data, reuse, *, fresh=False):
    plan = dict(data["plan"])
    if fresh:
        plan["rounds"] = 1
    task = s.start_task(k, PROCESS, plan)
    index, previous = 0, None
    while (point := k._checkpoint(task, with_inputs=True)) is not None:
        require(index < plan["rounds"], "Unexpected extra checkpoint")
        trial = data["rounds"][index]
        if point["step"] == "observe":
            require(point["inputs"] == dict(ids=plan["ids"], lines=plan["lines"]), "Wrong plan")
            actor, reply = METER, dict(packet=trial["packet"])
        elif point["step"] == "confirm":
            report = point["inputs"]["report"]
            require(report["round"] == index + 1, "Out-of-order report")
            action = trial["action"] if reuse else "hold"
            current = canonical.digest(report)
            actor = CUSTODIAN
            reply = dict(vote="hold" if action == "hold" else "adopt",
                         ticket=previous if action == "old_ticket" else current)
            if reuse and not fresh and index == 0:
                # A real refusal must leave the same checkpoint and event head.
                tip = k.tip()
                try:
                    k.hand_back(task, point["id"], reply, actor=METER)
                except ValueError as exc:
                    require(getattr(exc, "code", None) == "appointment_denied"
                            and tip == k.tip() and point["id"] == k.checkpoint(task)["id"],
                            "Wrong refusal or a side effect")
                    save(s.folder / "refusal.json", dict(code=exc.code, unchanged_tip=tip,
                                                         checkpoint=point["id"]))
                else:
                    raise ValueError("Meter answered for the custodian")
            index += 1
            previous = reply["ticket"]
        else:
            raise ValueError("Unexpected agent step")
        k.hand_back(task, point["id"], reply, actor=actor)
    result = k.outputs(task)
    require(index == plan["rounds"] and result["state"] == "ended" and result["exit"] == "done",
            "Run did not close")
    return result


def trace(k, output):
    events = review_reads.task_events(k.db, output["task"])["events"]
    by_number = {e["seq"]: e for e in events}
    require(len(events) == 2 * len(output["steps"]) + 2 and all(e["active"] for e in events),
            "Task event coverage")
    for step in output["steps"]:
        event = by_number[step["closed_seq"]]
        who = {"observe": METER, "confirm": CUSTODIAN}.get(step["step"], "system")
        require(event["actor"] == who and event["kind"] == "step_output"
                and event["step"] == step["step"], "Step attribution")
        for key in ("bank", "work"):
            ref = step["outputs"].get(key)
            if ref is not None:
                require(member_ports.reference(k.value(ref["name"])["value"]) == ref,
                        "Bad member reference")


def controls(s, k, data):
    for n in (0, -1):
        task = s.start_task(k, PROCESS, dict(data["plan"], rounds=n))
        result = k.outputs(task)
        require(result["exit"] == "invalid" and result["outputs"]["accepted"] is False
                and len(result["steps"]) == 1, "Invalid round count accepted")
        save(s.folder / f"guard{n}.json", result)
    fresh = exercise(s, k, data, True, fresh=True)
    require(sum(x["step"] == "check" for x in fresh["steps"]) == len(data["plan"]["ids"]),
            "Another task did not start empty")
    save(s.folder / "fresh.json", fresh)


def trial(folder, data, reuse):
    folder.mkdir()
    s = Station(folder)
    try:
        s.seed(HERE)
        with s.open() as k:
            result = exercise(s, k, data, reuse)
            trace(k, result)
            save(folder / "outputs.json", result)
            if reuse:
                controls(s, k, data)
            audit = k.audit()
            require(audit["ok"] and not audit["differences"] and audit["events"] == audit["replayed"],
                    "Event replay failed")
            save(folder / "audit.json", audit)
            print(folder.name, len(result["steps"]), "task steps,", audit["replayed"],
                  "station events replayed", flush=True)
    finally:
        s.close()


def run(s):
    data = check_results.load(HERE / "packets.json")
    trial(s.folder / "full", data, False)
    trial(s.folder / "incremental", data, True)
    full, incremental = (check_results.load(s.folder / label / "outputs.json")
                         for label in ("full", "incremental"))
    summary = check_results.verify(data, full, incremental)
    save(s.folder / "summary.json", summary)
    with (s.folder / "rounds.csv").open("x", encoding="utf-8", newline="") as stream:
        table = csv.writer(stream)
        table.writerow(["round", "scenario", "limit_ns", "base", "checked", "reused",
                        "invalid", "late", "passed", "adopted"])
        steps = incremental["steps"]
        for i, item in enumerate(steps):
            if item["step"] == "sumup":
                report = item["outputs"]["report"]
                n = report["round"]
                table.writerow([n, data["rounds"][n-1]["name"], report["limit"], report["base"],
                                *[" ".join(report[k]) for k in ("changed", "reused", "invalid", "late")],
                                report["passed"], steps[i+2]["outputs"]["accepted"]])
    print(json.dumps(summary, indent=2))
    return summary
