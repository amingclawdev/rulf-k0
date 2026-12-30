"""Scoped per-assembly task requirements (rf_kernel/task_requirements.py)."""

import json
import re

FIELD = "task_requirements"
SEQ_FIELD = "requirements_seq"
REQUIREMENT_FIELDS = {"id", "text", "word_refs", "targets"}
STEP_TARGET = {"process", "step"}
BRANCH_TARGET = {"process", "step", "branch"}
WRAPPER_SITES = ("before", "after")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_BASE = "params/parameters/" + FIELD


def _refuse(code, detail, path):
    from .projections import Refused
    raise Refused(code, detail, path)


def _bad(detail, path):
    _refuse("bad_task_requirement", detail, path)


def _content_digest(text, word_refs):
    from . import canonical
    return canonical.digest({"text": text, "word_refs": word_refs})


def _steps(snapshot, process):
    steps = snapshot["members"][process]["file"].get("steps", [])
    return steps if type(steps) is list else []


def _find_step(snapshot, process, step):
    found = [st for st in _steps(snapshot, process)
             if type(st) is dict and type(st.get("id")) is str and st["id"] == step]
    return found[0] if len(found) == 1 else None


def _is_v1_fork(st):
    par = st.get("parallel")
    return type(par) is dict and par.get("kind") == "fork" and "version" not in par


def _agent_branch_names(st):
    from .parallel_definition import _agent
    branches = st["parallel"].get("branches")
    if type(branches) is not list:
        return []
    return [br["name"] for br in branches
            if type(br) is dict and type(br.get("name")) is str and _agent(br.get("actor"))]


def _agent_step(st):
    from .projections import invocation
    from .parallel_definition import tool_rules
    return ("parallel" not in st and st.get("role") == "agent" and "call" not in st
            and not invocation(st) and not tool_rules(st))


def _target(snapshot, target, path):
    if type(target) is not dict:
        _bad("A target is an object", path)
    keys = target.keys()
    branched = keys == BRANCH_TARGET
    if keys == STEP_TARGET:
        branch = None
    elif branched:
        branch = target["branch"]
    else:
        _bad("A target has exactly process and step, plus branch for a fork branch", path)
    process, step = target["process"], target["step"]
    if type(process) is not str or process not in snapshot["gates"] \
            or process not in snapshot["members"]:
        _bad("The target process is not an exact reachable process path", path + "/process")
    if type(step) is not str:
        _bad("The target step is a step id", path + "/step")
    st = _find_step(snapshot, process, step)
    if st is None:
        _bad(f"No step {step!r} in {process}", path + "/step")
    if not branched:
        if "parallel" in st:
            _bad("A fork or join is not an ordinary target; name a branch", path + "/step")
        if not _agent_step(st):
            _bad("An ordinary target is an Agent step (no calls, system or tool steps)",
                 path + "/step")
        return {"process": process, "step": step}
    if process != snapshot["entry"]:
        _bad("A branch target addresses the root run's entry process", path + "/process")
    if not _is_v1_fork(st):
        _bad("A branch target addresses a version 1 fork step", path + "/step")
    if type(branch) is not str or _agent_branch_names(st).count(branch) != 1:
        _bad(f"No agent branch {branch!r} on fork {step}", path + "/branch")
    return {"process": process, "step": step, "branch": branch}


