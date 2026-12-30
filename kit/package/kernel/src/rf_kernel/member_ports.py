"""Members of a contract: parameters and variables, as declared implicit ports (T0278).

A process declares its members, a rule the members it needs, a step which of them it reads and
writes. Here a definition with members becomes one of ordinary ports: a member read is an input
whose sources are the initial value and every step that writes it, a member written is an output.
All that follows (issue, output, values by reference, replay, cases) reads the ports. Files and
digests keep the declared text."""

import json
from collections.abc import Mapping

from . import parallel_definition
from .canonical import canonical_bytes

BAD_MEMBER = "bad_member"
UNDECLARED = "undeclared_member"
FORK_WRITES = "fork_writes_member"
UNSUPPORTED_VARIABLE = "unsupported_variable"
PARAMETER, VARIABLE = "parameter", "variable"
READS, WRITES = ("read", "change"), ("write", "change")     # by the access of a rule's member
HEADER = "// rf-members "


def _names(ports):
    return {p["name"] for p in ports if isinstance(p, Mapping) and isinstance(p.get("name"), str)} \
        if isinstance(ports, list) else set()


def _refs(source):
    """Every reference in a source, whatever its form."""
    if not isinstance(source, dict):
        return []
    several = source.get("refs")
    bounds = [source.get(k) for k in ("from", "to", "task", "seq")] if "record" in source else []
    return [r for r in (source.get("ref"), source.get("of"), *bounds,
                        *(several if isinstance(several, (list, tuple)) else ()))
            if isinstance(r, str)]


def _port(m, name=None, **more):
    return {"name": name or m["name"], "type": m["type"], "meaning": m.get("meaning", ""), **more}


def _entries(d, fields, where, bad):
    """{name: member} of a definition, each of the right form, or {} after a finding."""
    from .loader import valid_id
    given, out = d.get("members"), {}
    if not isinstance(given, list) or not given:
        bad(BAD_MEMBER, where, "members: a list that is not empty, or no such field")
        return {}
    taken = _names(d.get("inputs")) | _names(d.get("outputs")) | {"exit"}
    for i, m in enumerate(given):
        at = f"{where}/{i}"
        if not isinstance(m, dict) or not {"name", "type"} <= set(m) or not valid_id(m["name"]) \
                or not isinstance(m["type"], str) or not m["type"]:
            bad(BAD_MEMBER, at, "a member has a name (an id), a type and a meaning")
        elif set(m) - fields:
            bad(BAD_MEMBER, at, f"unknown field {sorted(set(m) - fields)[0]}")
        elif m["name"] in taken or m["name"] in out:
            bad(BAD_MEMBER, at, f"{m['name']} is the name of a port or of another member")
        else:
            out[m["name"]] = m
    return out if len(out) == len(given) else {}


def rule(obj, rel, err):
    """The rule file with its members as ports."""
    d = obj["definition"]
    if "members" not in d:
        return obj
    found = []
    def bad(*finding):
        found.append(finding)
    mine = _entries(d, {"name", "type", "meaning", "access"}, rel + "#members", bad)
    for name, m in mine.items():
        if m.get("access") not in ("read", "write", "change"):
            bad(BAD_MEMBER, rel + "#members", f"{name}: access is read, write or change")
    for finding in found:
        err(*finding)
    if found or not all(isinstance(d.get(k, []), list) for k in ("inputs", "outputs")):
        return obj
    return dict(obj, definition=dict(
        d, inputs=d.get("inputs", []) + [_port(mine[n]) for n in sorted(mine) if mine[n]["access"] in READS],
        outputs=d.get("outputs", []) + [_port(mine[n]) for n in sorted(mine) if mine[n]["access"] in WRITES]))


