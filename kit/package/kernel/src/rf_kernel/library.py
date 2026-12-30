""







import sqlite3

from . import gitlib
from .canonical import canonical_bytes, digest, loads
from .loader import PROCESS_SUFFIX, RULE_SUFFIX, valid_id, visible

DECLARATION = "protocol.json"


class NotAFile(ValueError):
    ""

DIR, FILE = b"40000", b"100644"


class Counter:
    """Objects read from and written to the store by library operations."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.trees_read = self.files_read = self.objects_written = self.lookups = 0


COUNT = Counter()


def get(db, oid, kind=None):
    row = db.execute("SELECT raw FROM object WHERE oid=?", (oid,)).fetchone()
    raw = row[0] if row else None
    gitlib.verify_raw(oid, raw, kind)
    return raw


def read_tree(db, oid):
    COUNT.trees_read += 1
    return gitlib.parse_tree(get(db, oid, "tree")) if oid else {}


def read_file(db, oid):
    COUNT.files_read += 1
    return gitlib.content(get(db, oid, "blob"))


def store_objects(db, objects):
    for oid, raw in objects.items():
        try:
            inserted = db.execute("INSERT OR IGNORE INTO object VALUES (?, ?)",
                                  (oid, raw)).rowcount
        except sqlite3.IntegrityError as exc:
            if str(exc) != "missing physical source object":
                raise
            raise gitlib.ObjectError(f"absent_name {oid}") from None
        if inserted:
            COUNT.objects_written += 1
        else:
            row = db.execute("SELECT raw FROM object WHERE oid=?", (oid,)).fetchone()
            if row[0] != raw:
                raise gitlib.ObjectError(f"wrong_hash {oid}")






DIR_KIND = "dir"


def kind_of(name):
    """The kind a file named `name` is read as, or None."""
    if not visible(name):
        return None
    for suffix, kind in ((PROCESS_SUFFIX, "process"), (RULE_SUFFIX, "rule")):
        if name.endswith(suffix) and valid_id(name[:-len(suffix)]):
            return kind
    return None


def cached(db, oid, kind=DIR_KIND):
    row = db.execute("SELECT digest FROM subtree WHERE oid=? AND kind=?", (oid, kind)).fetchone()
    return None if row is None else row[0]


def cached_info(db, oid, kind=DIR_KIND):
    """(digest, own, parts) cached for a blob or directory read as `kind`, or None."""
    COUNT.lookups += 1
    row = db.execute("SELECT digest, own, parts FROM subtree WHERE oid=? AND kind=?",
                     (oid, kind)).fetchone()
    if row is None:
        return None
    return row[0], row[1], None if row[2] is None else loads(row[2])


def _remember(db, oid, kind, info):
    if kind is None:
        return
    d, own, parts = info
    db.execute("INSERT OR IGNORE INTO subtree VALUES (?, ?, ?, ?, ?)",
               (oid, kind, d, own, None if parts is None else canonical_bytes(parts).decode()))


def _parse(data):
    try:
        value = loads(data)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


# -- digests (the same values as loader.Tree.subtree) -----------------------

NONE = (None, None, None)


def step_digests(obj):
    """[(step id, digest)] for the steps the loader keeps."""
    out, seen = [], set()
    steps = obj.get("steps", [])
    for entry in steps if isinstance(steps, list) else []:
        if not isinstance(entry, dict):
            continue
        sid = entry.get("id")
        if not isinstance(sid, str) or not sid or sid in seen:
            continue
        seen.add(sid)
        out.append((sid, digest(entry)))
    return out


def process_own(obj):
    steps = obj.get("steps", [])
    head = {k: v for k, v in obj.items() if k != "steps"}
    if "steps" in obj and isinstance(steps, list):
        head["steps"] = [e.get("id") if isinstance(e, dict) else None for e in steps]
    else:
        head["steps"] = {"not_a_list": steps} if "steps" in obj else {"absent": True}
    return digest(head)


def process_info(own, steps):
    return digest({"own": own, "steps": steps}), own, steps


def file_info(name, data):
    """(subtree digest, own digest, parts) of a process or rule file."""
    obj = _parse(data)
    kind = kind_of(name)
    if obj is None or kind is None:
        return NONE
    if kind == "process":
        if not isinstance(obj.get("definition"), dict):
            return NONE
        return process_info(process_own(obj), [[i, d] for i, d in step_digests(obj)])
    d = digest(obj)
    return d, d, None


def file_subtree(name, data):
    return file_info(name, data)[0]


def _members(decl, key):
    v = decl.get(key, [])
    if not isinstance(v, list):
        return []

    return list(dict.fromkeys(x for x in v if valid_id(x)))


_KINDS = (("protocols", "", DIR), ("processes", PROCESS_SUFFIX, FILE), ("rules", RULE_SUFFIX, FILE))
_CACHE_KIND = {"protocols": DIR_KIND, "processes": "process", "rules": "rule"}


def _protocol(own, lists, members):
    return (digest({"own": own, "members": members}), own,
            {"lists": lists, "members": members})


def protocol_full(db, entries, decl_data):
    """Every member's cached digest is looked up (a declaration changed)."""
    decl = _parse(decl_data) if decl_data is not None else None
    if decl is None:
        return NONE
    lists = {key: _members(decl, key) for key, _, _ in _KINDS}
    members = {"protocols": {}, "processes": {}, "rules": {}}
    for key, suffix, kind in _KINDS:
        for m in lists[key]:
            entry = entries.get(m + suffix)
            if entry is None or entry[0] != kind:
                continue
            info = cached_info(db, entry[1], _CACHE_KIND[key])
            if info is not None and info[0] is not None:
                members[key][m] = info[0]
    return _protocol(digest(decl), lists, members)


