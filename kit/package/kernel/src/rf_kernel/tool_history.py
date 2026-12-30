"""Explicit evidence for a single original v2 calculation in this journal.

The owner declares scope and every additional dependency at both dispatches.
An empty dependency map means the pinned rule uses only its issued inputs.
This declaration does not establish determinism or authorize skipping checks.
"""

from . import assembly, fork_join, runner
from .canonical import canonical_bytes, digest, loads
from .interfaces import check_output

_REQUEST = {"scope", "dependencies", "source"}


def _text(value):
    return type(value) is str and value.strip()


def _original(db, seq, upto, ticket, inputs, proof):
    """One physical event and its effective completed issue. Never follow a link."""
    from . import projections as p, tool_receipts
    from .store import _check_envelope, _destination, _stored

    # Every event after the last physical rollback and through this point
    # belongs to this generation. During replay later rows may already exist.
    if not ticket["generation"] < seq <= upto:
        raise p.StaleWrite("History source outside the current rollback generation")
    row = db.execute("SELECT * FROM event WHERE seq=? AND kind='tool_returned' "
                     "AND stream='runs' AND actor='system' AND by_hand=0 AND task_id=subject",
                     (seq,)).fetchone()
    if not row:
        raise p.StaleWrite("History source is not a completed tool result")
    event = _stored(row)
    saved = event.pop("hash")
    _check_envelope(event)
    body = event["body"]
    if (digest(event) != saved or event["to_digest"] != _destination(db, event)
            or body.keys() != ticket.keys() | {"history", "outputs", "receipt"}
            or canonical_bytes(body["history"]) != canonical_bytes(proof)):
        raise p.StaleWrite("Expected an original calculation with matching history evidence")

    task = db.execute("SELECT * FROM task WHERE id=?", (event["task_id"],)).fetchone()
    issue = fork_join.issued(db, event["task_id"], body["checkpoint"])
    group = db.execute("SELECT * FROM branch_group WHERE grp=? AND task=?",
                       (body["group"], event["task_id"])).fetchone()
    if (not task or not issue or not group or issue["grp"] != group["grp"]
            or issue["actor"] != "system"
            or issue["state"] != "completed" or issue["returned_seq"] != seq
            or not task["created_seq"] < group["fork_seq"] <= issue["issued_seq"] < seq
            or fork_join.inputs_of(db, issue) != inputs):
        raise p.StaleWrite("History source differs from the effective issued calculation")
    original, *_ = tool_receipts.issued_facts(db, task, group, issue)
    original["generation"] = ticket["generation"]  # established by the sequence bounds above
    receipt = fork_join.normalized(group, issue, body["outputs"])
    expected = dict(original, history=proof, outputs=body["outputs"], receipt=receipt)
    if (canonical_bytes(expected) != canonical_bytes(body)
            or canonical_bytes(receipt).decode() != issue["receipt"]):
        raise p.StaleWrite("History source pins or original receipt differ")
    # A new activation issues its own tokens and basis. All other ticket
    # facts, including the leaf's verification sequence, must still match.
    activation = ("task", "group", "basis", "checkpoint", "attempt")
    current = ticket | {key: original[key] for key in activation}
    if canonical_bytes(current) != canonical_bytes(original):
        raise p.StaleWrite("History source does not match this tool ticket")
    return saved, body["outputs"]


def _resolve(db, upto, ticket, rule, inputs, request):
    from . import projections as p
    if (type(request) is not dict or request.keys() - _REQUEST
            or not _text(request.get("scope")) or type(request.get("dependencies")) is not dict
            or any(not _text(k) or not _text(v) for k, v in request["dependencies"].items())):
        raise p.Malformed("params/history", "Expected an explicit scope and dependency map")
    proof = dict(scope=request["scope"], dependencies=request["dependencies"],
                 definition=digest(rule), interpreter=runner.INTERPRETER,
                 interface=digest({side: rule[side] for side in ("inputs", "outputs")}))
    if "source" not in request:
        return proof, None
    seq = request["source"]
    if type(seq) is not int or seq <= 0:
        raise p.Malformed("params/history/source", "Expected a positive calculation sequence")
    saved, outputs = _original(db, seq, upto, ticket, inputs, proof)
    check_output(rule["outputs"], outputs)
    return dict(proof, source=seq, source_hash=saved), outputs


def prepare(db, jobs, history):
    """Freeze the entire request and refuse bad references before any launch."""
    from . import projections as p
    if history is None:
        return {}
    try:
        requests = loads(canonical_bytes(history))
    except ValueError as exc:
        raise p.Malformed("params/history", str(exc)) from None
    if type(requests) is not dict or requests.keys() - {t["branch"] for t, *_ in jobs}:
        raise p.Malformed("params/history", "Expected history keyed by open tool branch")
    resolutions = {}
    if requests:
        snap = assembly.read(db, jobs[0][0]["version"])
        upto = db.execute("SELECT max(seq) FROM event").fetchone()[0]
        for ticket, _, _, inputs in jobs:
            name = ticket["branch"]
            if name in requests:
                rule = snap["members"][ticket["rule"]]["file"]["definition"]
                resolutions[name] = _resolve(db, upto, ticket, rule, inputs, requests[name])
    return resolutions


def check(db, event, ticket, rule, inputs):
    """Recheck the dispatch decision inside the append and on every replay."""
    body = event["body"]
    proof = body["history"]
    if type(proof) is not dict:
        raise ValueError("Invalid tool history evidence")
    request = {k: proof[k] for k in _REQUEST if k in proof}
    expected, outputs = _resolve(db, event["seq"] - 1, ticket, rule, inputs, request)
    if (canonical_bytes(proof) != canonical_bytes(expected)
            or outputs is not None and canonical_bytes(outputs) != canonical_bytes(body["outputs"])):
        raise ValueError("Tool history evidence or reused outputs differ")