def _access(step, mine, where, bad):
    """(reads, writes, {member of the called process: member here}) of a step, or None."""
    a = step.get("members")
    if a is None:
        return [], [], {}
    calls = "call" in step
    allowed = {"branches"} if "parallel" in step else {"reads", "writes"} | ({"hands"} if calls else set())
    if not isinstance(a, dict) or not a or set(a) - allowed:
        bad(BAD_MEMBER, where, "members of this step: " + ", ".join(sorted(allowed)))
        return None
    if "branches" in a:
        return _branches(step, a["branches"], mine, where, bad)
    reads, writes, hands = a.get("reads", []), a.get("writes", []), a.get("hands", {})
    if any(not isinstance(x, list) or not all(isinstance(n, str) for n in x) or len(set(x)) != len(x)
           for x in (reads, writes)) or not isinstance(hands, dict) \
            or not all(isinstance(n, str) for n in hands.values()):
        bad(BAD_MEMBER, where, "reads and writes: lists of names, hands: {member there: member here}")
        return None
    good = True
    for n in [*reads, *writes, *hands.values()]:
        if n not in mine:
            bad(UNDECLARED, where, f"{n} is no member of the process")
            good = False
    for n in writes if good else ():
        if mine[n]["kind"] == PARAMETER or mine[n].get("handed") == "read":
            bad(BAD_MEMBER, where, f"{n} is not to be written: a parameter, or handed over to be read")
            good = False
    if good and calls:
        given = list(hands.values())
        if set(reads) != set(given) or not set(writes) <= set(given) or any(
                given.count(n) > 1 for n in writes):
            bad(BAD_MEMBER, where, "a call step reads what it hands over and writes of that what the "
                "called process writes, each such member handed over once")
            good = False
    taken = _names(step.get("inputs")) | _names(step.get("outputs"))
    for n in sorted({*reads, *writes, *hands}):         # by its name here, and there
        if n in taken:
            bad(BAD_MEMBER, where, f"{n} is also a port of the step")
            good = False
    return (reads, writes, hands) if good else None


def _branches(step, given, mine, where, bad):
    """The members the branches of a fork read. None writes: the join has no port to carry it."""
    declared = step["parallel"].get("branches") if isinstance(step["parallel"], dict) else None
    names = _names(declared)
    if not isinstance(given, dict) or not given or set(given) - names or any(
            not isinstance(b, dict) or set(b) - {"reads", "writes"} or any(
                not isinstance(x, list) or not all(isinstance(n, str) for n in x) for x in b.values())
            for b in given.values()):
        bad(BAD_MEMBER, where, "branches: {branch of this fork: {reads: [names]}}")
        return None
    good, writers = True, {}
    for branch, b in sorted(given.items()):
        for n in [*b.get("reads", []), *b.get("writes", [])]:
            if n not in mine:
                bad(UNDECLARED, where, f"{n} is no member of the process")
                good = False
        for n in b.get("writes", []):
            writers.setdefault(n, []).append(branch)
    for n, by in sorted(writers.items()):
        bad(FORK_WRITES, where, f"{n} is written by the branches {', '.join(by)} of one fork" if len(by) > 1
            else f"{n} is written by the branch {by[0]}: a join carries no member back")
    return ([], [], {}) if good and not writers else None


def _writers(steps):
    """{member: [references to the outputs that write it]}"""
    out = {}
    for s in steps:
        a = s.get("members") if isinstance(s, dict) else None
        if a and "branches" not in a:
            there = {n: p for p, n in a["hands"].items()} if "hands" in a else {}
            for n in a.get("writes", []):
                out.setdefault(n, []).append(f"{s.get('id')}.outputs.{there.get(n, n)}")
    return out


def _source(d, m, writers):
    first = [f"{d.get('id')}.inputs.{m['name']}"] if m["kind"] == PARAMETER or "handed" in m \
        else [m["initial"]["ref"]] if "initial" in m else []
    return {"text": f"The member {m['name']}.", "refs": first + writers.get(m["name"], [])}


