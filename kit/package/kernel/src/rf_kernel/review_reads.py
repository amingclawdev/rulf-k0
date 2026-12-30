""

















































































import hashlib
import re
import sqlite3
from copy import deepcopy
from pathlib import Path

from . import executor, fork_join, gitlib, library, member_ports, projections, tool_cases, values
from . import canonical
from .canonical import canonical_bytes, loads
from .library import DIR
from .loader import I18N_DIR, MAX_PATH_PARTS, thaw, valid_id
from .store import Store
from .wrappers import WRAPPERS


def dir_error(value):
    """None, or why `value` is not a directory of a library tree: "" (the
    library root) or protocol ids joined by "/", `i18n` allowed last."""
    if type(value) is not str:
        return "a directory path (a string)"
    if value == "":
        return None
    parts = value.split("/")
    if len(parts) > MAX_PATH_PARTS:
        return f"more than {MAX_PATH_PARTS} parts"
    for i, d in enumerate(parts):
        if not (valid_id(d) and (d != I18N_DIR or (i == len(parts) - 1 and i > 0))):
            return f"directory {d!r} is not a protocol id"
    return None





def _ranges_sql(ranges, col="seq"):
    """(SQL condition, params): `col` inside one of the effective ranges."""
    if not ranges:
        return "0", []
    if len(ranges) > 100:       # one parameter for them all: SQLite bounds the depth of a condition and the parameters
        return (f"EXISTS (SELECT 1 FROM json_each(?) WHERE {col} BETWEEN json_extract(value, '$[0]') "
                "AND json_extract(value, '$[1]'))"), [canonical.text([list(r) for r in ranges])]
    return "(" + " OR ".join(f"{col} BETWEEN ? AND ?" for _ in ranges) + ")", [x for r in ranges for x in r]


def _live(ranges):
    return lambda seq: any(a <= seq <= z for a, z in ranges)


def _last_effective(db, task, ranges=None):
    cond, params = _ranges_sql(Store.active_ranges(db) if ranges is None else ranges)
    return db.execute(f"SELECT seq, at FROM event WHERE task_id=? AND {cond} ORDER BY seq DESC LIMIT 1",
                      [task] + params).fetchone()


def _has_table(db, name):
    """Whether the store holds table `name` (an older format opened read-only lacks the newer ones)."""
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None







GOAL_CHARS = 120
GOAL_SCAN = 4 * GOAL_CHARS       # characters of the requirement read to find its first line


def _goal(text):
    if not isinstance(text, str):
        return None
    line = next((x.strip() for x in text.splitlines() if x.strip()), "")
    if not line:
        return None
    return line if len(line) <= GOAL_CHARS else line[:GOAL_CHARS].rstrip() + "…"


def _marked_runs(db, task_id=None):
    """{task: (goal text or None, paused failure seq or None)} for the runs started with a confirmed requirement.
    Only called on a store that has the run_evidence table (format 6)."""
    params = () if task_id is None else (task_id,)
    where = " WHERE r.task=?" if params else ""
    try:
        rows = db.execute("SELECT r.task, r.paused, substr(json_extract(e.body, '$.requirement.requirement'), 1, ?) "
                          "FROM run_evidence r JOIN event e ON e.seq = r.created_seq" + where,
                          (GOAL_SCAN,) + params).fetchall()
    except sqlite3.OperationalError:     # a SQLite without JSON functions: the same rows, the body parsed per run
        rows = []
        for task, paused, seq in db.execute(
                "SELECT r.task, r.paused, r.created_seq FROM run_evidence r" + where, params).fetchall():
            body = db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()
            req = loads(body[0]).get("requirement") if body else None
            rows.append((task, paused, req.get("requirement") if isinstance(req, dict) else None))
    return {task: (_goal(text), paused) for task, paused, text in rows}









ATTENTION_KINDS = ("person_review", "independent_review", "supervision", "person", "paused")


def _attention(db, task_id=None):
    """{task: attention} from open checkpoints and run pauses, optionally for one task."""
    out = {}
    params = () if task_id is None else (task_id,)
    checkpoint_scope = " AND c.task_id=?" if params else ""
    for tid, cid, seq, step, frame, holder, wrapper, wholder, at in db.execute(
            "SELECT c.task_id, c.id, c.issued_seq, c.step, c.frame, c.holder, w.wrapper, w.holder, w.at "
            "FROM checkpoint c JOIN task t ON t.id = c.task_id "
            "LEFT JOIN wrapper_checkpoint x ON x.id = c.id AND x.task = c.task_id "
            "LEFT JOIN task_wrapper w ON w.task = x.task AND w.n = x.n "
            "WHERE c.state = 'open' AND t.state != 'ended'" + checkpoint_scope + " ORDER BY c.issued_seq", params):
        if tid in out:
            continue
        if wrapper is not None:
            if wrapper not in WRAPPERS:      # an unknown stored kind is not named here
                continue
            kind, who, side = wrapper, wholder, at
        elif holder == "person":
            kind, who, side = "person", holder, None
        else:
            continue
        out[tid] = {"kind": kind, "checkpoint": cid, "seq": seq, "step": step, "frame": frame,
                    "holder": who, "at": side}
    pause_scope = " AND r.task=?" if params else ""
    for tid, seq, step, frame in db.execute(
            "SELECT r.task, r.paused, x.step, x.frame FROM run_evidence r JOIN task t ON t.id = r.task "
            "LEFT JOIN run_exception x ON x.seq = r.paused "
            "WHERE r.paused IS NOT NULL AND t.state != 'ended'" + pause_scope, params):
        out[tid] = {"kind": "paused", "checkpoint": None, "seq": seq, "step": step, "frame": frame,
                    "holder": None, "at": None}
    return out


def tasks(db, *, process_only=False):
    sql = ("SELECT * FROM task WHERE process IS NOT NULL ORDER BY created_seq, id" if process_only else
           "SELECT * FROM task ORDER BY created_seq")
    return _task_views(db, db.execute(sql), keyed=process_only)


def _task_views(db, rows, *, keyed):
    out = []
    ranges = Store.active_ranges(db)
    # The full list uses bulk evidence and attention. Narrow reads enrich only their own rows.
    records = _has_table(db, "run_evidence")
    marked = _marked_runs(db) if records and not keyed else {}
    attention = _attention(db) if records and not keyed else {}
    pilot = _has_table(db, "branch_group")
    for row in rows:
        r = {k: row[k] for k in row.keys() if k != "inputs"}
        last = _last_effective(db, row["id"], ranges)
        r["last_seq"], r["last_at"] = (last[0], last[1]) if last else (None, None)
        cp = db.execute("SELECT step, holder, frame FROM checkpoint WHERE task_id=? AND state='open'",
                        (row["id"],)).fetchone()
        r["open_checkpoint"] = None if cp is None else {"step": cp[0], "holder": cp[1]}
        if cp is None and pilot and row["state"] == "waiting":
            agg = fork_join.aggregate(db, row["id"])
            if agg is not None:
                r["open_checkpoint"] = {"step": agg["step"], "holder": agg["holder"],
                                        "outstanding": agg["outstanding"], "total": agg["total"]}
        if cp is not None and cp[2]:
            f = db.execute("SELECT process, depth FROM frame WHERE task=? AND id=?",
                           (row["id"], cp[2])).fetchone()
            r["open_checkpoint"].update(frame=cp[2], process=f[0] if f else None,
                                        depth=f[1] if f else None)
        if records and keyed:
            marked = _marked_runs(db, row["id"])
            attention = _attention(db, row["id"]) if row["state"] != "ended" else {}
        if row["id"] in marked:
            goal, paused = marked[row["id"]]
            r.update(requirement_recorded=True, goal=goal, paused_failure=paused)
        elif records and row["process"] is not None:
            # a process task on a store that records requirements, started without one (before the upgrade):
            # said not recorded, nothing inferred (no goal, no pause). A library task takes none: no key. A store
            # before format 6 keeps its earlier rows unchanged.
            r["requirement_recorded"] = False
        if row["id"] in attention:
            r["attention"] = attention[row["id"]]
        out.append(r)
    return out


def task_overview(db, task_id=None):
    count = db.execute("SELECT total FROM library_task_count WHERE id = 1").fetchone()
    if count is None:
        raise sqlite3.IntegrityError("Missing derived library task count")
    # Only process tasks can be running or waiting. The carrier of a live run
    # keeps its own library state, and that run is visible through process_only.
    visible = tasks(db, process_only=True)
    selected = None
    if task_id is not None:
        selected = next((r for r in visible if r["id"] == task_id), None)
        if selected is None:
            row = db.execute("SELECT * FROM task WHERE id = ?", (task_id,)).fetchone()
            if row is not None:
                selected = _task_views(db, [row], keyed=True)[0]
    return {"tasks": visible, "library_count": count[0], "selected": selected}


def _body(db, kind, text, task=None, step=None):
    ""







    body = loads(text)
    field = values.FIELDS.get(kind)
    if field is not None and isinstance(body, dict) and field in body:
        try:
            if task is None:
                body[field] = values.resolve(db, body[field])
            else:           # members by reference
                body = member_ports.shown(db, task, kind, step, body)
        except values.Finding as exc:
            body[field] = None
            body["unresolved"] = {"field": field, "code": exc.code, "detail": exc.path}
    return body


def _elide(body):
    if isinstance(body, dict) and isinstance(body.get("artifacts"), dict):
        body = dict(body, artifacts={d: {"chars": len(c) if isinstance(c, str) else None}
                                     for d, c in body["artifacts"].items()})
    return body


def task_events(db, task):
    rows = db.execute("SELECT seq, kind, step, execution, actor, by_hand, at, body FROM event "
                      "WHERE task_id=? ORDER BY seq", (task,)).fetchall()
    ranges = Store.active_ranges(db)
    events = [{"seq": r["seq"], "kind": r["kind"], "step": r["step"], "execution": r["execution"],
               "actor": r["actor"], "by_hand": bool(r["by_hand"]), "at": r["at"],
               "active": any(a <= r["seq"] <= b for a, b in ranges),
               "body": _elide(_body(db, r["kind"], r["body"], task, r["step"]))} for r in rows]


    wrap_cp = {e["body"].get("checkpoint"): e["body"]["wrapper"] for e in events
               if e["kind"] == "checkpoint_issued" and isinstance(e["body"], dict) and e["body"].get("wrapper") is not None}
    for e in events:
        b = e["body"] if isinstance(e["body"], dict) else {}
        e["wrapper"] = b.get("wrapper") if e["kind"] == "checkpoint_issued" else \
            wrap_cp.get(b.get("checkpoint")) if e["kind"] == "step_output" else None
        if e["kind"] == "step_output" and (members := member_ports.changed(db, task, e["step"], b)):
            e["members"] = members
    receipts = []
    if rows:
        lo, hi = rows[0]["seq"], rows[-1]["seq"]
        mine = {r["seq"] for r in rows}
        for cid, first, last, result in db.execute(
                "SELECT command_id, first_seq, last_seq, result FROM receipt "
                "WHERE first_seq BETWEEN ? AND ? ORDER BY first_seq", (lo, hi)):
            if any(first <= s <= last for s in mine):
                receipts.append({"command_id": cid, "events": [first, last],
                                 "result": loads(result)})
    wrappers = [_gate_row(r) for r in db.execute(
        "SELECT n, wrapper, process, step, at, holder FROM task_wrapper WHERE task=? ORDER BY n",
        (task,))]
    return {"events": events, "receipts": receipts, "wrappers": wrappers}


def _gate_row(r):
    ""


    out = dict(r)
    out["scope"] = "step" if out["n"] < 0 else "task"
    return out


def _tree_of(db, task):
    """(tree oid, commit) the read looks at: the task's pinned tree, or the
    latest publication (None when nothing is published)."""
    if task is not None:
        row = projections.task_row(db, task)
        return row["tree"], row["publication"]
    pub = library.current(db)
    return (None, None) if pub is None else (pub["tree"], pub["commit_oid"])