def pin(snapshot, params):
    if type(params) is not dict or FIELD not in params:
        return snapshot
    from .loader import valid_id
    from .word_records import validate_refs
    raw = params[FIELD]
    if type(raw) is not list or not raw:
        _bad("Expected a nonempty array of task requirements", _BASE)
    pinned, ids = [], set()
    for n, item in enumerate(raw):
        here = f"{_BASE}/{n}"
        if type(item) is not dict or item.keys() != REQUIREMENT_FIELDS:
            _bad("A task requirement has exactly id, text, word_refs and targets", here)
        rid = item["id"]
        if type(rid) is not str or not valid_id(rid):
            _bad("Expected an id matching [a-z][a-z0-9_]*", here + "/id")
        if rid in ids:
            _bad("Duplicate task requirement id", here + "/id")
        ids.add(rid)
        text = item["text"]
        if type(text) is not str or not text.strip():
            _bad("Expected nonblank text", here + "/text")
        validate_refs(item["word_refs"], here + "/word_refs")
        refs = [{"id": ref["id"], "digest": ref["digest"]} for ref in item["word_refs"]]
        targets = item["targets"]
        if type(targets) is not list or not targets:
            _bad("Expected a nonempty array of targets", here + "/targets")
        seen, detached = set(), []
        for m, target in enumerate(targets):
            where = f"{here}/targets/{m}"
            exact = _target(snapshot, target, where)
            key = (exact["process"], exact["step"], exact.get("branch"))
            if key in seen:
                _bad("Duplicate target", where)
            seen.add(key)
            detached.append(exact)
        pinned.append({"id": rid, "text": text, "word_refs": refs, "targets": detached})
    snapshot[FIELD] = pinned
    return snapshot


def _check_refs(db, pinned):
    from .word_records import check_refs
    for n, req in enumerate(pinned):
        check_refs(db, req["word_refs"], f"{_BASE}/{n}/word_refs")


def bind(db, event, fill, snap):
    body = event["body"]
    if fill and snap is None and type(body.get("parameters")) is dict and FIELD in body["parameters"]:
        _bad("A task requirement needs a process snapshot", _BASE)
    pinned = snap.get(FIELD) if type(snap) is dict else None
    if pinned is not None:
        _check_refs(db, pinned)
    if event["kind"] != "task_created" or pinned is None:
        if SEQ_FIELD in body:
            _refuse("unexpected_field", f"Unexpected {SEQ_FIELD}", f"body/{SEQ_FIELD}")
        return
    row = db.execute("SELECT seq FROM assembly WHERE digest=?", (body["snapshot"],)).fetchone()
    if row is None:
        _refuse("unknown_snapshot", f"No assembly {body['snapshot']}", "params/snapshot")
    if fill:
        if SEQ_FIELD in body:
            _refuse("unexpected_field", f"{SEQ_FIELD} is claimed by the kernel",
                    f"body/{SEQ_FIELD}")
        body[SEQ_FIELD] = row[0]
        return
    claimed = body.get(SEQ_FIELD)
    if type(claimed) is not int or claimed != row[0]:
        raise ValueError(f"Invalid {SEQ_FIELD} for task {event.get('task_id')}")


def _pinned(db, task):
    from . import assembly
    row = db.execute("SELECT created_seq FROM task WHERE id=?", (task,)).fetchone()
    if row is None:
        return None
    # Read only the two recorded scalars. json_type separates an absent key (NULL)
    # from JSON null and keeps true/false, which json_extract yields as 1/0, from
    # passing as integers; single-path calls only, no -> / ->> operators.
    path = "$." + SEQ_FIELD
    created = db.execute(
        "SELECT json_type(body), json_type(body, ?), json_extract(body, ?),"
        " json_type(body, '$.snapshot'), json_extract(body, '$.snapshot')"
        " FROM event WHERE seq=?", (path, path, row[0])).fetchone()
    if created is None:
        raise ValueError(f"No creating event for task {task}")
    shape, seq_type, seq, snap_type, claimed = created
    if shape != "object" or seq_type is None:
        return None
    if seq_type != "integer" or type(seq) is not int:
        raise ValueError(f"Invalid {SEQ_FIELD} for task {task}")
    key = db.execute("SELECT digest FROM task_snapshot WHERE task=?", (task,)).fetchone()
    if key is None or snap_type != "text" or key[0] != claimed:
        raise ValueError(f"Task {task} has no pinned assembly for its requirements")
    snap = assembly.read(db, key[0])
    pinned = snap.get(FIELD)
    if type(pinned) is not list:
        raise ValueError(f"Assembly of task {task} pins no task requirements")
    return snap, pinned, seq


