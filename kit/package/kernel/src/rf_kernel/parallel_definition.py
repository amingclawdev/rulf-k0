""





import re
from collections.abc import Mapping

from .schema import PARALLEL as FIELD
from .wrappers import ACTOR

FORK, JOIN = "fork", "join"
FORK_FIELDS = ("kind", "join", "branches")
JOIN_FIELDS = ("kind", "fork")
BRANCH_FIELDS = ("name", "actor", "instructions")
TOOL_FIELDS = ("name", "rule")
MIN_BRANCHES = 2
BRANCH_ACTOR_KIND = "agent"


RULES = {FORK: "kernel/runtime/fork_branches.rule.json",
         JOIN: "kernel/runtime/join_branches.rule.json"}

# The exact ports of the frozen definitions: (name, type, required).
PORTS = {
    FORK: {"inputs": (("group", "text", True), ("version", "text", True),
                      ("basis", "text", True), ("branches", "list", True)),
           "outputs": (("status", "text", True), ("binding", "record", False),
                       ("attempts", "record", False), ("findings", "list", True))},
    JOIN: {"inputs": (("binding", "record", True), ("attempts", "record", True),
                      ("receipts", "list", True)),
           "outputs": (("status", "text", True), ("branches", "list", False),
                       ("outcomes", "list", False), ("ignored", "list", True),
                       ("findings", "list", True))},
}

FORK_SOURCE = "branches"
FORK_SOURCE_TYPE = "list"

# Finding codes (the first three are the loader's ordinary names).
UNKNOWN_FIELD = "unknown_field"
MISSING_FIELD = "missing_field"
BAD_VALUE = "bad_value"
PORT_MISMATCH = "port_mismatch"
BAD_PARALLEL = "bad_parallel"   # an unsupported or invalid fork/join composition

_ID = re.compile(r"[a-z][a-z0-9_]*\Z")
_START = "start"


def _id(value):
    return isinstance(value, str) and _ID.match(value) is not None


def _nonblank(value):
    return isinstance(value, str) and value.strip() != ""


def _agent(value):
    m = ACTOR.match(value) if isinstance(value, str) else None
    return m is not None and m.group(1) == BRANCH_ACTOR_KIND


def _closed(obj, fields, where, out):
    for k in obj:
        if k not in fields:
            out.append((UNKNOWN_FIELD, where, str(k)))
    for k in fields:
        if k not in obj:
            out.append((MISSING_FIELD, where, k))


def field_findings(value, where):
    """Shape of one `parallel` value. Returns (findings, kind or None);
    kind is given only when the value has no finding."""
    out = []
    if not isinstance(value, Mapping):
        return [(BAD_VALUE, where, "parallel: not an object")], None
    kind = value.get("kind")
    if kind not in (FORK, JOIN):
        return [(BAD_VALUE, f"{where}/kind", "parallel kind: fork or join")], None
    fields = FORK_FIELDS if kind == FORK else JOIN_FIELDS
    tools = "version" in value
    if tools and (type(value["version"]) is not int or value["version"] != 2):
        out.append((BAD_VALUE, f"{where}/version", "only integer 2 or omitted"))
    _closed(value, fields + ("version",) if tools else fields, where, out)
    partner = "join" if kind == FORK else "fork"
    if partner in value and not _id(value[partner]):
        out.append((BAD_VALUE, f"{where}/{partner}", "not a step id"))
    if kind == FORK and "branches" in value:
        out += _branches(value["branches"], f"{where}/branches", tools)
    return out, (None if out else kind)


def written(obj):
    """A process file read with `parallel: null` as no such field (w377). Its digest stays that of the text."""
    steps = obj.get("steps") if isinstance(obj, dict) else None
    if not isinstance(steps, list) or not any(isinstance(s, dict) and FIELD in s and s[FIELD] is None for s in steps):
        return obj
    return dict(obj, steps=[{k: v for k, v in s.items() if k != FIELD or v is not None}
                            if isinstance(s, dict) else s for s in steps])


def tool_rules(step):
    """Ordered tool edges of a well-shaped v2 fork, including duplicate targets."""
    value = step.get(FIELD)
    if not isinstance(value, Mapping) or "version" not in value:
        return ()
    if field_findings(value, FIELD)[1] != FORK:
        return ()
    return tuple(b["rule"] for b in value["branches"])