def process(obj, rel, err):
    """The process file as the kernel reads it: `parallel: null` as absent, its members as ports; without
    members, or with findings, no ports are made of them."""
    obj = parallel_definition.written(obj)
    d, steps = (obj.get("definition"), obj.get("steps", [])) if isinstance(obj, dict) else (None, None)
    if not isinstance(d, dict):
        return obj
    steps = steps if isinstance(steps, list) else []
    if "members" not in d and not any(isinstance(s, dict) and "members" in s for s in steps):
        return obj
    found = []
    def bad(*finding):
        found.append(finding)
    where = rel + "#members"
    mine = _entries(d, {"name", "type", "meaning", "kind", "initial", "handed"}, where, bad) \
        if "members" in d else {}
    if "wrapper" in d:
        bad(BAD_MEMBER, where, "a wrapper process has no members")
    given = {p["name"]: p.get("type") for p in d.get("inputs") or []
             if isinstance(p, dict) and isinstance(p.get("name"), str)} if isinstance(d.get("inputs"), list) else {}
    given.update({n: m["type"] for n, m in mine.items() if m.get("kind") == PARAMETER})
    for n, m in mine.items():
        if m.get("kind") not in (PARAMETER, VARIABLE) or m["kind"] == PARAMETER and (
                "initial" in m or "handed" in m) or "initial" in m and "handed" in m \
                or m.get("handed", "read") not in ("read", "write"):
            bad(BAD_MEMBER, where, f"{n}: a parameter, or a variable with an initial value or handed over "
                "(read or write), or neither")
        elif "initial" in m:
            head = f"{d.get('id')}.inputs."
            ref = m["initial"].get("ref") if isinstance(m["initial"], dict) and len(m["initial"]) == 1 else None
            if not isinstance(ref, str) or not ref.startswith(head) or given.get(ref[len(head):]) != m["type"]:
                bad(BAD_MEMBER, where, f"{n}: initial is {{ref}} to an input or a parameter of the process, "
                    "of the same type")
    access = {}
    for i, s in enumerate(steps) if not found else ():
        if isinstance(s, dict):
            access[i] = _access(s, mine, f"{rel}#{s.get('id')}/members", bad)
    if not found:
        writers = _writers(steps)
        _round(d, steps, mine, writers, rel, bad)
        for i, (reads, _, _) in access.items():
            for n in [*reads, *(n for b in ((steps[i].get("members") or {}).get("branches") or {}).values()
                                for n in b.get("reads", []))]:
                if not _source(d, mine[n], writers)["refs"]:
                    bad(BAD_MEMBER, f"{rel}#{steps[i].get('id')}/members", f"nothing ever sets {n}")
    for finding in found:
        err(*finding)
    if found or not all(isinstance(x.get(k, []), list) for x in (d, *steps) if isinstance(x, dict)
                        for k in ("inputs", "outputs")):
        return obj
    source = {n: _source(d, m, writers) for n, m in mine.items()}
    given = [m for _, m in sorted(mine.items()) if m["kind"] == PARAMETER or "handed" in m]
    back = [m for m in given if m.get("handed") == "write"]
    outputs = {name: source[v["ref"].rpartition(".")[2]] if isinstance(v, dict) and str(v.get("ref", "")).startswith(
        f"{d.get('id')}.members.") else v for name, v in (d.get("output_sources") or {}).items()}
    lowered = dict(d, inputs=d.get("inputs", []) + [_port(m) for m in given],
                   outputs=d.get("outputs", []) + [_port(m, required=False) for m in back],
                   output_sources={**outputs, **{m["name"]: source[m["name"]] for m in back}})
    return dict(obj, definition=lowered, steps=[
        _step(s, access[i], mine, source) if isinstance(s, dict) and s.get("members") else s
        for i, s in enumerate(steps)])


