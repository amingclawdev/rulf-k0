""











import re
import sqlite3
from collections.abc import Mapping
from uuid import uuid4

from . import member_ports, values as step_values
from .canonical import canonical_bytes, digest, loads
from .interfaces import check_output
from .parallel_definition import field_findings, tool_rules

RULES = {"fork": "kernel/runtime/fork_branches.rule.json",
         "join": "kernel/runtime/join_branches.rule.json"}
RUNTIME_PORTS = {"fork": ("group", "version", "basis"),
                 "join": ("binding", "attempts", "receipts")}
RECEIPT_EVENT = "branch_returned"
BASIS_FORM = 1
_TOKEN = re.compile(r"[0-9a-f]{32}")


UNSUPPORTED = "parallel_unsupported"
UNDECLARED = "branches_undeclared"          # fork input names differ from the declaration,
                                            # or an item is not {name, inputs: record}
BRANCHES_OPEN = "branches_open"             # a join before every branch replied
NOT_FORKED = "fork_not_forked"              # a fork output other than forked
NOT_JOINED = "join_not_joined"              # a join output other than joined


def _refused(code, message, path=""):
    from .projections import Refused
    return Refused(code, message, path)


def _kind(step):
    p = step.get("parallel") if isinstance(step, Mapping) else None
    return p.get("kind") if isinstance(p, Mapping) else None


def runtime_ports(step):
    """Ports of a fork or join step the runtime supplies (no source)."""
    return RUNTIME_PORTS.get(_kind(step), ())


def ordinary(step):
    """The step without its runtime ports, for ordinary source resolution."""
    skip = runtime_ports(step)
    if not skip:
        return step
    return dict(step, inputs=[p for p in step.get("inputs") or []
                              if not (isinstance(p, dict) and p.get("name") in skip)])


# -- admission (before any work) ---------------------------------------------
def pair(snap, carried, marked):
    ""


    from .projections import invocation
    entry, found, where = snap["entry"], {}, {}
    for path in sorted(snap["gates"]):
        for st in snap["members"][path]["file"].get("steps", []):
            if not isinstance(st, dict):
                continue
            if invocation(st) == entry:
                found.setdefault("_recursive", []).append(st)
                where["_recursive"] = f"{path}#{st.get('id')}"
            if "parallel" not in st:
                continue
            address = f"{path}#{st.get('id')}"
            if path != entry:
                raise _refused(UNSUPPORTED, f"{address}: a fork or join outside the root run's "
                               "entry process (calls, children, nested regions)", address)
            found.setdefault(_kind(st), []).append(st)
            where[_kind(st)] = address
    if not (found.keys() - {"_recursive"}):
        return None
    if "_recursive" in found:
        raise _refused(UNSUPPORTED, "The entry process holding the pair is also called "
                       "(a nested activation)", where["_recursive"])
    if found.keys() != {"fork", "join"} or len(found["fork"]) != 1 or len(found["join"]) != 1:
        raise _refused(UNSUPPORTED, "Exactly one fork and one join step per run",
                       f"{entry}#steps")
    fork, join = found["fork"][0], found["join"][0]
    if "version" in fork["parallel"] or "version" in join["parallel"]:
        if not tool_rules(fork) or "version" not in join["parallel"] or (
                field_findings(join["parallel"], where["join"])[1] != "join"):
            raise _refused(UNSUPPORTED, "A tool pair requires two version 2 controls", where["fork"])
    if fork["parallel"].get("join") != join.get("id") or join["parallel"].get("fork") != fork.get("id"):
        raise _refused(UNSUPPORTED, "The fork and join do not name each other", where["fork"])
    for kind, st in (("fork", fork), ("join", join)):
        if st.get("role") != "system" or invocation(st) or "call" in st \
                or st.get("rule") != RULES[kind]:
            raise _refused(UNSUPPORTED, f"A {kind} is a system step bound to {RULES[kind]}",
                           where[kind])
        if set(st.get("sources") or {}) != ({"branches"} if kind == "fork" else set()):
            raise _refused(UNSUPPORTED, "A fork's sole source is branches; a join has none",
                           where[kind])
        member = snap["members"].get(RULES[kind])
        if member is None or member.get("method") is None:
            raise _refused(UNSUPPORTED, f"No pinned method for {RULES[kind]}", where[kind])
    sites = snap["gates"].get(entry, {})
    if sites.get(fork["id"], {}).get("after") or sites.get(join["id"], {}).get("before"):
        raise _refused(UNSUPPORTED, "A review gate inside the fork/join region", where["fork"])
    if carried:
        raise _refused(UNSUPPORTED, "A run with a pair takes no carrier", "read/carrier")
    if not marked:
        raise _refused(UNSUPPORTED, "A run with a pair needs a confirmed requirement",
                       "params/requirement")
    return {"fork": fork["id"], "join": join["id"]}


