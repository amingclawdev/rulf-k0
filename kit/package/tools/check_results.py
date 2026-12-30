"""Cross-check two K0 task exports against the synthetic packets, with no K0 imports."""

import argparse
import hashlib
import json
from pathlib import Path


PROCESS = "clock_review/track.process.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encode(value):
    # Typed comparison matters here. In Python, True == 1.
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def member(value):
    data = encode(value)
    header = f"blob {len(data)}\0".encode("ascii")
    return {"kind": "value", "name": hashlib.sha256(header + data).hexdigest()}


def natural(x):
    return type(x) is int and 0 <= x < 2**63


def fields(row, names):
    return (isinstance(row, dict) and row.keys() == names
            and all(type(v) is bool if k == "calls" else natural(v) for k, v in row.items()))


def peak(rows, lines):
    """Read all pairs afresh, including those that the incremental task skipped."""
    if len(rows) != 2 * lines + 1:
        return -1
    end = rows[-1]
    if not fields(end, {"ended", "bytes at most", "more"}) or end["ended"] or end["more"]:
        return -1
    times = []
    for line, (request, reply) in enumerate(zip(rows[:-1:2], rows[1::2], strict=True), 1):
        if not fields(request, {"line", "sent", "bytes", "calls"}):
            return -1
        if not fields(reply, {"line", "nanoseconds", "bytes", "own"}):
            return -1
        if request["line"] != line or reply["line"] != line:
            return -1
        times.append(reply["nanoseconds"])
    return max(times)


def scan(packet, ids, lines):
    """Check the experiment's input envelope. Bad inner records are test data."""
    require(packet.keys() == {"limit", "parts"} and natural(packet["limit"])
            and packet["limit"] > 0, "invalid report limit or packet")
    parts = packet["parts"]
    require(isinstance(parts, list) and [part["id"] for part in parts] == ids,
            "unexpected segment list")
    slots = {}
    for part in parts:
        require(part.keys() == {"id", "rows", "env"} and isinstance(part["rows"], list)
                and isinstance(part["env"], str) and part["env"], "bad segment envelope")
        ns = peak(part["rows"], lines)
        key = digest({"part": part, "lines": lines})
        slots[part["id"]] = {"peak": ns, "valid": ns >= 0, "key": key}
    return slots