def _candidate_tree(db, task):
    """(tree oid, head commit) of a task's candidate: its branch, else its pin."""
    b = db.execute("SELECT oid, tree FROM branch WHERE task=?", (task,)).fetchone()
    if b is not None:
        return b[1], b[0]
    return _tree_of(db, task)


def _published_seq(db, commit):
    ""

    if not commit:
        return None
    got = db.execute("SELECT seq FROM publication WHERE commit_oid=? ORDER BY seq LIMIT 1", (commit,)).fetchone()
    return got[0] if got else None


def directory(db, path, task=None, candidate=False):
    tree, commit = _candidate_tree(db, task) if candidate and task else _tree_of(db, task)
    out = {"path": path, "commit": commit, "exists": False, "dirs": [], "files": {},
           "published_seq": _published_seq(db, commit)}
    if tree is None:
        return out
    oid = tree if path == "" else library.tree_at(db, tree, path)
    if oid is None:
        return out
    try:
        entries = library.read_tree(db, oid)
    except ValueError:          # a file, not a directory
        return out
    out["exists"] = True
    for name, (mode, child) in sorted(entries.items()):
        if name.startswith("."):
            continue
        if mode == DIR:
            if name == I18N_DIR and path != "":
                for lname, (lmode, loid) in sorted(library.read_tree(db, child).items()):
                    if lmode != DIR and not lname.startswith("."):
                        out["files"][f"{I18N_DIR}/{lname}"] = \
                            library.read_file(db, loid).decode("utf-8")
            else:
                out["dirs"].append(name)
        else:
            out["files"][name] = library.read_file(db, child).decode("utf-8")
    return out


def candidate_diff(db, task):
    row = projections.task_row(db, task)
    branch = db.execute("SELECT oid, tree, base FROM branch WHERE task=?", (task,)).fetchone()
    out = {"pinned": row["publication"], "head": branch["oid"] if branch else row["publication"],
           "files": []}
    out["head_published_seq"] = _published_seq(db, out["head"])
    if branch is None or branch["tree"] == row["tree"]:
        return out
    out["files"] = _tree_diff(db, row["tree"], branch["tree"])
    return out


def _tree_diff(db, tree_a, tree_b):
    """[{path, change added|changed|removed}] sorted by path: the files that differ from tree `tree_a` (None: the
    empty tree) to tree `tree_b`, found by comparing tree objects (only directories whose objects differ)."""
    files = []
    if tree_a == tree_b:
        return files
    todo = [(tree_a, tree_b, "")]
    while todo:                         # iterative: only directories whose objects differ
        a, b, at = todo.pop()
        ea = library.read_tree(db, a) if a else {}
        eb = library.read_tree(db, b) if b else {}
        for name in sorted(set(ea) | set(eb)):
            x, y = ea.get(name), eb.get(name)
            if x == y:
                continue
            p = at + name
            if (x and x[0] == DIR) or (y and y[0] == DIR):
                todo.append((x[1] if x and x[0] == DIR else None,
                             y[1] if y and y[0] == DIR else None, p + "/"))
                if x and x[0] != DIR:
                    files.append({"path": p, "change": "removed"})
                if y and y[0] != DIR:
                    files.append({"path": p, "change": "added"})
            else:
                files.append({"path": p, "change": "added" if x is None else
                              "removed" if y is None else "changed"})
    files.sort(key=lambda f: f["path"])
    return files








REVIEW_WRONG = "wrong_checkpoint"          # unknown id, another task's, or not a person or wrapper checkpoint
REVIEW_CLOSED = "checkpoint_closed"        # decided, or its task ended
REVIEW_PATH = "path_not_reviewed"          # a file detail outside the reviewed scope


def _commit_tree(db, commit):
    """The tree of a stored commit, or None when the store cannot give it."""
    try:
        return gitlib.commit_tree(library.get(db, commit))
    except Exception:       # noqa: BLE001  an absent or unreadable object: said, never substituted
        return None


def _text_at(db, tree, path):
    """(decoded text or None for an absent side, problem or None)."""
    try:
        data = _file_at(db, tree, path)
    except (KeyError, ValueError, library.NotAFile):
        return None, None
    if data is None:
        return None, None
    try:
        return data.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, "not_utf8 " + path


def review_item(kernel, task, checkpoint, path=None):
    db = kernel.db
    row = projections.task_row(db, task)
    cp = db.execute("SELECT * FROM checkpoint WHERE id=?", (checkpoint,)).fetchone()
    if cp is None:
        if projections.checkpoint_existed(db, task, checkpoint):    # issued, then undone by a rollback
            raise projections.StaleWrite(f"Checkpoint {checkpoint} of {task} was undone by a rollback")
        raise projections.Refused(REVIEW_WRONG, f"No checkpoint {checkpoint} was issued to {task}", "checkpoint")
    if cp["task_id"] != task:
        raise projections.Refused(REVIEW_WRONG, f"Checkpoint {checkpoint} is not a checkpoint of {task}",
                                  "checkpoint")
    placement = db.execute("SELECT w.wrapper, w.holder, w.at FROM wrapper_checkpoint x JOIN task_wrapper w "
                           "ON w.task = x.task AND w.n = x.n WHERE x.id=? AND x.task=?",
                           (checkpoint, task)).fetchone()
    if placement is not None and placement[0] not in WRAPPERS:
        placement = None
    if placement is None and cp["holder"] != "person":
        raise projections.Refused(REVIEW_WRONG, f"Checkpoint {checkpoint} is held by {cp['holder']}, "
                                  "not a person step or a review wrapper", "checkpoint")
    if cp["state"] != "open" or row["state"] == "ended":
        raise projections.Refused(REVIEW_CLOSED, f"Checkpoint {checkpoint} of {task} is no longer open"
                                  + (f" (closed at {cp['closed_seq']})" if cp["closed_seq"] is not None else ""),
                                  "checkpoint")
    why = []
    ev = db.execute("SELECT kind, body FROM event WHERE seq=?", (cp["issued_seq"],)).fetchone()
    body = _body(db, ev[0], ev[1]) if ev is not None and ev[0] == "checkpoint_issued" else None
    if body is None:
        why.append("issue_event_unavailable")
        body = {}
    if isinstance(body.get("unresolved"), dict):
        why.append("inputs_unresolved " + str(body["unresolved"].get("code")))
    seen = body.get("seen")
    gate = next((g for g in projections.run_review(db, task)["gates"] if g["checkpoint"] == checkpoint), None)
    authors = gate["authors"] if gate is not None else None
    if placement is not None:
        kind, holder, at = placement
        if seen is None:
            why.append("seen_not_recorded")
        if gate is None:
            why.append("authors_not_recorded")
    else:
        kind, holder, at = "person", cp["holder"], None
    carrier = head = base = None



    ordinary = placement is None and ev is not None and ev[0] == "checkpoint_issued" and "seen" not in body
    if ordinary and projections._carrier_of(db, task) is None:
        out = {"task": task, "checkpoint": checkpoint, "seq": cp["issued_seq"], "kind": kind, "holder": holder,
               "step": cp["step"], "frame": cp["frame"], "at": at,
               "inputs": body.get("inputs"), "seen": seen, "authors": authors,
               "carrier": None, "base": None, "head": None, "current_head": None, "moved": None,
               "complete": False, "why": why, "files": []}
        if "task_requirements" in body:
            out["task_requirements"] = body["task_requirements"]
        if path is not None:
            raise projections.Refused(REVIEW_PATH, f"{path} is not a file of the reviewed scope of {checkpoint}",
                                      "path")
        out["complete"] = not why
        return out
    if isinstance(seen, dict):
        carrier, head, base = seen.get("carrier"), seen.get("head"), seen.get("base")
        why += ["seen_missing " + str(m) for m in seen.get("missing") or []]
    else:
        # no binding recorded: the carrier is the run's own (task_carrier); its head just before this checkpoint
        # was issued is read from history (projections.carrier_head_at); the base it then had is not recorded
        carrier = projections._carrier_of(db, task)
        if carrier is None:
            why.append("no_carrier")
        else:
            head = projections.carrier_head_at(db, carrier, cp["issued_seq"])
            why.append("base_not_recorded")
    head = head or None
    current_head = (projections.carrier_head(db, carrier)[0] or None) if carrier is not None else None
    moved = None if head is None or current_head is None else head != current_head
    files, trees = None, None
    if carrier is not None and head is not None and (isinstance(seen, dict) or base is not None):
        # a bound base of null is a carrier that pinned no publication: its candidate starts from the empty tree
        tb = None if base is None else _commit_tree(db, base)
        th = _commit_tree(db, head)
        if (base is not None and tb is None) or th is None:
            why += ["commit_unavailable " + c for c, t in ((base, tb), (head, th)) if c is not None and t is None]
        else:
            trees = (tb, th)
            files = _tree_diff(db, tb, th)
    elif carrier is not None:
        why.append("scope_unavailable")
    out = {"task": task, "checkpoint": checkpoint, "seq": cp["issued_seq"], "kind": kind, "holder": holder,
           "step": cp["step"], "frame": cp["frame"], "at": at,
           "inputs": body.get("inputs"), "seen": seen, "authors": authors,
           "carrier": carrier, "base": base, "head": head, "current_head": current_head, "moved": moved,
           "complete": False, "why": why, "files": files}
    if "task_requirements" in body:
        out["task_requirements"] = body["task_requirements"]
    if path is not None:
        if files is None or not any(f["path"] == path for f in files):
            raise projections.Refused(REVIEW_PATH, f"{path} is not a file of the reviewed scope of {checkpoint}",
                                      "path")
        before, p1 = _text_at(db, trees[0], path) if trees[0] else (None, None)
        after, p2 = _text_at(db, trees[1], path)
        why += [p for p in (p1, p2) if p]
        out["file"] = {"path": path, "before": before, "after": after}
    out["complete"] = not why
    return out


def _read_words(path):
    """(entries or None, why) of a words file `{format, entries: [...]}`."""
    try:
        data = loads(Path(path).read_bytes())
    except FileNotFoundError:
        return None, "absent"
    except (OSError, ValueError) as exc:
        return None, f"unreadable: {exc}"
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return None, "no entries list"
    return entries, None


def _strings(value, out):
    todo = [value]
    while todo:
        v = todo.pop()
        if isinstance(v, str):
            out.add(v)
        elif isinstance(v, dict):
            todo.extend(v.values())
        elif isinstance(v, (list, tuple)):
            todo.extend(v)
    return out


def _repo_path(path):
    ""

    if path is None:
        return None
    p = Path(path).resolve()
    for d in p.parents:
        if (d / ".git").exists():
            return p.relative_to(d).as_posix()
    return None


def words(kernel, later=None):
    from .store import words_digest
    db = kernel.db
    first = db.execute("SELECT body FROM event WHERE seq=0").fetchone()
    recorded = loads(first[0]).get("words") if first else None
    path = kernel.store.words
    initial = {"path": None if path is None else str(path), "repo_path": _repo_path(path), "recorded_digest": recorded}
    entries, why = (None, "no path") if path is None else _read_words(path)
    initial["entries"], initial["problem"] = entries, why
    if entries is not None:
        initial["digest"] = words_digest(path)
    out = {"initial": initial, "later": None, "cited_by": {}}
    if later is not None:
        lentries, lwhy = _read_words(later)
        out["later"] = {"path": str(later), "repo_path": _repo_path(later), "entries": lentries, "problem": lwhy}
    ids = {e.get("id") for part in (entries or [], (out["later"] or {}).get("entries") or [])
           for e in part if isinstance(e, dict) and isinstance(e.get("id"), str)}
    pub = library.current(db)
    if pub is None or not ids:
        return out
    tree = kernel.tree(pub["tree"], db)
    cited = {}

    def cite(address, basis):
        for s in sorted(_strings(thaw(basis), set()) & ids):
            cited.setdefault(s, []).append(address)
    for p, proto in tree.protocols.items():
        cite(p, proto.data.get("basis"))
    for p, proc in tree.processes.items():
        cite(p, (proc.data.get("definition") or {}).get("basis"))
    for a, st in tree.steps.items():
        cite(a, st.data.get("basis"))
    for p, rule in tree.rules.items():
        cite(p, (rule.data.get("definition") or {}).get("basis"))
    out["cited_by"] = {k: sorted(v) for k, v in sorted(cited.items())}
    out["commit"] = pub["commit_oid"]
    return out


