""




import hashlib
import json

from . import gitlib, library
from .canonical import canonical_bytes, loads
from .loader import path_error

THRESHOLD = 1024
FIELDS = {"task_created": "inputs", "checkpoint_issued": "inputs", "step_output": "outputs"}


class Finding(ValueError):
    def __init__(self, *lines):
        super().__init__("\n".join(lines))
        self.lines = list(lines)
        self.code, _, self.path = lines[0].partition(" ")


def _check(name, raw, kind):
    if raw is None:
        raise Finding(f"absent_name {name}")
    if not isinstance(raw, bytes) or hashlib.sha256(raw).hexdigest() != name or not raw.startswith(
            kind + b" "):
        raise Finding(f"wrong_hash {name}")
    return raw


def _keep(data, lookup, added):
    name, raw = gitlib.object_id("blob", data)
    held = lookup(name)
    if held is None:
        added[name] = raw
    elif held != raw:
        raise Finding(f"wrong_hash {name}")
    return name


def _read(name, lookup):
    raw = _check(name, lookup(name), b"blob")
    return loads(gitlib.content(raw))


def _file(value, source):
    if not isinstance(value, dict):
        return None
    files, missing = source["files"], set(source["absent"])
    paths, absent = [], []
    for path in sorted(value):
        if path in files:
            if files[path] is not value[path] and (
                    canonical_bytes(files[path]) != canonical_bytes(value[path])):
                return None
            paths.append(path)
        elif path in missing and value[path] is None:
            absent.append(path)
        else:
            return None
    return {"kind": "file", "tree": source["tree"], "paths": paths, "absent": absent}


def _record(value, threshold, sources, lookup, added):
    for source in sources:
        proof = _file(value, source)
        if proof is not None:
            return proof
    data = canonical_bytes(value)
    if len(data) < threshold:
        return {"kind": "inline", "inline": {"json": value}}
    return {"kind": "value", "name": _keep(data, lookup, added)}


def _resolve(ref, lookup, trees):
    if ref["kind"] == "inline":
        return ref["inline"]["json"]
    if ref["kind"] == "value":
        return _read(ref["name"], lookup)
    if ref["kind"] != "file":
        raise Finding("invalid_reference kind")
    tree = ref["tree"]
    files = trees.get(tree, {})
    missing = [f"missing_path {tree} {p}" for p in ref["paths"] if p not in files]
    if missing:
        raise Finding(*missing)
    return {**{p: files[p] for p in ref["paths"]}, **dict.fromkeys(ref["absent"])}


# Pure port adapters. Look up only the requested name, even for a large held map.
def _held(inputs):
    def lookup(name):
        if name in inputs["held"]:
            return gitlib.object_id("blob", inputs["held"][name].encode())[1]
        return None
    return lookup


def _writing(inputs, operation):
    added = {}
    try:
        result = operation(inputs["value"]["json"], _held(inputs), added)
    except Finding as exc:
        return {"findings": exc.lines, "added": {}}
    return dict(result, added={n: gitlib.content(b).decode() for n, b in added.items()},
                findings=[])


def keep_value(inputs):
    return _writing(inputs, lambda v, get, added: {"name": _keep(canonical_bytes(v), get, added)})


def record_step_value(inputs):
    sources = [inputs["source"]] if "source" in inputs else []
    return _writing(inputs, lambda v, get, added: _record(v, inputs["threshold"], sources,
                                                          get, added))


def read_value(inputs):
    return resolve_step_value(dict(inputs, kind="value", trees={}))


def resolve_step_value(inputs):
    try:
        value = _resolve(inputs, _held(inputs), inputs["trees"])
    except Finding as exc:
        return {"findings": exc.lines}
    return {"findings": [], "value": {"json": value}}


# SQLite boundary. Batch by tree level, never by file or by Git process.
def _objects(db, names):
    if not names:
        return {}
    return dict(db.execute("SELECT oid, raw FROM object WHERE oid IN "
                           "(SELECT value FROM json_each(?))", (json.dumps(sorted(names)),)))


def _files(db, selections, *, resolving=False, json_only=False):
    """{tree: {path: value}} for the requested paths that exist.

    Shared directory prefixes and shared blobs are fetched once per level.
    An absent entry in a tree differs from a missing object in the store.
    """
    out = {tree: {} for tree in selections}
    level = [(tree, tree, path, path.split("/")) for tree, paths in selections.items()
             for path in paths]
    files = []
    while level:
        ids = {oid for _, oid, _, _ in level}
        raw = _objects(db, ids)
        dirs = {oid: gitlib.parse_tree(_check(oid, raw.get(oid), b"tree"))
                for oid in ids if not resolving or oid in raw}
        following = []
        for tree, oid, path, parts in level:
            entry = dirs.get(oid, {}).get(parts[0])
            if entry is None:
                continue
            mode, child = entry
            if len(parts) == 1 and mode == library.FILE:
                files.append((tree, path, child))
            elif len(parts) > 1 and mode == library.DIR:
                following.append((tree, child, path, parts[1:]))
        level = following
    ids = {oid for _, _, oid in files}
    raw = _objects(db, ids)
    parsed = {}
    for oid in sorted(ids):
        if resolving and oid not in raw:
            continue  # _resolve reports every missing path in recorded order
        data = gitlib.content(_check(oid, raw.get(oid), b"blob"))
        try:
            parsed[oid] = loads(data)
        except ValueError:
            if not json_only:
                parsed[oid] = data.decode("utf-8", "replace")
    for tree, path, oid in files:
        if oid in parsed and (not json_only or parsed[oid] is not None):
            out[tree][path] = parsed[oid]
    return out