class Trace:
    """Consume exactly the steps implied by the input and the last adopted round."""

    def __init__(self, label, result):
        self.label = label
        require(result["process"] == PROCESS and result["state"] == "ended"
                and result["exit"] == "done" and encode(result["form"]) == b"1",
                f"{label} needs a completed track task")
        require(isinstance(result["steps"], list) and isinstance(result["task"], str)
                and result["task"], f"{label} missing task or steps")
        self.steps = iter(result["steps"])
        self.last_seq = 0
        self.executions = set()
        self.checks = 0
        self.bank = dict(round=0, accepted=0, slots={})
        self.adopted_parts = {}
        self.ticket = None
        self.take("begin", "observe", dict(bank=member(self.bank), empty={},
                                           go="start", negative=False))

    def take(self, name, target, outputs):
        step = next(self.steps, None)
        at = f"{self.label}, after event {self.last_seq}, expected {name}"
        require(step is not None and step["step"] == name and step["to"] == target,
                f"{at} leading to {target}")
        role = "agent" if name in ("observe", "confirm") else "system"
        require(step["process"] == PROCESS and step["holder"] == role and step["frame"] == ""
                and step["state"] == "closed" and step["wrapper"] is None, f"{at} in track")
        issued, closed = step["issued_seq"], step["closed_seq"]
        execution = step["execution"]
        require(natural(issued) and natural(closed) and self.last_seq < issued < closed
                and isinstance(execution, str) and execution and execution not in self.executions,
                f"{at} with a fresh execution and increasing event numbers")
        self.executions.add(execution)
        self.last_seq = closed
        require(encode(step["outputs"]) == encode(outputs), f"{at} has different outputs")
        if name == "check":
            self.checks += 1
        return step["outputs"]

    def assess(self, plan, packet, slots, action):
        ids = plan["ids"]
        number = self.bank["round"] + 1
        self.take("observe", "plan", dict(packet=packet))

        # Compare original segments directly. The report limit is outside the segment.
        parts = {p["id"]: encode(p) for p in packet["parts"]}
        reused = [key for key in ids if parts[key] == self.adopted_parts.get(key)]
        changed = [key for key in ids if key not in reused]
        evidence = digest(dict(ids=ids, lines=plan["lines"], packet=packet))
        meta = dict(round=number, base=self.bank["accepted"], evidence=evidence,
                    ok=True, limit=packet["limit"], reused=reused, changed=changed)
        measured = {key: slots[key] for key in reused}
        work = member(dict(todo=changed, slots=measured))
        self.take("plan", "check" if changed else "sumup",
                  dict(go="check" if changed else "sum", work=work, meta=meta))
        for pos, key in enumerate(changed, 1):
            measured[key] = slots[key]
            left = changed[pos:]
            work = member(dict(todo=left, slots=measured))
            self.take("check", "check" if left else "sumup",
                      dict(go="more" if left else "sum", measured=key, work=work))

        invalid = [key for key in ids if not slots[key]["valid"]]
        late = [key for key in ids if slots[key]["peak"] > packet["limit"]]
        report = dict(meta, invalid=invalid, late=late, passed=not (invalid or late))
        recorded = self.take("sumup", "confirm", dict(report=report))["report"]
        require(action in ("adopt", "hold", "old_ticket"), "unknown custodian action")
        vote = "hold" if action == "hold" else "adopt"
        current = digest(report)
        ticket = self.ticket if action == "old_ticket" else current
        require(ticket is not None, "missing earlier ticket")
        self.take("confirm", "settle", dict(ticket=ticket, vote=vote))
        self.ticket = ticket
        accepted = report["passed"] and vote == "adopt" and ticket == current
        self.bank["round"] = number
        if accepted:
            self.bank.update(accepted=number, slots=slots)
            self.adopted_parts = parts
        last = number == plan["rounds"]
        self.take("settle", "exit:done" if last else "observe",
                  dict(accepted=accepted, bank=member(self.bank), go="done" if last else "again"))
        self.final = dict(final=self.bank, accepted=accepted, report=report, exit="done")
        return recorded

    def finish(self, result):
        require(list(self.steps) == [], f"{self.label} has extra steps")
        require(encode(result["outputs"]) == encode(self.final), f"{self.label} final state")


def verify(packets, full, incremental):
    """Raise ValueError on any discrepancy. No target totals are inputs to this check."""
    try:
        plan, rounds = packets["plan"], packets["rounds"]
        ids, lines = plan["ids"], plan["lines"]
        require(isinstance(ids, list) and ids and all(isinstance(i, str) and i for i in ids)
                and len(set(ids)) == len(ids), "invalid segment IDs")
        require(natural(lines) and lines > 0 and isinstance(rounds, list) and rounds
                and natural(plan["rounds"]) and len(rounds) == plan["rounds"], "invalid plan")
        all_steps, reuse = Trace("full", full), Trace("incremental", incremental)
        matched = reused = passed = adopted = 0
        for trial in rounds:
            packet = trial["packet"]
            slots = scan(packet, ids, lines)
            first = all_steps.assess(plan, packet, slots, "hold")
            second = reuse.assess(plan, packet, slots, trial["action"])
            for field in ("round", "evidence", "limit", "ok", "passed", "invalid", "late"):
                require(encode(first[field]) == encode(second[field]),
                        f"round {first['round']} differs on {field}")
            matched += 1
            reused += len(second["reused"])
            passed += second["passed"]
            adopted += reuse.final["accepted"]
        all_steps.finish(full)
        reuse.finish(incremental)
        return dict(rounds=len(rounds), full_checks=all_steps.checks,
                    incremental_checks=reuse.checks, reused=reused, matched=matched,
                    passed=passed, adopted=adopted)
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise ValueError(f"malformed input or incomplete trace ({exc})") from exc


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate name in JSON")
    return obj


def reject_number(text):
    raise ValueError(f"integer required, got {text}")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique,
                      parse_float=reject_number, parse_constant=reject_number)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("packets", "full", "incremental"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    try:
        counts = verify(load(args.packets), load(args.full), load(args.incremental))
    except (ValueError, OSError) as error:
        parser.exit(1, f"Check failed: {error}\n")
    print(json.dumps(counts, indent=2))
