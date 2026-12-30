""




import hashlib
import sqlite3
from collections import Counter
from collections.abc import Mapping
from itertools import count

from . import dependencies, fork_join, library, member_ports, parallel_definition, runner, values
from .canonical import canonical_bytes, digest, loads
from .gitlib import object_id
from .interfaces import check_output
from .loader import carrier_source, record_readings, record_source, source_refs, thaw
from .wrappers import ACTOR, WRAPPERS

FORMAT = "rf-assembly/1"
SIDES = ("before", "after")


def reach(tree, entry):
    """Process paths reached by actual invocations. Visit each once."""
    from .projections import invocation
    seen, todo = {entry: None}, [entry]
    while todo:
        for address in tree.processes[todo.pop()].steps:
            called = invocation(tree.steps[address].data)
            if called in tree.processes and called not in seen:
                seen[called] = None
                todo.append(called)
    return seen.keys()


def parameters(given, wrappers=None):
    from .projections import BAD_WRAPPER, Malformed, Refused
    if given is None:
        given = {}
    if type(given) is not dict or given.keys() - {"holders", "person_review", "wrappers",
                                                  "task_requirements", "members"}:
        raise Malformed("params/parameters",
                        "Expected holders, person_review, wrappers, task_requirements and/or members")
    if wrappers is not None:
        if "wrappers" in given:
            raise Malformed("params/wrappers", "Placements supplied twice")
        given = dict(given, wrappers=wrappers)
    if type(given.get("person_review", False)) is not bool:
        raise Malformed("params/parameters/person_review", "Expected a boolean")
    holders = given.get("holders", {})
    if type(holders) is not dict:
        raise Malformed("params/parameters/holders", "Expected an object")
    for kind, holder in holders.items():
        if kind not in WRAPPERS or not _holder(kind, holder):
            raise Refused(BAD_WRAPPER, f"Unknown wrapper or wrong holder for {kind}",
                          f"params/parameters/holders/{kind}")
    if type(given.get("wrappers", [])) is not list:
        raise Refused(BAD_WRAPPER, "Wrappers are a list placed on a process task", "params/wrappers")
    return given


def _holder(kind, holder):
    actor = ACTOR.match(holder) if type(holder) is str else None
    return actor is not None and actor.group(1) == WRAPPERS[kind][0]


def _paired_steps(steps):
    """{step id: 'fork' | 'join'} of the entry steps declaring `parallel`."""
    out = {}
    for st in steps:
        p = st.get("parallel") if isinstance(st, Mapping) else None
        kind = p.get("kind") if isinstance(p, Mapping) else None
        if kind in ("fork", "join"):
            out[st.get("id")] = kind
    return out


def _refuse_paired(paired, item, where):
    ""


    from .projections import PAIRED_PLACEMENT, Refused
    if not isinstance(item, Mapping):
        return
    kind = paired.get(item.get("step"))
    if kind is not None:
        raise Refused(PAIRED_PLACEMENT, f"No {item.get('wrapper')} placement {item.get('at')} "
                      f"the {kind} step {item.get('step')!r}: no gate on either control point "
                      "of a fork/join pair", where)


def _placement_start(item, where):
    """Recognize the original W6 request or the closed interval request."""
    from .projections import BAD_WRAPPER, Refused
    fields = {"wrapper", "process", "step", "at", "holder"}
    if (type(item) is not dict or set(item) - {"interval"} != fields
            or not all(type(item[k]) is str for k in fields)):
        raise Refused(BAD_WRAPPER, "A placement is {wrapper, process, step, at, holder}", where)
    if "interval" not in item:
        return None
    spec = item["interval"]
    if (item["wrapper"] != "independent_review" or item["at"] != "after"
            or type(spec) is not dict or set(spec) != {"version", "start"}
            or type(spec["version"]) is not int or spec["version"] != 2
            or type(spec["start"]) is not str):
        raise Refused(BAD_WRAPPER, "Expected an after independent review with "
                      "interval {version: 2, start: step id}", where)
    return spec["start"]