def created(db, e, fill, snap, marked):
    """task_created: claim and keep the pair (or none). Replay of an event
    without `parallel` keeps its recorded meaning."""
    b = e["body"]
    if not fill and "parallel" not in b:
        if snap and any(tool_rules(st) for path in snap["gates"]
                        for st in snap["members"][path]["file"].get("steps", [])
                        if isinstance(st, dict)):
            raise ValueError("A recorded tool run must identify its pair")
        return
    found = None if snap is None else pair(snap, b.get("carrier") is not None, marked)
    if fill:
        if "parallel" in b:
            raise ValueError("The pair is the host's record")
        if found is None:
            return
        b["parallel"] = found
    elif b["parallel"] != found:
        raise ValueError(f"Recorded pair differs from the replayed one at {e['seq']}")
    db.execute("INSERT INTO branch_run VALUES (?,?,?)", (e["subject"], found["fork"], found["join"]))


def _absent_or_raise(db, table, err):
    ""





    try:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                            (table,)).fetchone()
    except sqlite3.Error as probe:
        raise err from probe
    if exists is not None:
        raise err


def role(db, task_id, step_id):
    """'fork', 'join' or None for a step of a task (one keyed read)."""
    try:
        row = db.execute("SELECT fork, join_step FROM branch_run WHERE task=?",
                         (task_id,)).fetchone()
    except sqlite3.OperationalError as err:
        _absent_or_raise(db, "branch_run", err)
        return None
    if row is None:
        return None
    return "fork" if step_id == row[0] else "join" if step_id == row[1] else None


def open_group(db, task_id):
    try:
        return db.execute("SELECT * FROM branch_group WHERE task=? AND state='open'",
                          (task_id,)).fetchone()
    except sqlite3.OperationalError as err:
        _absent_or_raise(db, "branch_group", err)
        return None