def _step(s, access, mine, source):
    reads, writes, hands = access
    if "branches" in s["members"]:      # read from here when the fork is issued (branch_inputs)
        names = {n for b in s["members"]["branches"].values() for n in b.get("reads", [])}
        return dict(s, members=dict(s["members"], sources={n: source[n] for n in sorted(names)}))
    ports = sorted(hands.items()) if hands else [(n, n) for n in sorted({*reads, *writes})]
    into = {there: here for there, here in ports if here in reads}
    more = {"required": False} if hands else {}
    return dict(s, inputs=s.get("inputs", []) + [_port(mine[here], there) for there, here in into.items()],
                outputs=s.get("outputs", []) + [_port(mine[here], there, **more) for there, here in ports
                                                if here in writes],
                sources={**(s.get("sources") or {}), **{there: source[here] for there, here in into.items()}})


def _round(d, steps, mine, writers, rel, bad):
    """No reference and no route reaches a member but through its declaration."""
    head = f"{d.get('id')}.members."
    ports = {f"{d.get('id')}.inputs.{n}" for n, m in mine.items() if m["kind"] == PARAMETER or "handed" in m}
    for refs in writers.values():
        for ref in refs:
            ports |= {ref, ref.replace(".outputs.", ".projection.", 1)}
    named = [(rel + "#" + f, name, v, f == "output_sources") for f in ("output_sources", "exports")
             if isinstance(d.get(f), dict) for name, v in d[f].items()]
    for s in steps:
        if isinstance(s, dict) and isinstance(s.get("sources"), dict):
            named += [(f"{rel}#{s.get('id')}/sources", name, v, False) for name, v in s["sources"].items()]
    for where, name, v, may in named:
        for ref in _refs(v):
            if ref.startswith(head) and (not may or set(v) != {"ref"} or ref[len(head):] not in mine):
                bad(UNDECLARED, f"{where}/{name}", f"{ref}: only an output of the process is the last value "
                    "of a member; a step names what it reads in its members")
            elif ref in ports:
                bad(UNDECLARED, f"{where}/{name}", f"{ref} is a member: read it as one")
    written = {ref for refs in writers.values() for ref in refs}
    for i, r in enumerate(d["routes"] if isinstance(d.get("routes"), list) else ()):
        if isinstance(r, dict) and isinstance(r.get("value"), str) \
                and f"{r.get('from')}.outputs.{r['value'].rpartition('.')[0]}" in written:
            bad(BAD_MEMBER, f"{rel}#routes/{i}", "a route is decided by an output, not by a member")


def names(d):
    """The names of the members a definition declares."""
    return _names([*(d.get("members") or ())]) if isinstance(d, Mapping) else set()


def earlier(step, carrier_source):
    """[(input, process, port)] of the inputs of a step that are read from an earlier run."""
    sources = step.get("sources") if isinstance(step.get("sources"), Mapping) else {}
    return [(name, c[2]["process"], c[2]["port"]) for name, v in sorted(sources.items())
            if (c := carrier_source(v)) and c[0] == "earlier"]


def link(step, target, caller):
    """Why a step does not fit the members its rule (UNDECLARED), or the process it calls
    (BAD_MEMBER), declares: (code, text) or None.
    `caller`: the definition of the step's own process. All frozen or plain."""
    theirs = {m["name"]: m for m in target.get("members") or ()}
    a = step.get("members") or {}
    if "call" not in step:
        want = tuple({n for n, m in theirs.items() if m.get("access") in x} for x in (READS, WRITES))
        have = (set(a.get("reads") or ()), set(a.get("writes") or ()))
        return None if want == have else (
            UNDECLARED, f"reads {sorted(have[0])} and writes {sorted(have[1])}; the rule reads {sorted(want[0])} "
            f"and writes {sorted(want[1])}")
    theirs = {n: m for n, m in theirs.items() if m.get("kind") == PARAMETER or "handed" in m}
    mine, hands = {m["name"]: m for m in caller.get("members") or ()}, a.get("hands") or {}
    if set(hands) != set(theirs):
        return BAD_MEMBER, f"hands over {sorted(hands)}; the called process expects {sorted(theirs)}"
    for there, here in sorted(hands.items()):
        m = theirs[there]
        if mine[here]["kind"] != m["kind"] or mine[here]["type"] != m["type"]:
            return BAD_MEMBER, f"{there} is a {m['kind']} of type {m['type']}, {here} is not"
        if (m.get("handed") == "write") != (here in (a.get("writes") or ())):
            return BAD_MEMBER, f"the called process {'writes' if m.get('handed') == 'write' else 'does not write'} {there}"
    return None


