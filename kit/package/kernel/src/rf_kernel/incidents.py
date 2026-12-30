"""Read the local exception facts. No writes, policy callbacks or recovery actions.

Site and branch identify the owner's archive of this store. A detached report
does not establish custody. Consumers must read back the referenced evidence.
"""
from . import canonical, projections, store


def _text(value):
    if type(value) is not str or not value.strip():
        raise ValueError("A nonempty identity or evidence reference is required")
    return value


def _report(site, branch, state, **facts):
    return dict(form="rf-exception/1", site=_text(site), branch=_text(branch),
                state=state, **facts)


def external_report(origin, reference, *, site, branch):
    """Preserve an explicit external observation without asserting a local event."""
    if origin not in ("agent", "client"):
        raise ValueError("Expected agent or client")
    return _report(site, branch, "reported", origin=origin, reference=_text(reference))


def _event(db, task, seq):
    row = db.execute("SELECT * FROM event WHERE task_id=? AND seq=?", (task, seq)).fetchone()
    if row is None:
        raise ValueError("Missing incident source")
    event = store._stored(row)
    saved = event.pop("hash")
    if event["stream"] != "runs" or event["subject"] != task or canonical.digest(event) != saved:
        raise ValueError("Inconsistent incident source")
    if event["kind"] in ("run_failed", "tool_failed", "tool_retried") and (
            event["actor"] != "system" or event["by_hand"]):
        raise ValueError("Unexpected system event writer")
    if event["kind"] == "step_output":
        event["body"] = projections.event_body(db, row["body"])
    return event, saved


def _closure(db, task, evidence):
    if task["state"] != "ended":
        if evidence["end_kind"] is not None or evidence["end_seq"] is not None:
            raise ValueError("An open task has terminal evidence")
        return None
    event, _ = _event(db, task["id"], task["ended_seq"])
    if (event["kind"] != "task_ended" or event["body"].get("exit") != task["exit"]
            or evidence["end_seq"] != task["ended_seq"] or evidence["end_exit"] != task["exit"]):
        raise ValueError("Inconsistent task end")
    code = evidence["end_kind"]
    if code in (projections.END_ROUTE, projections.END_DECLARED):
        return None
    if code != task["exit"] or (code == projections.ABANDONED and not (
            event["by_hand"] and event["actor"].startswith("person:")
            and event["body"].get("abandon") is True)):
        raise ValueError("Unconfirmed terminal exception")
    return code


def _terminal(db, task, item, event):
    code, seq = item["kind"], item["seq"]
    if code in (projections.CALL_DEPTH_EXIT, projections.ABANDONED):
        return event["kind"] == "task_ended" and seq == task["ended_seq"]
    if code not in (projections.NONCONVERGENT, projections.STOPPED):
        return False
    body = event["body"]
    if event["kind"] != "step_output" or seq >= task["ended_seq"]:
        return False
    decision = body.get("outputs", {}).get("decision")
    valid = (decision == "return" if code == projections.NONCONVERGENT else
             decision == "stop" or decision == "return" and
             (body.get("redirect") or {}).get("unsafe_writes"))
    if not valid or body.get("to") != projections.EXIT_PREFIX + code:
        return False
    gate = db.execute(
        "SELECT c.holder, c.execution, w.holder AS actor FROM checkpoint c "
        "JOIN wrapper_checkpoint x ON x.id=c.id AND x.task=c.task_id "
        "JOIN task_wrapper w ON w.task=x.task AND w.n=x.n "
        "WHERE c.task_id=? AND c.id=? AND c.state='closed' AND c.closed_seq=?",
        (task["id"], item["checkpoint"], seq)).fetchone()
    return (gate is not None and event["actor"] == gate["actor"] and event["by_hand"]
            and gate["execution"] == event["execution"] and event["step"] == item["step"]
            and body.get("frame", "") == item["frame"] and body.get("checkpoint") == item["checkpoint"])