def selection(db, tree, paths, *, json_only=False):
    """A direct carrier read supplies both the logical map and its evidence."""
    files = _files(db, {tree: paths}, json_only=json_only)[tree]
    absent = [] if json_only else sorted(set(paths) - files.keys())
    return {"tree": tree, "files": files, "absent": absent}


def resolve(db, record):
    """Objects are literal records (including every format-2 record).
    Only a pair of disjoint port maps carries references."""
    if not isinstance(record, list):
        return record
    if len(record) != 2 or not all(isinstance(m, dict) for m in record) or (
            record[0].keys() & record[1].keys()):
        raise Finding("invalid_reference ports")
    inline, refs = record
    blobs, selections = set(), {}
    for ref in refs.values():
        if ref["kind"] == "value":
            blobs.add(ref["name"])
        elif ref["kind"] == "file":
            selections.setdefault(ref["tree"], set()).update(ref["paths"])
        else:
            raise Finding("invalid_reference kind")
    held = _objects(db, blobs)
    trees = _files(db, selections, resolving=True)
    values = dict(inline)
    for port, ref in refs.items():
        values[port] = _resolve(ref, held.get, trees)
    return dict(sorted(values.items()))


def _known(db, event, ports):
    """Fixed order for the trees known in this invocation. Never scan history."""
    if event["kind"] == "task_created":
        created = event["body"]
    else:
        raw = db.execute("SELECT body FROM event WHERE seq=(SELECT created_seq FROM task "
                         "WHERE id=?)", (event["task_id"],)).fetchone()[0]
        created = loads(raw)
    carrier = created.get("carrier") or {}
    read_at = ports.get("read_at")
    heads = [h for h in (read_at, carrier.get("head")) if isinstance(h, str) and len(h) == 64]
    raw = _objects(db, heads)

    def commit_tree(head):
        obj = raw.get(head) if isinstance(head, str) else None
        if isinstance(obj, bytes) and obj.startswith(b"commit "):
            return gitlib.commit_tree(_check(head, obj, b"commit"))
        return None

    current = None
    if carrier:
        row = db.execute("SELECT coalesce(b.tree,t.tree) FROM task t LEFT JOIN branch b "
                         "ON t.id=b.task WHERE t.id=?", (carrier["task"],)).fetchone()
        if row:
            current = row[0]
    return list(dict.fromkeys(t for t in (commit_tree(read_at), current,
                                          commit_tree(carrier.get("head")), created["tree"]) if t))


def roots(record):
    """Names required even if this event later loses effect."""
    if isinstance(record, list):
        for ref in record[1].values():
            if ref["kind"] == "file":
                yield ref["tree"], "tree"
            else:
                yield ref["name"], "blob"


def export_ref(oid, kind):
    group = "values" if kind == "blob" else "trees"
    return f"refs/rf-kernel/{group}/{oid}"


def index_roots(db, record, ctx):
    for oid, kind in roots(record):
        if db.execute("INSERT OR IGNORE INTO value_ref VALUES (?,?)", (oid, kind)).rowcount:
            ctx.move(export_ref(oid, kind), None, oid)


def record(db, event, ports, ctx, origins, held=()):
    """Record immediate ports only. Reuse evidence from resolved sources,
    even when a callee renames a port or the carrier has moved. The ports `held`, which
    carry members, are recorded by reference whatever their size."""
    inline, refs, added = {}, {}, {}
    known = None

    def sources(port, value):
        nonlocal known
        if not isinstance(value, dict):
            return
        origin = origins.get(port)
        if origin is not None:
            yield origin
        if not value and port not in ("library", "files", "read_back"):
            return
        if any(path_error(p) is not None for p in value):
            return
        if known is None:
            known = _known(db, event, ports)
        for tree in known:
            yield selection(db, tree, value)

    def lookup(name):
        if name in added:
            return added[name]
        row = db.execute("SELECT raw FROM object WHERE oid=?", (name,)).fetchone()
        if row is None and db.execute("SELECT 1 FROM value_ref WHERE oid=?", (name,)).fetchone():
            raise Finding(f"absent_name {name}")  # never repair a prior reference on reuse
        return row[0] if row else None

    for port, value in ports.items():
        ref = _record(value, 0 if port in held else THRESHOLD, sources(port, value), lookup, added)
        if ref["kind"] == "inline":
            inline[port] = value
        else:
            refs[port] = ref
    # A selection with no present paths requires no lookups on delivery.
    # Check its root here even for an empty or forwarded selection.
    empty = {ref["tree"] for ref in refs.values() if ref["kind"] == "file" and not ref["paths"]}
    trees = _objects(db, empty)
    for tree in sorted(empty):
        _check(tree, trees.get(tree), b"tree")
    if added:
        library.store_objects(db, added)
        ctx.objects.update(added)
        ctx.value_blobs.update(added)
    return [inline, refs] if refs else inline


def event_roots(kind, body):
    field = FIELDS.get(kind)
    return roots(body.get(field)) if field else ()


def retained(db, required):
    """Physical history owns the value blobs and the complete file trees.
    Check hashes at the source before a reset or a replay into another DB.
    Visit shared subtrees once, including those reachable only before rollback.
    """
    objects = {}
    level = dict(required)
    while level:
        raw = _objects(db, level)
        following = {}
        for oid, kind in sorted(level.items()):
            data = _check(oid, raw.get(oid), kind.encode())
            objects[oid] = data
            if kind == "tree":
                for mode, child in gitlib.parse_tree(data).values():
                    if child not in objects:
                        following[child] = "tree" if mode == library.DIR else "blob"
        level = following
    return objects