def referrers(kernel, path, task=None, candidate=False):
    db = kernel.db
    tree_oid, commit = _candidate_tree(db, task) if candidate and task else _tree_of(db, task)
    out = {"path": path, "commit": commit, "referrers": []}
    if tree_oid is None:
        return out
    tree = kernel.tree(tree_oid, db)
    out["referrers"] = [{"relation": k, "source": src} for k, src in tree.referrers(path)]
    return out


def _content(db, digest):
    r = db.execute("SELECT content FROM artifact WHERE digest=?", (digest,)).fetchone()
    return None if r is None else r[0]


def _attach_event(db, task, address, cases, method_digest):
    ""






    ranges = Store.active_ranges(db)

    def find(owner, before=None):
        q = "SELECT seq, body FROM event WHERE kind='node_attached' AND task_id=?"
        args = [owner]
        if before is not None:
            q += " AND seq<?"
            args.append(before)
        for seq, body in db.execute(q + " ORDER BY seq DESC", args):
            if not any(a <= seq <= b for a, b in ranges):
                continue
            b = loads(body)
            if b.get("path") != address:
                continue
            m = b.get("method") if isinstance(b.get("method"), dict) else None
            if b.get("cases") == cases and (m.get("digest") if m else None) == method_digest:
                return seq, b
            return None, None          # its latest attach of the address is another content
        return None, None

    seq_pub = None
    if task is not None:
        if db.execute("SELECT 1 FROM candidate_attach WHERE task=? AND address=?", (task, address)).fetchone():
            seq, b = find(task)
            if seq is not None:
                return seq, b
        seq_pub = projections.candidate_base(db, task)
        if seq_pub is None:
            return None, None
    row = projections._published_row(db, "published_attach", address, seq_pub)
    if row is None:
        return None, None
    owner = db.execute("SELECT task FROM publication WHERE seq=?", (row["from_seq"],)).fetchone()
    return (None, None) if owner is None else find(owner[0], before=row["from_seq"])


def _on_disk(path, digest):
    try:
        data = Path(path).read_bytes()
    except OSError:
        return "absent"
    return "same" if hashlib.sha256(data).hexdigest() == digest else "different"


def _view_tree(kernel, task):
    """(tree oid) as `verification` sees members: a task's candidate (its
    branch, else its pin), or the latest publication."""
    db = kernel.db
    if task is None:
        pub = library.current(db)
        return None if pub is None else pub["tree"]
    b = db.execute("SELECT tree FROM branch WHERE task=?", (task,)).fetchone()
    return b[0] if b else projections.task_row(db, task)["tree"]


def member_detail(kernel, address, task=None):
    db = kernel.db
    v = kernel.verification(task, address)
    oid = _view_tree(kernel, task)
    tree = None if oid is None else kernel.tree(oid, db)
    node = None if tree is None else tree.node(address)
    out = {"path": address, "kind": v["kind"], "stored": v["stored"], "state": v["state"],
           "counts": v["counts"], "reason": v["reason"], "record": v["record"],
           "record_seq": v["record_seq"],
           "digest": node.digest if node else None,
           "interface_digest": getattr(node, "interface_digest", None) or None,
           "source": address, "method": v["method"], "cases_digest": v["cases"],
           "attached_seq": None, "locations": {}, "files": {}, "cases": None,
           "host_dir": None if kernel.host_dir is None else str(Path(kernel.host_dir).resolve())}
    if node is not None and v["kind"] == "step":
        rule = node.data.get("rule")
        if node.data.get("role") == "system" and isinstance(rule, str):
            rv = kernel.verification(task, rule)
            out.update(source=rule, method=rv["method"], cases_digest=rv["cases"])
        else:
            out["source"] = None
    if out["cases_digest"]:
        seq, body = _attach_event(db, task, out["source"], out["cases_digest"], (out["method"] or {}).get("digest"))
        out["attached_seq"] = seq
        out["locations"] = dict((body or {}).get("locations") or {})
        text = _content(db, out["cases_digest"])
        try:
            out["cases"] = None if text is None else loads(text).get("cases")
        except ValueError:
            out["cases"] = None
        digests = {"cases": out["cases_digest"],
                   "method": (out["method"] or {}).get("digest")}
        for part, loc in out["locations"].items():
            if out["host_dir"] is not None:
                full = str(Path(out["host_dir"], loc))
                out["files"][part] = {"path": full, "folder": str(Path(full).parent),
                                      "on_disk": _on_disk(full, digests.get(part))}
    return out


def case_trace(kernel, path, case_id, task=None, n=0):
    """Explicitly rerun the requested case without producing verification evidence."""

    db = kernel.db
    view = projections.View(db, task, candidate=task is not None)
    att = view.attach(path)
    oid = _view_tree(kernel, task)
    if oid is None or att is None or att["cases"] is None:
        return {"path": path, "case": case_id, "problem": "no cases attached"}
    tree = kernel.tree(oid, db)
    if path not in tree.processes:
        return {"path": path, "case": case_id, "problem": "not a process"}
    obj = thaw(tree.processes[path].data)
    tools = None
    if fork_join.has_pair(tree, path):
        try:
            tools = tool_cases.prepare(view, tree, path)
            library.check_files(db, oid, {path, *tools.sources})
            data = executor.read_cases(tool_cases.artifact(view, att["cases"], path), path)
            executor.check_case_shapes(data, tree, path)
        except ValueError as exc:
            return {"path": path, "case": case_id, "problem": str(exc).splitlines()[0]}
    else:
        data = loads(_content(db, att["cases"])).get("cases", [])
    cases = [c for c in data if c.get("id") == case_id]
    if len(cases) <= n:
        return {"path": path, "case": case_id, "n": n, "problem": "no such case"}
    cases = cases[n:]
    sources = {}
    for st in obj.get("steps", []):

        if isinstance(st, dict) and projections.HOLDERS.get(st.get("role")) == "system" \
                and not isinstance(st.get("call"), str) and not projections.invocation(st):
            if tools is not None and "parallel" in st:
                continue
            ratt = view.attach(st.get("rule"))
            if ratt is None or ratt["method"] is None:
                return {"path": path, "case": case_id,
                        "problem": f"no method attached to {st.get('rule')}"}


            try:
                sources[st["rule"]] = executor.implementation(db, st["rule"], loads(ratt["method"]),
                                                              getattr(kernel, "outside", None), view)
            except projections.Refused as exc:
                return {"path": path, "case": case_id, "problem": str(exc).splitlines()[0]}
    trace = []
    rec = view.counted(path)[1]
    same_id = [r for r in (rec or {}).get("results", []) if r.get("case") == case_id]
    recorded = same_id[n] if len(same_id) > n else None
    outside = {}
    budget = executor.Budget()
    if recorded is not None and "executor" in recorded:
        # Verified on its generated executor: compared with that. The trace is the kernel's walk.
        try:
            processes = assembly_model.reach(tree, path)
            program = executor.program(db, view, tree, processes, path,
                                       getattr(kernel, "outside", None))
            if program is None:
                return {"path": path, "case": case_id, "problem": "no adapter for its executor"}
        except projections.Refused as exc:
            return {"path": path, "case": case_id, "problem": str(exc).splitlines()[0]}
        methods = {}
        for process in processes:
            for address in tree.processes[process].steps:
                rule = tree.steps[address].data.get("rule")
                if rule and rule not in methods:
                    methods[rule] = executor.implementation(db, rule, view.tool_binding(rule),
                                                            kernel.outside, view)
        budget.admit(methods.values())
        budget.case()
        result, = program.verify(cases[:1])
        given = member_ports.case(obj["definition"], cases[0])
        walk = executor.walk_whole({p: thaw(tree.processes[p].data) for p in processes}, path,
                                   given.get("inputs"), methods, budget, trace,
                                   bounds=program.bounds)
        own = program.bounds or {"steps": executor.SYSTEM_RUNS, "calls": executor.CALL_DEPTH}
        outside = {"walk": walk, "bounds": {
            "executor": recorded["bounds"],
            "walk": {"steps": own["steps"], "calls": own["calls"],
                     "step_seconds": program.limits["run_seconds"],
                     "case_seconds": program.limits["case_seconds"]}}}
    else:
        budget.admit(sources.values())
        result = executor.run_process_case(
            obj, path, cases[0], sources, budget, trace, tools=tools)
    calls = {st["id"]: st["call"] for st in obj.get("steps", [])
             if isinstance(st, dict) and isinstance(st.get("call"), str)}
    modules = view.modules(path)
    if modules:
        bound = {st["id"]: modules[st["rule"]] for st in obj["steps"] if st.get("rule") in modules}
        for t in trace:
            if t["step"] in bound:
                t["module"] = {k: bound[t["step"]][k] for k in ("module", "kind")}
    for t in trace:
        if t["step"] in calls:
            t.update(call=calls[t["step"]], **({} if outside else {
                "fed_by": "case data (the called process is not run)"}))
            t["fed"] = not outside
    return {"path": path, "case": case_id, "n": n, "expected_exit": cases[0].get("exit"),
            "name": cases[0].get("name"), "inputs": cases[0].get("inputs"),
            "trace": trace, "result": result, "record_seq": view.counted(path)[0],
            "recorded": recorded, **outside, **({"modules": modules} if modules else {}),
            "as_recorded": None if recorded is None else (
                canonical_bytes(recorded) == canonical_bytes(result)
                if tools is not None or outside else
                recorded.get("steps") == result.get("steps")
                and recorded.get("exit") == result.get("exit")
                and recorded.get("passed") == result.get("passed"))}


def assembly(kernel, task):
    ""




    db = kernel.db
    row = projections.task_row(db, task)
    out = {"task": task, "process": row["process"], "publication": row["publication"],
           "tree": row["tree"], "index": row["index_digest"], "created_seq": row["created_seq"],
           "methods": [], "wrappers": [], "same": [], "snap": None, "stored": False, "derived": False}
    if row["process"] is None:
        return out
    out["methods"] = [dict(r) for r in db.execute(
        "SELECT rule, digest, language, entry, interpreter FROM task_method WHERE task=? ORDER BY rule", (task,))]
    key = review_assembly.pin_of(db, task)
    if key is not None:
        snap = assembly_model.describe(db, key, task)        # the host's read; evidence at this task's start
        out.update(snap=key, digest=key, stored=True, entry=snap["entry"],
                   wrappers=review_assembly.placements(snap), evidence=snap["evidence"],
                   series=review_assembly.series_by_digest(db, key).get(key, []))
        out["start_form"], out["request"] = review_assembly.start_form(db, task)
        runs = review_assembly.runs_by_digest(db, key).get(key, [])
        pubs = review_assembly.publications(db)
        on = review_assembly.assembled_on(db, _live(Store.active_ranges(db)), pubs, key).get(key, [])
        out["publications"] = review_assembly.publications_of(on, runs, pubs)
        out["same"] = [{k: r[k] for k in ("id", "label", "state", "exit", "created_seq")}
                       for r in runs if r["id"] != task]
        members = sorted(snap["members"])
        dirs = {p.rsplit("/", 1)[0] for p in members}
        out["view"] = _base(kernel, row["tree"], dirs, task)
        out["contains"] = members
        return out
    out["wrappers"] = [dict(r, kind=r["wrapper"], scope="task", owner=row["process"]) for r in db.execute(
        "SELECT n, wrapper, process, step, at, holder FROM task_wrapper WHERE task=? ORDER BY n", (task,))]

    groups, of = snapshot_groups(db)
    out["snap"] = of.get(task)
    out["derived"] = out["snap"] is not None
    g = groups.get(out["snap"])
    out["same"] = [{k: r[k] for k in ("id", "label", "state", "exit", "created_seq")}
                   for r in (g["runs"] if g else []) if r["id"] != task]
    out["publications"] = g["publications"] if g else []



    dirs, seen = set(), set()
    todo = [row["process"]] + [w["process"] for w in out["wrappers"] if isinstance(w.get("process"), str)]
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        dirs.add(p.rsplit("/", 1)[0])
        summ = _summary(p, _file_at(db, row["tree"], p))
        for st in (summ or {}).get("steps", []):
            if isinstance(st.get("rule"), str):
                dirs.add(st["rule"].rsplit("/", 1)[0])
            if isinstance(st.get("call"), str):
                todo.append(st["call"])
    out["view"] = _base(kernel, row["tree"], dirs, task)
    out["contains"] = sorted(seen | {st_rule for st_rule in _bound_rules(db, row["tree"], seen)})
    return out


