""











from collections import OrderedDict
from itertools import count

from . import assembly
from .canonical import digest as content_digest
from .canonical import loads, text

SIDES = assembly.SIDES
SUMMARY_LIMIT = 256
_SUMMARIES = OrderedDict()


def has_table(db, name):
    """Whether this store has the table (a format-3 store has no assembly tables)."""
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def is_digest(key):
    return isinstance(key, str) and len(key) == 64 and all(c in "0123456789abcdef" for c in key)


def stored(db, key):
    """Whether `key` is a stored execution version of this store (on the effective history)."""
    return is_digest(key) and has_table(db, "assembly") and \
        db.execute("SELECT 1 FROM assembly WHERE digest=?", (key,)).fetchone() is not None


def pin_of(db, task):
    """The digest a task pinned at its start, or None (library task, pre-assembly task, format 3)."""
    if not has_table(db, "task_snapshot"):
        return None
    row = db.execute("SELECT digest FROM task_snapshot WHERE task=?", (task,)).fetchone()
    return row[0] if row else None


def _names(snap):
    out = {}
    for path, member in snap["members"].items():
        f = member.get("file") if isinstance(member, dict) else None
        d = f.get("definition") if isinstance(f, dict) else None
        out[path] = d.get("name") if isinstance(d, dict) else None
    return out


def placements(snap):
    """Every gate of the pin as an actual placement, in the host's install order and numbering
    (assembly.install_gates: process path, then local step id, before then after; declarations -1, -2, ...,
    task placements 0, 1, ...): {n, kind, wrapper, process, holder, step, at, scope, owner, name},
    plus the pinned interval in route order when present. `owner` is the
    invoking process whose step carries the gate; the same wrapper at the same step name in two processes is two
    placements, and every invocation of the owner runs them (task placements only at the top invocation)."""
    names = _names(snap)
    numbers = {"step": count(-1, -1), "task": count()}
    out = []
    for path, sites in sorted(snap["gates"].items()):
        for step, sides in sorted(sites.items()):
            for side in SIDES:
                for g in sides.get(side, ()):
                    placement = {"n": next(numbers[g["scope"]]), "kind": g["wrapper"], "wrapper": g["wrapper"],
                                 "process": g["process"], "holder": g["holder"], "step": step, "at": side,
                                 "scope": g["scope"], "owner": path, "name": names.get(g["process"])}
                    if "interval" in g:
                        placement["interval"] = g["interval"]
                    out.append(placement)
    return out


def summary(db, key):
    """Compact summary of one stored version (cached by its content digest)."""
    got = _SUMMARIES.get(key)
    if got is not None:
        _SUMMARIES.move_to_end(key)
        return got
    snap = assembly.read(db, key)
    names = _names(snap)
    got = {"entry": snap["entry"], "name": names.get(snap["entry"]),
           "members": {p: {"digest": m["digest"], "method": m["method"]} for p, m in sorted(snap["members"].items())},
           "wrapper_processes": list(snap["wrappers"]), "wrappers": placements(snap)}
    _SUMMARIES[key] = got
    while len(_SUMMARIES) > SUMMARY_LIMIT:
        _SUMMARIES.popitem(last=False)
    return got


def publications(db):
    """{commit: {seq, publication, tree}} of the publications on the effective history."""
    return {c: {"seq": s, "publication": c, "tree": t}
            for s, c, t in db.execute("SELECT seq, commit_oid, tree FROM publication ORDER BY seq")}


def series_by_digest(db, key=None):
    """{digest: [{series_id, name, description}]} in the order each series registered that digest (the host's
    snapshot_series(digest) order); attributes as they are now (a rename rewrites no history)."""
    if not has_table(db, "assembly_version"):
        return {}
    q = ("SELECT v.digest, s.series_id, s.name, s.description FROM assembly_version v "
         "JOIN assembly_series s USING(series_id)")
    args = ()
    if key is not None:
        q += " WHERE v.digest=?"
        args = (key,)
    out = {}
    for d, sid, name, desc in db.execute(q + " ORDER BY v.seq", args):
        out.setdefault(d, []).append({"series_id": sid, "name": name, "description": desc})
    return out


