"""Owner appointments for contract upgrades. No public grant or lock command."""

from types import MappingProxyType

from . import library
from .canonical import canonical_bytes, loads
from .loader import PROCESS_SUFFIX, path_error, valid_id
from .wrappers import ACTOR


def appointments(config):
    """Copy the trusted configuration. Never take it from a role or its inputs."""
    if config is None:
        return MappingProxyType({})
    if type(config) is not dict or not config:
        raise ValueError("Expected a non-empty mapping of upgrade processes")
    result = {}
    for path, steps in config.items():
        if path_error(path) or not path.endswith(PROCESS_SUFFIX) or type(steps) is not dict or not steps:
            raise ValueError("Expected process paths mapped to named write steps")
        for step, actor in steps.items():
            if not valid_id(step) or type(actor) is not str or not ACTOR.fullmatch(actor):
                raise ValueError("Expected a step id and a named agent or person")
        result[path] = MappingProxyType(dict(steps))
    return MappingProxyType(result)


def bind(body, snap, ctx, fill):
    """Record only appointments reached by this run. Replay uses its original facts."""
    from .projections import HOLDERS, Refused
    key = "upgrade_writers"
    if fill:
        if key in body:
            raise Refused("bad_upgrade_binding", "Only the runtime supplies write appointments")
        policy = getattr(ctx, key, None)
        if not policy or snap is None:
            return
        selected = {p: dict(policy[p]) for p in policy if p in snap["gates"]}
        if not selected:
            return
        body[key] = selected
    elif key not in body:
        return
    if snap is None or "carrier" not in body:
        raise Refused("bad_upgrade_binding", "An upgrade needs a snapshot and a carrier")
    for path, names in appointments(body[key]).items():
        member = snap["members"].get(path, {}).get("file", {})
        steps = {s["id"]: s for s in member.get("steps", [])}
        for name, actor in names.items():
            step = steps.get(name, {})
            if (HOLDERS.get(step.get("role")) != actor.partition(":")[0]
                    or step.get("expansion") != "act" or "parallel" in step):
                raise Refused("bad_upgrade_binding", f"No matching write step at {path}#{name}")


def _required(db, task, frame, process, source):
    from . import assembly
    top = int(not frame)
    row = db.execute("SELECT pending FROM gate_plan WHERE task=? AND process=? AND step=? "
                     "AND at='after' AND top=?", (task, process, source, top)).fetchone()
    pending = loads(row[0]) if row else None
    if not isinstance(pending, list):
        return set()
    required = set()
    for n in pending:
        if type(n) is not int:
            return set()
        w = db.execute("SELECT wrapper, step, at FROM task_wrapper WHERE task=? AND n=?",
                       (task, n)).fetchone()
        if w is None:
            return set()
        if w[0] != "independent_review" or w[1] != source or w[2] != "after":
            continue
        if assembly.interval_for(db, task, n) is not None:
            return set()
        required.add(n)
    return required