def _bound_rules(db, tree, procs):
    """The rules the processes `procs` bind (as pinned in `tree`)."""
    out = set()
    for p in procs:
        for st in (_summary(p, _file_at(db, tree, p)) or {}).get("steps", []):
            if isinstance(st.get("rule"), str):
                out.add(st["rule"])
    return out


TIMELINE_LIMIT = 5000       # events of one timeline (its tasks' own; never the store's)


def _summary(path, data):
    """What the tree view needs of one member file (None: no member)."""
    if data is None:
        return None
    try:
        obj = loads(data)
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    d = obj.get("definition") if isinstance(obj.get("definition"), dict) else {}
    if path.endswith(".process.json"):
        # the whole definition and steps: the page draws the level's graph from them
        steps = [st for st in obj.get("steps", []) if isinstance(st, dict)]
        return {"kind": "process", "id": d.get("id"), "name": d.get("name"), "definition": d,
                "steps": steps}
    if path.endswith(".rule.json"):
        # the whole definition: the narration says the rule's meaning, text and ports
        return {"kind": "rule", "id": d.get("id"), "name": d.get("name"), "definition": d}
    if path.endswith("protocol.json"):
        return {"kind": "protocol", "id": obj.get("id"), "name": obj.get("name"),
                "processes": obj.get("processes"), "rules": obj.get("rules"),
                "protocols": obj.get("protocols")}
    return None


def _file_at(db, tree, path):
    oid = library.tree_at(db, tree, path) if tree else None
    return None if oid is None else library.read_file(db, oid)


def _pending(summary):
    return sum(1 for st in (summary or {}).get("steps", []) if st.get("expansion") == "pending")


def _base(kernel, tree, dirs, task):
    """The members of the protocols `dirs` in `tree` (summaries) with the states at the task's pin."""
    db = kernel.db
    files = {}
    for d in sorted(dirs):
        oid = library.tree_at(db, tree, d) if tree and d else None
        if oid is None:
            continue
        for name, (mode, child) in library.read_tree(db, oid).items():
            if mode != DIR and (name.endswith((".process.json", ".rule.json")) or name == "protocol.json"):
                summ = _summary(f"{d}/{name}", library.read_file(db, child))
                if summ is not None:
                    files[f"{d}/{name}"] = summ
    states = kernel.states(task)
    i18n = {}
    for d in sorted(dirs):
        text = _file_at(db, tree, f"{d}/{I18N_DIR}/zh.json") if tree and d else None
        try:
            i18n[d] = loads(text) if text is not None else None
        except ValueError:
            i18n[d] = None
    return {"protocols": sorted(d for d in dirs if d), "files": files, "i18n": i18n,
            "states": {a: v for a, v in states.items() if a.split("#")[0] in files},
            **({"modules": kinds} if (kinds := {
                a: k for a, k in (kernel.module_kinds(task) if projections.has_modules(db) else {}).items()
                if a.split("#")[0] in files}) else {}),
            "pending": sum(_pending(f) for f in files.values())}



INTERFACE_LIMIT = 200       # interfaces said per publication (the rest counted)
NOTE_LIMIT = 20             # cases / ports / interfaces carried per event (the rest counted)
VALUE_LIMIT = 400           # characters of one carried value (a longer one is clipped)
PHASES = ("expand", "settle", "interface", "methods", "verify", "other")
SETTLED = ("rule", "call", "act")


def _clip(value):
    """A carried value, or {"clipped": <its first VALUE_LIMIT characters>} when longer."""
    text = canonical.text(value, sort_keys=True)
    return value if len(text) <= VALUE_LIMIT else {"clipped": text[:VALUE_LIMIT]}


def _step_changes(before, after):
    """[{step, op add|change|remove, before, after}] of the steps of a process summary:
    `before`/`after` are the expansion marks (None: unmarked or absent)."""
    sb = {st.get("id"): st for st in (before or {}).get("steps", []) if isinstance(st, dict)}
    sa = {st.get("id"): st for st in (after or {}).get("steps", []) if isinstance(st, dict)}
    out = []
    for sid in list(sa) + [x for x in sb if x not in sa]:
        b, a = sb.get(sid), sa.get(sid)
        if b == a:
            continue
        out.append({"step": sid, "op": "add" if b is None else "remove" if a is None else "change",
                    "before": (b or {}).get("expansion"), "after": (a or {}).get("expansion")})
    return out


def write_phase(process, changes):
    """The phase of a write: by the process of the task that wrote it (an expand run
    grows members: `expand`; an update run settles marks: `settle`); a write by no such
    process: `settle` when it turns a pending step into a settled one, else `expand`."""
    base = (process or "").rsplit("/", 1)[-1]
    if base == "expand.process.json":
        return "expand"
    if base == "update.process.json":
        return "settle"
    if any(c["before"] == "pending" and c["after"] in SETTLED for c in changes):
        return "settle"
    return "expand"


EVENT_PHASE = {"snapshot_assembled": "interface", "node_attached": "methods",
               "verification_recorded": "verify"}


def fill_phases(events, process_of=None):
    """An event that is not itself a write, publication, attachment or verification
    (a task's start and end, step outputs, checkpoints) takes the phase of its task's
    process when that is an expand or update run (`process_of`: task -> process);
    else the phase of the next phased event of its own task, else of the last one;
    a task with none: `other`."""
    by_task = {}
    for e in events:
        base = ((process_of or {}).get(e["task"]) or "").rsplit("/", 1)[-1]
        if e["phase"] is None and base in ("expand.process.json", "update.process.json"):
            e["phase"] = write_phase(base, [])
        by_task.setdefault(e["task"], []).append(e)
    for evs in by_task.values():
        nxt = None
        for e in reversed(evs):
            if e["phase"] is None:
                e["phase"] = nxt
            else:
                nxt = e["phase"]
        last = None
        for e in evs:
            if e["phase"] is None:
                e["phase"] = last or "other"
            last = e["phase"]


def _ports(ports):
    return [_clip({k: p.get(k) for k in ("name", "type", "required") if k in p})
            for p in (ports or [])[:NOTE_LIMIT] if isinstance(p, dict)]


def _interface_note(node):
    """The concrete interface of one loaded member: its ports (name and type), for a
    step its sources and what it binds or calls, for a process its exits, and the
    interface digest."""
    data = thaw(node.data)
    d = data if "#" in getattr(node, "address", "") else data.get("definition") or {}
    out = {"inputs": _ports(d.get("inputs")), "outputs": _ports(d.get("outputs")),
           "digest": node.interface_digest}
    if isinstance(d.get("exits"), list):
        out["exits"] = d["exits"][:NOTE_LIMIT]
    if isinstance(d.get("sources"), dict):
        out["sources"] = _clip(d["sources"])
    for f in ("rule", "call", "role", "expansion"):
        if isinstance(d.get(f), str):
            out[f] = d[f]
    return out


def _cases_of(db, digest):
    """The cases of a stored cases file ([...] or None when the store has no such file)."""
    text = _content(db, digest) if digest else None
    try:
        cases = None if text is None else loads(text).get("cases")
    except (ValueError, AttributeError):
        cases = None
    return cases if isinstance(cases, list) else None


def _attach_note(db, b):
    cases = _cases_of(db, b.get("cases"))
    method = b.get("method") if isinstance(b.get("method"), dict) else None
    return {"path": b.get("path"), "locations": dict(b.get("locations") or {}),
            "method": None if method is None else {k: method.get(k) for k in
                                                   ("language", "entry", "interpreter", "digest")},
            "cases_digest": b.get("cases"), "cases_total": None if cases is None else len(cases),
            "cases": None if cases is None else [
                {"id": c.get("id"), "inputs": _clip(c.get("inputs")),
                 "expected": _clip(c["outputs"]) if "outputs" in c else None,
                 "exit": c.get("exit")} for c in cases[:NOTE_LIMIT] if isinstance(c, dict)]}


def _verify_note(db, b):
    """Per case what the record holds (case id, outputs produced or exit reached and the
    steps walked, passed), with the case's inputs and expected values joined from the
    cases file the record names (`from_cases`: False when the store has no such file)."""
    path = b.get("path") or ""
    level = "step" if "#" in path else "process" if path.endswith(".process.json") else "rule"
    cases = _cases_of(db, b.get("cases"))

    by_id = {}
    for c in cases or []:
        if isinstance(c, dict):
            by_id.setdefault(c.get("id"), []).append(c)
    seen, results = {}, []
    for r in (b.get("results") or [])[:NOTE_LIMIT]:
        n = seen[r.get("case")] = seen.get(r.get("case"), -1) + 1
        same = by_id.get(r.get("case"), [])
        nres = sum(1 for x in b.get("results") or [] if x.get("case") == r.get("case"))
        c = same[n] if n < len(same) and len(same) == nres else {}
        item = {"case": r.get("case"), "n": n, "passed": bool(r.get("passed")),
                "inputs": _clip(c.get("inputs")) if c else None}
        if level == "process":
            item.update(exit=r.get("exit"), steps=list(r.get("steps") or []), expected_exit=c.get("exit"))
        else:
            item.update(outputs=_clip(r.get("outputs")),
                        expected=_clip(c["outputs"]) if "outputs" in c else None)
        for k in ("error", "reason"):
            if k in r:
                item[k] = _clip(r[k])
        results.append(item)
    out = {"path": path, "level": level, "passed": bool(b.get("passed")), "results": results,
           "results_total": len(b.get("results") or []), "from_cases": cases is not None}
    if level == "step" and b.get("rule"):
        out["rule"] = b.get("rule")
    return out