def _pin_intervals(obj, sites, requests):
    """Resolve task intervals from entry routes after all gates are known.

    Keep this check on replay too. Only new requests can have an interval.
    """
    from .projections import (BAD_WRAPPER, Refused, ROUTE_START, _ends_here,
                              _position, _steps, invocation)
    steps = _steps(obj)
    try:
        first = _position(obj, ROUTE_START)
    except ValueError:
        raise Refused(BAD_WRAPPER, "No unique entry for the interval", requests[0][-1]) from None
    incoming = Counter([first])
    outgoing = {sid: [] for sid in steps}
    for route in obj["definition"].get("routes", []):
        source = route["from"]
        if source in steps:
            # Both ordinary and call outputs resolve a target of "start"
            # through _position, including a re-entry downstream of the gate.
            # Reuse its answer above. End and named exits remain terminals.
            target = first if route["to"] == ROUTE_START else route["to"]
            outgoing[source].append(target)
            incoming[target] += 1

    def reachable(source):
        seen, todo = set(), [source]
        while todo:
            sid = todo.pop()
            if sid in steps and sid not in seen:
                seen.add(sid)
                todo.extend(outgoing[sid])
        return seen

    live = reachable(first)
    # Every reachable cycle has a second incoming edge at its first visit.
    may_cycle = any(incoming[sid] > 1 for sid in live)
    occupied = set()
    for start, end, gate, where in requests:
        if start not in live:
            raise Refused(BAD_WRAPPER, f"Unknown or unreachable interval start {start!r}", where)
        members = []
        sid = start
        while True:
            if sid not in steps:
                raise Refused(BAD_WRAPPER, f"Interval from {start!r} does not reach {end!r}", where)
            if sid in occupied:
                raise Refused(BAD_WRAPPER, f"Cyclic or overlapping interval at {sid!r}", where)
            if incoming[sid] != 1 or len(outgoing[sid]) != 1:
                raise Refused(BAD_WRAPPER, f"Interval needs one route in and out at {sid!r}", where)
            if invocation(steps[sid]) or "parallel" in steps[sid]:
                raise Refused(BAD_WRAPPER, f"Interval crosses a call or parallel step {sid!r}", where)
            if any(other is not gate for side in SIDES for other in sites[sid][side]):
                raise Refused(BAD_WRAPPER, f"Interval overlaps another gate at {sid!r}", where)
            occupied.add(sid)
            members.append(sid)
            successor, = outgoing[sid]
            if sid == end:
                break
            sid = successor
        if successor not in steps and not _ends_here(successor):
            raise Refused(BAD_WRAPPER, f"Invalid interval continuation {successor!r}", where)
        # A loop may re-enter via a predecessor outside the interval.
        if may_cycle and start in reachable(successor):
            raise Refused(BAD_WRAPPER, f"Cycle through interval starting at {start!r}", where)
        gate["interval"] = dict(version=2, start=start, steps=members)