RUN_FIELDS = ("id", "label", "state", "exit", "created_seq", "ended_seq", "publication", "publication_seq",
              "tree", "index_digest")


def runs_by_digest(db, key=None):
    """{digest: [task rows in creation order]} of the tasks that pinned each version (task_snapshot)."""
    if not has_table(db, "task_snapshot"):
        return {}
    q = ("SELECT s.digest, " + ", ".join("t." + f for f in RUN_FIELDS) +
         " FROM task_snapshot s JOIN task t ON t.id=s.task")
    args = ()
    if key is not None:
        q += " WHERE s.digest=?"
        args = (key,)
    out = {}
    for r in db.execute(q + " ORDER BY t.created_seq", args):
        out.setdefault(r[0], []).append(dict(zip(RUN_FIELDS, r[1:])))
    return out


def version_order(db):
    ""


    if not has_table(db, "assembly"):
        return []
    if not has_table(db, "task_snapshot"):
        return [(e, d) for d, e in db.execute("SELECT digest, evidence_seq FROM assembly")]
    return [(o, d) for d, o in db.execute(
        "SELECT a.digest, max(a.evidence_seq, coalesce(max(t.created_seq), -1)) FROM assembly a "
        "LEFT JOIN task_snapshot s ON s.digest=a.digest LEFT JOIN task t ON t.id=s.task GROUP BY a.digest")]


# The members of a list of any length, given as one parameter (JSON): a statement takes 32,766 parameters in
# some builds of SQLite, and what is listed here grows with the store.
LISTED = "(SELECT value FROM json_each(?))"


def listed(keys):
    return text(list(keys))


def series_of(db, keys):
    """series_by_digest restricted to `keys` (one query)."""
    keys = list(keys)
    if not keys or not has_table(db, "assembly_version"):
        return {}
    out = {}
    for d, sid, name, desc in db.execute(
            "SELECT v.digest, s.series_id, s.name, s.description FROM assembly_version v "
            f"JOIN assembly_series s USING(series_id) WHERE v.digest IN {LISTED} ORDER BY v.seq", (listed(keys),)):
        out.setdefault(d, []).append({"series_id": sid, "name": name, "description": desc})
    return out


def newest_runs(db, keys):
    """{digest: (run count, newest run row)} for `keys` only (one query; no other run row is read)."""
    keys = list(keys)
    if not keys or not has_table(db, "task_snapshot"):
        return {}
    q = ("SELECT c.d, c.n, " + ", ".join("t." + f for f in RUN_FIELDS) +
         " FROM (SELECT s.digest AS d, count(*) AS n, max(t.created_seq) AS m FROM task_snapshot s "
         f"JOIN task t ON t.id=s.task WHERE s.digest IN {LISTED} GROUP BY s.digest) c "
         "JOIN task_snapshot s ON s.digest=c.d JOIN task t ON t.id=s.task AND t.created_seq=c.m")
    return {r[0]: (r[1], dict(zip(RUN_FIELDS, r[2:]))) for r in db.execute(q, (listed(keys),))}


def assembled_on(db, live, pubs, key=None):
    """{digest: [publication seq, ...]} the effective standalone assembly events were recorded on (one indexed
    range over the `assembly:` stream subjects; never a walk of the whole log)."""
    q = ("SELECT seq, task_id, json_extract(body, '$.publication') FROM event WHERE task_id>=? AND task_id<? "
         "AND kind='assembly_recorded'")
    args = ["assembly:", "assembly;"]
    if key is not None:
        q = ("SELECT seq, task_id, json_extract(body, '$.publication') FROM event WHERE task_id=? "
             "AND kind='assembly_recorded'")
        args = ["assembly:" + key]
    out = {}
    for seq, subject, commit in db.execute(q + " ORDER BY seq", args):
        if live(seq) and commit in pubs:
            out.setdefault(subject[len("assembly:"):], []).append(pubs[commit]["seq"])
    return out


def publications_of(pub_seqs, runs, pubs):
    """The distinct publications one version was assembled or started on, by seq."""
    by_seq = {p["seq"]: p for p in pubs.values()}
    seqs = set(pub_seqs) | {r["publication_seq"] for r in runs if r["publication_seq"] is not None}
    return [by_seq[s] for s in sorted(seqs) if s in by_seq]