class _FrameView(projections.View):
    ""



    def __init__(self, db, task, seq):
        self.db, self.task, self.candidate, self.seq = db, task, True, seq


        self.replay = True
        self.empty = seq is None
        self.own = {"candidate_state": {}, "candidate_attach": {}}
        self._pub, self._rec = {}, {}
        self.known = set() if seq is None else {
            r[0] for r in db.execute("SELECT address FROM published_state WHERE from_seq<=? AND "
                                     "(to_seq IS NULL OR to_seq>?)", (seq, seq))}

    def _get(self, own, table, address):
        r = self.own[own].get(address)
        if r is not None:
            return r
        if self.empty:
            return None
        key = (table, address, self.seq)
        if key not in self._pub:
            self._pub[key] = projections._published_row(self.db, table, address, self.seq)
        return self._pub[key]

    def record(self, seq):
        if seq not in self._rec:
            self._rec[seq] = projections.View.record(self, seq)
        return self._rec[seq]

    def written(self, before, after, seq):
        for a in set(before) | set(after):
            if before.get(a) != after.get(a):
                now, was = after.get(a), before.get(a)
                self.own["candidate_state"][a] = {"address": a, "kind": (now or was)[0],
                                                  "state": projections.SEMANTIC if now else projections.REMOVED,
                                                  "digest": now[1] if now else None, "seq": seq}
                self.known.add(a)

    def attached(self, b, seq):
        path, cur = b.get("path"), self.attach(b.get("path"))
        row = self.row(path)
        m = b.get("method")
        self.own["candidate_attach"][path] = {
            "address": path, "kind": row["kind"] if row else ("process" if m is None else "rule"),
            "method": None if not isinstance(m, dict) else canonical.text(m, sort_keys=True, ensure_ascii=True),
            "cases": b.get("cases"), "verified": cur["verified"] if cur is not None else None, "seq": seq}

    def recorded(self, path, seq):
        cur = self.attach(path)
        base = dict(cur) if cur is not None else {"address": path, "kind": None, "method": None, "cases": None}
        base.update(verified=seq, seq=seq)
        self.own["candidate_attach"][path] = base

    def published(self, seq):
        self.seq, self.empty = seq, False
        self.own = {"candidate_state": {}, "candidate_attach": {}}
        self.known |= {r[0] for r in self.db.execute("SELECT address FROM published_state WHERE from_seq=?", (seq,))}

    def states(self, files):
        """{address: effective state} of every member known so far whose file the timeline shows (`files`):
        Verified by View.verified, else the stored state; a removed or unknown address is left out."""
        out = {}
        for a in self.known:
            if a.split("#")[0] not in files:
                continue
            r = self.row(a)
            if r is None:
                continue
            out[a] = projections.VERIFIED if r["state"] == projections.INTERFACE and self.verified(a)[0] \
                else r["state"]
        return out


def timeline(kernel, task):
    db = kernel.db
    row = projections.task_row(db, task)
    ranges = Store.active_ranges(db)
    cond, params = _ranges_sql(ranges)
    runs = _carrier_runs(db, task, ranges)
    made = [r[0] for r in db.execute(
        "SELECT json_extract(body, '$.commit') FROM event WHERE kind='snapshot_assembled' "
        f"AND task_id=? AND {cond}", [task] + params)]
    then = [r[0] for r in db.execute(
        "SELECT id FROM task WHERE process IS NULL AND publication IN %s ORDER BY created_seq"
        % review_assembly.LISTED, (review_assembly.listed(made),))] if made else []
    tasks = [task] + runs + [t for t in then if t != task]
    labels = {t: dict(db.execute("SELECT label, process, state, exit FROM task WHERE id=?",
                                 (t,)).fetchone()) for t in tasks}

    all_tasks = review_assembly.listed(tasks)
    rows = db.execute("SELECT seq, task_id, kind, step, at, body FROM event WHERE task_id IN %s "
                      "AND %s ORDER BY seq LIMIT ?" % (review_assembly.LISTED, cond),
                      [all_tasks] + params + [TIMELINE_LIMIT + 1]).fetchall()
    out = {"task": task, "tasks": [dict(labels[t], id=t, role="carrier" if t == task and runs else
                                         "run" if t in runs else "then" if t in then else "task")
                                    for t in tasks],
           "truncated": len(rows) > TIMELINE_LIMIT, "base": {}, "events": []}
    rows = rows[:TIMELINE_LIMIT]
    # the protocols the timeline touches, as they are in the pinned tree, with their states
    touched = set()
    for r in rows:
        b = loads(r["body"])
        p = b.get("path") if r["kind"] in ("node_written", "node_attached",
                                           "verification_recorded") else None
        if isinstance(p, str):
            touched.add(p.rsplit("/", 1)[0] if "/" in p else "")
    out["base"] = _base(kernel, row["tree"], touched, task)
    base_files = out["base"]["files"]
    files = {p: f for p, f in base_files.items()}
    pending = out["base"]["pending"]
    run, layer, last_key, last_seq = None, 0, None, None
    windows = run_windows(db, runs, ranges)
    cps = _checkpoints(db, runs)







    views = {task: _FrameView(db, task, row["publication_seq"])}

    def view_of(t):
        if t not in views and t in then:
            views[t] = _FrameView(db, t, projections.task_row(db, t)["publication_seq"])
        return views.get(t)
    frame = views[task]
    eff, modules = dict(out["base"]["states"]), projections.has_modules(db)
    for r in rows:
        b = loads(r["body"])
        ev = {"seq": r["seq"], "task": r["task_id"], "kind": r["kind"], "step": r["step"],
              "at": r["at"], "active": any(a <= r["seq"] <= z for a, z in ranges),
              "states": {}, "files": {}, "attached": [], "verified": None, "phase": None}
        if r["kind"] == "task_ended":
            ev["exit"] = b.get("exit")
        if r["kind"] == "step_output":
            ev["to"] = b.get("to")
            if members := member_ports.changed(db, r["task_id"], r["step"], b):
                ev["members"] = members
        if r["kind"] == "node_written":
            path, git = b.get("path"), b.get("git") or {}
            after = _file_at(db, git.get("tree"), path)
            parent = git.get("parent")
            before_tree = gitlib.commit_tree(library.get(db, parent)) if parent else \
                projections.task_row(db, r["task_id"])["tree"]
            before = _file_at(db, before_tree, path)
            nb, na = projections._nodes(path, before), projections._nodes(path, after)
            if r["task_id"] == task:
                frame.written(nb, na, r["seq"])
            else:                       # another task's write: its own candidate, said as written there
                for a in set(nb) | set(na):
                    if nb.get(a) != na.get(a):
                        ev["states"][a] = projections.SEMANTIC if na.get(a) else "Removed"
            ev["files"][path] = _summary(path, after)
            prior = files.get(path) if path in files else _summary(path, before)
            ev["changes"] = {path: {"op": "add" if before is None else "remove" if after is None
                                    else "change",
                                    "steps": _step_changes(prior, ev["files"][path])}}
            files[path] = ev["files"][path]
            ev["phase"] = write_phase(labels[r["task_id"]]["process"],
                                      ev["changes"][path]["steps"])

            w = _attribute(windows, cps, r["seq"], b.get("for")) if r["task_id"] == task else None
            if w is not None:           # the run's step that made this write (the task view links it)
                ev["by"] = {"task": w[0], "step": w[1], "checkpoint_seq": w[2]}
        elif r["kind"] == "snapshot_assembled":
            ev["phase"] = "interface"
            ev["interfaces"], loaded = {}, None
            try:
                commit = b.get("commit")
                loaded = kernel.tree(gitlib.commit_tree(library.get(db, commit)), db) if commit else None
            except Exception:           # MVP: a tree that does not load has no interfaces to say
                loaded = None
            if r["task_id"] == task:
                frame.published(r["seq"])
            other = _FrameView(db, task, r["seq"]) if r["task_id"] != task else None   # that publication, judged
            for a, st, dg in db.execute("SELECT address, state, digest FROM published_state "
                                        "WHERE from_seq=?", (r["seq"],)):
                if other is not None:
                    ev["states"][a] = projections.VERIFIED if st == projections.INTERFACE and other.verified(a)[0] else st
                    if modules and (k := other.module_kinds(a)):
                        ev.setdefault("modules", {})[a] = k["modules"]
                else:
                    frame.known.add(a)
                node = loaded.node(a) if loaded is not None else None
                if node is not None and a.split("#")[0].rsplit("/", 1)[0] in touched:
                    if len(ev["interfaces"]) < INTERFACE_LIMIT:
                        ev["interfaces"][a] = _interface_note(node)
                    else:
                        ev["interfaces_more"] = ev.get("interfaces_more", 0) + 1
        elif r["kind"] == "node_attached":
            ev["attached"] = [b.get("path")]
            ev["phase"] = "methods"
            ev["attach"] = _attach_note(db, b)
            if view_of(r["task_id"]) is not None:
                view_of(r["task_id"]).attached(b, r["seq"])
        elif r["kind"] == "verification_recorded":
            ev["verified"] = {"path": b.get("path"), "passed": bool(b.get("passed"))}
            ev["phase"] = "verify"
            ev["verify"] = _verify_note(db, b)
            if view_of(r["task_id"]) is not None:
                view_of(r["task_id"]).recorded(b.get("path"), r["seq"])
        own = view_of(r["task_id"]) if r["task_id"] == task or r["kind"] in ("node_attached",
                                                                          "verification_recorded") else None
        if own is not None and r["kind"] in ("node_written", "node_attached", "verification_recorded",
                                             "snapshot_assembled"):
            now = own.states(files)
            for a in set(eff) | set(now):
                if eff.get(a) != now.get(a):
                    ev["states"][a] = now.get(a) or "Removed"
                    if modules and now.get(a) and (k := own.module_kinds(a)):
                        ev.setdefault("modules", {})[a] = k["modules"]
            eff = now
        pending = sum(_pending(f) for f in files.values())
        ev["pending"] = pending
        # the layer (presentation grouping, given here so the page only buckets): consecutive
        # events of one kind by one task within one run, verifications also by member level
        # (rules, steps, processes); events that change no member have no layer
        if r["kind"] == "task_created" and r["task_id"] in runs:
            run = r["task_id"]
        key = None
        if ev["states"] or ev["files"] or ev["attached"] or ev["verified"]:
            level = None
            if r["kind"] == "verification_recorded":
                vp = b.get("path") or ""
                level = 1 if "#" in vp else 2 if vp.endswith(".process.json") else 0
            key = (r["kind"], r["task_id"], run, level)
            # another task's events in between (a run that named no carrier) also end a layer
            foreign = last_seq is not None and db.execute(
                "SELECT 1 FROM event WHERE seq>? AND seq<? AND task_id NOT IN %s LIMIT 1"
                % review_assembly.LISTED, (last_seq, r["seq"], all_tasks)).fetchone()
            last_seq = r["seq"]
            if key != last_key or foreign:
                layer += 1
                last_key = key
            ev["layer"] = layer
        else:
            ev["layer"] = None
        if r["kind"] == "task_ended" and r["task_id"] == run:
            run, last_key = None, None
        out["events"].append(ev)
    fill_phases(out["events"], {t: labels[t]["process"] for t in tasks})
    return out



PREVIEW = 160               # characters of the short form of one top-level value of a step's inputs/outputs


def _preview(value):
    """{key: {"short": first PREVIEW characters of its JSON, "size": characters}} of a step's
    inputs or outputs (the full values stay in the event; the page opens them on demand)."""
    if not isinstance(value, dict):
        value = {"": value}
    out = {}
    for k, v in list(value.items())[:NOTE_LIMIT]:
        text = canonical.text(v, sort_keys=True)
        out[k] = {"short": text[:PREVIEW], "size": len(text)}
    return out


def run_windows(db, runs, ranges=None):
    ""

    out = {}
    cond, params = _ranges_sql(Store.active_ranges(db) if ranges is None else ranges)
    for run in runs:



        open_, wins = {}, []
        for seq, kind, step, execution in db.execute(
                "SELECT seq, kind, step, execution FROM event WHERE task_id=? "
                f"AND kind IN ('checkpoint_issued','step_output') AND {cond} ORDER BY seq", [run] + params):
            key = ("x", execution) if execution else ("s", step)
            if kind == "checkpoint_issued":
                open_[key] = len(wins)
                wins.append([step, seq, None])
            elif key in open_:
                wins[open_.pop(key)][2] = seq
        out[run] = [tuple(w) for w in wins]
    return out


def writer_of(windows, seq):
    ""


    got = _window_of(windows, seq)
    return None if got is None else got[:2]


def _window_of(windows, seq):
    """(run, step, checkpoint seq) of the innermost execution window holding `seq`, or None."""
    best = None
    for run, wins in windows.items():
        for step, a, z in wins:
            if a < seq and (z is None or seq < z) and (best is None or a > best[2]):
                best = (run, step, a)
    return best


def _checkpoints(db, runs):
    """{checkpoint id: (run, step, issued seq)} of the runs (the host's checkpoint table)."""
    out = {}
    for run in runs:
        for cid, step, seq in db.execute("SELECT id, step, issued_seq FROM checkpoint WHERE task_id=?",
                                         (run,)):
            out[cid] = (run, step, seq)
    return out


