"""Read-only preflight and locked rebinding for an explicitly scoped upgrade."""

import hashlib
import os
import re
import sqlite3
import stat
import struct
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from . import assessment, canonical, installation, schema, store

_CATALOG = "rf-kernel-transition-catalog/1"
_SCOPE = "rf-kernel-transition-scope/1"
_ACQUISITION = "rf-kernel-scratch-acquisition/1"
_REVIEW = "rf-kernel-transition-review/1"
_CUSTODY = "rf-kernel-writer-custody/1"
_PERIOD = "rf-kernel-writing-period/1"
_BASIS = "rf-kernel-transition-basis/1"
_CONFIRMATION = "rf-kernel-transition-confirmation/1"
_TERMS = frozenset("compatibility.release." + suffix for suffix in
                   ("history", "identity", "write-admission", "carrier", "rehearsal", "sqlite"))
_DIGEST = re.compile("[0-9a-f]{64}")
_NAME = re.compile("[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
_MAX_RECORD = 8 << 20


class Refusal(ValueError):
    """The controlled transition could not be admitted."""

    def __init__(self, message, *, evidence=None):
        super().__init__(message)
        self.evidence = evidence


@dataclass(frozen=True)
class Prepared:
    path: Path
    words: Path | None
    scope: str
    transition_bytes: bytes
    assessment_run: assessment.AssessmentRun
    evidence: dict = field(repr=False, compare=False)
    locked_evidence: list = field(default_factory=list, repr=False, compare=False)


@dataclass(frozen=True)
class LockedTransition:
    effect: str
    source_format: int
    tip: tuple[int, str]
    target: installation.InstalledProfile


@dataclass(frozen=True)
class _FileAccess:
    mode: str
    identity: tuple


def _require(condition, detail):
    if not condition:
        raise Refusal(detail)


def _fields(record, required, optional=()):
    required = set(required.split())
    _require(type(record) is dict and required <= record.keys() <= required.union(optional),
             f"Malformed deployment record (requires {', '.join(sorted(required))})")
    return record


def _original(record, schema_name, required, optional=()):
    _fields(record, "schema " + required, optional)
    _require(record["schema"] == schema_name, f"Expected {schema_name}")
    return record


def _digest(value):
    _require(type(value) is str and _DIGEST.fullmatch(value), "Malformed evidence digest")
    return value


def _name(value):
    _require(type(value) is str and _NAME.fullmatch(value), "Malformed deployment identifier")
    return value


def _natural(value):
    _require(type(value) is int and 0 <= value <= (1 << 53) - 1, "Expected a nonnegative integer")
    return value


def _file_id(value):
    _require(type(value) is list and len(value) == 2, "Malformed file identity")
    return tuple(map(_natural, value))


def _tip_record(seq, event_hash):
    return {"seq": _natural(seq), "hash": _digest(event_hash)}


def _tip_value(value):
    _fields(value, "seq hash")
    return _tip_record(value["seq"], value["hash"])


def _id(info):
    return info.st_dev, info.st_ino


def _stamp(info):
    return (*_id(info), info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _absolute(value):
    _require(type(value) is str, "Expected a deployed absolute path")
    path = Path(value)
    _require(path.is_absolute() and str(path) == value and path.resolve(strict=True) == path,
             f"Unsafe deployed path {value}")
    return path


def _regular(path):
    info = path.lstat()
    _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and path.resolve() == path,
             f"Expected a regular, unaliased file at {path}")
    return info


def _optional_file(path):
    try:
        return _regular(path)
    except FileNotFoundError:
        return None


def _check_wal_index(path, wal, shm):
    """Refuse incomplete or stale WAL indexes before handing them to SQLite."""
    with Path(str(path) + "-shm").open("rb") as stream:
        index = stream.read(96)
        _require(_id(os.fstat(stream.fileno())) == _id(shm), "SQLite shared memory was replaced")
    _require(len(index) == 96 and index[:48] == index[48:] and index[12] == 1,
             "SQLite WAL index needs initialization or recovery")
    version, _, _, _, _, page_size, frames, pages = struct.unpack("=IIIBBHII", index[:24])
    page_size = 65536 if page_size == 1 else page_size
    _require(version == 3007000 and 512 <= page_size <= 65536
             and page_size & (page_size - 1) == 0 and frames > 0 and pages > 0,
             "SQLite WAL index has no usable commit")
    words = struct.unpack("=10I", index[:40])
    first, second = 0, 0
    for at in range(0, len(words), 2):
        first = (first + words[at] + second) & 0xffffffff
        second = (second + words[at + 1] + first) & 0xffffffff
    _require((first, second) == struct.unpack("=II", index[40:48]),
             "SQLite WAL index header checksum differs")

    frame_size = 24 + page_size
    with Path(str(path) + "-wal").open("rb") as stream:
        header = stream.read(32)
        _require(len(header) == 32 and _stamp(os.fstat(stream.fileno())) == _stamp(wal),
                 "SQLite WAL was replaced")
        magic, wal_version, wal_pagesize = struct.unpack(">III", header[:12])
        _require(magic in (0x377f0682, 0x377f0683) and wal_version == version
                 and wal_pagesize == page_size and header[16:24] == index[32:40]
                 and wal.st_size >= 32 + frames * frame_size,
                 "SQLite WAL and its existing index disagree")
        stream.seek(32 + (frames - 1) * frame_size)
        commit = stream.read(24)
        stream.seek(32 + frames * frame_size)
        next_frame = stream.read(24)
    _require(len(commit) == 24 and commit[8:16] == header[16:24]
             and int.from_bytes(commit[4:8], "big") == pages
             and struct.unpack(">II", commit[16:24]) == struct.unpack("=II", index[24:32]),
             "SQLite WAL index does not name an existing committed frame")
    _require(not next_frame or len(next_frame) == 24 and next_frame[8:16] != header[16:24],
             "SQLite WAL contains frames beyond the verified index")


def _source_access(path, *, writable=False, standalone=None):
    """Inspect the main file and named sidecars before any SQLite open."""
    main = _regular(path)
    _require(main.st_size > 0, f"{path} is an empty file, not a store; nothing to upgrade")
    with path.open("rb") as stream:
        header = stream.read(100)
        _require(_stamp(main) == _stamp(os.fstat(stream.fileno())), "SQLite source file replaced")
    _require(len(header) == 100 and header[:16] == b"SQLite format 3\0",
             f"{path} is not an SQLite database")
    wal, shm, journal = (_optional_file(Path(str(path) + suffix))
                         for suffix in ("-wal", "-shm", "-journal"))
    _require(journal is None or journal.st_size == 0,
             "SQLite rollback journal may need recovery")
    version = header[18:20]
    _require(version in (b"\x01\x01", b"\x02\x02"), "Unknown SQLite journal header")
    if version == b"\x01\x01":
        _require(wal is None and shm is None, "Unexpected SQLite WAL sidecars")
        mode = "rollback"
    else:
        _require(not writable, "WAL writer upgrades are held pending close-effect verification")
        if wal is None and shm is None:
            _require(standalone is not None,
                     "Missing SQLite WAL sidecars and no pinned standalone image")
            _require(canonical.file_digest(path) == _digest(standalone),
                     "SQLite standalone main bytes differ from the pinned image")
            mode = "immutable"
        else:
            _require(wal is not None and shm is not None and shm.st_size >= 32768,
                     "SQLite WAL requires existing readable WAL and shared-memory sidecars")
            _check_wal_index(path, wal, shm)
            mode = "wal"
    records = (_stamp(main), None if wal is None else _stamp(wal),
               None if shm is None else _id(shm), None if journal is None else _stamp(journal))
    _require(_stamp(_regular(path)) == records[0], "SQLite source file changed during inspection")
    return _FileAccess(mode, records)


@contextmanager
def _snapshot(path, access):
    uri = path.as_uri() + "?mode=ro"
    if access.mode == "immutable":
        uri += "&immutable=1"
    with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        yield db


def _read_bytes(path, limit=_MAX_RECORD):
    before = _stamp(_regular(path))
    _require(before[2] <= limit, f"Evidence exceeds its size bound at {path}")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
        _require(_stamp(os.fstat(stream.fileno())) == before, f"Evidence changed at {path}")
    _require(len(raw) <= limit and _stamp(_regular(path)) == before,
             f"Evidence changed or exceeds its size bound at {path}")
    return raw


def _record(path):
    return canonical.loads(_read_bytes(path))


class _Artifacts:
    def __init__(self, directory):
        self.directory = _absolute(str(directory))
        _require(self.directory.is_dir(), "Evidence catalog has no artifact directory")
        self.originals = {}

    def record(self, identity):
        path = self.directory / f"{_digest(identity)}.json"
        raw = _read_bytes(path)
        _require(hashlib.sha256(raw).hexdigest() == identity,
                 f"Pinned evidence digest differs at {path}")
        value = canonical.loads(raw)
        _require(canonical.canonical_bytes(value) == raw, f"Noncanonical original at {path}")
        self.originals[identity] = raw.decode("utf-8")
        return value

    def blob(self, identity, limit):
        path = self.directory / _digest(identity)
        before = _stamp(_regular(path))
        _require(before[2] <= limit, f"Pinned original exceeds its size bound at {path}")
        _require(canonical.file_digest(path) == identity and _stamp(_regular(path)) == before,
                 f"Pinned original differs at {path}")
        self.originals[identity] = {"path": str(path), "sha256": identity, "bytes": before[2]}
        return path


@dataclass(frozen=True)
class _Selection:
    path: Path
    scope_id: str
    scope_digest: str
    scope: dict
    catalog: dict
    artifacts: _Artifacts
    target: installation.InstalledProfile
    policy: dict
    store_id: str
    acquisition: dict
    review: dict
    evaluator_pin: dict
    evaluator_digest: str

    def check_path(self):
        root = _absolute(self.catalog["scratch_root"])
        _require(_id(root.lstat()) == _file_id(self.catalog["root_id"])
                 and self.path.parent.resolve(strict=True) == self.path.parent
                 and _id(self.path.parent.lstat()) == _file_id(self.scope["parent_id"])
                 and _id(_regular(self.path)) == _file_id(self.scope["file_id"]),
                 "Scoped scratch directory or SQLite file was replaced")
        for suffix in (".owner", ".writer"):
            _optional_file(Path(str(self.path) + suffix))


def _release_terms(source, decision_sha256):
    _require(hashlib.sha256(source).hexdigest() == decision_sha256,
             "Decision source differs from the frozen terms")
    terms = {}
    for line in source.decode("utf-8").splitlines():
        found = re.fullmatch(r"\| `(compatibility\.release\.[a-z-]+)` \| (.+) \|", line)
        if found:
            terms[found[1]] = hashlib.sha256(found[2].encode("utf-8")).hexdigest()
    _require(terms.keys() == _TERMS, "Incomplete decision term mapping")
    return terms


def _review(artifacts, scope_id, scope, store_id, decision_sha256):
    review = _original(artifacts.record(scope["review"]), _REVIEW,
                       "scope store format tip target reviewer policy spec terms",
                       ("carrier_absent",))
    expected = {"scope": scope_id, "store": store_id, "format": scope["format"],
                "tip": scope["tip"], "target": scope["target"]}
    _require(all(review[key] == value for key, value in expected.items()),
             "Review does not bind this rehearsal scope")
    _name(review["reviewer"])
    _name(review["policy"])
    _require(review["spec"] == decision_sha256, "Review does not resolve the frozen decision terms")
    terms = _release_terms(artifacts.blob(decision_sha256, _MAX_RECORD).read_bytes(), decision_sha256)
    if "carrier_absent" in review:
        _digest(review["carrier_absent"])
    _require(review["terms"] == terms,
             "Review term mapping differs from the frozen decision")
    return review


def _resolve(scope_id):
    scope_id = _name(scope_id)
    target = installation.installed_profile()
    policy = target._transition_policy()
    directory = target.descriptor_path.parent
    catalog = _original(_record(directory / "transition-catalog.json"), _CATALOG,
                        "scratch_root root_id scopes evaluators confirmations")
    for section in ("scopes", "evaluators", "confirmations"):
        _require(type(catalog[section]) is dict, f"Malformed transition catalog {section}")
    artifacts = _Artifacts(directory / "transition-artifacts")
    _require(scope_id in catalog["scopes"], f"Unknown scratch rehearsal scope {scope_id}")
    pin = _digest(catalog["scopes"][scope_id])
    scope = _original(artifacts.record(pin), _SCOPE,
                      "acquisition path file_id parent_id format tip target evaluator review operators limits",
                      ("custody", "basis", "standalone", "history"))
    _natural(scope["format"])
    _tip_value(scope["tip"])
    _require(type(scope["operators"]) is list and bool(scope["operators"]),
             "The rehearsal scope has no authorized operators")
    for operator in scope["operators"]:
        _name(operator)
    for name in ("custody", "basis", "standalone", "history"):
        if name in scope:
            _digest(scope[name])
    expected_target = _fields(scope["target"], "manifest profile shape")
    for value in expected_target.values():
        _digest(value)
    _require(expected_target["shape"] == target.write_shape,
             "Pinned target write shape differs from the loaded installation")
    _limits(scope["limits"])
    root = _absolute(catalog["scratch_root"])
    path = _absolute(scope["path"])
    _require(root.is_dir() and path.name == "events.sqlite3" and root in path.parents
             and root != root.parent and path.parent != directory,
             "Scope does not select an existing database under controlled scratch custody")

    acquisition = _original(artifacts.record(scope["acquisition"]), _ACQUISITION,
                            "copy purpose original producer method origin")
    _require(acquisition["purpose"] == "scratch", "Acquisition is outside scratch custody")
    for key in ("copy", "producer", "method", "origin"):
        _name(acquisition[key])
    _digest(acquisition["original"])
    store_id = canonical.digest({"copy": acquisition["copy"], "acquisition": scope["acquisition"]})
    review = _review(artifacts, scope_id, scope, store_id, policy["decision_sha256"])
    evaluator_id = _name(scope["evaluator"])
    _require(evaluator_id in catalog["evaluators"], "No independently pinned evaluator deployment")
    evaluator_digest = _digest(catalog["evaluators"][evaluator_id])
    evaluator = artifacts.record(evaluator_digest)
    _require(type(evaluator) is dict and type(evaluator.get("identity")) is dict,
             "Evaluator deployment has no pinned identity")
    selected = _Selection(path, scope_id, pin, scope, catalog, artifacts, target, policy, store_id,
                          acquisition, review, evaluator, evaluator_digest)
    selected.check_path()
    return selected


def _same_selected(prepared, selected):
    _require(prepared.path == selected.path, "Prepared database is outside the pinned scratch scope")
    _require(prepared.evidence.get("scope_digest") == selected.scope_digest
             and prepared.evidence.get("evaluator_digest") == selected.evaluator_digest
             and prepared.evidence.get("scratch_root") == [selected.catalog["scratch_root"],
                                                          selected.catalog["root_id"]],
             "Prepared scope or evaluator deployment has changed")
    _require(prepared.evidence.get("target_manifest") == selected.target.manifest_record
             and prepared.evidence.get("target_capture") == selected.target.capture_record,
             "Prepared installation release or capture has changed")


def _selected_path(prepared):
    selected = _resolve(prepared.scope)
    _same_selected(prepared, selected)
    return selected.path


def _pinned_file(prepared):
    selected = _resolve(prepared.scope)
    _same_selected(prepared, selected)
    return _file_id(selected.scope["file_id"])


def _standalone_digest(prepared):
    selected = _resolve(prepared.scope)
    _same_selected(prepared, selected)
    return selected.scope.get("standalone")


def _limits(limits):
    _fields(limits, "rows bytes seconds")
    ceilings = {"rows": 10_000_000, "bytes": 1 << 30, "seconds": 300}
    _require(all(0 < _natural(limits[key]) <= ceilings[key] for key in ceilings),
             "Scoped inventory limits are outside the permitted bounds")
    return limits


class _Budget:
    def __init__(self, limits):
        self.rows = limits["rows"]
        self.bytes = limits["bytes"]
        self.end = time.monotonic() + limits["seconds"]

    def charge(self, size, *, rows=1):
        self.rows -= rows
        self.bytes -= size
        _require(self.rows >= 0 and self.bytes >= 0 and time.monotonic() < self.end,
                 "Explicit observation exceeded the rehearsal inventory bound")

    @contextmanager
    def bind(self, db):
        db.set_progress_handler(lambda: time.monotonic() >= self.end, 1000)
        try:
            yield
        finally:
            db.set_progress_handler(None, 0)


def _quote(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def _encoded_row(row, budget):
    chunks = []
    for value in row:
        encoded = b"B" + value if type(value) is bytes else b"J" + canonical.canonical_bytes(value)
        budget.charge(len(encoded) + 8, rows=0)
        chunks.extend((len(encoded).to_bytes(8, "big"), encoded))
    budget.charge(0)
    return b"".join(chunks)


def _logical_inventory(db, budget):
    """Inventory every declared column and row, including duplicate typed rows."""
    result = {"format": db.execute("PRAGMA user_version").fetchone()[0],
              "shape": store.shape_digest(db), "tables": {}}
    names = [row[0] for row in db.execute(
        "SELECT name FROM sqlite_schema WHERE type='table' AND substr(name,1,7)<>'sqlite_' "
        "ORDER BY name COLLATE BINARY")]
    for name in names:
        columns = [row[0] for row in db.execute(
            "SELECT name FROM pragma_table_xinfo(?) WHERE hidden<>1 ORDER BY cid", (name,))]
        _require(bool(columns), f"No declared columns in application table {name}")
        column_list = ", ".join(map(_quote, columns))
        rows = sorted(_encoded_row(row, budget)
                      for row in db.execute(f"SELECT {column_list} FROM {_quote(name)}"))
        digest = hashlib.sha256()
        for row in rows:
            digest.update(row)
        result["tables"][name] = {"count": len(rows), "digest": digest.hexdigest()}
    return result


def _histories(db, entries, budget):
    index = {}
    for entry in entries:
        if entry["definition"] != schema.FORMAT:
            continue
        identity = canonical.digest(entry)
        for selector in entry["events"]:
            key = canonical.canonical_bytes(selector)
            index.setdefault(key, set()).add(identity)
    observed = set()
    for kind, text in db.execute("SELECT kind, body FROM event ORDER BY seq"):
        budget.charge(len(text) if isinstance(text, (str, bytes)) else 0)
        body = canonical.loads(text)
        _require(type(body) is dict and canonical.canonical_bytes(body).decode() == text,
                 "Physical event form has a malformed original body")
        form = canonical.canonical_bytes(installation.event_form(kind, body))
        identities = index.get(form, set())
        _require(len(identities) == 1, f"No unique pinned interpretation for event form {form!r}")
        observed.update(identities)
    _require(0 < len(observed) <= 16, "Incomplete observed history coverage")
    return sorted(observed)


def _words_fact(digest):
    return {"kind": "none"} if digest is None else {"kind": "sha256", "digest": _digest(digest)}


def _words(path, limit):
    if path is None:
        return None
    _require(path.is_absolute() and path.resolve(strict=True) == path,
             f"Words snapshot path is not an original regular file: {path}")
    before = _stamp(_regular(path))
    _require(before[2] <= limit, "Words snapshot exceeds its bound")
    result = canonical.file_digest(path)
    _require(_stamp(_regular(path)) == before, f"Words snapshot changed at {path}")
    return result


def _source_head(db, path):
    fmt = _natural(db.execute("PRAGMA user_version").fetchone()[0])
    if fmt > store.STORE_FORMAT:
        raise Refusal(f"The store {path.parent} has format {fmt}; this host knows format "
                      f"{store.STORE_FORMAT} and does not touch a newer one.")
    try:
        row = db.execute("SELECT seq, hash FROM event ORDER BY seq DESC LIMIT 1").fetchone()
    except sqlite3.Error as exc:
        raise Refusal(f"{path} is not an rf-kernel event database ({exc})") from exc
    _require(row is not None, f"{path} is not an rf-kernel event database (no events)")
    return fmt, _tip_record(*row)


def _attempt(diagnostics, label, action):
    try:
        return action()
    except (ValueError, OSError, sqlite3.Error) as exc:
        diagnostics[label] = str(exc)
        return None


def _observed_history(db, selected, budget, source):
    _require("history" in selected.scope, "Missing independent source history registry")
    book = _original(selected.artifacts.record(selected.scope["history"]),
                     "rf-kernel-source-history/1", "store tip format producer method entries")
    _require(all(book[key] == source[key] for key in ("store", "tip", "format")),
             "Original history registry differs from this SQLite source")
    _name(book["producer"])
    _name(book["method"])
    entries = book["entries"]
    _require(type(entries) is list and 0 < len(entries) <= 16, "Malformed source history registry")
    for entry in entries:
        _fields(entry, "definition events semantics")
        _fields(entry["semantics"], "reader reducer")
        for value in entry["semantics"].values():
            _digest(value)
        _require(type(entry["events"]) is list and entry["events"], "Missing event form selectors")
        for form in entry["events"]:
            _fields(form, "kind markers")
            _require(type(form["kind"]) is str and type(form["markers"]) is dict,
                     "Malformed history selector")
    return _histories(db, entries, budget)


def _marked_tip(db):
    rows = db.execute("SELECT seq, event_hash FROM verified_tip LIMIT 2").fetchall()
    _require(len(rows) == 1, "Missing or ambiguous verified tip marker")
    return _tip_record(*rows[0])


def _backup(db, selected, budget, source, evidence):
    identity = selected.acquisition["original"]
    path = selected.artifacts.blob(identity, selected.scope["limits"]["bytes"])
    access = _source_access(path, writable=True)
    source_inventory = _logical_inventory(db, budget)
    with _snapshot(path, access) as original, budget.bind(original):
        original_inventory = _logical_inventory(original, budget)
        _require(_source_head(original, path) == (source["format"], source["tip"]),
                 "Pinned SQLite backup does not have the attributed source tip")
    _require(_source_access(path, writable=True) == access
             and canonical.file_digest(path) == identity, "Pinned SQLite backup changed")
    evidence["logical_inventory"] = {"source": source_inventory, "backup": original_inventory}
    _require(source_inventory == original_inventory,
             "Scratch source differs from the pinned backup logical inventory")
    return identity


def _period(db, selected, identity, source, end, seen):
    period = _original(selected.artifacts.record(identity), _PERIOD,
                       "store format start tip manifest capture producer method original")
    _require(period["store"] == source["store"] and period["format"] == source["format"],
             "Writing period does not resolve to this source")
    _name(period["producer"])
    _name(period["method"])
    start, tip = _natural(period["start"]), _tip_value(period["tip"])
    _require(end < start <= tip["seq"] <= source["tip"]["seq"],
             "Writing periods overlap or fall outside the selected history")
    actual = db.execute("SELECT hash FROM event WHERE seq=?", (tip["seq"],)).fetchone()
    _require(actual is not None and actual[0] == tip["hash"],
             "Writing period does not end at the attributed event")
    selected.artifacts.blob(period["original"], selected.scope["limits"]["bytes"])
    key = (_digest(period["manifest"]), _digest(period["capture"]))
    if key not in seen:
        seen[key] = installation.archived_installation(selected.artifacts.directory, *key)
    return start, tip["seq"], seen[key]


def _custody(db, selected, source):
    identity = selected.scope.get("custody")
    _require(identity is not None, "Missing pinned predecessor writing periods")
    custody = _original(selected.artifacts.record(identity), _CUSTODY,
                        "store format tip acquisition snapshot primary periods coverage origin producer method",
                        ("words",))
    _require(all(custody[k] == source[k] for k in ("store", "format", "tip"))
             and custody["acquisition"] == selected.scope["acquisition"]
             and custody["snapshot"] == selected.acquisition["original"],
             "Custody inventory does not bind the scoped acquisition, backup and tip")
    for key in ("origin", "producer", "method"):
        _name(custody[key])
    _require(custody["coverage"] in ("complete", "partial"), "Unknown writer coverage")
    _require(type(custody["periods"]) is list and 0 < len(custody["periods"]) <= 1024
             and custody["primary"] in custody["periods"], "No selected primary writing period")
    predecessor, other_profiles, seen, end, gap = None, set(), {}, -1, False
    for period in custody["periods"]:
        start, next_end, archived = _period(db, selected, period, source, end, seen)
        gap = gap or start != end + 1
        end = next_end
        _require(archived.profile["store_format"] == source["format"],
                 "Archived writer has a different writing format")
        if period == custody["primary"]:
            predecessor = archived
        other_profiles.add(archived.required_digest)
    gap = gap or end != source["tip"]["seq"]
    _require(gap == (custody["coverage"] == "partial"),
             "Attributed writing periods disagree with the stated coverage")
    other_profiles.discard(predecessor.required_digest)
    writer = {k: custody[k] for k in ("store", "format", "tip", "coverage", "origin")}
    writer.update(manifest=predecessor.manifest, profile=predecessor.required_digest,
                  inventory=identity)
    if not gap or other_profiles:
        writer["other_profiles"] = sorted(other_profiles)
    return writer, predecessor, custody.get("words")


def _carrier(db, source, selected, predecessor):
    statement = ("SELECT count(*) FROM task_carrier c JOIN task t ON t.id=c.task "
                 "WHERE t.state IN ('running','waiting')")
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    if "task_carrier" in tables:
        count = db.execute(statement).fetchone()[0]
    else:
        pin = selected.review.get("carrier_absent")
        _require(pin is not None and predecessor is not None
                 and source["shape"] == predecessor.write_shape,
                 "No exact historical schema attests absence of carrier support")
        original = _original(selected.artifacts.record(pin), "rf-kernel-carrier-absence/1",
                             "format shape manifest producer method original")
        _require(original["format"] == source["format"] and original["shape"] == source["shape"]
                 and original["manifest"] == predecessor.manifest,
                 "Carrier absence does not resolve to the observed historical schema")
        _name(original["producer"])
        _name(original["method"])
        selected.artifacts.blob(original["original"], selected.scope["limits"]["bytes"])
        count = 0
    return {"store": selected.store_id, "tip": source["tip"], "open_runs": _natural(count)}


_BASIS_FIELDS = ("mode store tip source_format target_format prior_manifest prior_profile "
                 "prior_inventory source_shape source_histories words target_manifest "
                 "target_profile target_shape source_snapshot")


def _basis(selected, source):
    scope = selected.scope
    identity = scope.get("basis")
    _require(identity is not None, "Missing independently reviewed transition basis")
    basis = _original(selected.artifacts.record(identity), _BASIS,
                       "scope acquisition review producer method observations")
    _require(basis["scope"] == selected.scope_id and basis["acquisition"] == scope["acquisition"]
             and basis["review"] == scope["review"], "Basis does not resolve to the scoped review")
    _name(basis["producer"])
    _name(basis["method"])
    facts = _fields(basis["observations"], _BASIS_FIELDS)
    if source["format"] == 6:
        _require(selected.acquisition["origin"] == selected.policy["retained_origin"],
                 "Format 6 requires the retained original named by the installation policy")
    return {**facts, "inventory": identity, "origin": scope["review"]}


def _collect(db, selected, words):
    scope = selected.scope
    seen = selected.artifacts.originals
    diagnostics = {}
    evidence = {"scope": selected.scope_id, "scope_digest": selected.scope_digest,
                "evaluator_digest": selected.evaluator_digest, "originals": seen,
                "scratch_root": [selected.catalog["scratch_root"], selected.catalog["root_id"]],
                "observations": diagnostics, "database": str(selected.path),
                "words_path": None if words is None else str(words),
                "target_manifest": selected.target.manifest_record,
                "target_capture": selected.target.capture_record}
    fmt, tip = _source_head(db, selected.path)
    source = {"store": selected.store_id, "format": fmt, "tip": tip}
    target = selected.target.facts()
    intent = {"store": selected.store_id, "format": scope["format"], "tip": scope["tip"],
              "target_manifest": scope["target"]["manifest"],
              "target_profile": scope["target"]["profile"],
              "evaluator": canonical.digest(selected.evaluator_pin["identity"])}
    transition = {"schema": "store-transition/1", "operation": "upgrade", "intent": intent,
                  "source": source, "target": target, "evaluator": selected.evaluator_pin["identity"]}
    if fmt not in (store.STORE_FORMAT,) or fmt != scope["format"] or tip != scope["tip"]:
        return transition, evidence
    budget = _Budget(scope["limits"])
    with budget.bind(db):
        source["shape"] = store.shape_digest(db)
        marker = _attempt(diagnostics, "verified_tip", lambda: _marked_tip(db))
        if marker is not None:
            source["verified_tip"] = marker
        recorded = _attempt(diagnostics, "bootstrap",
                            lambda: _words_fact(store._bootstrap_words(db)))
        if recorded is not None:
            source["words"] = recorded
        if recorded is not None and recorded["kind"] == "sha256":
            furnished = _attempt(diagnostics, "words",
                                 lambda: _words_fact(_words(words, scope["limits"]["bytes"])))
            if furnished is not None:
                target["words"] = furnished

        histories = _attempt(diagnostics, "history",
                             lambda: _observed_history(db, selected, budget, source))
        if histories is not None:
            source["histories"] = histories
        if fmt == store.STORE_FORMAT:
            profile = _attempt(diagnostics, "requirement", lambda: store.required_profile(db))
            if profile is not None:
                source["required_profile"] = profile
            return transition, evidence

        if "basis" in scope:
            intent["basis"] = {"inventory": scope["basis"], "origin": scope["review"]}
        prior = _attempt(diagnostics, "custody", lambda: _custody(db, selected, source))
        predecessor = None
        if prior is not None:
            transition["prior_writer"], predecessor, attributed_words = prior
            transition["predecessor"] = predecessor.facts()
            if recorded is not None and recorded["kind"] == "sha256":
                def prior_words():
                    _require(attributed_words is not None, "Custody does not attribute original words")
                    original_words = selected.artifacts.blob(attributed_words, scope["limits"]["bytes"])
                    return _words_fact(_words(original_words, scope["limits"]["bytes"]))
                attributed = _attempt(diagnostics, "predecessor_words", prior_words)
                if attributed is not None:
                    transition["predecessor"]["words"] = attributed
            evidence["predecessor_manifest"] = predecessor.manifest_record
            evidence["predecessor_capture"] = predecessor.capture_record

        carrier = _attempt(diagnostics, "carrier", lambda: _carrier(db, source, selected, predecessor))
        if carrier is not None:
            transition["carrier"] = carrier
        started = time.monotonic()
        snapshot = _attempt(diagnostics, "snapshot",
                            lambda: _backup(db, selected, budget, source, evidence))
        evidence["inventory_ms"] = round((time.monotonic() - started) * 1000)
        if snapshot is not None:
            source["snapshot"] = snapshot
        basis = _attempt(diagnostics, "basis", lambda: _basis(selected, source))
        if basis is not None:
            transition["transition_evidence"] = basis
    return transition, evidence


def _bound_assessment(selected, transition, evidence):
    raw = canonical.canonical_bytes(transition)
    evidence["transition"] = raw.decode("utf-8")
    try:
        run = assessment.assess(selected.evaluator_pin, transition)
    except assessment.AssessmentRefusal as exc:
        output = exc.output_bytes
        if output is not None:
            evidence["assessment_transport_hex"] = output.hex()
        evidence["evaluator"] = exc.evidence
        raise Refusal(str(exc), evidence=evidence) from exc
    _require(run.input_bytes == raw, "Evaluator did not assess the exact canonical transition")
    verified = canonical.loads(run.output_bytes)
    assessment.validate_assessment(transition, verified)
    _require(canonical.canonical_bytes(verified) == run.output_bytes,
             "Evaluator returned noncanonical assessment bytes")
    evidence["assessment"] = run.output_bytes.decode("utf-8")
    evidence["evaluator"] = run.evidence
    return run


def _supplied_var(var):
    path = Path(os.path.abspath(var)) / "events.sqlite3"
    _require(path.exists(), f"No store at {path.parent} (no events.sqlite3 file)")
    _require(path.resolve(strict=True) == path, "Requested store path is an alias")
    return path


def _words_path(words):
    return None if words is None else Path(os.path.abspath(words))


def _wrap(exc, evidence=None):
    if isinstance(exc, Refusal):
        if exc.evidence is None:
            exc.evidence = evidence
        return exc
    if isinstance(exc, store.StoreOwned):
        return Refusal("The store is open in another process (a service or a kernel); "
                       f"close that process and retry. {exc}", evidence=evidence)
    return Refusal(str(exc), evidence=evidence)


def preflight(var, *, words, scope) -> Prepared:
    """Bind one exact read-only source snapshot to the independent assessment."""
    evidence = None
    try:
        path = _supplied_var(var)
        words = _words_path(words)
        selected = _resolve(scope)
        _require(path == selected.path, "Requested store is outside the pinned scratch scope")
        with store._owner_lock(path, exclusive=True):
            selected.check_path()
            standalone = selected.scope.get("standalone")
            access = _source_access(path, standalone=standalone)
            with _snapshot(path, access) as db:
                transition, evidence = _collect(db, selected, words)
            run = _bound_assessment(selected, transition, evidence)
            selected.target.recheck()
            selected.check_path()
            _require(_source_access(path, standalone=standalone) == access,
                     "SQLite source changed during preflight")
        return Prepared(path, words, scope, run.input_bytes, run, evidence)
    except Refusal as exc:
        if exc.evidence is None:
            exc.evidence = evidence
        raise
    except (ValueError, OSError, sqlite3.Error, TypeError, KeyError, AttributeError) as exc:
        raise _wrap(exc, evidence) from exc


def _authorize(selected, confirmation, transition):
    _require(confirmation is not None, "Upgrade requires current independent operator confirmation")
    confirmation = _name(confirmation)
    records = selected.catalog["confirmations"]
    _require(confirmation in records, "Unknown independent operator confirmation")
    original = _original(selected.artifacts.record(records[confirmation]), _CONFIRMATION,
                         "scope scope_digest acquisition copy source target operation evaluator "
                         "evaluator_digest decision_input operator review starts expires")
    expected = {"scope": selected.scope_id, "scope_digest": selected.scope_digest,
                "acquisition": selected.scope["acquisition"], "copy": selected.acquisition["copy"],
                "source": {key: transition["source"][key] for key in ("store", "format", "tip")},
                "target": selected.scope["target"], "operation": "upgrade",
                "evaluator": transition["intent"]["evaluator"],
                "evaluator_digest": selected.evaluator_digest,
                "decision_input": canonical.digest(transition), "review": selected.scope["review"]}
    _require(all(original[key] == value for key, value in expected.items()),
             "Operator confirmation is for a different transition")
    operator = _name(original["operator"])
    starts, expires = _natural(original["starts"]), _natural(original["expires"])
    _require(operator in selected.scope["operators"] and operator != selected.review["reviewer"],
             "Operator confirmation is not independent and scoped")
    _require(starts <= time.time() < expires and 0 < expires - starts <= 86400,
             "Operator confirmation is outside its current rehearsal window")
    return confirmation


def _rebind_locked(db, path, prepared, confirmation) -> LockedTransition:
    """Recollect and rerun inside the connection and lock held by Store."""
    evidence = None
    try:
        _require(db.in_transaction, "Locked transition requires an active SQLite transaction")
        selected = _resolve(prepared.scope)
        _same_selected(prepared, selected)
        opened = next((item[2] for item in db.execute("PRAGMA database_list")
                       if item[1] == "main"), None)
        _require(opened is not None and path == selected.path
                 and Path(opened).resolve(strict=True) == selected.path,
                 "Locked SQLite connection does not address the scoped source")
        transition, evidence = _collect(db, selected, prepared.words)
        prepared.locked_evidence.append(evidence)
        raw = canonical.canonical_bytes(transition)
        evidence["transition"] = raw.decode("utf-8")
        _require(raw == prepared.transition_bytes == prepared.assessment_run.input_bytes,
                 "Locked source or decisive observations changed since preflight")
        run = _bound_assessment(selected, transition, evidence)
        _require(run.output_bytes == prepared.assessment_run.output_bytes
                 and run.evidence == prepared.assessment_run.evidence,
                 "Evaluator assessment or proof changed since preflight")
        verdict = run.assessment
        if verdict["status"] != "supported":
            raise Refusal(_assessment_summary(verdict), evidence=evidence)
        effect = verdict["effect"]
        if effect == "upgrade":
            _require(db.execute("PRAGMA query_only").fetchone()[0] == 0,
                     "Changing transition requires the owning writer transaction")
            _authorize(selected, confirmation, transition)
        else:
            _require(effect == "no_change" and db.execute("PRAGMA query_only").fetchone()[0] == 1,
                     "A current repeat requires a query-only transaction")
        selected.target.recheck()
        selected.check_path()
        if effect == "upgrade":
            refreshed = _resolve(prepared.scope)
            _same_selected(prepared, refreshed)
            _require(refreshed.target.capture == selected.target.capture,
                     "Candidate capture changed during locked assessment")
            _authorize(refreshed, confirmation, transition)
        src = transition["source"]
        return LockedTransition(effect, src["format"], (src["tip"]["seq"], src["tip"]["hash"]),
                                selected.target)
    except Refusal as exc:
        if exc.evidence is None:
            exc.evidence = evidence
        raise
    except (ValueError, OSError, sqlite3.Error, TypeError, KeyError, AttributeError) as exc:
        raise _wrap(exc, evidence) from exc


def _assessment_summary(verdict):
    details = ", ".join(f"{finding['code']} at {finding['path']}" for finding in verdict["findings"])
    return f"Assessment {verdict['status']} ({verdict['effect']})" + (f": {details}" if details else "")


def apply(prepared, *, confirmation=None) -> str:
    """Request the closed Store mutation entry using an independently scoped handoff."""
    try:
        return store.Store._apply_transition(prepared, confirmation)
    except Refusal:
        raise
    except (ValueError, OSError, sqlite3.Error, TypeError, KeyError, AttributeError) as exc:
        raise _wrap(exc) from exc


def preview(var, *, words):
    """Return a legacy read-only diagnostic without asserting an assessment."""
    try:
        path = _supplied_var(var)
        _optional_file(Path(str(path) + ".owner"))
        with store._owner_lock(path, exclusive=True):
            access = _source_access(path)
            with _snapshot(path, access) as db:
                fmt, _ = _source_head(db, path)
                recorded = store._bootstrap_words(db)
                if words is not None:
                    furnished = _words(_words_path(words), 1 << 30)
                else:
                    furnished = None
                _require(recorded is None or recorded == furnished,
                         f"Words snapshot {words} is not the one the store was made with (digest mismatch)")
            _require(_source_access(path) == access, "SQLite source changed during inspection")
        return fmt
    except Refusal:
        raise
    except (ValueError, OSError, sqlite3.Error, TypeError, KeyError, AttributeError) as exc:
        raise _wrap(exc) from exc