def _gates(tree, processes, entry, params, strict=True):
    from .projections import BAD_WRAPPER, HOLDERS, Refused, _position, _steps, ROUTE_START
    gates = {}
    names, wrappers = {}, set()
    w6_reviews = []

    def add(site, side, kind, path, holder, scope, where, start=None):
        if kind not in WRAPPERS or path not in tree.processes:
            raise Refused(BAD_WRAPPER, f"Unknown wrapper {kind} or process {path}", where)
        if holder is None:
            raise Refused("missing_holder", f"No holder for {kind}", where)
        role, decisions = WRAPPERS[kind]
        if not _holder(kind, holder):
            raise Refused(BAD_WRAPPER, f"{kind} is held by a {role}", where)
        if names.setdefault(holder, kind) != kind:
            raise Refused(BAD_WRAPPER, "The three wrappers are held by three different names", where)
        obj = thaw(tree.processes[path].data)
        try:
            step = _steps(obj)[_position(obj, ROUTE_START)]
        except (KeyError, ValueError):
            raise Refused(BAD_WRAPPER, f"No entry step in {path}", where) from None
        if HOLDERS.get(step.get("role")) != role:
            raise Refused(BAD_WRAPPER, f"The entry step of {path} must be held by {role}", where)
        # Use the hand-back type rules on this port alone. Other required
        # outputs are supplied by the holder along with the decision.
        ports = [port for port in step.get("outputs", []) if port["name"] == "decision"]
        try:
            for decision in decisions:
                check_output(ports, {"decision": decision})
        except ValueError:
            raise Refused(BAD_WRAPPER, f"The entry step of {path} needs a decision output "
                          "that accepts text", where) from None
        if start is not None:
            outputs = {p["name"]: p for p in step["outputs"]}
            for name, required in (("decision", True), ("reason", False), ("step", False)):
                port = outputs.get(name, {})
                if port.get("type") != "text" or port.get("required", True) is not required:
                    raise Refused(BAD_WRAPPER, f"{path} needs a text decision and optional "
                                  "text reason and step outputs for interval review", where)
        elif scope == "task" and kind == "independent_review":
            w6_reviews.append((where, step["outputs"]))
        wrappers.add(path)
        gate = dict(wrapper=kind, process=path, holder=holder, scope=scope)
        site[side].append(gate)
        return gate

    for path in processes:
        sites = gates[path] = {}
        for address in tree.processes[path].steps:
            step = tree.steps[address]
            site = sites[step.id] = {"before": [], "after": []}
            for side in SIDES:
                for i, gate in enumerate(step.data.get(side, ())):
                    kind = gate["wrapper"]
                    if kind == "person_review" and not params.get("person_review"):
                        continue
                    add(site, side, kind, gate["process"], params.get("holders", {}).get(kind),
                        "step", f"{address}/{side}/{i}")
    # Replay (strict=False) keeps the recorded meaning of an older placement.
    paired = _paired_steps(tree.steps[a].data for a in tree.processes[entry].steps) \
        if strict else {}
    intervals = []
    for i, item in enumerate(params.get("wrappers", [])):
        where = f"params/wrappers/{i}"
        start = _placement_start(item, where)
        site = gates[entry].get(item["step"])
        if site is None or item["at"] not in SIDES:
            raise Refused(BAD_WRAPPER, f"No step {item['step']} {item['at']} which to place it", where)
        _refuse_paired(paired, item, where)
        gate = add(site, item["at"], item["wrapper"], item["process"], item["holder"],
                   "task", where, start)
        if start is not None:
            intervals.append((start, item["step"], gate, where))
    if intervals:
        _pin_intervals(thaw(tree.processes[entry].data), gates[entry], intervals)
        # An unrestricted W6 return can enter the interval from another
        # site, bypassing its prefix. Check actual hand-back types, including
        # custom ports that accept text. Declarations only redo their site.
        for where, outputs in w6_reviews:
            targets = [p for p in outputs if p["name"] == "step"]
            try:
                check_output(targets, {"step": intervals[0][0]})
            except ValueError:
                continue
            raise Refused(BAD_WRAPPER, "An unrestricted W6 redirect overlaps the interval", where)
    order = {kind: i for i, kind in enumerate(WRAPPERS)}
    for sites in gates.values():
        for site in sites.values():
            for side in SIDES:
                site[side].sort(key=lambda g: order[g["wrapper"]])
    return gates, sorted(wrappers)


def compose(tree, entry, params, methods, strict=True):
    """The execution version contains only definitions and effective decisions.
    `strict=False` only when re-deriving a recorded event (replay, catch-up):
    the result is the same object; only refusals added later are skipped."""
    from .projections import MissingInput, Refused, _compiler
    processes = reach(tree, entry)
    members, executed = set(processes), set()
    for path in processes:
        for address in tree.processes[path].steps:
            step = tree.steps[address].data
            tools = parallel_definition.tool_rules(step)
            members.update(tools)
            executed.update(tools)
            if "rule" in step:
                members.add(step["rule"])
                if step.get("role") == "system":
                    executed.add(step["rule"])
    if methods.keys() != executed:
        raise ValueError("Pinned methods differ from the assembly's system rules")
    # The compiler contract an outside method is bound to is pinned with it (none for Python).
    members.update(filter(None, (_compiler(m) for m in methods.values() if "language" in m)))

    def check(paths):
        for err in tree.errors:
            if err.path.split("#")[0] in paths or any(
                    err.path.startswith(path + "/") for path in paths):
                raise Refused("closure_invalid", f"{err.code} {err.detail}", err.path)

    check(members)
    gates, wrappers = _gates(tree, processes, entry, params, strict)
    check(wrappers)
    files = {}
    for path in sorted(members | set(wrappers)):
        node = tree.node(path)
        files[path] = dict(file=thaw(node.data), digest=tree.subtree[path],
                           method=methods[path]["digest"] if path in methods else None)
        if path in tree.processes:
            for address in node.steps:
                step = tree.steps[address]
                supplied = fork_join.runtime_ports(step.data)
                for port in step.data.get("inputs", ()):
                    name = port["name"]
                    src = step.data.get("sources", {}).get(name)
                    if name in supplied:
                        continue
                    if port.get("required") is not False and not (
                            carrier_source(src) or record_source(src) or source_refs(src, True)):
                        raise MissingInput(f"Missing required input {name} of step {step.id}: "
                                           "no source", f"{address}/sources/{name}")
    snapshot = dict(format=FORMAT, entry=entry, members=files, wrappers=wrappers, gates=gates)
    readings = record_readings({path: f["file"] for path, f in files.items()})
    if readings:
        snapshot["readings"] = readings
    from . import task_requirements
    snapshot = member_ports.pin(task_requirements.pin(snapshot, params), params.get("members", {}))
    member_ports.settled(gates, files)
    return dependencies.pin(tree, snapshot)