# -- the fork's and join's runtime inputs (checkpoint_issued) -----------------
def runtime_inputs(db, ctx, task, e, step, kind, given):
    """The full inputs of a fork or join checkpoint: the ordinary ones
    resolved by the walk plus the three runtime facts."""
    if kind == "fork":
        if set(given) != {"branches"}:
            raise ValueError("A fork's only ordinary input is branches")
        branches = given["branches"]
        declared = [b["name"] for b in step["parallel"]["branches"]]
        names = ([i.get("name") if isinstance(i, dict) else None for i in branches]
                 if isinstance(branches, list) else None)
        if names != declared:
            raise _refused(UNDECLARED, f"Fork {e['step']} input names {names} are not the "
                           f"frozen declaration {declared}", f"{e['step']}/inputs/branches")




        tools = tool_rules(step)
        if tools or "inputs" not in e["body"]:
            for i, item in enumerate(branches):
                if set(item) != {"name", "inputs"} or not isinstance(item["inputs"], dict):
                    raise _refused(UNDECLARED, f"Fork {e['step']} branch item {i} "
                                   f"({item['name']}) is not {{name, inputs}} with inputs a "
                                   "record", f"{e['step']}/inputs/branches/{i}")
                if tools:
                    rule = ctx.definition(db, task, tools[i])["definition"]
                    try:
                        check_output(rule["inputs"], item["inputs"])
                    except ValueError as exc:
                        raise _refused(UNDECLARED, f"Inputs of {tools[i]}: {exc}",
                                       f"{e['step']}/inputs/branches/{i}/inputs") from None
        version = ctx.snapshot_id(db, task["id"])
        if not isinstance(version, str):
            raise _refused(UNSUPPORTED, "A fork needs a pinned execution version", e["step"])
        basis = digest({"form": BASIS_FORM, "version": version,
                        "publication": task["publication"], "branches": branches})
        return {"group": e["execution"], "version": version, "basis": basis,
                "branches": branches}
    if given:
        raise ValueError("A join has no ordinary inputs")
    g = open_group(db, task["id"])
    if g is None or g["join_checkpoint"] is not None:
        raise ValueError("No fork activation waits for this join")
    if g["outstanding"]:
        raise _refused(BRANCHES_OPEN, f"{g['outstanding']} branches of {g['grp']} have not "
                       "replied", e["step"])
    rows = db.execute("SELECT name, attempt, receipt, state FROM branch_issue WHERE grp=? ORDER BY n",
                      (g["grp"],)).fetchall()
    if "version" in step["parallel"] and (len(rows) != 2 or any(
            r["state"] != "completed" or r["receipt"] is None for r in rows)):
        raise _refused(BRANCHES_OPEN, "A tool join requires both completions", e["step"])
    db.execute("UPDATE branch_group SET join_checkpoint=? WHERE grp=?",
               (e["body"]["checkpoint"], g["grp"]))
    return {"binding": binding_of(db, g), "attempts": {r[0]: r[1] for r in rows},
            "receipts": [loads(r[2]) for r in rows]}


def result_problem(kind, outputs, step=None, issued=None):
    ""




    status = outputs.get("status") if isinstance(outputs, dict) else None
    if kind == "fork" and status != "forked":
        return f"{NOT_FORKED}: status {status!r}, findings {outputs.get('findings')!r}"
    if kind == "join" and status != "joined":
        return f"{NOT_JOINED}: status {status!r}, findings {outputs.get('findings')!r}"
    if kind == "fork" and step is not None:
        return binding_problem(step, issued, outputs)
    if kind == "join" and step is not None and "version" in step["parallel"]:
        expected = [{"name": r["branch"], "attempt": r["attempt"], "end": r["end"],
                     "exit": r["exit"], "outputs": r["outputs"]} for r in issued["receipts"]]
        if canonical_bytes(outputs.get("outcomes")) != canonical_bytes(expected):
            return f"{NOT_JOINED}: tool outcomes differ from the ordered receipts"
    return None


def binding_problem(step, issued, outputs):
    """The binding consistency guard of a forked result, or None: its binding
    and attempts bind exactly the activation the runtime issued (`issued`,
    the fork checkpoint's inputs) in declaration order. One definition, used
    by the walk before the output event and by the reducer on what is
    recorded."""
    binding, attempts = outputs.get("binding"), outputs.get("attempts")
    names = [x["name"] for x in step["parallel"]["branches"]]
    bound = binding.get("branches") if isinstance(binding, dict) else None
    if (not isinstance(bound, list) or [x.get("name") if isinstance(x, dict) else None
                                        for x in bound] != names
            or any(binding.get(k) != issued[k] for k in ("group", "version", "basis"))
            or any("inputs" not in i
                   or canonical_bytes(x.get("inputs")) != canonical_bytes(i["inputs"])
                   for x, i in zip(bound, issued["branches"]))
            or any(not isinstance(x.get("inputs_digest"), str) for x in bound)
            or not isinstance(attempts, dict) or sorted(attempts) != sorted(names)
            or any(type(attempts[n]) is not int or attempts[n] < 1 for n in names)):
        return f"{NOT_FORKED}: the fork output does not bind the issued activation"
    if tool_rules(step):
        if (set(binding) != {"form", "group", "version", "basis", "branches"}
                or type(binding["form"]) is not int or binding["form"] != BASIS_FORM
                or any(set(x) != {"name", "inputs", "inputs_digest"}
                       or x["inputs_digest"] != digest(x["inputs"])
                       or attempts[x["name"]] != 1 for x in bound)):
            return f"{NOT_FORKED}: tool branches need exact input digests and initial attempts"
    return None