def branch_link(step, branch, target):
    """The same for a branch of a fork that binds a rule."""
    mine = ((step.get("members") or {}).get("branches") or {}).get(branch) or {}
    return link({"members": {"reads": mine.get("reads") or ()}}, target, None)


def reference(value):
    """How a member's value stands in a record or a reading."""
    from .gitlib import object_id
    return {"kind": "value", "name": object_id("blob", canonical_bytes(value))[0]}


def branch_sources(step):
    a = step.get("members") or {}
    return {f" {n}": v for n, v in a["sources"].items()} if "sources" in a else {}


def branch_inputs(step, out, resolve, pid):
    """The members its branches read, put into the items of a fork's input `branches`."""
    from .projections import MissingInput, step_inputs
    a = step.get("members") or {}
    if not a.get("branches"):
        return
    held = step_inputs(None, None, {"id": step.get("id"), "inputs": [{"name": n} for n in a["sources"]],
                                    "sources": a["sources"]}, {"definition": {"id": pid}}, resolve)
    items = []
    for item in out.get("branches") if isinstance(out.get("branches"), list) else ():
        reads = (a["branches"].get(item.get("name")) or {}).get("reads", ()) if isinstance(item, dict) else ()
        if reads and isinstance(item.get("inputs"), dict):
            if set(reads) & set(item["inputs"]):
                raise MissingInput(f"A branch of {step.get('id')} is given a member as an input")
            item = dict(item, inputs={**item["inputs"], **{n: held[n] for n in reads}})
        items.append(item)
    if "branches" in out:
        out["branches"] = items


_CHANGES = {}       # {digest of a snapshot: (its entry, {process: {step: ({output: variable written}, called)}})}


def _pinned(db, task):
    """(entry, {process: {step: ({port: variable written}, called process)}}, whether a step writes a member,
    {process: its definition}) of the contract a task pinned, or None where it has no member."""
    from . import assembly
    # By the event that began it: that stays when a rollback takes the task out of the state.
    row = db.execute("SELECT json_extract(body, '$.snapshot'), json_extract(body, '$.value') FROM event "
                     "WHERE task_id=? AND kind='task_created' ORDER BY seq LIMIT 1", (task,)).fetchone()
    if row is None or row[0] is None:
        return None
    if row[0] not in _CHANGES:
        pinned, some, out, files, any_ = assembly.read(db, row[0], row[1]), False, {}, {}, False
        for path, member in pinned["members"].items():
            file = member.get("file") if isinstance(member, dict) else None
            if not isinstance(file, dict) or file.get("kind") != "process":
                continue
            out[path], files[path] = {}, file
            any_ = any_ or bool(file["definition"].get("members"))
            for s in file.get("steps", []):
                a = s.get("members") or {}
                there = {here: port for port, here in (a.get("hands") or {}).items()}
                out[path][s["id"]] = ({there.get(n, n): n for n in sorted(a.get("writes") or ())}, s.get("call"))
                some = some or bool(a.get("writes"))
        if len(_CHANGES) >= 256:
            _CHANGES.clear()
        _CHANGES[row[0]] = (pinned["entry"], out, some, files) if any_ else None
    return _CHANGES[row[0]]