def reference(oid):
    return [{}, {"snapshot": {"kind": "value", "name": oid}}]


def event_roots(kind, body):
    yield from values.event_roots(kind, body)
    if kind in ("assembly_recorded", "task_created") and "snapshot" in body:
        yield from values.roots(reference(body["value"]))
        yield from values.roots([{}, _member_refs(body.get("parameters"))])


def _keep(db, ctx, data):
    """Force a value object even below the port inlining threshold."""
    added = {}

    def lookup(oid):
        row = db.execute("SELECT raw FROM object WHERE oid=?", (oid,)).fetchone()
        if row is None and db.execute("SELECT 1 FROM value_ref WHERE oid=?", (oid,)).fetchone():
            raise values.Finding(f"absent_name {oid}")
        return row[0] if row else None

    oid = values._keep(data, lookup, added)
    if added:
        library.store_objects(db, added)
        ctx.objects.update(added)
        ctx.value_blobs.update(added)
    return oid


def keep(db, ctx, snapshot):
    data = canonical_bytes(snapshot)
    return {"snapshot": hashlib.sha256(data).hexdigest(), "value": _keep(db, ctx, data)}


def keep_members(db, ctx, parameters):
    """The parameters as an event holds them: the values of members by reference (S14)."""
    if not (parameters or {}).get("members"):
        return parameters
    return dict(parameters, members={n: {"kind": "value", "name": _keep(db, ctx, canonical_bytes(v))}
                                     for n, v in sorted(parameters["members"].items())})


def _member_refs(parameters):
    refs = parameters.get("members") if isinstance(parameters, dict) else None
    if not refs:
        return {}
    if type(refs) is not dict or not all(type(r) is dict and set(r) == {"kind", "name"} and r["kind"] == "value"
                                         and type(r["name"]) is str for r in refs.values()):
        raise ValueError("A member's value stands in the parameters of an event")
    return refs


def given_parameters(db, parameters):
    """The parameters of an event with the values of members again."""
    refs = _member_refs(parameters)
    return dict(parameters, members=values.resolve(db, [{}, refs])) if refs else parameters


def value_oid(db, key):
    from .projections import Refused
    row = db.execute("SELECT oid FROM assembly WHERE digest=?", (key,)).fetchone()
    if not row:
        raise Refused("unknown_snapshot", f"No assembly {key}", "params/snapshot")
    return row[0]


def read(db, key, oid=None):
    if oid is None:
        oid = value_oid(db, key)
    snapshot = values.resolve(db, reference(oid))["snapshot"]
    if digest(snapshot) != key:
        raise values.Finding(f"wrong_hash {key}")
    return snapshot


def describe(db, key, task_id=None):
    """Join evidence at the last effective observation or at a particular
    task's start. Neither a later publication nor a project edit rewrites it."""
    from .projections import Refused, _published_row, task_row
    snap = read(db, key)
    if task_id is None:
        seq = db.execute("SELECT evidence_seq FROM assembly WHERE digest=?", (key,)).fetchone()[0]
    else:
        seq = task_row(db, task_id)["created_seq"]
        if not db.execute("SELECT 1 FROM task_snapshot WHERE task=? AND digest=?",
                          (task_id, key)).fetchone():
            raise Refused("snapshot_mismatch", f"Task {task_id} did not pin {key}", "task_id")
    cases = loads(db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()[0]).get("cases", {})
    evidence = {}
    for path, member in snap["members"].items():
        att = _published_row(db, "published_attach", path, seq)
        attached = loads(att["method"])["digest"] if att and att["method"] else None
        item = evidence[path] = dict(cases=cases.get(path), attached_method=attached,
                                     attached_cases=att["cases"] if att else None)
        if member["method"] != attached:
            item["warning"] = "executed method not verified"
    return dict(by_reference(snap), evidence=evidence)