# -- the fork's and join's outputs (step_output) ------------------------------
def output(db, e, fill, task, cp, step, kind, issued_inputs):
    """After the ordinary step_output reduction of a fork or join."""
    b, outs = e["body"], e["body"]["outputs"]
    problem = result_problem(kind, outs, step if kind == "join" else None, issued_inputs)
    if problem:
        raise _refused(NOT_FORKED if kind == "fork" else NOT_JOINED, problem, "outputs")
    if kind == "join":
        if "issue" in b:
            raise ValueError("Only a fork output issues branches")
        g = open_group(db, task["id"])
        if g is None or g["join_checkpoint"] != cp["id"]:
            raise ValueError("The join output is not for the open activation")
        db.execute("UPDATE branch_group SET state='joined', closed_seq=? WHERE grp=?",
                   (e["seq"], g["grp"]))
        return
    decl = step["parallel"]
    if b["to"] != decl["join"]:
        raise ValueError("A fork's output goes directly to its join")
    problem = binding_problem(step, issued_inputs, outs)    # kept: the reducer's own guard
    if problem:
        raise _refused(NOT_FORKED, problem, "outputs/binding")
    binding, attempts = outs["binding"], outs["attempts"]
    names = [x["name"] for x in decl["branches"]]
    bound = binding["branches"]
    from . import task_requirements
    wanted = (task_requirements.by_branch(db, task["id"], task["process"], cp["step"])
              if "version" not in decl else {})
    if fill and "issue" not in b:
        b["issue"] = [{"name": n, "checkpoint": uuid4().hex,
                       **({"task_requirements": wanted[n]} if n in wanted else {})}
                      for n in names]
    issue = b.get("issue")
    if (not isinstance(issue, list) or [x.get("name") if isinstance(x, dict) else None
                                        for x in issue] != names
            or any(set(x) - {"task_requirements"} != {"name", "checkpoint"}
                   or type(x["checkpoint"]) is not str
                   or not _TOKEN.fullmatch(x["checkpoint"]) for x in issue)
            or len({x["checkpoint"] for x in issue}) != len(issue)):
        raise ValueError("A fork issues one fresh token per declared branch, in order")
    for x in issue:
        if ("task_requirements" in x) != (x["name"] in wanted) or (
                x["name"] in wanted and canonical_bytes(x["task_requirements"])
                != canonical_bytes(wanted[x["name"]])):
            raise ValueError(f"Branch {x['name']} is not issued exactly its task requirements")
    for x in issue:
        if db.execute("SELECT 1 FROM branch_issue WHERE checkpoint=? UNION ALL "
                      "SELECT 1 FROM checkpoint WHERE id=?",
                      (x["checkpoint"], x["checkpoint"])).fetchone():
            raise ValueError(f"Branch token {x['checkpoint']} is not fresh")
    group = binding["group"]
    db.execute("INSERT INTO branch_group VALUES (?,?,?,?,?,?,?,?,?,?,'open',NULL,NULL)",
               (group, task["id"], cp["id"], cp["step"], decl["join"], e["seq"],
                binding["version"], binding["basis"], canonical_bytes(_binding_row(step, binding)).decode(),
                len(names)))
    for n, (x, d, item) in enumerate(zip(issue, decl["branches"], bound)):
        actor, instructions = (("system", d["rule"]) if "version" in decl
                               else (d["actor"], d["instructions"]))
        db.execute("INSERT INTO branch_issue VALUES (?,?,?,?,?,?,?,?,?,?,'open',?,NULL,NULL)",
                   (x["checkpoint"], task["id"], group, n, d["name"], actor,
                    instructions, inputs_row(step, d["name"], item["inputs"]),
                    item["inputs_digest"], attempts[d["name"]], e["seq"]))
    db.execute("UPDATE task SET state='waiting' WHERE id=?", (task["id"],))