def _attribute(windows, cps, seq, for_):
    ""


    if isinstance(for_, dict):          # recorded: that checkpoint's, or another run's (None here)
        got = cps.get(for_.get("checkpoint"))
        return got if got is not None and got[0] == for_.get("task") else None
    return _window_of(windows, seq)


def _process_tree(db, tree, process):
    """{path: summary} of a process and the processes it calls (recursively), in `tree`,
    and {rule path: name} of the rules their steps bind."""
    procs, rules, todo = {}, {}, [process]
    while todo:
        p = todo.pop()
        if p in procs or not isinstance(p, str):
            continue
        summ = _summary(p, _file_at(db, tree, p))
        procs[p] = summ
        for st in (summ or {}).get("steps", []):
            if isinstance(st.get("call"), str):
                todo.append(st["call"])
            if isinstance(st.get("rule"), str) and st["rule"] not in rules:
                r = _summary(st["rule"], _file_at(db, tree, st["rule"]))
                rules[st["rule"]] = (r or {}).get("name")
    return procs, rules


def _carrier_runs(db, task, ranges):
    ""

    cond, params = _ranges_sql(ranges)
    return [r[0] for r in db.execute(
        "SELECT task_id FROM event WHERE kind='task_created' "
        f"AND json_extract(body, '$.carrier.task')=? AND {cond} ORDER BY seq", [task] + params)
        if projections.task_row(db, r[0]) is not None]


def walk(kernel, task):
    """The walk of a task through its process: per step execution the holder, the inputs
    and outputs (short forms; the event holds the values), the route value `to`, and the
    carrier writes it made; the exit. A carrier (no process): its runs in order, each such
    a walk, and its own member events outside the runs as plain entries."""
    db = kernel.db
    row = projections.task_row(db, task)
    ranges = Store.active_ranges(db)
    cond, params = _ranges_sql(ranges)
    runs = [task] if row["process"] is not None else _carrier_runs(db, task, ranges)
    windows = run_windows(db, runs, ranges)
    carrier = task if row["process"] is None else None
    if carrier is None:
        c = db.execute("SELECT json_extract(body, '$.carrier.task') FROM event "
                       "WHERE task_id=? AND kind='task_created'", (task,)).fetchone()
        carrier = c[0] if c else None
    writes = {}         # (run, checkpoint seq) -> the carrier writes made for that execution
    if carrier is not None:
        cps = _checkpoints(db, runs)
        for seq, path, for_ in db.execute(
                "SELECT seq, json_extract(body, '$.path'), json_extract(body, '$.for') FROM event "
                f"WHERE task_id=? AND kind='node_written' AND {cond} ORDER BY seq", [carrier] + params):
            w = _attribute(windows, cps, seq, loads(for_) if for_ else None)
            if w is not None:
                writes.setdefault((w[0], w[2]), []).append({"seq": seq, "path": path})
    out = {"task": task, "carrier": carrier if carrier != task else None,
           "role": "process" if row["process"] is not None else "carrier", "runs": [], "plain": []}
    for run in runs:
        r = projections.task_row(db, run)
        procs, rules = _process_tree(db, r["tree"], r["process"])
        wraps = {x["n"]: _gate_row(x) for x in db.execute(
            "SELECT n, wrapper AS kind, process, step, at, holder FROM task_wrapper WHERE task=?", (run,))}
        invocations = _invocations(db, run)
        frames = {f["id"]: f["process"] for f in invocations}
        execs = []
        invalidated = {}
        for step, a, z in windows[run]:
            cpb, execution = db.execute("SELECT body, execution FROM event WHERE seq=?", (a,)).fetchone()
            cp = _body(db, "checkpoint_issued", cpb, run, step)
            ob = _body(db, "step_output", db.execute("SELECT body FROM event WHERE seq=?",
                                                     (z,)).fetchone()[0], run, step) if z else {}
            wi = cp.get("wrapper")
            wp = None if wi is None else (wraps.get(wi) or _gate_row({"n": wi}))
            frame = cp.get("frame") or ""
            ex = {"step": step, "execution": execution or "", "checkpoint_seq": a, "output_seq": z,
                  "wrapper": wp,
                  "holder": cp.get("holder"),
                  "frame": frame,

                  "process": r["process"] if not frame else frames.get(frame),
                  "inputs": None if "unresolved" in cp else _preview(cp.get("inputs")),
                  "outputs": None if z is None or "unresolved" in ob else _preview(ob.get("outputs")),
                  "to": ob.get("to"), "method": ob.get("method"),
                  "wrote": list(writes.get((run, a), []))}
            for part, b in (("inputs", cp), ("outputs", ob)):
                if "unresolved" in b:
                    ex.setdefault("unresolved", {})[part] = b["unresolved"]
            if "seen" in cp:
                ex["seen"] = cp["seen"]
            if "redo" in cp:
                ex["redo"] = cp["redo"]
            if "redirect" in ob:
                ex["redirect"] = ob["redirect"]
                for item in ob["redirect"]["affected"]:
                    invalidated[item["seq"]] = z
            if z is not None and (members := member_ports.changed(db, run, step, ob)):
                ex["members"] = members
            execs.append(ex)
        if invalidated:
            for ex in execs:
                if ex["output_seq"] in invalidated:
                    ex["invalidated_by"] = invalidated[ex["output_seq"]]
        out["runs"].append({"task": run, "label": r["label"], "process": r["process"],
                            "state": r["state"], "exit": r["exit"], "created_seq": r["created_seq"],
                            "ended_seq": r["ended_seq"], "processes": procs, "rules": rules,
                            "execs": execs, "invocations": invocations})
    if row["process"] is None:
        made = {w["seq"] for ws in writes.values() for w in ws}
        for seq, kind, body in db.execute(
                "SELECT seq, kind, body FROM event WHERE task_id=? AND kind IN ('node_written',"
                f"'node_attached','verification_recorded','snapshot_assembled') AND {cond} ORDER BY seq",
                [task] + params):
            if seq in made:
                continue
            b = loads(body)
            out["plain"].append({"seq": seq, "kind": kind, "path": b.get("path"),
                                 "passed": b.get("passed") if kind == "verification_recorded" else None,
                                 "commit": b.get("commit") if kind == "snapshot_assembled" else None})
    return out


def _invocations(db, run):
    ""




    try:
        rows = db.execute("SELECT id, parent, process, depth, inputs_seq, position, state, exit FROM frame "
                          "WHERE task=? ORDER BY inputs_seq", (run,)).fetchall()
    except sqlite3.OperationalError:        # a store from before invocations: none recorded
        return []
    out = []
    for fid, parent, process, depth, seq, position, state, exit_ in rows:
        ev = db.execute("SELECT step FROM event WHERE seq=?", (seq,)).fetchone()
        out.append({"id": fid, "parent": parent or "", "process": process, "depth": depth,
                    "call_seq": seq, "call_step": ev[0] if ev else None,
                    "position": position, "state": state, "exit": exit_})
    return out


CASE_BOUND = 500            # cases carried per record by `verifications` (the rest counted)
_RECORD_DIGESTS = ("member", "method", "rule", "rule_member", "cases")


def _level(path):
    return "step" if "#" in path else "process" if path.endswith(".process.json") else "rule"


def _record_item(db, seq, task, body, active):
    """One stored verification record of `verifications`."""
    path = body.get("path") or ""
    level = _level(path)
    cases = _cases_of(db, body.get("cases"))


    by_id = {}
    for c in cases or []:
        if isinstance(c, dict):
            by_id.setdefault(c.get("id"), []).append(c)
    stored = [r for r in body.get("results") or [] if isinstance(r, dict)]
    n_results, seen = {}, {}
    for r in stored:
        n_results[r.get("case")] = n_results.get(r.get("case"), 0) + 1
    results = []
    for r in stored[:CASE_BOUND]:
        occ = seen.get(r.get("case"), 0)
        seen[r.get("case")] = occ + 1
        item = {"case": r.get("case"), "n": occ, "passed": bool(r.get("passed"))}
        if level == "process":
            item.update(exit=r.get("exit"), steps=list(r.get("steps") or []))
        else:
            item["outputs"] = _clip(r.get("outputs"))
        for k in ("error", "reason", "failure"):
            if k in r:
                item[k] = _clip(r[k])
        if cases is None:
            item["cases"] = "not recorded"
        else:
            same = by_id.get(r.get("case")) or []
            c = same[occ] if len(same) == n_results[r.get("case")] else None
            if not same:
                item["cases"] = "not in this record's cases file"
            elif c is None:          # not distinguishable: nothing is borrowed from another case
                item["cases"] = f"{len(same)} cases and {n_results[r.get('case')]} results share this id"
            else:
                item.update(name=c.get("name"), inputs=_clip(c.get("inputs")), input_brief=_input_brief(c.get("inputs")))
                if level != "process" and "outputs" in c and "outputs" in r:
                    item["compare"] = _compare(c["outputs"], r.get("outputs"))
                if level == "process":
                    item["expected_exit"] = c.get("exit")
                    if c.get("steps"):
                        item["fed"] = _clip(c["steps"])       # agent / person step outputs the case feeds
                if "outputs" in c:
                    item["expected"] = _clip(c["outputs"])
        results.append(item)
    n_pass = sum(1 for r in stored if r.get("passed"))
    out = {"seq": seq, "task": task, "active": active, "path": path, "level": level,
           "passed": bool(body.get("passed")),
           "counts": {"cases": len(stored), "passed": n_pass, "failed": len(stored) - n_pass},
           "tip": body.get("tip"), "head": body.get("head"),
           "steps": body.get("steps"), "system_steps": body.get("system_steps"),

           "calls": list(body.get("calls") or []),
           "from_cases": cases is not None, "results": results,
           "results_more": max(0, len(stored) - CASE_BOUND)}
    for k in _RECORD_DIGESTS:
        out[k] = body.get(k)

    occ = {}
    out["_ids"] = []
    for r in stored:
        n = occ[r.get("case")] = occ.get(r.get("case"), -1) + 1
        out["_ids"].append((r.get("case"), n))
    return out


def _shape(v):
    """One value said by its shape, from the full value: a path by its target, a list by its count, an
    object by its field names, a short scalar as itself."""
    if isinstance(v, list):
        return {"kind": "list", "count": len(v)}
    if isinstance(v, dict):
        return {"kind": "object", "keys": list(v)[:6], "more": max(0, len(v) - 6)}
    if isinstance(v, str) and v and " " not in v and ("/" in v or "#" in v):
        return {"kind": "path", "target": v.rsplit("/", 1)[-1]}
    if isinstance(v, str) and len(v) > 40:
        return {"kind": "text", "value": v[:38] + "…"}
    return {"kind": "value", "value": v}


def _input_brief(inputs):
    """The first input that has a value, by its shape (never the serialised value)."""
    if not isinstance(inputs, dict):
        return None if inputs is None else {"field": None, **_shape(inputs)}
    for k, v in inputs.items():
        if v is not None:
            return {"field": k, **_shape(v)}
    return {"field": next(iter(inputs), None), "kind": "value", "value": None}


def _compare(expected, actual):
    """Expected against produced outputs, from the full values: equal or not, and which top-level fields differ."""
    canon = lambda v: canonical.text(v, sort_keys=True)
    if canon(expected) == canon(actual):
        return {"same": True, "fields": list(expected)[:8] if isinstance(expected, dict) else None}
    if isinstance(expected, dict) and isinstance(actual, dict):
        keys = list(dict.fromkeys([*expected, *actual]))
        # a key present on one side only is a difference too (an explicit null against a missing key)
        diff = [k for k in keys if (k in expected) != (k in actual) or canon(expected.get(k)) != canon(actual.get(k))]
        return {"same": False, "differing": [{"field": k, "expected": _shape(expected.get(k)) if k in expected else None,
                                               "actual": _shape(actual.get(k)) if k in actual else None} for k in diff[:6]],
                "more": max(0, len(diff) - 6)}
    return {"same": False, "differing": [{"field": None, "expected": _shape(expected), "actual": _shape(actual)}], "more": 0}