def _issue(req, seq):
    return {"id": req["id"], "text": req["text"],
            "word_refs": [dict(ref) for ref in req["word_refs"]], "seq": seq,
            "digest": _content_digest(req["text"], req["word_refs"])}


def _ordinary(req, process, steps):
    return any("branch" not in t and t["process"] == process and t["step"] in steps
               for t in req["targets"])


def _branched(req, process, fork, branch=None):
    return any("branch" in t and t["process"] == process and t["step"] == fork
               and (branch is None or t["branch"] == branch) for t in req["targets"])


def select(db, task, process, step, *, at=None, interval=None):
    if type(task) is not str or type(process) is not str or type(step) is not str:
        raise ValueError("select takes a task id, a process path and a step id")
    if at is not None and at not in WRAPPER_SITES:
        raise ValueError("at is before or after")
    if interval is not None:
        steps = interval.get("steps") if type(interval) is dict else None
        if type(steps) is not list or not all(type(s) is str for s in steps):
            raise ValueError("An interval names its steps")
    found = _pinned(db, task)
    if found is None:
        return []
    snap, pinned, seq = found
    if process not in snap["gates"] or process not in snap["members"]:
        return []
    if interval is not None:
        wanted = set(interval["steps"])
    else:
        if at is not None:
            site = snap["gates"].get(process, {}).get(step)
            if type(site) is not dict or not site.get(at):
                return []
        wanted = {step}
    return [_issue(r, seq) for r in pinned if _ordinary(r, process, wanted)]


def by_branch(db, task, process, fork):
    if type(task) is not str or type(process) is not str or type(fork) is not str:
        raise ValueError("by_branch takes a task id, a process path and a fork step id")
    found = _pinned(db, task)
    if found is None:
        return {}
    snap, pinned, seq = found
    if process != snap["entry"] or process not in snap["gates"] \
            or process not in snap["members"]:
        return {}
    st = _find_step(snap, process, fork)
    if st is None or not _is_v1_fork(st):
        return {}
    out = {}
    for r in pinned:
        for t in r["targets"]:
            if "branch" in t and t["process"] == process and t["step"] == fork:
                out.setdefault(t["branch"], []).append(_issue(r, seq))
    return out


def received(db, task, covered, direct):
    if not covered:
        return direct
    found = _pinned(db, task)
    if found is None:
        return direct
    snap, pinned, seq = found
    from .canonical import canonical_bytes
    by_id = {r["id"]: r for r in pinned}
    ids = {r["id"] for r in direct}
    for c in covered:
        row = db.execute("SELECT step, body FROM event WHERE task_id=? AND kind='checkpoint_issued' "
                         "AND seq=?", (task, c["seq"])).fetchone()
        if row is None:
            raise ValueError(f"No covered checkpoint {c['seq']} for task {task}")
        body = json.loads(row[1]) if row[1] is not None else None
        if type(body) is not dict:
            raise ValueError(f"Covered checkpoint {c['seq']} of task {task} has no body")
        if FIELD not in body:
            continue
        got = body[FIELD]
        if type(got) is not list or not got:
            raise ValueError(f"Covered checkpoint {c['seq']} of task {task} has invalid {FIELD}")
        for g in got:
            gid = g.get("id") if type(g) is dict else None
            r = by_id.get(gid) if type(gid) is str else None
            if r is None or canonical_bytes(g) != canonical_bytes(_issue(r, seq)) \
                    or not any("branch" not in t and t["step"] == row[0] for t in r["targets"]):
                raise ValueError(f"Covered checkpoint {c['seq']} of task {task} issued "
                                 "requirements that differ from its pinned assembly")
            ids.add(r["id"])
    if any("branch" in t for r in pinned for t in r["targets"]):
        forks = joined_forks(db, task, covered, snap)
        if forks:
            ids.update(r["id"] for r in pinned
                       if any(_branched(r, snap["entry"], f) for f in forks))
    return [_issue(r, seq) for r in pinned if r["id"] in ids]