# -- a branch hand-back ---------------------------------------------------------
def issued(db, task_id, token):
    """The branch row of this task with this token, or None (direct lookup)."""
    try:
        return db.execute("SELECT * FROM branch_issue WHERE checkpoint=? AND task=?",
                          (token, task_id)).fetchone()
    except sqlite3.OperationalError as err:
        _absent_or_raise(db, "branch_issue", err)
        return None


def returned(db, e, ctx, fill):
    """Reducer of `branch_returned`: an admitted reply to one open branch,
    recorded as its normalized receipt (route end: exit null)."""
    from . import projections as p
    task = p.task_row(db, e["task_id"])
    b = e["body"]
    if set(b) - {"checkpoint", "outputs", "receipt"} or type(b.get("checkpoint")) is not str:
        raise ValueError("A branch reply is {checkpoint, outputs}")
    row = issued(db, task["id"], b["checkpoint"])
    if row is None:
        raise p.Refused(p.NO_OPEN_CHECKPOINT, f"No branch {b['checkpoint']} of {task['id']}",
                        "read/checkpoint")
    if row["actor"] == "system":
        raise p.Refused(p.SYSTEM_OUTPUT_BY_HAND, "Only the owner records a tool result",
                        "read/checkpoint")
    g = db.execute("SELECT * FROM branch_group WHERE grp=?", (row["grp"],)).fetchone()
    if row["state"] != "open" or g["state"] != "open" or task["state"] == "ended":
        raise p.StaleWrite(f"Branch {b['checkpoint']} of {task['id']} is no longer open")
    if not e["by_hand"] or e["actor"] != row["actor"]:
        raise p.Refused(p.NOT_HOLDER, f"Branch {row['name']} is assigned to {row['actor']}, "
                        f"not {e['actor']}", "actor")
    outs = b.get("outputs")
    if not isinstance(outs, dict) or set(outs) != {"result"} or not isinstance(outs["result"], dict):
        raise p.Refused(p.OUTPUTS_NOT_DECLARED, 'A branch reply is {"result": {...}}', "outputs")
    p._paused_check(p._evidence(db, task["id"]))
    receipt = normalized(g, row, outs)
    p._claim(e, fill, "receipt", receipt)
    complete(db, e, g, row, receipt)


def normalized(g, row, outs):
    """The join contract is shared by both control versions."""
    receipt = {"group": g["grp"], "branch": row["name"], "attempt": row["attempt"],
               "version": g["version"], "basis": g["basis"],
               "inputs_digest": row["inputs_digest"], "end": "end", "exit": None,
               "outputs": outs}
    return receipt


def complete(db, e, g, row, receipt):
    db.execute("UPDATE branch_issue SET state='completed', receipt=?, returned_seq=? "
               "WHERE checkpoint=?", (canonical_bytes(receipt).decode(), e["seq"], row["checkpoint"]))
    db.execute("UPDATE branch_group SET outstanding=outstanding-1 WHERE grp=?", (g["grp"],))
    if g["outstanding"] == 1:       # the last reply: the join may be issued
        db.execute("UPDATE task SET state='running' WHERE id=?", (g["task"],))


def end_task(db, task_id, seq):
    """A person's abandonment terminates outstanding work of the open group."""
    g = open_group(db, task_id)
    if g is None:
        return
    db.execute("UPDATE branch_group SET state='ended', closed_seq=? WHERE grp=?", (seq, g["grp"]))
    db.execute("UPDATE branch_issue SET state='terminated' WHERE grp=? AND state IN ('open','failed')",
               (g["grp"],))


# -- members in the rows (S14) ----------------------------------------------------
# A row holds the members a branch reads by reference, in the form an event has: [values, references].
# The binding is in the content store since the event of the fork; there the inputs of a branch are found.
def _binding_row(step, binding):
    reads = (step.get("members") or {}).get("branches")
    return [{}, {"binding": member_ports.reference(binding)}] if reads else binding