def changed(db, task, step, body):
    """{output of this step record: the variable of the step's process that was written with it},
    or {} when the step writes none. `body`: of the step_output event, as stored. It is
    derived from the snapshot the task pinned and the address of the step; nothing says it twice."""
    pinned = _pinned(db, task)
    if pinned is None or not pinned[2]:
        return {}
    cp = json.loads(body).get("checkpoint") if isinstance(body, str) else body.get("checkpoint")
    row = db.execute("SELECT frame, EXISTS (SELECT 1 FROM wrapper_checkpoint w WHERE w.id=checkpoint.id) "
                     "FROM checkpoint WHERE id=?", (cp,)).fetchone()
    issued, process = _places(db, task, pinned)
    if row is None:
        found = issued("checkpoint", cp)
        row = None if found is None else (found[1], found[2] is not None)
    return {} if row is None or row[1] else dict(pinned[1].get(process(row[0]), {}).get(step, ({},))[0])


def _places(db, task, pinned):
    """(issued, process): where a checkpoint or an execution was issued, and the process of a frame."""
    def issued(field, value):
        # By the events: they stay when a rollback takes the checkpoint out of the state.
        for at, execution, raw in db.execute(
                "SELECT step, execution, body FROM event WHERE task_id=? AND kind='checkpoint_issued' "
                "ORDER BY seq", (task,)):
            b = json.loads(raw)
            if (execution if field == "execution" else b.get("checkpoint")) == value:
                return at, b.get("frame") or "", b.get("wrapper")
        return None
    def process(frame):
        if not frame:
            return pinned[0]
        row = db.execute("SELECT process FROM frame WHERE task=? AND id=?", (task, frame)).fetchone()
        if row is not None:
            return row[0]
        at, outer, _ = issued("execution", frame)
        return pinned[1][process(outer)][at][1]
    return issued, process


def shown(db, task, kind, step, body):
    """The body of an event of a task as a reading gives it: its ports as values, those that carry members
    by reference, as the event holds them."""
    from . import values
    field = values.FIELDS.get(kind)
    stored = body.get(field)
    if not isinstance(stored, list):
        return body
    pinned, names = _pinned(db, task), ()
    if pinned is not None and kind == "task_created":
        names = [m["name"] for m in pinned[3][pinned[0]]["definition"].get("members") or ()]
    elif pinned is not None and "wrapper" not in body:      # a gate stands in no process that writes members
        obj = pinned[3][_places(db, task, pinned)[1](body.get("frame") or "")]
        names = held(obj, next(s for s in obj["steps"] if s["id"] == step), field)
    refs = {n: r for n, r in stored[1].items() if n in names}
    given = values.resolve(db, [stored[0], {n: r for n, r in stored[1].items() if n not in refs}])
    return dict(body, **{field: dict(sorted({**given, **refs}.items()))})


def held(obj, step, field):
    """The ports of a step's event that carry members: its own, what a call hands over, and for a fork and
    its join the ports in which the inputs of the branches stand."""
    pair = step.get("parallel")
    if pair is not None:
        fork = step if "join" in pair else next(s for s in obj["steps"] if s["id"] == pair["fork"])
        return ("branches", "binding") if (fork.get("members") or {}).get("branches") else ()
    a = step.get("members")
    if not a:
        return ()
    names, hands = a.get("reads" if field == "inputs" else "writes") or (), a.get("hands")
    return [there for there, here in hands.items() if here in names] if hands else names


def variables(d):
    return [m["name"] for m in d.get("members") or () if m["kind"] == VARIABLE]


def last(obj, resolve):
    """{variable: its last value} at the end of a walk."""
    from .projections import step_inputs
    d, writers = obj["definition"], _writers(obj.get("steps", []))
    mine = {m["name"]: m for m in d.get("members") or () if m["kind"] == VARIABLE}
    return step_inputs(None, None, {"id": "exit", "inputs": [{"name": n, "required": False} for n in mine],
                                    "sources": {n: _source(d, m, writers) for n, m in mine.items()}}, obj, resolve)


