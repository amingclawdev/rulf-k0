"""Read-only inspection of one new top-level package in an isolated memory trial.

Facts only: no writes, no installs, no runs, no role or business decisions.
The result is meant to be checked again by a separate supervisor contract."""
import hashlib
import re

from . import canonical, dependencies, executor, library, loader, projections, runner, wrappers

GRANT_KEYS = frozenset({"site", "actor", "carrier", "publication", "head", "root",
                        "files", "index", "runtime", "foreign_review"})
TASK_ID = re.compile(r"t[0-9]+-[0-9a-f]{12}")
HEX = re.compile(r"[0-9a-f]{64}")
RESERVED = frozenset({"kernel"})
BAD_GRANT, BAD_STORE, BAD_CARRIER = "bad_grant", "bad_store", "bad_carrier"
BAD_FILES, BAD_TREE, BAD_INDEX = "bad_files", "bad_tree", "bad_index"
BAD_EVIDENCE = "bad_evidence"


def _no(code, message, path=""):
    raise projections.Refused(code, message, path)


def _text(value, where):
    if type(value) is not str or not value.strip():
        _no(BAD_GRANT, f"{where} must be a nonblank string", where)
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        _no(BAD_GRANT, f"{where} contains a lone surrogate", where)
    return value


def _hex(value, where):
    if not HEX.fullmatch(_text(value, where)):
        _no(BAD_GRANT, f"{where} must be a lowercase sha256 hex digest", where)
    return value


def _decode(data, where):
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        _no(BAD_FILES, f"{where} is not valid UTF-8", where)


def _plain(value, code, where):
    copy = dict(value) if type(value) is dict else None
    if copy is None or any(type(key) is not str for key in copy):
        _no(code, f"{where} must be a dict with exact string keys", where)
    return copy


def _findings(errors, root):
    errors = list(errors)
    if errors:
        _no(BAD_TREE, f"{len(errors)} declaration finding(s), first: {errors[0]}", root)


def _check_grant(site, actor, grant, files, foreign_review):
    if set(grant) != GRANT_KEYS:
        _no(BAD_GRANT, "grant must have exactly the granted keys", "grant")
    for key in ("site", "actor", "carrier", "root", "runtime"):
        _text(grant[key], f"grant/{key}")
    if _text(site, "site") != grant["site"]:
        _no(BAD_GRANT, "site does not match the grant", "site")
    if not wrappers.ACTOR.fullmatch(_text(actor, "actor")) or actor != grant["actor"]:
        _no(BAD_GRANT, "actor is not a named actor matching the grant", "actor")
    if not TASK_ID.fullmatch(grant["carrier"]):
        _no(BAD_GRANT, "carrier must be a task id", "grant/carrier")
    for key in ("publication", "head"):
        if grant[key] is not None:
            _text(grant[key], f"grant/{key}")
    if grant["runtime"] != runner.INTERPRETER:
        _no(BAD_GRANT, "runtime does not match the kernel interpreter", "grant/runtime")
    _hex(grant["index"], "grant/index")
    _hex(grant["foreign_review"], "grant/foreign_review")
    if type(foreign_review) is not bytes or not foreign_review.strip():
        _no(BAD_EVIDENCE, "foreign review must be nonempty bytes", "foreign_review")
    if hashlib.sha256(foreign_review).hexdigest() != grant["foreign_review"]:
        _no(BAD_EVIDENCE, "foreign review digest does not match the grant", "foreign_review")
    root = grant["root"]
    if not loader.valid_id(root) or root in RESERVED:
        _no(BAD_GRANT, "root is not a valid, unreserved id", "grant/root")
    want = grant["files"]
    if set(want) != set(files):
        _no(BAD_FILES, "files must exactly match the granted paths", "files")
    for path in sorted(files):
        _hex(want[path], f"grant/files/{path}")
        parts = path.split("/")
        name = parts[-1]
        if (parts[0] != root or len(parts) < 2
                or loader.I18N_DIR in parts or loader.path_error(path) is not None
                or not (name == loader.DECLARATION_FILE or name.endswith(loader.PROCESS_SUFFIX)
                        or name.endswith(loader.RULE_SUFFIX))):
            _no(BAD_FILES, f"{path} is not an accepted declaration path under {root}", path)
        data = files[path]
        if type(data) is not bytes or hashlib.sha256(data).hexdigest() != want[path]:
            _no(BAD_FILES, f"{path} does not match its granted digest", path)
        text = _decode(data, path)
        projections.check_file_text(path, text)
        canonical.canonical_bytes(canonical.loads(text))
    if f"{root}/{loader.DECLARATION_FILE}" not in files:
        _no(BAD_FILES, "the root protocol.json is missing", root)


def _candidate(k, grant):
    carrier = grant["carrier"]
    task = projections.task_row(k.db, carrier)
    if task["state"] != "library" or task["process"] is not None:
        _no(BAD_CARRIER, "carrier is not a library task", carrier)
    branch = k.db.execute("SELECT oid, base, tree FROM branch WHERE task=?", (carrier,)).fetchone()
    head, base, tree = ((branch[0], branch[1], branch[2]) if branch is not None
                        else (task["publication"], task["publication"], task["tree"]))
    pub = library.current(k.db)
    pub_commit = pub["commit_oid"] if pub is not None else None
    if (grant["head"] != head or grant["publication"] != pub_commit or base != pub_commit
            or head != pub_commit or (pub is not None and tree != pub["tree"])):
        _no(BAD_CARRIER, "carrier is not the unchanged clean publication candidate", carrier)
    if projections.open_runs(k.db, carrier):
        _no(BAD_CARRIER, "carrier has open runs", carrier)
    return library.files(k.db, tree)


