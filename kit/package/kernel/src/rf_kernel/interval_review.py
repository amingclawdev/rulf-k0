"""Effective evidence for explicit, top-level serial interval placements."""

from . import values
from .canonical import canonical_bytes, loads


def claim(event, fill, name, value):
    """Compare even JSON scalar types (e.g. true is not event number 1)."""
    body = event["body"]
    if value is None:
        if name in body:
            raise ValueError(f"Unexpected {name} at {event['seq']}")
    elif fill and name not in body:
        body[name] = value
    elif name not in body or canonical_bytes(body[name]) != canonical_bytes(value):
        raise ValueError(f"Wrong {name} at {event['seq']}")


def current(db, task, interval, inputs=None):
    """Identify each effective output by its event and logical work, in route order."""
    refs = []
    if inputs is not None:
        inputs.update(interval=interval, current=[])
    for step in interval["steps"]:
        row = db.execute(
            "SELECT v.seq, v.outputs, w.key, c.closed_seq, w.seq FROM step_value v "
            "JOIN work w ON w.task=v.task_id AND w.frame=v.frame AND w.step=v.step "
            "JOIN checkpoint c ON c.id=w.checkpoint "
            "WHERE v.task_id=? AND v.frame='' AND v.step=? ORDER BY w.seq DESC LIMIT 1",
            (task, step)).fetchone()
        if row is None or row[0] != row[3] or (refs and row[4] <= refs[-1]["seq"]):
            raise ValueError(f"Missing or out-of-order interval output for {step}")
        ref = {"step": step, "seq": row[0], "work": row[2]}
        refs.append(ref)
        if inputs is not None:
            inputs["current"].append(dict(ref, outputs=values.resolve(db, loads(row[1]))))
    return refs


def issued(db, task, bound, interval, head):
    """Do not bind a handback to a later execution or a different carrier head."""
    from .projections import StaleWrite
    if bound is None or bound["frame"] or bound["decision"] is not None:
        raise ValueError("Missing open top-level interval review")
    seen = loads(db.execute("SELECT body FROM event WHERE seq=?",
                            (bound["issued_seq"],)).fetchone()[0])["seen"]
    if (seen["interval"] != interval or seen["head"] != head
            or seen["current"] != current(db, task, interval)
            or seen["work"] != bound["key"]):
        raise StaleWrite("Interval results or carrier head changed during independent review")
    return seen


def redirect(db, task, event, seen):
    from .projections import Refused, BAD_DECISION
    interval = seen["interval"]
    outputs = event["body"]["outputs"]
    reason = outputs.get("reason")
    target = outputs.get("step", interval["start"])
    if not isinstance(reason, str) or not reason.strip():
        raise Refused(BAD_DECISION, "An interval return requires a nonblank reason", "outputs")
    if target not in interval["steps"]:
        raise Refused(BAD_DECISION, f"{target!r} is outside the reviewed interval", "outputs")
    affected = seen["current"][interval["steps"].index(target):]
    steps = {r["step"] for r in affected}
    checkpoints = {c["checkpoint"] for c in seen["covered"] if c["step"] in steps}
    writes = [w["seq"] for w in seen["writes"] if w["checkpoint"] in checkpoints]
    snapshot = db.execute("SELECT digest FROM task_snapshot WHERE task=?", (task,)).fetchone()[0]
    result = {"requested": outputs.get("step"), "target": target, "reason": reason,
              "reviewer": event["actor"], "snapshot": snapshot, "interval": interval,
              "work": seen["work"], "affected": affected, "unsafe_writes": writes}
    if writes:
        result["hold"] = "committed_writes"
    return result


def invalidate(db, task, decision, resume):
    """Retire only current values. Historical checkpoints, events and writes stay put."""
    for ref in decision["affected"]:
        step = ref["step"]
        changed = db.execute("DELETE FROM step_value WHERE task_id=? AND frame='' AND step=? "
                             "AND seq=?", (task, step, ref["seq"]))
        if changed.rowcount != 1:
            raise ValueError(f"Missing effective interval value for {step}")
        if resume:
            db.execute("INSERT INTO work_redo VALUES (?,'',?,?)", (task, step, ref["work"]))


def redo(db, task, key):
    """No other review can intervene along an interval's serial redo path."""
    row = db.execute(
        "SELECT r.decided_seq, e.body FROM review r JOIN event e ON e.seq=r.decided_seq "
        "WHERE r.task=? AND r.frame='' AND r.decision='return' "
        "ORDER BY r.issued_seq DESC LIMIT 1", (task,)).fetchone()
    decision = loads(row[1]).get("redirect") if row else None
    if decision and any(x["work"] == key for x in decision["affected"]):
        return {"decision_seq": row[0], "target": decision["target"],
                "reason": decision["reason"], "reviewer": decision["reviewer"]}
    return None


def enrich(db, gate):
    """Link review reads to the evidence actually issued and returned."""
    from .assembly import interval_for
    if gate["wrapper"] != "independent_review":
        return
    interval = interval_for(db, gate["task"], gate["n"])
    if not interval:
        return
    issued = db.execute("SELECT body FROM event WHERE seq=?", (gate["issued_seq"],)).fetchone()
    detail = {"interval": interval, "current": loads(issued[0])["seen"]["current"]}
    if gate["decision"] == "return":
        body = db.execute("SELECT body FROM event WHERE seq=?", (gate["decided_seq"],)).fetchone()
        detail["redirect"] = loads(body[0])["redirect"]
    return detail


def pending(db, task):
    """Affected steps remain unavailable as earlier plans until whole-interval acceptance.

    A second return can name a shorter suffix. Keep the union of outstanding work
    until an acceptance of the same placement and work. Old records have no redirect.
    """
    from .assembly import interval_for
    outstanding = {}
    for n, key, decision, seq in db.execute(
            "SELECT n, key, decision, decided_seq FROM review WHERE task=? AND frame='' "
            "AND n>=0 AND wrapper='independent_review' ORDER BY issued_seq", (task,)):
        if decision == "accept":
            outstanding.pop((n, key), None)
        elif decision == "return" and interval_for(db, task, n):
            row = db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()
            redirect = loads(row[0])["redirect"]
            outstanding.setdefault((n, key), set()).update(r["step"] for r in redirect["affected"])
    return set().union(*outstanding.values())