def _record_diff(a, b):
    """What differs between two consecutive records of one address."""
    changed = [k for k in _RECORD_DIGESTS if a.get(k) != b.get(k)]
    sa, sb = a.get("steps") or {}, b.get("steps") or {}
    steps = sorted(k for k in set(sa) | set(sb) if sa.get(k) != sb.get(k))
    ya, yb = a.get("system_steps") or {}, b.get("system_steps") or {}
    system = {}
    for k in sorted(set(ya) | set(yb)):
        pa, pb = ya.get(k) or {}, yb.get(k) or {}
        parts = sorted(p for p in set(pa) | set(pb) if pa.get(p) != pb.get(p))
        if parts:
            system[k] = parts
    if steps:
        changed.append("steps")
    if system:
        changed.append("system_steps")

    steps_detail = [{"step": k, "change": "added" if k not in sa else "removed" if k not in sb else "changed"}
                    for k in steps]
    ca, cb = set(a.get("calls") or []), set(b.get("calls") or [])
    calls = [{"process": c, "change": "added" if c in cb else "removed"} for c in sorted(ca ^ cb)]
    ia, ib = set(a["_ids"]), set(b["_ids"])
    key = lambda i: {"case": i[0], "n": i[1]}
    return {"from": a["seq"], "to": b["seq"], "digests_changed": changed,
            "steps_changed": steps, "steps_detail": steps_detail, "system_steps_changed": system,
            "calls_changed": calls,
            "cases_added": [key(i) for i in b["_ids"] if i not in ia],
            "cases_removed": [key(i) for i in a["_ids"] if i not in ib],
            "cases_common": [key(i) for i in b["_ids"] if i in ia]}


def verifications(kernel, path):
    db = kernel.db
    ranges = Store.active_ranges(db)
    records = []
    for seq, task, body in db.execute(
            "SELECT seq, task_id, body FROM event WHERE kind='verification_recorded' ORDER BY seq"):
        b = loads(body)
        if b.get("path") != path:
            continue
        records.append(_record_item(db, seq, task, b, any(x <= seq <= y for x, y in ranges)))
    diffs = [_record_diff(a, b) for a, b in zip(records, records[1:])]
    for r in records:
        del r["_ids"]
    return {"path": path, "level": _level(path), "records": records, "diffs": diffs,
            "case_bound": CASE_BOUND}















from . import assembly as assembly_model, review_assembly  # noqa: E402


def _uses(db, tree, roots):
    """The member files a process (and each root) uses in `tree`: itself, the processes its steps call
    (transitively) and the rules its steps bind. [(path, object id or None)] in visit order."""
    out, seen, todo = [], set(), list(roots)
    while todo:
        p = todo.pop(0)
        if not isinstance(p, str) or p in seen:
            continue
        seen.add(p)
        try:
            oid = library.tree_at(db, tree, p) if tree else None
        except (KeyError, ValueError):
            oid = None
        out.append((p, oid))
        if p.endswith(".process.json") and oid is not None:
            for st in (_summary(p, _file_at(db, tree, p)) or {}).get("steps", []):
                for k in ("call", "rule"):
                    if isinstance(st.get(k), str):
                        todo.append(st[k])
    return out


_TASK_LIST_FIELDS = ("id", "label", "state", "exit", "created_seq", "ended_seq")
_GROUPS = {}
_GROUPS_LIMIT = 4


def _memo_key(db):
    """The store file and its tip (seq, hash): the hash chain names the whole history, so a later append or a
    rollback gives another key; never the connection's identity."""
    tip = db.execute("SELECT seq, hash FROM event ORDER BY seq DESC LIMIT 1").fetchone()
    files = tuple(r[2] for r in db.execute("PRAGMA database_list") if r[1] == "main")
    return files, tuple(tip) if tip else None


def snapshot_groups(db):
    ""



    memo_key = _memo_key(db)
    if memo_key in _GROUPS:
        return _GROUPS[memo_key]
    sql = ("SELECT id, label, process, publication, publication_seq, tree, index_digest, state, "
           "exit, created_seq, ended_seq FROM task AS t WHERE t.process IS NOT NULL")
    if review_assembly.has_table(db, "task_snapshot"):
        sql += " AND NOT EXISTS (SELECT 1 FROM task_snapshot AS s WHERE s.task=t.id)"
    uses_memo, groups, of = {}, {}, {}
    for row in db.execute(sql + " ORDER BY t.created_seq, t.id"):
        task = row["id"]
        run = {k: row[k] for k in _TASK_LIST_FIELDS}
        w = [{"n": n, "kind": kind, "process": process, "step": step, "at": at, "holder": holder}
             for n, kind, process, step, at, holder in db.execute(
                 "SELECT n, wrapper, process, step, at, holder FROM task_wrapper WHERE task=? ORDER BY n", (task,))]
        roots = (row["process"],) + tuple(x["process"] for x in w)
        mk = (row["tree"], roots)
        if mk not in uses_memo:
            uses_memo[mk] = _uses(db, row["tree"], roots)
        members = uses_memo[mk]
        meth = dict(db.execute("SELECT rule, digest FROM task_method WHERE task=? ORDER BY rule", (task,)))
        content = {"process": row["process"], "members": members, "methods": sorted(meth.items()),
                   "wrappers": [[x["kind"], x["process"], x["step"], x["at"], x["holder"]] for x in w]}
        key = hashlib.sha256(canonical.text(content, separators=(",", ":")).encode()).hexdigest()[:16]
        g = groups.setdefault(key, {"key": key, "process": row["process"], "members": members, "methods": meth,
                                    "wrappers": w, "runs": [], "publications": [], "indexes": []})
        pub = {"seq": row["publication_seq"], "publication": row["publication"], "tree": row["tree"]}
        if pub not in g["publications"]:
            g["publications"].append(pub)
        if row["index_digest"] not in g["indexes"]:
            g["indexes"].append(row["index_digest"])
        g["runs"].append(dict(run, publication_seq=row["publication_seq"], tree=row["tree"]))
        of[task] = key
    while len(_GROUPS) >= _GROUPS_LIMIT:
        _GROUPS.pop(next(iter(_GROUPS)))
    _GROUPS[memo_key] = (groups, of)
    return _GROUPS[memo_key]


def _stored_name(db, tree, path):
    summ = _summary(path, _file_at(db, tree, path)) if tree and isinstance(path, str) else None
    return (summ or {}).get("name")


def _latest(db):
    latest = db.execute("SELECT seq, commit_oid, tree FROM publication ORDER BY seq DESC LIMIT 1").fetchone()
    return None if latest is None else {"seq": latest[0], "publication": latest[1], "tree": latest[2]}


def _last_run(db, run, ranges):
    if run is None:
        return None
    last = _last_effective(db, run["id"], ranges)
    return {"id": run["id"], "seq": last[0] if last else None, "at": last[1] if last else None}


def _run_item(r):
    return {k: r[k] for k in ("id", "label", "state", "exit", "created_seq", "ended_seq", "publication_seq", "tree")}


def _snapshot_item(db, g, ranges):
    """A derived row (legacy grouping of process tasks with no stored pin): never a stored version."""
    newest = g["runs"][-1]
    tree = newest["tree"]
    return {"key": g["key"], "stored": False, "derived": True, "digest": None, "series": [],
            "process": g["process"], "name": _stored_name(db, tree, g["process"]),

            "wrappers": [dict(w, name=_stored_name(db, tree, w["process"]), scope="task", owner=g["process"])
                         for w in g["wrappers"]],
            "publications": g["publications"], "indexes": g["indexes"],
            "publication": newest and g["publications"][-1]["publication"], "tree": tree,
            "runs": list(reversed(g["runs"])), "run_count": len(g["runs"]),
            "last_run": _last_run(db, newest, ranges), "_order": newest["created_seq"]}


def _stored_items(kernel, ranges):
    """One row per stored digest (run or not): projections read once for the whole list (assembly, series,
    task pins, publications, the `assembly:` subjects' events), each version's compact summary from the
    digest-keyed cache."""
    db = kernel.db
    if not review_assembly.has_table(db, "assembly"):
        return []
    pubs = review_assembly.publications(db)
    series = review_assembly.series_by_digest(db)
    runs = review_assembly.runs_by_digest(db)
    on = review_assembly.assembled_on(db, _live(ranges), pubs)
    return [_stored_item(db, key, seq, evidence_seq, pubs, series, runs, on, ranges)
            for key, seq, evidence_seq in db.execute("SELECT digest, seq, evidence_seq FROM assembly").fetchall()]


def _stored_item(db, key, seq, evidence_seq, pubs, series, runs, on, ranges):
    """The full row of one stored version (the earlier API's row)."""
    s = review_assembly.summary(db, key)
    rs = runs.get(key, [])
    publications = review_assembly.publications_of(on.get(key, []), rs, pubs)
    newest = rs[-1] if rs else None
    indexes = []
    for r in rs:
        if r["index_digest"] not in indexes:
            indexes.append(r["index_digest"])
    return {"key": key, "stored": True, "derived": False, "digest": key, "process": s["entry"],
            "name": s["name"], "series": series.get(key, []),
            "wrappers": [deepcopy(w) if "interval" in w else dict(w) for w in s["wrappers"]],
            "members": len(s["members"]), "publications": publications, "indexes": indexes,
            "publication": publications[-1]["publication"] if publications else None,
            "tree": publications[-1]["tree"] if publications else None,
            "request_seq": seq, "evidence_seq": evidence_seq,
            "runs": [_run_item(r) for r in reversed(rs)], "run_count": len(rs),
            "last_run": _last_run(db, newest, ranges),
            "_order": max(evidence_seq, newest["created_seq"] if newest else -1)}


LIBRARY_TASK_PAGE_SIZE = 50


def _library_task_query(db, *, before=None, limit=None, history=False):
    fields = "*" if history else ", ".join(_TASK_LIST_FIELDS)
    sql = f"SELECT {fields} FROM task WHERE process IS NULL"
    if history:
        sql += " AND state NOT IN ('running', 'waiting')"
    args = ()
    if before is not None:
        sql += " AND created_seq < ?"
        args = (before,)
    sql += " ORDER BY created_seq DESC, id DESC"
    if limit is not None:
        sql += " LIMIT ?"
        args += (limit,)
    return db.execute(sql, args)


def _library_task_rows(db):
    return [dict(row) for row in _library_task_query(db)]


def library_tasks(db, before=None, *, history=False):
    """Newest effective library tasks, with an exclusive cursor on the creation event sequence."""
    rows = _library_task_query(db, before=before, limit=LIBRARY_TASK_PAGE_SIZE + 1, history=history).fetchall()
    has_more = len(rows) > LIBRARY_TASK_PAGE_SIZE
    rows = rows[:LIBRARY_TASK_PAGE_SIZE]
    rows = _task_views(db, rows, keyed=True) if history else [dict(row) for row in rows]
    return {"library_writes": rows, "has_more": has_more,
            "next_before": rows[-1]["created_seq"] if has_more else None, "page_size": LIBRARY_TASK_PAGE_SIZE}


def assemblies(kernel):
    ""




    db = kernel.db
    groups, _ = snapshot_groups(db)
    ranges = Store.active_ranges(db)
    snaps = _stored_items(kernel, ranges) + [_snapshot_item(db, g, ranges) for g in groups.values()]
    snaps.sort(key=lambda s: (-s["_order"], s["key"]))
    for s in snaps:
        del s["_order"]
    return {"derived": "stored versions from the assembly table; rows with stored false are derived from the "
                       "task records of process tasks that pinned no stored version",
            "identity": "stored: the rf-assembly/1 content digest; derived: content of the members used, "
                        "the pinned methods and the wrappers",
            "latest": _latest(db), "snapshots": snaps, "library_writes": _library_task_rows(db)}