def _inspect(k, site, actor, grant, files, foreign_review):
    grant = _plain(grant, BAD_GRANT, "grant")
    if "files" in grant:
        grant["files"] = _plain(grant["files"], BAD_FILES, "grant/files")
    files = _plain(files, BAD_FILES, "files")
    _check_grant(site, actor, grant, files, foreign_review)
    if (str(k.store.path) != ":memory:" or k.store.repo is not None) \
            and not (k.store.repo is not None and k.store.disk_owner()):
        _no(BAD_STORE, "only an isolated memory store or an active disk owner may be inspected")
    if k.db.in_transaction:
        _no(BAD_STORE, "inspection cannot run inside an open transaction")
    with k.store.snapshot():
        return _examine(k, grant, files)


def _read_index(k, tree, digest):
    from . import index
    from .kernel import SUPPORTED, runnable
    if k.index_path is None or k.host_dir is None:
        _no(BAD_INDEX, "the kernel has no host index", "grant/index")
    failure = None
    try:
        here = k.host_dir.resolve()
        with index.open_inside(str(here), str(here / "index.json")) as f:
            raw = f.read(index.READ_LIMIT + 1)
    except projections.Refused:
        raise
    except (OSError, index.LinkInPath) as exc:
        failure = f"index unreadable: {exc}"
    if failure is not None:
        _no(BAD_INDEX, failure, "grant/index")
    if type(raw) is not bytes or len(raw) > index.READ_LIMIT:
        _no(BAD_INDEX, "index larger than its read limit", "grant/index")
    if hashlib.sha256(raw).hexdigest() != digest:
        _no(BAD_INDEX, "index bytes do not match the granted digest", "grant/index")
    try:
        parsed = canonical.loads(raw.decode("utf-8"), canonical.MAX_DEPTH)
        if type(parsed) is dict:
            canonical.canonical_bytes(parsed)
    except projections.Refused:
        raise
    except (ValueError, UnicodeError, TypeError, RecursionError):
        parsed = None
    if (type(parsed) is not dict or type(parsed.get("format")) is not int
            or parsed["format"] != index.INDEX_FORMAT):
        _no(BAD_INDEX, f"index is not UTF-8 JSON with integer format {index.INDEX_FORMAT}",
            "grant/index")
    return index.read_index(str(k.index_path), tree, data=raw, supported=SUPPORTED,
                            runnable=runnable)


def _examine(k, grant, files):
    existing = _candidate(k, grant)
    root = grant["root"]
    if any(p == root or p.startswith(root + "/") for p in existing):
        _no(BAD_TREE, f"root {root} already exists", root)
    tree = loader.load_files({**existing, **files}, strict=True)
    _findings(list(tree.errors) + [w for w in tree.warnings if w.code in loader.UNPUBLISHABLE], root)
    _findings(dependencies.cited_errors(k.db, dependencies.sources(tree)), root)
    members = []
    for path in sorted(files):
        if path.endswith("/" + loader.DECLARATION_FILE):
            ok = path[:-len(loader.DECLARATION_FILE) - 1] in tree.protocols
        else:
            ok = path in tree.processes or path in tree.rules
            members.append(path)
        if not ok:
            _no(BAD_TREE, f"{path} does not load as a declaration", path)
    if not members:
        _no(BAD_TREE, "the package has no process or rule", root)
    report = _read_index(k, tree, grant["index"])
    if not report.ok or report.digest != grant["index"]:
        _no(BAD_INDEX, "local index is not clean or does not match the grant", "grant/index")
    for path in members:
        pos = report.line(path)
        if pos is None or not report.is_usable(path):
            _no(BAD_INDEX, f"{path} has no usable index row", path)
        entry = report.entries[pos]
        if "native" in entry:
            _no(BAD_INDEX, f"{path} declares a native entry", path)
        arts = report.artifacts or {}
        if path in tree.rules:
            method = arts.get((pos, "method"))
            if type(method) is not bytes or not method.strip():
                _no(BAD_INDEX, f"{path} has no verified method bytes", path)
        raw = arts.get((pos, "cases"))
        if type(raw) is not bytes or not raw.strip():
            _no(BAD_INDEX, f"{path} has no verified cases", path)
        cases = executor.read_cases(_decode(raw, path), path)
        canonical.canonical_bytes(cases)
        executor.check_case_shapes(cases, tree, path)
        ids = [c["id"] for c in cases]
        if any(not i.strip() for i in ids) or len(set(ids)) != len(ids):
            _no(BAD_INDEX, f"{path} case ids must be nonempty and distinct", path)
    return {"status": "inspected", "grant": canonical.digest(grant), "members": members,
            "files": dict(sorted(grant["files"].items())), "index": grant["index"],
            "foreign_review": grant["foreign_review"], "requires_local_review": True,
            "requires_local_verification": True, "business_ready": False}


def inspect_package(k, *, site, actor, grant, files, foreign_review):
    try:
        return _inspect(k, site, actor, grant, files, foreign_review)
    except (projections.UnknownTask, projections.Malformed) as exc:
        raise projections.Refused(BAD_CARRIER, str(exc), "grant/carrier") from None
    except UnicodeError:
        raise projections.Refused(BAD_FILES, "text contains malformed Unicode", "files") from None