def tasks(db, digest):
    if type(digest) is not str or not _SHA256.fullmatch(digest):
        _bad("Expected a lowercase SHA-256 requirement digest", "digest")
    out, seen = [], set()
    for (task,) in db.execute("SELECT id FROM task ORDER BY created_seq").fetchall():
        if task in seen:
            continue
        found = _pinned(db, task)
        if found is None:
            continue
        if any(_content_digest(r["text"], r["word_refs"]) == digest for r in found[1]):
            seen.add(task)
            out.append(task)
    return out


def _join_port(ref, join, outs):
    from . import projections
    for sep in projections.SEPARATORS:
        if sep == ".inputs.":
            continue
        start = 0
        while (k := ref.find(sep, start)) >= 0:
            head, port = ref[:k], ref[k + len(sep):]
            start = k + 1
            if head == join and port in outs:
                return port
    return None


def joined_forks(db, task, covered, snap):
    from . import canonical, projections, values
    file = snap["members"][snap["entry"]]["file"]
    pid, by_id = file["definition"]["id"], {st["id"]: st for st in file["steps"]}
    pair = db.execute("SELECT fork, join_step FROM branch_run WHERE task=?", (task,)).fetchone()
    if pair is None:
        return set()
    fork, join = pair[0], pair[1]
    fst = by_id.get(fork)
    if fst is None or join not in by_id or not _is_v1_fork(fst) or fst["parallel"]["join"] != join:
        return set()
    jv = db.execute("SELECT seq, outputs FROM step_value WHERE task_id=? AND frame='' AND step=?",
                    (task, join)).fetchone()
    if jv is None or db.execute(
            "SELECT 1 FROM branch_group WHERE task=? AND fork_step=? AND join_step=? "
            "AND state='joined' AND closed_seq=?", (task, fork, join, jv[0])).fetchone() is None:
        return set()
    latest = {}
    for c in covered:
        s = c["step"]
        if (c["frame"] == "" and s in by_id and s not in (fork, join) and not _is_v1_fork(by_id[s])
                and c["seq"] > jv[0] and (s not in latest or c["seq"] > latest[s]["seq"])):
            latest[s] = c
    if not latest:
        return set()
    jout = values.resolve(db, canonical.loads(jv[1]))
    outs = {p: canonical.canonical_bytes(jout[p]) for p in ("outcomes", "branches") if p in jout}
    if not outs:
        return set()
    taskrow = projections.task_row(db, task)
    at = projections.here_of(db, taskrow, "")
    for s, c in latest.items():
        cp = db.execute("SELECT checkpoint, seq FROM work WHERE task=? AND frame='' AND step=? "
                        "ORDER BY seq DESC LIMIT 1", (task, s)).fetchone()
        if cp is None or cp[0] != c["checkpoint"] or cp[1] != c["seq"]:
            continue
        row = db.execute("SELECT body FROM event WHERE task_id=? AND seq=? AND kind='checkpoint_issued'",
                         (task, c["seq"])).fetchone()
        if row is None:
            continue
        body = canonical.loads(row[0])
        if body.get("checkpoint") != c["checkpoint"] or "inputs" not in body:
            continue
        inputs = values.resolve(db, body["inputs"])
        sources = by_id[s].get("sources")
        if not isinstance(sources, dict):
            continue
        for name, source in sources.items():
            if name not in inputs:
                continue
            for ref, seq, iport in projections._latest_matches(
                    db, taskrow, at, pid, source, before=c["seq"]):
                if iport is not None or seq != jv[0]:
                    continue
                out = _join_port(ref, join, outs)
                if out is not None and canonical.canonical_bytes(inputs[name]) == outs[out]:
                    return {fork}
    return set()