def _branches(branches, where, tools):
    out = []
    if not isinstance(branches, (list, tuple)):
        return [(BAD_VALUE, where, "not a list")]
    if tools and len(branches) != 2:
        out.append((BAD_VALUE, where, "exactly two tool branches"))
    elif len(branches) < MIN_BRANCHES:
        out.append((BAD_VALUE, where, f"fewer than {MIN_BRANCHES} branches"))
    names, actors = set(), set()
    for i, b in enumerate(branches):
        w = f"{where}/{i}"
        if not isinstance(b, Mapping):
            out.append((BAD_VALUE, w, "branch: not an object"))
            continue
        _closed(b, TOOL_FIELDS if tools else BRANCH_FIELDS, w, out)
        name, actor = b.get("name"), b.get("actor")
        if "name" in b:
            if not _id(name):
                out.append((BAD_VALUE, f"{w}/name", "not an id"))
            elif name in names:
                out.append((BAD_VALUE, f"{w}/name", f"duplicate branch {name}"))
            else:
                names.add(name)
        if tools:
            if "rule" in b and not _nonblank(b["rule"]):
                out.append((BAD_VALUE, f"{w}/rule", "not a fixed rule address"))
            continue
        if "actor" in b:
            if not _agent(actor):
                out.append((BAD_VALUE, f"{w}/actor", "not an agent: actor"))
            elif actor in actors:
                out.append((BAD_VALUE, f"{w}/actor", "actor holds another branch"))
            else:
                actors.add(actor)
        if "instructions" in b and not _nonblank(b["instructions"]):
            out.append((BAD_VALUE, f"{w}/instructions", "not a nonblank text"))
    return out


def _ports(ports):
    """(name, type, required) per port, or None for a shape the ordinary
    shape check reports."""
    if ports is None:
        return ()
    if not isinstance(ports, (list, tuple)):
        return None
    got = []
    for p in ports:
        if not (isinstance(p, Mapping) and isinstance(p.get("name"), str)
                and isinstance(p.get("type"), str)):
            return None
        got.append((p["name"], p["type"], p.get("required", True) is not False))
    return tuple(got)


def _empty_list(value):
    return isinstance(value, (list, tuple)) and len(value) == 0


def step_findings(step, kind, addr, process, steps=None):
    ""

    out = []

    def bad(detail, path=addr):
        out.append((BAD_PARALLEL, path, detail))

    if step.get("role") != "system":
        bad(f"a {kind} step has role system")
    if step.get("expansion") != "rule":
        bad(f"a {kind} step is marked expansion rule")
    if "call" in step:
        bad(f"a {kind} step calls no process")
    if step.get("rule") != RULES[kind]:
        bad(f"a {kind} step binds rule {RULES[kind]}")
    for side in ("before", "after"):
        if side in step and not _empty_list(step[side]):
            bad(f"no {side} gate on a {kind} step", f"{addr}/{side}")
    for f in ("input_source", "input_sources"):
        if f in step:
            bad(f"{f}: not allowed on a {kind} step", f"{addr}/{f}")
    for side in ("inputs", "outputs"):
        got = _ports(step.get(side))
        if got is not None and got != PORTS[kind][side]:
            out.append((PORT_MISMATCH, addr,
                        f"{side} differ from {RULES[kind]}: names, types and required-ness"))
    src = step.get("sources")
    where = f"{addr}/sources"
    if kind == JOIN:
        if src is not None and not (isinstance(src, Mapping) and len(src) == 0):
            bad("a join step has no sources: the runtime supplies them", where)
    else:
        out += _fork_source(src, where, process, step.get("id"), steps)
    return out


def _fork_source(src, where, process, fork=None, steps=None):
    ""

    if not (isinstance(src, Mapping) and set(src) == {FORK_SOURCE}):
        return [(BAD_PARALLEL, where,
                 f"a fork step has exactly one source, {FORK_SOURCE}; the runtime "
                 "supplies the others")]
    where = f"{where}/{FORK_SOURCE}"
    v = src[FORK_SOURCE]
    pid = process.get("id")
    shape = ("a {ref} to a process input or to an output of the step "
             "immediately before the fork")
    if not (isinstance(v, Mapping) and set(v) == {"ref"} and isinstance(v["ref"], str)):
        return [(BAD_PARALLEL, where, shape)]
    ref = v["ref"]
    if not (isinstance(pid, str) and ref.startswith(f"{pid}.inputs.")):
        # Step ids hold no dot, so the first ".outputs." is the only split.
        head, sep, port = ref.partition(".outputs.")
        if sep and _id(head) and port:
            return _producer_source(head, port, where, process, fork, steps)
        return [(BAD_PARALLEL, where, shape)]
    port = ref[len(f"{pid}.inputs."):]
    inputs = process.get("inputs")
    match = [p for p in inputs if isinstance(p, Mapping) and p.get("name") == port] \
        if isinstance(inputs, (list, tuple)) else []
    if len(match) != 1:
        return [(BAD_PARALLEL, where, f"no single process input {port!r}")]
    p = match[0]
    if p.get("type") != FORK_SOURCE_TYPE or p.get("required", True) is False:
        return [(BAD_PARALLEL, where,
                 f"process input {port!r} is a required {FORK_SOURCE_TYPE} port")]
    return []