def protocol_update(old, child, mode, child_digest):
    """The protocol's digest with one member's digest replaced (no lookups)."""
    _, own, parts = old
    lists, members = parts["lists"], {k: dict(v) for k, v in parts["members"].items()}
    for key, suffix, kind in _KINDS:
        if mode == kind and child.endswith(suffix):
            m = child[:len(child) - len(suffix)] if suffix else child
            if m in lists[key]:
                if child_digest is None:
                    members[key].pop(m, None)
                else:
                    members[key][m] = child_digest
    return _protocol(own, lists, members)


# -- write ------------------------------------------------------------------

def write(db, base_tree, path, data, leaf=None, *, remove_dir=False):
    ""







    parts = path.split("/")
    if len(parts) < (1 if remove_dir else 2) or any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"Bad library path {path!r}")
    levels, oids, oid = [], [], base_tree
    for depth, name in enumerate(parts[:-1]):
        oids.append(oid)
        entries = read_tree(db, oid)
        levels.append(entries)
        nxt = entries.get(name)
        if nxt is not None and nxt[0] != DIR:
            raise ValueError(f"Not a directory: {'/'.join(parts[:depth + 1])}")
        oid = nxt[1] if nxt else None
    oids.append(oid)
    levels.append(read_tree(db, oid))
    objects, digests = {}, {}
    leaf_name = parts[-1]
    if remove_dir:
        if data is not None or levels[-1].get(leaf_name, (None,))[0] != DIR:
            raise ValueError(f"{path} is no directory to remove")
    elif levels[-1].get(leaf_name, (None,))[0] == DIR:
        raise NotAFile(f"{path} is a directory, not a file")
    child, child_digest = None, None
    if data is not None:
        child = (FILE, gitlib.put(objects, "blob", data))
        info = leaf if leaf is not None else file_info(leaf_name, data)
        _remember(db, child[1], kind_of(leaf_name), info)
        child_digest = info[0]
    for depth in range(len(parts) - 1, -1, -1):
        entries = dict(levels[depth])
        name = parts[depth]
        if child is None:
            entries.pop(name, None)
        else:
            entries[name] = child
        dirpath = "/".join(parts[:depth])
        if not entries and depth > 0:
            child, child_digest = None, None
            continue
        tree = gitlib.put(objects, "tree", gitlib.tree_data(entries))
        info = NONE
        if depth > 0:
            old = cached_info(db, oids[depth]) if oids[depth] else None
            if name == DECLARATION and depth == len(parts) - 1:
                info = protocol_full(db, entries, data)
            elif old is not None and old[2] is not None and "lists" in old[2]:
                if DECLARATION in entries:
                    get(db, entries[DECLARATION][1], "blob")
                mode = child[0] if child else levels[depth].get(name, (None,))[0]
                info = protocol_update(old, name, mode, child_digest)
            elif DECLARATION in entries:
                info = protocol_full(db, entries, read_file(db, entries[DECLARATION][1]))
            _remember(db, tree, DIR_KIND, info)
            digests[dirpath] = info[0]
        child, child_digest = (DIR, tree), info[0]
    store_objects(db, objects)
    return child[1], objects, digests