# Ordering visits the stored versions and the memoized groups of unpinned process tasks. Only the requested
# page hydrates stored object summaries, series, newest runs and last effective events, with at most one full
# selected row. The legacy form also returns all library writes.
PAGE_SIZE = 50
SUMMARY_FIELDS = ("key", "digest", "name", "process", "stored", "derived", "series", "run_count", "last_run",
                  "runs", "wrapper_labels")


def wrapper_labels(wrappers, stored):
    """Keep each pinned interval distinct even when several use the same wrapper process."""

    out, seen = [], set()
    for w in wrappers:
        kind = w.get("kind") or w.get("wrapper")
        if stored and "interval" not in w:
            if (kind, w.get("process")) in seen:
                continue
            seen.add((kind, w.get("process")))
        label = {"kind": kind, "name": w.get("name") or None}
        if "interval" in w:
            label["interval"] = deepcopy(w["interval"])
        if label["name"] is None:
            label["process"] = w.get("process")
        out.append(label)
    return out


def _derived_summary(db, g, ranges):
    newest = g["runs"][-1]
    tree, names = newest["tree"], {}
    for w in g["wrappers"]:        # the same stored-name lookup the full row makes, once per wrapper process
        if w["process"] not in names:
            names[w["process"]] = _stored_name(db, tree, w["process"])
    return {"key": g["key"], "digest": None, "name": _stored_name(db, tree, g["process"]),
            "process": g["process"], "stored": False, "derived": True, "series": [],
            "run_count": len(g["runs"]), "last_run": _last_run(db, newest, ranges), "runs": [_run_item(newest)],
            "wrapper_labels": wrapper_labels([dict(w, name=names[w["process"]]) for w in g["wrappers"]], False)}


def _stored_summaries(db, keys, ranges):
    series = review_assembly.series_of(db, keys)
    runs = review_assembly.newest_runs(db, keys)
    out = {}
    for key in keys:
        s = review_assembly.summary(db, key)
        n, newest = runs.get(key, (0, None))
        out[key] = {"key": key, "digest": key, "name": s["name"], "process": s["entry"], "stored": True,
                    "derived": False, "series": series.get(key, []), "run_count": n,
                    "last_run": _last_run(db, newest, ranges), "runs": [_run_item(newest)] if newest else [],

                    "wrapper_labels": wrapper_labels(s["wrappers"], True)}
    return out


def _selected_row(kernel, key, groups, ranges):
    """The earlier API's full row of one version (stored digest or derived key), or None."""
    db = kernel.db
    if review_assembly.stored(db, key):
        seq, evidence_seq = db.execute("SELECT seq, evidence_seq FROM assembly WHERE digest=?", (key,)).fetchone()
        pubs = review_assembly.publications(db)
        on = review_assembly.assembled_on(db, _live(ranges), pubs, key)
        row = _stored_item(db, key, seq, evidence_seq, pubs, review_assembly.series_by_digest(db, key),
                           review_assembly.runs_by_digest(db, key), on, ranges)
    elif key in groups:
        row = _snapshot_item(db, groups[key], ranges)
    else:
        return None
    del row["_order"]
    return row


def assemblies_page(kernel, page=0, snap=None, task_id=None, *, versions_only=False):
    ""



    db = kernel.db
    groups, of = snapshot_groups(db)
    ranges = Store.active_ranges(db)
    order = [(-o, k, True) for o, k in review_assembly.version_order(db)]
    order += [(-g["runs"][-1]["created_seq"], k, False) for k, g in groups.items()]
    order.sort(key=lambda x: (x[0], x[1]))
    total = len(order)
    last = max(0, (total - 1) // PAGE_SIZE)
    page = min(max(0, int(page)), last)
    want = None
    if snap is not None:
        at = next((i for i, x in enumerate(order) if x[1] == snap), None)
        if at is not None:
            want, page = snap, at // PAGE_SIZE
    elif task_id is not None:
        pin = review_assembly.pin_of(db, task_id)
        want = pin if pin is not None else of.get(task_id)
    visible = order[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
    stored = _stored_summaries(db, [k for _, k, s in visible if s], ranges)
    rows = [stored[k] if s else _derived_summary(db, groups[k], ranges) for _, k, s in visible]
    selected = _selected_row(kernel, want, groups, ranges) if want is not None else None
    data = {
        "derived": "stored versions from the assembly table; rows with stored false are derived from the "
                   "task records of process tasks that pinned no stored version",
        "identity": "stored: the rf-assembly/1 content digest; derived: content of the members used, "
                    "the pinned methods and the wrappers",
        "latest": _latest(db), "snapshots": rows, "total": total, "page": page, "page_size": PAGE_SIZE,
        "selected": selected,
    }
    if not versions_only:
        data["library_writes"] = _library_task_rows(db)
    return data


def assembly_currency(kernel, snap):
    ""




    db = kernel.db
    if review_assembly.stored(db, snap):
        pubs = review_assembly.publications(db)
        on = review_assembly.assembled_on(db, _live(Store.active_ranges(db)), pubs, snap).get(snap, [])
        runs = review_assembly.runs_by_digest(db, snap).get(snap, [])
        return review_assembly.currency(kernel, snap, _latest(db),
                                        review_assembly.publications_of(on, runs, pubs))
    groups, _ = snapshot_groups(db)
    g = groups.get(snap)
    if g is None:
        return {"snap": snap, "problem": "no such snapshot"}
    latest = _latest(db)
    out = {"snap": snap, "stored": False, "derived": True, "assembled_on": g["publications"], "latest": latest,
           "members": [], "differs": [], "uncompared": []}
    if latest is None:
        out["uncompared"].append({"address": None, "why": "no publication in the store"})
        out["current"] = None
        return out
    out["on_latest"] = any(p["seq"] == latest["seq"] for p in g["publications"])
    wrapper_paths = {w["process"] for w in g["wrappers"]}
    for p, oid in g["members"]:
        out["members"].append(p)
        try:
            now = library.tree_at(db, latest["tree"], p)
        except (KeyError, ValueError):
            out["uncompared"].append({"address": p, "why": "not a library path"})
            continue
        kind = "wrapper" if p in wrapper_paths else "file"
        if oid is None:
            out["uncompared"].append({"address": p, "why": "not in the pinned tree"})
        elif oid != now:
            out["differs"].append({"address": p, "kind": kind, "pinned": oid, "latest": now})
    for rule, dig in sorted(g["methods"].items()):
        now = db.execute("SELECT method FROM published_attach WHERE address=? AND to_seq IS NULL", (rule,)).fetchone()
        try:
            now_digest = loads(now[0]).get("digest") if now and now[0] else None
        except ValueError:
            now_digest = None
        if now_digest is None:
            out["uncompared"].append({"address": rule, "why": "no method published now"})
        elif now_digest != dig:
            out["differs"].append({"address": rule, "kind": "method", "pinned": dig, "latest": now_digest})
    # behind when anything differs; in line only when everything was compared; else not known (None)
    out["current"] = False if out["differs"] else (True if not out["uncompared"] else None)
    return out









REQUIREMENT_FIELDS = ("requirement", "cited_words", "confirmation")



RECORDED_FIELDS = ("requirement", "acceptance", "cited_words", "confirmation", "snapshot")
WORD_ID = re.compile(r"w\d+")
PATHS_SHOWN = 4


def _word_ids(value, path, out):
    todo = [(value, path)]
    while todo:
        v, p = todo.pop()
        if isinstance(v, dict):
            todo.extend((x, f"{p}.{k}") for k, x in v.items())
        elif isinstance(v, list):
            todo.extend((x, f"{p}[{i}]") for i, x in enumerate(v))
        elif isinstance(v, str) and WORD_ID.fullmatch(v):
            out.setdefault(v, []).append(p)









WHY_NO_KIND = "the store has no record kind for a task's confirmed requirement"
WHY_LIBRARY = "a library task runs no process and takes no confirmed requirement"
WHY_BEFORE = ("this task was started before the store recorded confirmed requirements (format 6); "
              "none is inferred for it")
WHY_KIND_LIBRARY = "library"
WHY_KIND_BEFORE = "before_requirements"


def _unrecorded_why(db, process):
    """The unrecorded answer's `why` (and, from format 6 on, `why_kind`)."""
    if not _has_table(db, "run_evidence"):
        return {"why": WHY_NO_KIND}
    if process is None:
        return {"why": WHY_LIBRARY, "why_kind": WHY_KIND_LIBRARY}
    return {"why": WHY_BEFORE, "why_kind": WHY_KIND_BEFORE}


def task_requirement(kernel, task_id):
    db = kernel.db
    row = db.execute("SELECT id, label, process, inputs, created_seq FROM task WHERE id=?", (task_id,)).fetchone()
    if row is None:
        return {"task": task_id, "problem": "no such task"}

    ev = db.execute("SELECT seq, at, actor, body FROM event WHERE seq=? AND kind='task_created'",
                    (row["created_seq"],)).fetchone()




    stored = loads(row["inputs"]) if row["inputs"] else None
    raw = loads(ev[3]) if ev and ev[3] else {}
    if isinstance(raw, dict) and "inputs" in raw:
        stored = raw["inputs"]
    body = _body(db, "task_created", ev[3], task_id) if ev and ev[3] else {}
    if not (isinstance(body, dict) and "inputs" in body):   # no start event body with inputs: the task row's record
        body = dict(body) if isinstance(body, dict) else {}
        body["inputs"] = stored
        try:
            body = member_ports.shown(db, task_id, "task_created", None, body)
        except values.Finding as exc:
            body["inputs"] = None
            body["unresolved"] = {"field": "inputs", "code": exc.code, "detail": exc.path}
    refs = stored[1] if isinstance(stored, list) and len(stored) == 2 and isinstance(stored[1], dict) else {}
    inputs = body["inputs"]
    unresolved = None
    found = {}
    if isinstance(body.get("unresolved"), dict):
        # only the inline ports can be scanned; the ports kept by reference are named, not guessed
        inline = stored[0] if refs and isinstance(stored[0], dict) else {}
        unresolved = {"code": body["unresolved"]["code"], "detail": body["unresolved"]["detail"], "ports": sorted(refs)}
        _word_ids(dict(body, inputs=inline, unresolved=None), "task_created", found)
    else:
        _word_ids(body, "task_created", found)
    def ordinal(item):
        digits = item[0][1:].lstrip("0")
        return len(digits), digits

    words = [{"id": w, "count": len(ps), "paths": sorted(ps)[:PATHS_SHOWN]}
             for w, ps in sorted(found.items(), key=ordinal)]
    pin = review_assembly.pin_of(db, task_id) if row["process"] is not None else None
    snap = pin if pin is not None else snapshot_groups(db)[1].get(task_id) if row["process"] is not None else None
    req = body.get("requirement") if isinstance(body, dict) else None
    head = {"recorded": True, "record": {k: req.get(k) for k in RECORDED_FIELDS}} if isinstance(req, dict) else {
        "recorded": False,
        **_unrecorded_why(db, row["process"]),
        "record": {k: None for k in REQUIREMENT_FIELDS}}
    head["word_ref_status"] = "unverified"
    if isinstance(req, dict) and "word_refs" in req:
        head["record"]["word_refs"] = req["word_refs"]
        head["word_ref_status"] = "verified_at_start"
    return {"task": task_id,
            **head,
            "label": row["label"],
            "started": None if ev is None else {"seq": ev[0], "at": ev[1], "actor": ev[2], "carrier": body.get("carrier")},
            "inputs": None if inputs is None else (
                {k: _clip(v) for k, v in inputs.items()} if isinstance(inputs, dict) else _clip(inputs)),
            "inputs_chars": None if inputs is None else len(canonical_bytes(inputs).decode()),
            "inputs_stored": {"chars": len(row["inputs"] or ""), "references": refs},
            **({"inputs_unresolved": unresolved} if unresolved else {}),
            "assembly": None if row["process"] is None else {"process": row["process"], "snap": snap,
                                                              "stored": pin is not None},
            "words_in_start": words}