def by_reference(snap):
    """A snapshot as a reading gives it: the values of its parameters by reference (S14, w402), their names
    in `by_reference`. With the values in their place and without that field it is the snapshot pinned."""
    if not snap.get("parameters"):
        return snap
    return dict(snap, parameters={n: {"kind": "value", "name": object_id("blob", canonical_bytes(v))[0]}
                                  for n, v in snap["parameters"].items()}, by_reference=sorted(snap["parameters"]))


def _saved_body(db, key):
    from .projections import Refused
    row = db.execute("SELECT e.body FROM assembly a JOIN event e ON e.seq=a.seq "
                     "WHERE a.digest=?", (key,)).fetchone()
    if not row:
        raise Refused("unknown_snapshot", f"No assembly {key}", "params/snapshot")
    return loads(row[0])


def saved_parameters(db, key, strict=True):
    body = _saved_body(db, key)
    params = parameters(given_parameters(db, body["parameters"]), body.get("wrappers"))
    if strict and params.get("wrappers"):
        snap = read(db, key)
        member = snap["members"].get(snap["entry"]) or {}
        paired = _paired_steps(member.get("file", {}).get("steps", ()))
        for item in params["wrappers"]:
            _refuse_paired(paired, item, "params/snapshot")
    return params


def require_tool_evidence(db, snap, methods, cases, *, task_id=None, saved=None):
    """Check the selected controls and leaves at the applicable publication.

    The assembly digest covers definitions and method bytes. A saved start
    must additionally preserve each full binding and its independent cases.
    """
    from .projections import Refused, View
    rules = {rule for process in snap["gates"]
             for step in snap["members"][process]["file"]["steps"]
             for rule in parallel_definition.tool_rules(step)}
    if not rules:
        return
    rules.update(parallel_definition.RULES.values())
    view = View(db, task_id, replay=True)
    original = _saved_body(db, saved) if saved is not None else None
    for path in sorted(rules):
        method, case = methods.get(path), cases.get(path)
        member = snap["members"].get(path)
        if (not method or not member or method["language"] != "python"
                or method["entry"] != "run" or method["interpreter"] != runner.INTERPRETER
                or member["method"] != method["digest"] or not case):
            raise Refused(fork_join.UNSUPPORTED,
                          f"{path}: expected a pinned Python file method and cases", path)
        if original is not None and (original["methods"].get(path) != method
                                     or original["cases"].get(path) != case):
            raise Refused("snapshot_stale", f"{path}: saved method or cases changed", path)
        ok, reason = view.verified(path)
        if not ok:
            raise Refused(fork_join.UNSUPPORTED, f"{path}: not Verified: {reason}", path)
        attached = view.attach(path)
        if (view.row(path)["digest"] != member["digest"]
                or not attached["method"] or loads(attached["method"]) != method
                or attached["cases"] != case):
            raise Refused(fork_join.UNSUPPORTED, f"{path}: differs from Verified evidence", path)
        for artifact in (method["digest"], case):
            row = db.execute("SELECT content FROM artifact WHERE digest=?", (artifact,)).fetchone()
            if row is None or hashlib.sha256(row[0].encode()).hexdigest() != artifact:
                raise Refused(fork_join.UNSUPPORTED, f"{path}: missing or changed artifact", path)


def _recompose(db, ctx, body, tree, strict):
    from .projections import check_methods
    methods = body.get("methods", {})
    check_methods(methods)
    # Explicit starts use the most recent request on the effective history.
    params = (parameters(given_parameters(db, body["parameters"]), body.get("wrappers")) if "parameters" in body
              else saved_parameters(db, body["snapshot"], strict))
    expected = compose(ctx.tree(db, tree), body["process"], params, methods, strict)
    if strict:
        pinned = getattr(ctx, "permission_contracts", False) is True
    else:
        from . import canonical
        pinned = canonical.digest(expected) != body.get("snapshot")
    if pinned:
        from . import appointments
        expected = appointments.pin(ctx.tree(db, tree), expected)
    library.check_files(db, tree, expected["members"])
    return expected