def _status(db, task, evidence, item, event):
    kind, body = event["kind"], event["body"]
    seq, retry, code = item["seq"], item["retried_seq"], item["kind"]
    if code not in projections.FAILURE_CODES:
        if retry is not None or not _terminal(db, task, item, event):
            raise ValueError("Inconsistent terminal exception")
        return "closed"

    tool = kind == "tool_failed"
    if (kind not in ("run_failed", "tool_failed") or body.get("code") != code
            or body.get("reason") != item["reason"] or body.get("checkpoint") != item["checkpoint"]):
        raise ValueError("Failure differs from its event")
    if tool:
        _text(body.get("branch"))
        _text(body.get("group"))
        if (code != projections.METHOD_FAILED or body.get("task") != task["id"]
                or body.get("version") != evidence["digest"] or type(body.get("attempt")) is not int
                or item["frame"] or item["work"] is not None):
            raise ValueError("Invalid tool failure")
    elif any(body.get(k) != item[k] for k in ("frame", "step", "work")):
        raise ValueError("Failure position differs from its event")

    if retry is not None:
        next_event, _ = _event(db, task["id"], retry)
        name, redo = next_event["kind"], next_event["body"]
        if (retry <= seq or name != ("tool_retried" if tool else "run_retried")
                or type(redo.get("failure")) is not int or redo["failure"] != seq
                or (tool and (redo.get("checkpoint") == body["checkpoint"]
                    or redo.get("attempt") != body["attempt"] + 1
                    or any(redo.get(k) != body.get(k) for k in
                           ("task", "version", "branch", "group", "basis", "inputs_digest", "rule"))))
                or (not tool and (not next_event["by_hand"] or next_event["actor"] == "system"))):
            raise ValueError("Retry refers to another failure")
        return "retried"

    if task["state"] == "ended" and evidence["end_kind"] == projections.ABANDONED:
        return "closed"
    if not tool:
        if task["state"] != "running" or evidence["paused"] != seq:
            raise ValueError("Failure is not the current pause")
        open_steps = db.execute("SELECT * FROM checkpoint WHERE task_id=? AND state='open'",
                                (task["id"],)).fetchall()
        pos = projections.here(db, task)
        if (pos["frame"], pos["position"]) != (item["frame"], item["step"]):
            raise ValueError("Moved past this pause")
        if item["checkpoint"] is None:
            if open_steps or code != projections.SYSTEM_BUDGET:
                raise ValueError("Unexpected pause without a checkpoint")
        elif (len(open_steps) != 1 or open_steps[0]["id"] != item["checkpoint"]
              or open_steps[0]["step"] != item["step"] or open_steps[0]["frame"] != item["frame"]
              or (open_steps[0]["holder"] == "system") == (code == projections.REFUSAL_LIMIT)):
            raise ValueError("Missing the checkpoint of this pause")
        return "paused"
    current = db.execute(
        "SELECT i.name FROM branch_issue i JOIN branch_group g ON g.grp=i.grp AND g.task=i.task "
        "WHERE i.task=? AND i.checkpoint=? AND i.returned_seq=? AND i.grp=? AND i.state='failed' "
        "AND i.actor='system' AND g.state='open' AND g.fork_step=? "
        "AND g.version=? AND g.basis=? AND g.join_step=? AND g.join_checkpoint IS NULL "
        "AND i.attempt=? AND i.inputs_digest=? AND i.instructions=?",
        (task["id"], item["checkpoint"], seq, body["group"], item["step"], evidence["digest"],
         body.get("basis"), task["position"], body["attempt"], body.get("inputs_digest"),
         body.get("rule"))).fetchone()
    if task["state"] != "waiting" or current is None or current[0] != body["branch"]:
        raise ValueError("Failure is not the current tool attempt")
    return "branch_failed"


def exception_report(kernel, task, *, site, branch):
    """Observe format-9 task incidents in a single snapshot, including retried attempts."""
    result = _report(site, branch, "observed", task=_text(task), incidents=[])
    with kernel.store.snapshot():
        db = kernel.db
        current = projections.task_row(db, task)
        evidence = db.execute("SELECT * FROM run_evidence WHERE task=?", (task,)).fetchone()
        result["task_state"] = current["state"]
        result["marked"] = evidence is not None
        result["read_at"] = list(kernel.store._tip(db))
        pending = set()
        terminal = None
        if evidence is not None:
            pinned = db.execute("SELECT digest FROM task_snapshot WHERE task=?", (task,)).fetchone()
            if (not pinned or pinned[0] != evidence["digest"]
                    or evidence["created_seq"] != current["created_seq"]):
                raise ValueError("Execution version does not match the task")
            terminal = _closure(db, current, evidence)
        if evidence is not None and evidence["paused"] is not None:
            pending.add(evidence["paused"])
        pending.update(row[0] for row in db.execute(
            "SELECT i.returned_seq FROM branch_group g JOIN branch_issue i ON i.grp=g.grp "
            "WHERE g.task=? AND g.state='open' AND i.state='failed'", (task,)))
        for item in db.execute("SELECT * FROM run_exception WHERE task=? ORDER BY seq", (task,)):
            if evidence is None or item["digest"] != evidence["digest"]:
                raise ValueError("Exception not bound to this execution")
            seq = item["seq"]
            event, digest = _event(db, task, seq)
            kind, body = event["kind"], event["body"]
            state = _status(db, current, evidence, item, event)
            if item["kind"] not in projections.FAILURE_CODES:
                if terminal != item["kind"]:
                    raise ValueError("Unexpected terminal exception")
                terminal = None
            if state in ("branch_failed", "paused"):
                pending.remove(seq)
            result["incidents"].append(dict(
                state=state, code=item["kind"], event=kind, execution=item["digest"],
                source=dict(site=site, branch=branch, seq=seq, digest=digest),
                tool_branch=body.get("branch") if kind == "tool_failed" else None,
                step=item["step"], frame=item["frame"], checkpoint=item["checkpoint"],
                work=item["work"], retried_seq=item["retried_seq"]))
        if pending or terminal is not None:
            raise ValueError("Missing evidence for a stopped execution")
    return result