def tree_at(db, tree, path):
    """Object id at `path` below `tree` (None if absent)."""
    oid = tree
    for name in path.split("/"):
        entry = read_tree(db, oid).get(name)
        if entry is None:
            return None
        oid = entry[1]
    return oid


def check_files(db, tree, paths):
    """Verify the primary files a cached declaration read depends on."""
    directories, files = {}, set()

    def file(entry, parent, path):
        if entry is None:
            raise gitlib.ObjectError(f"missing_path {parent} {path}")
        mode, oid = entry
        if mode != FILE:
            raise gitlib.ObjectError(f"wrong_kind {oid} (expected file at {path})")
        if oid not in files:
            get(db, oid, "blob")
            files.add(oid)

    def directory(oid):
        if oid not in directories:
            entries = read_tree(db, oid)
            if DECLARATION in entries:
                file(entries[DECLARATION], oid, DECLARATION)
            directories[oid] = entries
        return directories[oid]

    for path in sorted(set(paths)):
        *dirs, name = path.split("/")
        oid = tree
        for part in dirs:
            entry = directory(oid).get(part)
            if entry is None:
                raise gitlib.ObjectError(f"missing_path {oid} {path}")
            mode, oid = entry
            if mode != DIR:
                raise gitlib.ObjectError(f"wrong_kind {oid} (expected directory at {path})")
        file(directory(oid).get(name), oid, path)


def files(db, tree, prefix="", *, names=None):
    ""

    out, todo = {}, [(tree, prefix)]
    while todo:
        oid, at = todo.pop()
        if names is not None and oid is not None:
            names[oid] = "tree"
        for name, (mode, child) in read_tree(db, oid).items():
            p = f"{at}{name}"
            if mode == DIR:
                todo.append((child, p + "/"))
            else:
                out[p] = read_file(db, child)
                if names is not None:
                    names[child] = "blob"
    return dict(sorted(out.items()))


def check_objects(db, names, checked):
    """Check a loaded tree's source objects in the caller's SQLite snapshot."""
    pending = [oid for oid, kind in names.items() if (oid, kind) not in checked]
    for start in range(0, len(pending), 256):
        ids = pending[start:start + 256]
        placeholders = ",".join("?" for _ in ids)
        objects = dict(db.execute(f"SELECT oid, raw FROM object WHERE oid IN ({placeholders})",
                                  ids))
        for oid in ids:
            gitlib.verify_raw(oid, objects.get(oid), names[oid])
            checked.add((oid, names[oid]))


def all_objects(db, tree, out=None):
    ""
    out = {} if out is None else out
    todo = [tree]
    while todo:
        oid = todo.pop()
        if oid in out:
            continue
        out[oid] = get(db, oid, "tree")
        for mode, child in gitlib.parse_tree(out[oid]).values():
            if mode == DIR:
                todo.append(child)
            else:
                out[child] = get(db, child, "blob")
    return out


def current(db):
    """The latest publication row, or None."""
    return db.execute("SELECT * FROM publication ORDER BY seq DESC LIMIT 1").fetchone()


def empty_tree():
    return gitlib.object_id("tree", gitlib.tree_data({}))