def case(d, c):
    """A case with its `before` among the inputs and, where they are ports, its `after` among the
    outputs. ValueError when it does not say what the declaration `d` asks for."""
    mine = {m["name"]: m for m in d.get("members") or ()}
    if not mine:
        return c
    of_rule = "access" in next(iter(mine.values()))
    if of_rule:
        first = {n for n, m in mine.items() if m["access"] in READS}
        back = may = {n for n, m in mine.items() if m["access"] in WRITES}
    else:
        first = {n for n, m in mine.items() if m["kind"] == PARAMETER or "handed" in m}
        back, may = {n for n, m in mine.items() if m.get("handed") == "write"}, set(variables(d))
    before, after = c.get("before", {}), c.get("after", {})
    if type(before) is not dict or set(before) != first:
        raise ValueError(f"before: the values of {sorted(first)}")
    if type(after) is not dict or set(after) - may or ("outputs" in c or of_rule) and not back <= set(after):
        raise ValueError(f"after: the values of {sorted(back)}" + (
            "" if of_rule else f" when it gives outputs, and of {sorted(may)} as wanted"))
    if set(mine) & (set(c["inputs"]) | set(c.get("outputs") or ())):
        raise ValueError("a member is given in before and after, not among the inputs and outputs")
    out = dict(c, inputs={**c["inputs"], **before})
    if "outputs" in c:
        out["outputs"] = {**c["outputs"], **{n: after[n] for n in back}}
    return out


def pin(snapshot, given):
    """The snapshot with the values of the parameters of its entry process, if it has any."""
    from .interfaces import check_output
    from .projections import Refused
    d = snapshot["members"][snapshot["entry"]]["file"]["definition"]
    ports = [_port(m) for m in d.get("members") or () if m["kind"] == PARAMETER]
    try:
        check_output(ports, given)
    except ValueError as exc:
        raise Refused("member_values", f"Parameters of {snapshot['entry']}: " + str(exc).replace("output", "parameter"),
                      "params/parameters/members") from None
    return dict(snapshot, parameters=given) if ports else snapshot


def start(snapshot, inputs):
    """The inputs of a start with the pinned parameters. The start itself names none."""
    from .projections import Refused
    pinned = snapshot.get("parameters", {})
    for n in sorted(set(pinned) & set(inputs)):
        raise Refused("member_fixed", f"The parameter {n} is fixed by the snapshot, not by a start",
                      f"params/inputs/{n}")
    return {**inputs, **pinned} if pinned else inputs


def started(snapshot, inputs):
    """Hold a recorded start to its snapshot."""
    for n, value in (snapshot or {}).get("parameters", {}).items():
        if n not in inputs or canonical_bytes(inputs[n]) != canonical_bytes(value):
            raise ValueError(f"The parameter {n} is not the one the snapshot pins")


def settled(gates, files):
    """A review that sends a process back after its variables were written: not settled what they
    then are, so refused."""
    from .projections import Refused
    for path, sites in sorted(gates.items()):
        if _writers(files[path]["file"].get("steps", [])) and any(
                gates for sides in sites.values() for gates in sides.values()):
            raise Refused("member_return", f"{path} writes variables and has a review that can send it back: "
                          "what they are after a return is not defined", path)


def no_variable(tree, processes, takes, steps=None):
    """A step whose method's language takes parameters only touches no variable (T0281 1b).
    `takes(rule)`: what the adapter of the rule's method says it takes."""
    from .projections import Refused
    for path in processes:
        d = tree.processes[path].data["definition"]
        mine = set(variables(d))
        for address in tree.processes[path].steps if mine else ():
            step = tree.steps[address].data
            said = step.get("members") or {}
            touched = mine & {*(said.get("reads") or ()), *(said.get("writes") or ())}
            if touched and (steps is None or address in steps) and "rule" in step and takes(step["rule"]) == PARAMETER:
                raise Refused(UNSUPPORTED_VARIABLE, f"{address} touches {', '.join(sorted(touched))}: a variable; "
                              "the language of its method takes parameters only", address)


def header(d):
    """The line before the source of an outside method that says which members it may touch."""
    mine = d.get("members") or ()
    return HEADER + json.dumps({m["name"]: m["access"] for m in mine}, sort_keys=True,
                               separators=(",", ":")) + "\n" if mine else ""
