"""Owner receipts for version 2 tool branches. Replay never invokes a method."""

from contextlib import contextmanager
from uuid import uuid4

from . import assembly, fork_join, tool_history
from .canonical import canonical_bytes, digest, loads
from .interfaces import check_output
from .parallel_definition import tool_rules

KINDS = ("tool_returned", "tool_failed", "tool_retried")


@contextmanager
def owner_event(ctx, event):
    """Bind one dispatcher yield to one append. System actor alone is insufficient."""
    db = ctx.store.db
    if not db.in_transaction or ctx.pending_tool is not None:
        raise ValueError("A tool event requires the owner's append plan")
    seq = db.execute("SELECT max(seq)+1 FROM event").fetchone()[0]
    claim = (seq, event.kind, event.task_id, event.from_digest, digest(event.body))
    ctx.pending_tool = claim
    try:
        yield
    finally:
        if ctx.pending_tool is claim:
            ctx.pending_tool = None


def _pins(db, task, g, *, completed):
    """Use the creation event and its publication even after new assemblies."""
    from . import projections as p
    tid, key = task["id"], g["version"]
    ev = p._evidence(db, tid)
    created = db.execute("SELECT e.body FROM task_snapshot s JOIN event e ON e.task_id=s.task "
                         "WHERE s.task=? AND s.digest=? AND e.seq=? AND e.kind='task_created'",
                         (tid, key, task["created_seq"])).fetchone()
    if not created or not ev or ev["digest"] != key or ev["created_seq"] != task["created_seq"]:
        raise p.StaleWrite("Tool activation lost its creation evidence")
    # A later pause blocks dispatch, but does not change an earlier calculation.
    if not completed:
        p._paused_check(ev)
    body = loads(created[0])
    snap = assembly.read(db, key)
    if (body["snapshot"] != key or body["requirement"]["snapshot"] != key
            or body["publication"] != task["publication"] or body["tree"] != task["tree"]
            or snap["entry"] != task["process"] or body["process"] != task["process"]
            or body["parallel"] != {"fork": g["fork_step"], "join": g["join_step"]}):
        raise p.StaleWrite("Tool activation differs from the original run")
    step = p._steps(snap["members"][snap["entry"]]["file"])[g["fork_step"]]
    paths = tool_rules(step)
    if not paths:
        raise p.Refused(fork_join.UNSUPPORTED, "Only v2 system branches accept tool events")
    assembly.require_tool_evidence(db, snap, body["methods"], body["cases"], task_id=tid)
    verified = loads(ev["verified"])
    view = p.View(db, tid, replay=True)
    for path in set(paths).union(fork_join.RULES.values()):
        pin = p.pinned_method(db, tid, path)
        if (pin is None or {k: pin[k] for k in p.METHOD_FIELDS} != body["methods"][path]
                or type(body["verified"].get(path)) is not int
                or body["verified"][path] != view.attach(path)["verified"]
                or verified.get(path) != body["verified"][path]):
            raise p.StaleWrite(f"Tool evidence changed for {path}")
    return snap, step, body


def _binding(db, task, g, step):
    """Check original issued inputs and persisted activation, including order."""
    from . import projections as p
    fork = db.execute("SELECT body FROM event WHERE seq=? AND task_id=? AND execution=? "
                      "AND kind='step_output' AND step=?",
                      (g["fork_seq"], task["id"], g["grp"], g["fork_step"])).fetchone()
    if fork is None:
        raise p.StaleWrite("Missing fork event")
    body = p.event_body(db, fork[0])
    binding = fork_join.binding_of(db, g)
    branches = [{"name": b["name"], "inputs": b["inputs"]} for b in binding["branches"]]
    basis = digest({"form": fork_join.BASIS_FORM, "version": g["version"],
                    "publication": task["publication"], "branches": branches})
    issued = {"group": g["grp"], "version": g["version"], "basis": basis, "branches": branches}
    if (body["checkpoint"] != g["fork_checkpoint"] or basis != g["basis"]
            or canonical_bytes(body["outputs"]["binding"]) != canonical_bytes(binding)
            or fork_join.binding_problem(step, issued, body["outputs"])):
        raise p.StaleWrite("Tool activation lost its original binding")
    return binding["branches"], body["issue"]