def _producer_source(head, port, where, process, fork, steps):
    ""




    def no(detail):
        return [(BAD_PARALLEL, where, detail)]

    same = [s for s in steps if isinstance(s, Mapping) and s.get("id") == head] \
        if isinstance(steps, (list, tuple)) else []
    if len(same) != 1:
        return no(f"no single step {head!r} in this process")
    s = same[0]
    if head == fork or FIELD in s or "call" in s:
        return no(f"step {head!r} is an ordinary step: no call, fork or join")
    outs = s.get("outputs")
    match = [p for p in outs if isinstance(p, Mapping) and p.get("name") == port] \
        if isinstance(outs, (list, tuple)) else []
    if len(match) != 1 or match[0].get("type") != FORK_SOURCE_TYPE \
            or match[0].get("required", True) is False:
        return no(f"step {head!r} has one required {FORK_SOURCE_TYPE} output {port!r}")
    routes = _routes(process)
    into = [r for r in routes if r.get("to") == fork]
    if not _id(fork) or not into or any(r.get("from") != head for r in into):
        return no(f"every route into fork {fork!r} comes from step {head!r}")
    if process.get("entry") == fork:
        return no(f"fork {fork!r} sourced from step {head!r} is not the entry")
    if head not in _reach(process, routes, _step_ids(steps)):
        return no(f"step {head!r} is not reachable from the entry")
    return []


def _routes(d):
    routes = d.get("routes")
    return [r for r in routes if isinstance(r, Mapping)] \
        if isinstance(routes, (list, tuple)) else []


def _reach(d, routes, sdefs):
    """The step ids reachable from the same start as the runtime: the entry
    when it is a text, else the start routes."""
    def targets(source):
        return [r["to"] for r in routes if r.get("from") == source and isinstance(r.get("to"), str)]

    entry = d.get("entry")
    todo, seen = ([entry] if isinstance(entry, str) else targets(_START)), set()
    while todo:     # iterative walk over step ids; bounded by the step count
        s = todo.pop()
        if s in seen or s not in sdefs:
            continue
        seen.add(s)
        todo += targets(s)
    return seen


def _step_ids(steps):
    """The addressed steps, as the loader addresses them: valid id, first
    occurrence."""
    out = {}
    for s in steps if isinstance(steps, (list, tuple)) else ():
        if isinstance(s, Mapping) and _id(s.get("id")) and s["id"] not in out:
            out[s["id"]] = s
    return out


def process_findings(rel, process, steps):
    """All `parallel` findings of one process (definition `process`, raw
    `steps`). Returns (findings, declares) where `declares` is whether any
    addressed step carries the field."""
    out = []
    sdefs = _step_ids(steps)
    forks, joins = {}, {}
    for sid, s in sdefs.items():
        if FIELD not in s:
            continue
        addr = f"{rel}#{sid}"
        found, kind = field_findings(s[FIELD], f"{addr}/{FIELD}")
        out += found
        if kind is None:
            continue
        (forks if kind == FORK else joins)[sid] = s[FIELD]
        out += step_findings(s, kind, addr, process, steps)
    declares = any(FIELD in s for s in sdefs.values())
    if not declares:
        return out, False
    for f, p in forks.items():
        j = p["join"]
        if j not in joins or joins[j]["fork"] != f:
            out.append((BAD_PARALLEL, f"{rel}#{f}/{FIELD}/join",
                        f"{j!r} is not a join step naming fork {f!r}"))
    for j, p in joins.items():
        f = p["fork"]
        if f not in forks or forks[f]["join"] != j:
            out.append((BAD_PARALLEL, f"{rel}#{j}/{FIELD}/fork",
                        f"{f!r} is not a fork step naming join {j!r}"))
    if len(forks) > 1 or len(joins) > 1:
        out.append((BAD_PARALLEL, rel, "at most one fork/join pair per process"))
    if len(forks) == 1 and len(joins) == 1:
        (f, p), = forks.items()
        if p["join"] in joins and joins[p["join"]]["fork"] == f:
            if p.get("version") != joins[p["join"]].get("version"):
                out.append((BAD_PARALLEL, rel, "fork and join versions must match"))
            out += _flow(rel, process, sdefs, f, p["join"])
    return out, True


def _flow(rel, d, sdefs, fork, join):
    ""

    out = []

    def bad(detail, path=rel):
        out.append((BAD_PARALLEL, path, detail))

    for f in ("slot", "wrapper"):
        if f in d:
            bad(f"a process with {f} holds no fork/join pair")
    routes = _routes(d)
    out_fork = [r for r in routes if r.get("from") == fork]
    into_join = [r for r in routes if r.get("to") == join]
    if len(out_fork) != 1 or out_fork[0].get("to") != join or "value" in out_fork[0]:
        bad(f"fork {fork!r} has exactly one route out, to {join!r}, with no value")
    if len(into_join) != 1 or into_join[0].get("from") != fork:
        bad(f"join {join!r} has exactly one route in, from {fork!r}")
    entry = d.get("entry")
    if entry == join:
        bad(f"join {join!r} is not the entry", f"{rel}#entry")
    seen = _reach(d, routes, sdefs)
    if fork not in seen or join not in seen:
        bad(f"fork {fork!r} and join {join!r} are not reachable from the entry")
    return out