def register(db, ctx, event, tree, fill=False):
    ""


    body = event["body"]
    key, oid = body["snapshot"], body["value"]
    snap = read(db, key, oid)
    expected = _recompose(db, ctx, body, tree, fill)
    errors = dependencies.cited_errors(db, expected.get("word_refs", {}))
    if errors:
        from .projections import Refused
        raise Refused(errors[0].code, errors[0].detail, errors[0].path)
    if digest(expected) != key:
        raise values.Finding(f"wrong_hash {key}")
    cases = body.get("cases", {})
    if not isinstance(cases, dict) or cases.keys() - snap["members"].keys():
        raise ValueError("Invalid assembly case evidence")
    require_tool_evidence(db, snap, body.get("methods", {}), cases,
                          saved=key if "parameters" not in body else None)
    values.index_roots(db, reference(oid), ctx)
    values.index_roots(db, [{}, _member_refs(body.get("parameters"))], ctx)
    if "parameters" in body:
        db.execute("INSERT OR REPLACE INTO assembly VALUES (?,?,?,?)",
                   (key, oid, event["seq"], event["seq"]))
    else:
        db.execute("UPDATE assembly SET evidence_seq=? WHERE digest=?", (event["seq"], key))
    if event["kind"] == "task_created":
        db.execute("INSERT INTO task_snapshot VALUES (?,?)", (event["task_id"], key))
    return snap


def require_no_carrier(snapshot):
    """A saved assembly needs no carrier until it is started."""
    from .executor import StartRefused
    missing = {}
    for path in snapshot["gates"]:
        for step in snapshot["members"][path]["file"]["steps"]:
            for port, src in step.get("sources", {}).items():
                if carrier_source(src) is not None:
                    missing[f"{path}#{step['id']}/sources/{port}"] = (
                        "reads the task's carrier, and the task is started without one")
    if missing:
        raise StartRefused(missing)


def install_gates(db, task, snap):
    """Number resolved gates in canonical site order. Only task placements
    (nonnegative numbers) can redirect an independent review."""
    numbers = {"step": count(-1, -1), "task": count()}
    for path, sites in sorted(snap["gates"].items()):
        for step, sides in sorted(sites.items()):
            for side in SIDES:
                gates = sides[side]
                if not gates:
                    continue
                all_ids, declared = [], []
                for g in gates:
                    number = next(numbers[g["scope"]])
                    if g["scope"] == "step":
                        declared.append(number)
                    all_ids.append(number)
                    db.execute("INSERT INTO task_wrapper VALUES (?,?,?,?,?,?,?)",
                               (task, number, g["wrapper"], g["process"], step, side, g["holder"]))
                    if "interval" in g:
                        # Index the pinned end gate by placement. This disjoint
                        # key is never a before/after scheduling instruction.
                        db.execute("INSERT INTO gate_plan VALUES (?, '', ?, 'interval', 1, ?)",
                                   (task, str(number), canonical_bytes(g["interval"]).decode()))
                for top, pending in ((True, all_ids), (False, declared)):
                    if pending and (not top or path == snap["entry"]):
                        db.execute("INSERT INTO gate_plan VALUES (?,?,?,?,?,?)",
                                   (task, path, step, side, top, canonical_bytes(pending).decode()))


def interval_for(db, task_id, n):
    """The pinned serial interval, or None for prior placements and declarations."""
    if n < 0:
        return None
    try:
        row = db.execute("SELECT pending FROM gate_plan WHERE task=? AND process='' "
                         "AND step=? AND at='interval' AND top=1", (task_id, str(n))).fetchone()
    except sqlite3.OperationalError as err:
        fork_join._absent_or_raise(db, "gate_plan", err)  # pre-assembly stores
        return None
    return loads(row[0]) if row else None


def catch_up(db, ctx, body):
    ""


    oid = body["value"]
    if db.execute("SELECT 1 FROM object WHERE oid=? UNION ALL SELECT 1 FROM value_ref WHERE oid=?",
                  (oid, oid)).fetchone():
        return
    tree = body["tree"] if "tree" in body else library.current(db)["tree"]
    snap = _recompose(db, ctx, body, tree, False)
    if digest(snap) != body["snapshot"] or keep(db, ctx, snap)["value"] != oid:
        raise values.Finding(f"wrong_hash {oid}")