def _approved(db, ctx, start, run, at, cp, issued, writes, carrier, actor):
    """Positive evidence: accepted, head-bound direct independent reviews of the source."""
    from .projections import Refused, StaleWrite, carrier_head_at, event_body

    def deny(why):
        raise Refused("upgrade_approval_required", why)

    task, frame, until = cp["task_id"], cp["frame"], cp["issued_seq"]
    records = [(k, v) for k, v in issued["inputs"].items()
               if isinstance(v, dict) and isinstance(v.get("writes"), list)]
    if len(records) != 1 or records[0][1]["writes"] is not writes:
        deny("The proposal must be the sole issued record with writes")
    name, record = records[0]
    steps = {s.get("id"): s for s in ctx.definition(db, run, at["process"]).get("steps", [])
             if isinstance(s, dict)}
    sources = steps.get(cp["step"], {}).get("sources")
    src = sources.get(name) if isinstance(sources, dict) else None
    ref = src.get("ref") if type(src) is dict and set(src) == {"ref"} else None
    parts = ref.split(".") if type(ref) is str else []
    if len(parts) != 3 or parts[1] != "outputs" or not valid_id(parts[0]) or not parts[2]:
        deny("The proposal must come from a direct source step output")
    sstep, port = parts[0], parts[2]

    sv = db.execute("SELECT seq FROM step_value WHERE task_id=? AND frame=? AND step=?",
                    (task, frame, sstep)).fetchone()
    if sv is None:
        deny("No source output")
    if sv[0] > until:
        raise StaleWrite("The proposal's source step ran again")
    rows = db.execute(
        "SELECT c.id, c.issued_seq, c.closed_seq, w.key FROM checkpoint c "
        "JOIN work w ON w.checkpoint=c.id AND w.task=c.task_id AND w.frame=c.frame AND w.step=c.step "
        "WHERE c.task_id=? AND c.frame=? AND c.step=? AND c.state='closed' AND c.closed_seq=?",
        (task, frame, sstep, sv[0])).fetchall()
    if len(rows) != 1:
        deny("The source output has no exact execution")
    sid, s_issued, s_closed, key = rows[0]

    required = _required(db, task, frame, at["process"], sstep)
    if not required:
        deny("The source needs direct independent review gates")

    head = carrier_head_at(db, carrier, until)
    if (head is None or carrier_head_at(db, carrier, s_issued) != head
            or carrier_head_at(db, carrier, s_closed) != head):
        raise StaleWrite("The candidate head moved while the proposal was authored")
    if db.execute("SELECT 1 FROM review WHERE task=? AND issued_seq>? AND issued_seq<? "
                  "AND decision='return' AND decided_seq>? LIMIT 1",
                  (task, s_issued, until, s_closed)).fetchone():
        deny("A return intervened after the source")

    latest = {}
    for r in db.execute(
            "SELECT checkpoint, n, key, issued_seq, head, decision, decided_seq, decided_head "
            "FROM review WHERE task=? AND issued_seq>? AND issued_seq<? AND frame=? AND step=? "
            "AND at='after' AND wrapper='independent_review' ORDER BY issued_seq",
            (task, s_closed, until, frame, sstep)):
        latest[r[1]] = r
    if set(latest) != required:
        deny("Not every obligatory independent review was recorded")
    want = canonical_bytes(record)
    for rc, _n, rkey, ri, rhead, decision, dseq, dhead in latest.values():
        if decision != "accept" or dseq is None or dseq >= until or rkey != key:
            deny("An independent review did not accept this source execution")
        body = event_body(db, db.execute("SELECT body FROM event WHERE seq=?", (ri,)).fetchone()[0])
        seen, inp = body.get("seen"), body.get("inputs")
        if body.get("checkpoint") != rc or not isinstance(seen, dict) or not isinstance(inp, dict):
            deny("Malformed review gate")
        if not (seen.get("basis") == seen.get("head") == rhead == dhead == head):
            raise StaleWrite("The review is not bound to the write head")
        covered = seen.get("covered")
        if not isinstance(covered, list) or not any(
                isinstance(c, dict) and c.get("checkpoint") == sid for c in covered):
            deny("The review does not cover the source checkpoint")
        outs = inp.get("outputs")
        if (inp.get("step") != sstep or inp.get("at") != "after" or not isinstance(outs, dict)
                or port not in outs or canonical_bytes(outs[port]) != want):
            deny("The reviewed output is not the issued proposal")
        reviewer = db.execute("SELECT actor FROM event WHERE seq=?", (dseq,)).fetchone()
        if reviewer is None or reviewer[0] == actor:
            deny("The reviewer may not be the appointed writer")


def check(db, ctx, event, fill, cp, issued, writes, path, content):
    """The ordinary carrier, head, before, open checkpoint and content checks also apply."""
    from .projections import Refused, StaleWrite, carrier_head, carrier_head_at, here, task_row
    run = task_row(db, cp["task_id"])
    start = loads(db.execute("SELECT body FROM event WHERE seq=?", (run["created_seq"],)).fetchone()[0])
    policy = start.get("upgrade_writers")
    if policy is None:
        return
    if fill and (not db.in_transaction or not ctx.writer_locked):
        raise Refused("writer_lock_required", "Upgrade writes require the runtime writer transaction")
    at = here(db, run)
    actor = policy.get(at["process"], {}).get(cp["step"])
    if (actor is None or not event["by_hand"] or event["actor"] != actor
            or cp["holder"] != actor.partition(":")[0] or cp["frame"] != at["frame"]
            or at["position"] != cp["step"] or "wrapper" in issued):
        raise Refused("upgrade_writer_denied", "Not the appointed writer and step", "actor")

    carrier = event["task_id"]
    current = library.current(db)
    head, base = carrier_head(db, carrier)
    if (ctx.snapshot_id(db, run["id"]) != start["snapshot"]
            or current is None or current["seq"] != run["publication_seq"]
            or current["commit_oid"] != base or base != start["publication"]
            or start["carrier"]["task"] != carrier):
        raise StaleWrite("Upgrade snapshot, carrier or publication moved")

    # A multi-file proposal advances only by its own committed receipts.
    prior = db.execute("SELECT count(*), max(seq) FROM write_for WHERE checkpoint=?",
                       (cp["id"],)).fetchone()
    n, last = prior
    if not n:
        expected = carrier_head_at(db, carrier, cp["issued_seq"])
        if issued["inputs"].get("read_at", expected) != expected:
            raise StaleWrite("The proposal was prepared on a different candidate")
    else:
        previous = db.execute("SELECT body FROM event WHERE seq=?", (last,)).fetchone()[0]
        expected = loads(previous)["git"]["commit"]
    if head != expected:
        raise StaleWrite("Upgrade candidate no longer follows the issued proposal")
    item = writes[n] if n < len(writes) else None
    if (not isinstance(item, dict) or item.get("path") != path or "content" not in item
            or canonical_bytes(item["content"]) != canonical_bytes(content)):
        raise Refused("not_proposed", "Not the next outstanding proposed write", "params/for")
    _approved(db, ctx, start, run, at, cp, issued, writes, carrier, actor)