def _check_sibling(db, g, n, step, bound, upto):
    """A completed sibling keeps its original receipt, even across a rollback."""
    from . import projections as p
    decl = step["parallel"]["branches"][n]
    row = db.execute("SELECT * FROM branch_issue WHERE grp=? AND n=?", (g["grp"], n)).fetchone()
    if (not row or row["task"] != g["task"] or row["actor"] != "system"
            or row["name"] != decl["name"] or row["instructions"] != decl["rule"]
            or row["inputs_digest"] != bound["inputs_digest"]
            or row["inputs"] != fork_join.inputs_row(step, decl["name"], bound["inputs"])
            or row["state"] not in ("open", "failed", "completed")
            or g["outstanding"] != (1 if row["state"] == "completed" else 2)):
        raise p.StaleWrite("Sibling differs from the issued tool group")
    if row["state"] != "completed":
        return
    event = db.execute("SELECT body FROM event WHERE seq=? AND task_id=? AND kind='tool_returned' "
                       "AND actor='system' AND by_hand=0 AND seq>? AND seq<=?",
                       (row["returned_seq"], g["task"], row["issued_seq"], upto)).fetchone()
    if not event:
        raise p.StaleWrite("Missing completed tool event")
    body = loads(event[0])
    receipt = canonical_bytes(fork_join.normalized(g, row, body["outputs"]))
    if (body["checkpoint"] != row["checkpoint"] or body["rule"] != decl["rule"]
            or canonical_bytes(body["receipt"]) != receipt or row["receipt"] != receipt.decode()):
        raise p.StaleWrite("Completed tool receipt differs from its journal event")


def issued_facts(db, task, g, row):
    """Reconstruct one issue from its own frozen task, fork and retry, if any."""
    from . import projections as p
    tid, checkpoint = task["id"], row["checkpoint"]
    snap, step, body = _pins(db, task, g, completed=row["state"] == "completed")
    bound, issue = _binding(db, task, g, step)
    n = row["n"]
    if n not in (0, 1):
        raise p.StaleWrite("Invalid tool branch index")
    decl = step["parallel"]["branches"][n]
    path = decl["rule"]
    if (row["name"] != decl["name"] or row["instructions"] != path
            or row["inputs_digest"] != bound[n]["inputs_digest"]
            or row["inputs"] != fork_join.inputs_row(step, decl["name"], bound[n]["inputs"])):
        raise p.StaleWrite("Tool branch differs from the fork declaration or binding")
    rule = snap["members"][path]["file"]["definition"]
    check_output(rule["inputs"], bound[n]["inputs"])
    if row["attempt"] == 1:
        if row["issued_seq"] != g["fork_seq"] or issue[n]["checkpoint"] != checkpoint:
            raise p.StaleWrite("Initial tool token changed")
    else:
        retry = db.execute("SELECT body FROM event WHERE seq=? AND task_id=? "
                           "AND kind='tool_retried'", (row["issued_seq"], tid)).fetchone()
        prior = loads(retry[0]) if retry else {}
        if any(prior.get(k) != v for k, v in (("checkpoint", checkpoint), ("group", g["grp"]),
                                               ("branch", row["name"]), ("attempt", row["attempt"]))):
            raise p.StaleWrite("Tool attempt differs from its retry")
    facts = dict(task=tid, group=g["grp"], checkpoint=checkpoint, branch=row["name"],
                 attempt=row["attempt"], version=g["version"], basis=g["basis"],
                 inputs_digest=row["inputs_digest"], rule=path, method=body["methods"][path]["digest"],
                 cases=body["cases"][path], verified=body["verified"][path])
    return facts, rule, step, bound


def _current(db, tid, checkpoint, state, upto):
    from . import projections as p
    task = p.task_row(db, tid)
    g = fork_join.open_group(db, tid)
    row = fork_join.issued(db, tid, checkpoint)
    if (not g or not row or row["state"] != state or row["grp"] != g["grp"]
            or row["actor"] != "system" or task["state"] != "waiting"
            or g["join_checkpoint"] is not None or g["outstanding"] < 1
            or task["position"] != g["join_step"]):
        raise p.StaleWrite("Tool attempt is no longer current")
    facts, rule, step, bound = issued_facts(db, task, g, row)
    # Rollbacks can restore the very same task head, token and attempt. Count
    # the last physical rollback before this event, including during rebuild.
    if upto is None:
        upto = db.execute("SELECT max(seq) FROM event").fetchone()[0]
    other = 1 - row["n"]
    _check_sibling(db, g, other, step, bound[other], upto)
    facts["generation"] = db.execute("SELECT coalesce(max(seq),0) FROM event "
                                     "WHERE kind='rollback' AND seq<=?", (upto,)).fetchone()[0]
    return facts, g, row, rule


def ticket(db, task_id, checkpoint, *, upto=None):
    """Take these facts into dispatch. Never reissue them for a late result."""
    return _current(db, task_id, checkpoint, "open", upto)[0]