def inputs_row(step, name, inputs):
    """The column `inputs` of a branch."""
    reads = (((step.get("members") or {}).get("branches") or {}).get(name) or {}).get("reads") or ()
    row = [{n: v for n, v in inputs.items() if n not in reads},
           {n: member_ports.reference(inputs[n]) for n in reads}] if reads else inputs
    return canonical_bytes(row).decode()


def binding_of(db, g):
    """The binding of a group, with its values."""
    row = loads(g["binding"])
    return step_values.resolve(db, row)["binding"] if isinstance(row, list) else row


def inputs_of(db, row):
    """The inputs of a branch, with their values, as JSON text."""
    if not row["inputs"].startswith("["):
        return row["inputs"]
    g = db.execute("SELECT binding FROM branch_group WHERE grp=?", (row["grp"],)).fetchone()
    return canonical_bytes(binding_of(db, g)["branches"][row["n"]]["inputs"]).decode()


# -- reads (never write authority) ------------------------------------------------
def _shown(row):
    """The inputs of a branch as a reading gives them: the members it reads by reference (S14)."""
    kept = loads(row)
    return dict(sorted({**kept[0], **kept[1]}.items())) if isinstance(kept, list) else kept


def held_value(db, name):
    """The value with this name that a branch was given as a member, or None: one that no event holds
    by reference on its own, as the port of the fork is recorded whole."""
    for r in db.execute("SELECT grp, n, inputs FROM branch_issue WHERE inputs LIKE '[%' ORDER BY grp, n"):
        for port, ref in loads(r["inputs"])[1].items():
            if ref["name"] == name:
                return {"value": loads(inputs_of(db, r))[port]}
    return None


def read(db, task_id):
    ""
    g = open_group(db, task_id)
    if g is None:
        return None
    rows = db.execute("SELECT * FROM branch_issue WHERE grp=? ORDER BY n", (g["grp"],)).fetchall()
    issued = db.execute("SELECT body FROM event WHERE seq=?", (g["fork_seq"],)).fetchone()
    targeted = {x["name"]: x["task_requirements"]
                for x in ((loads(issued[0]).get("issue") or []) if issued else [])
                if isinstance(x, dict) and "task_requirements" in x}
    return {"group": g["grp"], "version": g["version"], "basis": g["basis"],
            "fork": g["fork_step"], "join": g["join_step"], "task": task_id,
            "fork_seq": g["fork_seq"], "outstanding": g["outstanding"],
            "join_checkpoint": g["join_checkpoint"],
            "branches": [{"name": r["name"], "actor": r["actor"],
                          "instructions": r["instructions"], "inputs": _shown(r["inputs"]),
                          "inputs_digest": r["inputs_digest"], "attempt": r["attempt"],
                          "checkpoint": r["checkpoint"], "state": r["state"],
                          **({"task_requirements": targeted[r["name"]]}
                             if r["name"] in targeted else {}),
                          **({"rule": r["instructions"],
                              "failure": r["returned_seq"] if r["state"] == "failed" else None}
                             if r["actor"] == "system" else {})} for r in rows]}


def aggregate(db, task_id):
    """For an old single-checkpoint reader while branches are outstanding: one
    honest aggregate wait, never a sibling as the sole wait. Not a token."""
    g = open_group(db, task_id)
    if g is None or not g["outstanding"]:
        return None
    return {"id": None, "task_id": task_id, "step": g["join_step"], "execution": None,
            "holder": "branches", "state": "branches", "issued_seq": None, "closed_seq": None,
            "frame": "", "group": g["grp"], "outstanding": g["outstanding"],
            "total": db.execute("SELECT count(*) FROM branch_issue WHERE grp=?",
                                (g["grp"],)).fetchone()[0],
            "read": "branches"}


def has_pair(tree, path):
    """Whether a process or any process it calls declares `parallel` (the
    process-case walk does not support paired work)."""
    from .assembly import reach
    return any(tree.steps[a].data.get("parallel") is not None
               for p in reach(tree, path) for a in tree.processes[p].steps)