def start_form(db, task):
    ""

    row = db.execute("SELECT json_type(body, '$.parameters'), json_extract(body, '$.parameters'), "
                     "json_type(body, '$.wrappers'), json_extract(body, '$.wrappers') FROM event "
                     "WHERE task_id=? AND kind='task_created' ORDER BY seq LIMIT 1", (task,)).fetchone()
    if row is None:
        return None, None
    if row[0] is None:
        return "snapshot", None

    def val(t, v):
        return None if t in (None, "null") else loads(v) if t in ("object", "array") else v
    request = {"parameters": val(row[0], row[1])}      # members by reference, as stored
    if row[2] is not None:
        request["wrappers"] = val(row[2], row[3])
    return "process", request


def _gate_list(gates, path, step, side):
    return ((gates.get(path) or {}).get(step) or {}).get(side) or []


def currency(kernel, key, latest, on):
    """Whether one stored version is the version the host would assemble now: the host's own check of a start
    by digest (the latest effective request of this digest, `_prepare` on the latest publication, digest
    equality). The differences are named per member (file or wrapper digest, executed method) and per gate
    site. What the host cannot assemble now is listed as uncompared with its reason."""
    from .projections import Refused
    from .executor import StartRefused
    db = kernel.db
    snap = assembly.read(db, key)
    out = {"snap": key, "stored": True, "assembled_on": on, "latest": latest,
           "members": sorted(snap["members"]), "differs": [], "uncompared": []}
    if latest is None:
        out["uncompared"].append({"address": None, "why": "no publication in the store"})
        out["current"] = None
        return out
    out["on_latest"] = any(p["seq"] == latest["seq"] for p in on)
    tree = kernel.tree(latest["tree"], db)
    wrapper_paths = set(snap["wrappers"])
    fresh, why = None, None
    try:
        params = assembly.saved_parameters(db, key)
        fresh = kernel._prepare(tree, snap["entry"], params)[0]
    except StartRefused as exc:
        why = exc
        for address, reason in sorted(exc.refusals.items()):
            out["uncompared"].append({"address": address, "why": reason})
    except (Refused, ValueError) as exc:
        why = exc
        out["uncompared"].append({"address": getattr(exc, "path", None) or None,
                                  "why": f"the host does not assemble this version now: {exc}"})
    old = snap["members"]
    if fresh is None:
        # the files can still be compared with the latest publication; the methods cannot
        for p in sorted(old):
            now = tree.subtree.get(p) if p in tree.subtree else None
            if old[p]["digest"] != now:
                out["differs"].append({"address": p, "kind": "wrapper" if p in wrapper_paths else "file",
                                       "pinned": old[p]["digest"], "latest": now})
        out["current"] = False if out["differs"] else None
        out["refused"] = str(why).splitlines()[0] if str(why) else type(why).__name__
        return out
    new = fresh["members"]
    wrapper_paths |= set(fresh["wrappers"])
    for p in sorted(set(old) | set(new)):
        o, n = old.get(p), new.get(p)
        od, nd = (o or {}).get("digest"), (n or {}).get("digest")
        if od != nd:
            out["differs"].append({"address": p, "kind": "wrapper" if p in wrapper_paths else "file",
                                   "pinned": od, "latest": nd})
        if o is not None and n is not None and o["method"] != n["method"]:
            out["differs"].append({"address": p, "kind": "method", "pinned": o["method"], "latest": n["method"]})
    og, ng = snap["gates"], fresh["gates"]
    for p in sorted(set(og) | set(ng)):
        for step in sorted(set(og.get(p) or {}) | set(ng.get(p) or {})):
            for side in SIDES:
                a, b = _gate_list(og, p, step, side), _gate_list(ng, p, step, side)
                if a != b:
                    out["differs"].append({"address": f"{p}#{step}", "kind": "gate", "at": side,
                                           "pinned": a, "latest": b})
    if content_digest(fresh) != key and not out["differs"]:
        out["differs"].append({"address": None, "kind": "version", "pinned": key, "latest": content_digest(fresh)})
    out["current"] = not out["differs"]
    return out