def _retry(db, e, fill):
    from . import projections as p
    b, tid = e["body"], e["task_id"]
    failure, actor = b.get("failure"), b.get("initiator")
    if (type(failure) is not int or failure <= 0 or type(actor) is not str
            or actor.partition(":")[0] not in ("agent", "person") or not actor.partition(":")[2].strip()):
        raise ValueError("A tool retry names a failure and the agent or person initiating it")
    x = db.execute("SELECT checkpoint FROM run_exception WHERE seq=? AND task=? "
                   "AND kind=? AND retried_seq IS NULL", (failure, tid, p.METHOD_FAILED)).fetchone()
    if not x:
        raise p.StaleWrite("No current tool failure for this task")
    facts, g, row, _ = _current(db, tid, x[0], "failed", e["seq"] - 1)
    if row["returned_seq"] != failure:
        raise p.StaleWrite("The retry must name this attempt's failure")
    token = uuid4().hex if fill else b.get("checkpoint")
    if (type(token) is not str or not fork_join._TOKEN.fullmatch(token)
            or db.execute("SELECT 1 FROM branch_issue WHERE checkpoint=? UNION ALL "
                          "SELECT 1 FROM checkpoint WHERE id=? UNION ALL "
                          "SELECT 1 FROM run_exception WHERE task=? AND checkpoint=?",
                          (token, token, tid, token)).fetchone()):
        raise ValueError("A retry needs a fresh branch token")
    expected = dict(facts, checkpoint=token, attempt=row["attempt"] + 1)
    if fill and set(b) == {"failure", "initiator"}:
        b.update(expected)
    if canonical_bytes(b) != canonical_bytes(dict(expected, failure=failure, initiator=actor)):
        raise ValueError("Tool retry differs from the recorded attempt")
    db.execute("UPDATE run_exception SET retried_seq=? WHERE seq=?", (e["seq"], failure))
    db.execute("UPDATE branch_issue SET state='open', checkpoint=?, attempt=?, issued_seq=?, "
               "returned_seq=NULL, receipt=NULL WHERE checkpoint=?",
               (token, expected["attempt"], e["seq"], row["checkpoint"]))


def reduce(db, e, ctx, fill):
    """Journal the outcome of just this attempt. Failed slots still block join."""
    from . import projections as p
    tid, kind, b = e["task_id"], e["kind"], e["body"]
    if fill:
        claim, ctx.pending_tool = ctx.pending_tool, None
        if claim != (e["seq"], kind, tid, e["from_digest"], digest(b)):
            raise p.Refused(p.SYSTEM_OUTPUT_BY_HAND, "Only the owner may record tool events")
    if e["actor"] != "system" or e["by_hand"] or e["subject"] != tid:
        raise ValueError("A tool event is a system record for its task")
    if kind == "tool_retried":
        _retry(db, e, fill)
        return
    if type(b.get("checkpoint")) is not str:
        raise ValueError("Missing tool checkpoint")
    facts, g, row, rule = _current(db, tid, b["checkpoint"], "open", e["seq"] - 1)
    if canonical_bytes({k: b.get(k) for k in facts}) != canonical_bytes(facts):
        raise p.StaleWrite("Tool result does not match its current dispatch ticket")
    if kind == "tool_failed":
        if (b.keys() - facts.keys() != {"code", "reason"} or b["code"] != p.METHOD_FAILED
                or type(b["reason"]) is not str or not b["reason"].strip()):
            raise ValueError("Invalid tool failure")
        p._exception(db, p._evidence(db, tid), e["seq"], tid, b["code"], "", g["fork_step"],
                     row["checkpoint"], None, b["reason"])
        db.execute("UPDATE branch_issue SET state='failed', returned_seq=? WHERE checkpoint=?",
                   (e["seq"], row["checkpoint"]))
        return
    fields = {"outputs"}
    if "history" in b:
        fields.add("history")
    if fill and b.keys() - facts.keys() != fields:
        raise ValueError("A tool completion carries its ticket and actual outputs")
    check_output(rule["outputs"], b.get("outputs"))
    if "history" in b:
        tool_history.check(db, e, facts, rule, fork_join.inputs_of(db, row))
    receipt = fork_join.normalized(g, row, b["outputs"])
    if fill:
        b["receipt"] = receipt
    if (b.keys() - facts.keys() != fields | {"receipt"}
            or canonical_bytes(b.get("receipt")) != canonical_bytes(receipt)):
        raise ValueError("Recorded tool receipt differs from its outputs")
    fork_join.complete(db, e, g, row, receipt)
