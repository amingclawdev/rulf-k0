""















import fcntl
import os
import re
import sqlite3
import stat
import struct
from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass, fields
from datetime import datetime, timezone
from functools import cache
from pathlib import Path
from tempfile import mkstemp

from . import assembly, export as exporter, library, projections, source_objects, values
from .canonical import canonical_bytes, digest, file_digest, loads
from .schema import FORMAT

_SCHEMA = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
_DERIVED_START = _SCHEMA.index("CREATE TABLE verified_tip")
_DERIVED = _SCHEMA[_DERIVED_START:]
_ZERO = "0" * 64
_EMPTY = (-1, _ZERO)
_TABLES = tuple(re.findall(r"^CREATE TABLE (\w+)", _DERIVED, flags=re.MULTILINE))
_GUARDS = frozenset(re.findall(r"^CREATE TRIGGER (\w+) BEFORE", _SCHEMA, flags=re.MULTILINE))
_PHYSICAL_GUARD = "protect_physical_object"
_DIGEST = re.compile(r"[0-9a-f]{64}")
_INSERT = """INSERT INTO event
    (seq, stream, kind, subject, task_id, step, execution, actor, by_hand,
     from_digest, to_digest, body, prev_hash, hash, at)
    VALUES (:seq, :stream, :kind, :subject, :task_id, :step, :execution, :actor,
            :by_hand, :from_digest, :to_digest, :body, :prev_hash, :hash, :at)"""


@dataclass(frozen=True)
class Event:
    kind: str
    subject: str
    task_id: str | None
    body: dict
    stream: str = "runs"
    actor: str = "system"
    by_hand: bool = False
    step: str | None = None
    execution: str | None = None
    from_digest: str | None = None


_FACT_FIELDS = tuple(f.name for f in fields(Event))


def _event_record(request, seq, previous):
    event = dict(vars(request), body=loads(canonical_bytes(request.body)),
                 by_hand=int(request.by_hand), seq=seq, prev_hash=previous,
                 at=datetime.now(timezone.utc).isoformat())
    _check_envelope(event)
    return event


def _check_envelope(e):
    kind = e["kind"]
    expected = projections.STREAMS.get(kind)
    if expected is None and kind != "rollback":
        raise ValueError(f"Unknown event kind {kind!r}")
    if e["stream"] != (expected or "runs"):
        raise ValueError("Wrong event stream")
    if (kind == "bootstrap") != (e["seq"] == 0):
        raise ValueError("Only bootstrap may occupy position zero")
    if (e["task_id"] is None) != (e["seq"] == 0):
        raise ValueError("Only event zero has no task id")
    for field in ("kind", "subject", "task_id", "actor", "step", "execution", "from_digest"):
        v = e[field]
        if v is None and field in ("task_id", "step", "execution", "from_digest"):
            continue
        if type(v) is not str or not v.strip():
            raise ValueError(f"Invalid {field}")
    actor = e["actor"]

    if actor != "system" and (actor.partition(":")[0] not in ("agent", "person")
                              or not actor.partition(":")[2].strip()):
        raise ValueError("Invalid actor")
    if kind in projections.STEP_KINDS:
        if not e["step"] or not e["execution"]:
            raise ValueError("A step occurrence needs a step and execution")
    elif e["step"] is not None or e["execution"] is not None:
        raise ValueError("Unexpected step occurrence")


def _destination(db, e):
    if e["kind"] == "rollback":
        if e["from_digest"] != e["prev_hash"]:
            raise projections.StaleWrite("Stale rollback: the tip moved since it was read")
        target = e["body"].get("target")
        if (e["subject"] != "store" or set(e["body"]) != {"target"}
                or type(target) is not int or not 0 <= target < e["seq"]):
            raise projections.Refused(projections.ROLLBACK_TARGET,
                                      f"Rollback target {target!r}: an event before this one",
                                      "params/target")
        return db.execute("SELECT hash FROM event WHERE seq=?", (target,)).fetchone()[0]
    return digest({k: e[k] for k in _FACT_FIELDS})


def _inside_batch(db, target):
    ""

    row = db.execute("SELECT first_seq, last_seq, command_id FROM receipt WHERE first_seq <= ? "
                     "ORDER BY first_seq DESC LIMIT 1", (target,)).fetchone()
    return tuple(row) if row is not None and row[0] <= target < row[1] else None


def ledger_tip(db):
    """(n, hash) of the last record of the ledger."""
    row = db.execute("SELECT n, hash FROM ledger ORDER BY n DESC LIMIT 1").fetchone()
    return _EMPTY if row is None else tuple(row)


def ledger_add(db, kind, key, content, event):
    """One record beside the events, chained to the one before. `event`: (seq, hash) of the last event."""
    n, previous = ledger_tip(db)
    row = dict(n=n + 1, kind=kind, key=key, content=digest(content), event_seq=event[0],
               event_hash=event[1], prev_hash=previous)
    db.execute("INSERT INTO ledger VALUES (:n,:kind,:key,:content,:event_seq,:event_hash,:prev_hash,:hash)",
               dict(row, hash=digest(row)))


def _is_digest(value, expected):
    try:
        return digest(value) == expected
    except (TypeError, ValueError):     # content that no kernel writes, as bytes in a text
        return False


def ledger_differences(db):
    """What is wrong with the ledger, or with the receipts and refusals it holds: read whole."""
    held = {"receipt": {r["command_id"]: dict(r) for r in db.execute("SELECT * FROM receipt")},
            "refusal": {str(r["n"]): dict(r) for r in db.execute("SELECT * FROM refusal")}}
    out, (last, previous), seq = [], _EMPTY, -1
    for row in db.execute("SELECT l.*, e.hash AS there FROM ledger l LEFT JOIN event e ON e.seq=l.event_seq "
                          "ORDER BY l.n"):
        row = dict(row)
        there, n = row.pop("there"), row["n"]
        event = row["event_hash"] == (there if row["event_seq"] >= 0 else _ZERO)
        if (n != last + 1 or row["prev_hash"] != previous or row["event_seq"] < seq or not event
                or not _is_digest({k: v for k, v in row.items() if k != "hash"}, row["hash"])):
            out.append(f"ledger: broken at {n}")
        record = held[row["kind"]].pop(row["key"], None)
        if (record is None or not _is_digest(record, row["content"]) or record.get("n", n) != n
                or record.get("last_seq", row["event_seq"]) != row["event_seq"]
                or record.get("failed_seq") not in (None, row["event_seq"])):
            out.append(f"ledger: record of {n} changed or missing")
        last, previous, seq = n, row["hash"], row["event_seq"]
    for kind, rows in held.items():
        if rows:
            out.append(f"ledger: {kind}s outside the ledger: {sorted(rows, key=str)}")
    return out


_TOOL_PREFIX = "rf-tool/v2/"


def internal_receipt(task, kind, body, previous, *, tool=False):
    """Bind one owner command to the physical chain, even after rollback."""
    # Service command IDs have at most 200 characters. These three full
    # digests keep the two internal namespaces outside the service's IDs.
    prefix = _TOOL_PREFIX if tool else "rf-direct/v2/"
    request = digest(dict(task=task, kind=kind, body=body, previous=previous))
    command = f"{prefix}{digest(task)}/{previous}/{request}"

    def committed(events):
        first, last = events[0], events[-1]
        return {"result": "Committed", "command_id": command, "task_id": task,
                "events": [first["seq"], last["seq"]], "tip": [last["seq"], last["hash"]]}
    return command, request, committed


def _direct_receipt(db, accepted):
    # Receipts survive rollback and reopen. Seek the command_id index, not
    # the event history. A similar-looking service ID must not opt a store in.
    started = db.execute("SELECT 1 FROM receipt WHERE command_id >= ? AND command_id < ? "
                         "AND length(command_id) > 200 LIMIT 1",
                         (_TOOL_PREFIX, _TOOL_PREFIX + "\uffff")).fetchone()
    first = accepted[0]
    if started is None:
        # An isolated owner may admit a transcription between two service
        # commands. Once receipts have begun, leave no hole in that ledger.
        if first["kind"] != "words_recorded" or db.execute(
                "SELECT 1 FROM receipt LIMIT 1").fetchone() is None:
            return None
    # A direct append has no service envelope. Bind all its committed facts.
    return internal_receipt(first["task_id"], first["kind"], [e["hash"] for e in accepted],
                            first["prev_hash"])


def _stored(row):
    e = dict(row)
    body = loads(e["body"])
    if canonical_bytes(body).decode() != e["body"] or type(body) is not dict:
        raise ValueError("Event body is not a canonical JSON object")
    e["body"] = body
    return e


def _bootstrap_words(db):
    columns = db.execute("SELECT * FROM event WHERE seq=0")
    row = columns.fetchone()
    if row is None:
        raise StoreFormat("Store has no bootstrap event 0")
    event = _stored(zip((column[0] for column in columns.description), row))
    saved = event.pop("hash")
    _check_envelope(event)
    body = event["body"]
    recorded = body.get("words")
    if (event["kind"] != "bootstrap" or event["subject"] != "bootstrap"
            or event["prev_hash"] != _ZERO or digest(event) != saved
            or event["to_digest"] != _destination(db, event)
            or body.get("format") != FORMAT or body.keys() - {"format", "words"}
            or ("words" in body and (type(recorded) is not str or not _DIGEST.fullmatch(recorded)))):
        raise StoreFormat("Invalid bootstrap event 0")
    return recorded


def _stat_token(path):
    info = path.stat(follow_symlinks=False)
    return info.st_dev, info.st_ino, info.st_mode


def _file_identity(path):
    db = _stat_token(path)
    parent = _stat_token(path.parent)
    if not stat.S_ISREG(db[2]) or not stat.S_ISDIR(parent[2]):
        raise StoreFormat(f"Invalid store file at {path}")
    return db[:2], parent[:2]


def _sidecars(path):
    result = []
    for suffix in ("-journal", "-wal", "-shm"):
        try:
            result.append(_stat_token(path.with_name(path.name + suffix)))
        except FileNotFoundError:
            result.append(None)
    return tuple(result)


def _connect(path, *, mode, immutable=False):
    uri = path.as_uri() + f"?mode={mode}" + ("&immutable=1" if immutable else "")
    conn = sqlite3.connect(uri, uri=True, isolation_level=None, timeout=60)
    conn.row_factory = sqlite3.Row
    return conn


def _read_open(path):
    """Inspect under the writer lock without creating WAL sidecars."""
    journal, wal, shm = _sidecars(path)
    with path.open("rb") as main:
        header = main.read(100)
    if len(header) != 100 or header[:16] != b"SQLite format 3\0":
        raise StoreFormat(f"The store {path} is empty or is not an SQLite database")
    if journal is not None or any(item is not None and not stat.S_ISREG(item[2])
                                  for item in (wal, shm)):
        raise StoreFormat(f"The store {path} has journal or sidecar files requiring recovery")
    if header[18:20] == b"\x02\x02":
        if (wal is None) != (shm is None):
            raise StoreFormat(f"The store {path} is missing a required WAL sidecar")
    elif header[18:20] != b"\x01\x01" or wal is not None or shm is not None:
        raise StoreFormat(f"The store {path} has an unexpected SQLite journal state")
    # With the writer lock held and neither sidecar present, there is no
    # WAL history to omit. This connection is only used for the open probe.
    return _connect(path, mode="ro", immutable=header[18:20] == b"\x02\x02" and wal is None)


def shape_digest(db):
    """Canonical identity of the application schema, including its SQL text."""
    rows = db.execute("SELECT type, name, tbl_name, sql FROM sqlite_schema "
                      "WHERE substr(name, 1, 7) != 'sqlite_' ORDER BY type, name, tbl_name")
    return digest([list(row) for row in rows])


@cache
def expected_shape():
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(_SCHEMA)
        return shape_digest(db)


def _format(db):
    return db.execute("PRAGMA user_version").fetchone()[0]


def _required_profile_row(db):
    try:
        rows = db.execute("SELECT id, profile FROM store_requirement LIMIT 2").fetchall()
    except sqlite3.Error as exc:
        raise StoreFormat("Unreadable store execution profile requirement") from exc
    if len(rows) != 1 or rows[0][0] != 1:
        raise StoreFormat("Missing or invalid store execution profile requirement")
    profile = rows[0][1]
    if type(profile) is not str or not _DIGEST.fullmatch(profile):
        raise StoreFormat("Invalid store execution profile requirement")
    return profile


def required_profile(db):
    if _format(db) != STORE_FORMAT:
        raise StoreFormat(f"An execution profile requirement applies to format {STORE_FORMAT}")
    return _required_profile_row(db)


def _statements(script):
    statement = ""
    for line in script.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            yield statement
            statement = ""


def _reset_tables(db, holdings, *, preserve_objects=False):
    if preserve_objects:
        db.execute(f"DROP TRIGGER IF EXISTS {_PHYSICAL_GUARD}")
    for name in _TABLES:
        if preserve_objects and name == "object":
            continue
        db.execute(f'DROP TABLE IF EXISTS "{name}"')
    for sql in _statements(_DERIVED):
        if not preserve_objects or not re.search(r"^CREATE TABLE object ", sql, re.MULTILINE):
            db.execute(sql)
    required, objects, physical = holdings
    if not preserve_objects:
        library.store_objects(db, objects)
    db.executemany("INSERT INTO value_ref VALUES (?,?)", required.items())
    if physical:
        db.executemany("INSERT INTO physical_object VALUES (?,?)", physical.items())


def words_digest(path):
    if path is None or not Path(path).is_file():
        return None
    return file_digest(path)






























RETENTION_FORMAT = 8
STORE_FORMAT = 10
_RECEIPT_INDEX = "CREATE UNIQUE INDEX IF NOT EXISTS receipt_range ON receipt (first_seq, last_seq)"


class StoreFormat(ValueError):
    ""



class StoreNotUpgraded(projections.Refused):
    ""


    def __init__(self, path, fmt):
        var = Path(path).parent
        super().__init__(
            "store_not_upgraded",
            f"The store {var} has format {fmt}, made by an older host; this host "
            f"(format {STORE_FORMAT}) does not write it, does not read it and does not raise it. "
            f"The store stays with the host that wrote it; its content comes over as files.")


class StoreOwned(ValueError):
    ""



STORE_REFUSALS = (StoreFormat, StoreNotUpgraded, StoreOwned)


def _require_format(path, fmt):
    if fmt > STORE_FORMAT:
        raise StoreFormat(
            f"The store {path} has format {fmt}; this host writes "
            f"format {STORE_FORMAT} and does not open a newer one. Use a host of "
            f"that format or later.")
    if fmt < STORE_FORMAT:
        raise StoreNotUpgraded(path, fmt)


def _logged(path, page):
    """(the pages in the committed part of the write-ahead log, the number of pages of the store after it)."""
    try:
        log = path.with_name(path.name + "-wal").open("rb")
    except FileNotFoundError:
        return set(), 0
    with log:
        head = log.read(32)
        magic = int.from_bytes(head[:4], "big")
        if len(head) != 32 or magic & ~1 != 0x377F0682 or int.from_bytes(head[8:12], "big") != page:
            return set(), 0
        order = ">" if magic & 1 else "<"

        def add(sums, raw):
            a, b = sums
            for x, y in struct.iter_unpack(order + "II", raw):
                a = (a + x + b) & 0xFFFFFFFF
                b = (b + y + a) & 0xFFFFFFFF
            return a, b

        sums = add((0, 0), head[:24])
        if sums != struct.unpack(">II", head[24:]):
            return set(), 0
        pages, waiting, total = set(), set(), 0
        while len(frame := log.read(24 + page)) == 24 + page and frame[8:16] == head[16:24]:
            sums = add(add(sums, frame[:8]), frame[24:])
            if sums != struct.unpack(">II", frame[16:24]):
                break
            number, commit = struct.unpack(">II", frame[:8])
            waiting.add(number)
            if commit:
                pages, waiting, total = pages | waiting, set(), commit
    return pages, total


def inspect_file(path):
    """Refuse, by reading alone and before a lock file or a connection is made, what is no sound store of this
    format: another format, no store, or a file with fewer bytes than its header says. A checkpoint that was
    interrupted leaves a short file and a log with all the rest; that one is sound. A store has its number from
    its first event, so no kernel leaves another one in its log; one put there by hand is refused after the locks."""
    try:
        with path.open("rb") as main:
            header, size = main.read(100), os.fstat(main.fileno()).st_size
    except FileNotFoundError:
        return
    if len(header) != 100 or header[:16] != b"SQLite format 3\0":
        raise StoreFormat(f"The store {path} is empty or is not an SQLite database")
    _require_format(path, int.from_bytes(header[60:64], "big", signed=True))
    page = int.from_bytes(header[16:18], "big")
    page = 65536 if page == 1 else page
    said = page * int.from_bytes(header[28:32], "big")
    if not said or header[24:28] != header[92:96]:
        raise StoreFormat(f"The store {path} has a file header that no kernel writes")
    if size < said:
        pages, total = _logged(path, page)
        if (not pages.issuperset(range(size // page + 1, max(total, said // page) + 1))
                and path.stat().st_size < said):        # an owner at work may have finished its checkpoint meanwhile
            raise StoreFormat(f"The store {path} is cut short: it has {size} bytes, its header says {said}")
        if path.stat().st_size < said and not path.with_name(path.name + "-shm").exists():
            raise StoreFormat(f"The store {path} is cut short, its log has the rest, and its -shm file is missing")


def _owner_lock(database, *, exclusive):
    path = Path(str(database) + ".owner")
    path.parent.mkdir(parents=True, exist_ok=True)
    f = path.open("ab")
    try:
        fcntl.flock(f, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        raise StoreOwned(
            f"The store {database} is owned by a service process; write through the service"
            if not exclusive else
            f"The store {database} is open for writing by another process; the service "
            "must be its only writer")
    return f


@contextmanager
def _writer_lock(path):
    with path.with_name(path.name + ".writer").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


class Store:
    """A single admitted connection. Only append() adds post-bootstrap facts."""

    def __init__(self, database, *, words=None, repo=None, memory=False, owner=False,
                 upgrade=False, permission_contracts=False, upgrade_writers=None):
        if upgrade:
            raise StoreFormat("Apply upgrades through the scoped transition controller")
        if memory and str(database) != ":memory:":
            raise ValueError("Audit memory stores cannot name a persistent database")
        self.path = Path(database) if memory else Path(database).resolve()
        self.words = None if words is None else Path(words).absolute()
        self.repo = None if memory else Path(repo or self.path.with_name("library.git"))
        self._initialize_replay(read_only=False, fmt=STORE_FORMAT)
        self._owner = self._db = self.exporter = None
        self._installation = self._schema_cookie = self._identity = None

        if memory:
            self._db = sqlite3.connect(":memory:", isolation_level=None)
            try:
                self._db.executescript(_SCHEMA)
                self._db.execute(f"PRAGMA user_version = {STORE_FORMAT}")
                self._register_functions(self._db)
            except BaseException:
                self.close()
                raise
            return

        if (owner is not True or permission_contracts is not True or self.words is not None
                or type(upgrade_writers) is not dict or not upgrade_writers):
            raise StoreFormat('Disk stores require an exclusive owner, permission contracts, '
                              'upgrade writer appointments and no words file')
        import os
        import threading
        from .installation import installed_profile
        from .upgrade_writes import appointments
        try:
            policy = appointments(dict(upgrade_writers))
        except StoreFormat:
            raise
        except Exception as exc:
            raise StoreFormat('Invalid upgrade writer appointments') from exc
        if not policy:
            raise StoreFormat('Disk stores require upgrade writer appointments')
        try:
            installation = installed_profile()
        except StoreFormat:
            raise
        except Exception as exc:
            raise StoreFormat('The authoritative installation is missing or invalid') from exc
        if installation is None:
            raise StoreFormat('The authoritative installation is missing')
        self._installation = installation
        self._check_binding(policy)
        self._policy = policy
        self._opening = os.urandom(24).hex()
        self._opened_by = (os.getpid(), threading.get_ident())
        self.ctx.upgrade_writers = policy
        self.ctx.permission_contracts = True

        self._other_format()
        try:
            self._owner = _owner_lock(self.path, exclusive=owner)
            with self._lock():
                bootstrap_tip = None
                if not self.path.exists():
                    if self._installation is None:
                        raise StoreFormat("The existing store disappeared before it could be opened")
                    bootstrap_tip = self._initialize_new()
                self._identity = _file_identity(self.path)
                with closing(_read_open(self.path)) as probe, probe:
                    probe.execute("BEGIN")
                    self.format = _format(probe)
                    self._require_format(self.format)
                    if self._installation is None:
                        self._installation = installed_profile()
                    self._check_admission(probe, cache_shape=False)

                self._db = _connect(self.path, mode="rw")
                self._check_file()
                self._register_functions(self._db)
                with self._transaction():
                    pass
                self._db.execute("PRAGMA journal_mode=WAL")
                self.exporter = exporter.Worker(self.path, self.repo, owner=owner)
                if bootstrap_tip is not None:
                    self.exporter.submit((_EMPTY, bootstrap_tip, {}, {}, False))
        except BaseException:
            self.close()
            raise

    def _require_format(self, fmt):
        _require_format(self.path, fmt)

    def _other_format(self):
        inspect_file(self.path)

    @staticmethod
    def _plain_policy(value):
        from types import MappingProxyType
        if isinstance(value, (MappingProxyType, dict)):
            return {k: Store._plain_policy(v) for k, v in value.items()}
        if isinstance(value, (tuple, list)):
            return [Store._plain_policy(v) for v in value]
        return value

    def _check_binding(self, policy):
        installation = self._installation
        manifest = getattr(installation, 'manifest_record', None)
        if type(manifest) is not dict:
            raise StoreFormat('The installation manifest is missing')
        evidence = manifest.get('release_evidence')
        if type(evidence) is not str or not evidence:
            raise StoreFormat('The installation lacks release evidence')
        if 'release' not in manifest or 'inventory' not in manifest:
            raise StoreFormat('The installation manifest is incomplete')
        expected = {'upgrade_writers': {
            'path': str(installation.descriptor_path.parent / 'installation-artifacts' / evidence),
            'sha256': evidence}}
        fixed = manifest.get('fixed')
        if (type(fixed) is not dict or fixed.keys() != expected.keys()
                or type(fixed['upgrade_writers']) is not dict
                or fixed['upgrade_writers'].keys() != expected['upgrade_writers'].keys()
                or any(type(v) is not str for v in fixed['upgrade_writers'].values())
                or fixed != expected):
            raise StoreFormat('The installation binding does not match')
        record = {'release': manifest['release'],
                  'inventory': digest(manifest['inventory']),
                  'scope': 'isolated-disk-owner',
                  'upgrade_writers': self._plain_policy(policy)}
        try:
            measured = digest(record)
        except Exception as exc:
            raise StoreFormat('The upgrade writer appointments cannot be measured') from exc
        if measured != evidence:
            raise StoreFormat('The upgrade writer appointments do not match the installation')

    def disk_owner(self):
        import os
        import threading
        opening = getattr(self, '_opening', None)
        policy = getattr(self, '_policy', None)
        owner = getattr(self, '_owner', None)
        db = getattr(self, '_db', None)
        if (self.repo is None or db is None or type(opening) is not str or policy is None
                or owner is None):
            return False
        try:
            db.total_changes
        except Exception:
            return False
        if getattr(owner, 'closed', False) is not False or getattr(owner, 'exclusive', True) is not True:
            return False
        return (self.ctx.permission_contracts is True
                and self.ctx.upgrade_writers is policy
                and getattr(self, 'read_only', False) is False
                and getattr(self, '_opened_by', None) == (os.getpid(), threading.get_ident()))

    def _initialize_replay(self, *, read_only, fmt):
        self.read_only, self.format = read_only, fmt
        self.events_read = 0
        self.ctx = projections.Context(self)
        self._pending = None
        self.receipt = None

    def _register_functions(self, db):
        db.row_factory = sqlite3.Row
        db.create_function("rf_kernel_pending_hash", 0, lambda: self._pending)
        db.create_function("rf_kernel_store_format_2", 0, lambda: None)

    def _initialize_new(self):
        """Publish only a complete, words- and profile-bound SQLite image."""
        self._installation.recheck()
        fd, name = mkstemp(prefix=f".{self.path.name}.init-", dir=self.path.parent)
        os.close(fd)
        staged = Path(name)
        try:
            with closing(_connect(staged, mode="rw")) as db, db:
                self._db = db
                self._register_functions(db)
                db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN IMMEDIATE")
                self._installation.recheck()
                initial_words = words_digest(self.words)
                for sql in _statements(_SCHEMA):
                    db.execute(sql)
                body = {"format": FORMAT}
                if initial_words is not None:
                    body["words"] = initial_words
                event = _event_record(Event("bootstrap", "bootstrap", None, body), 0, _ZERO)
                event["to_digest"] = _destination(db, event)
                event["hash"] = digest(event)
                self._insert_event(event)
                self._project(event, fill=False)
                tip = (0, event["hash"])
                self._publish(tip)
                self._bind_requirement(self._installation.required_digest)
                self._check_admission(db, cache_shape=False)
                if words_digest(self.words) != initial_words:
                    raise StoreFormat("Initial words changed during store creation")
            # SQLite committed and closed before the store name can appear.
            with staged.open("rb") as file:
                os.fsync(file.fileno())
            os.link(staged, self.path)
            staged.unlink()
            self._sync_parent()
            return tip
        finally:
            self._db = None
            staged.unlink(missing_ok=True)

    def _sync_parent(self):
        fd = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def _check_file(self):
        try:
            identity = _file_identity(self.path)
        except OSError as exc:
            raise StoreFormat(f"Could not locate the admitted store file at {self.path}") from exc
        if identity != self._identity:
            raise StoreFormat(f"The admitted store file at {self.path} has changed")

    def _check_admission(self, db, *, cache_shape):
        if _format(db) != STORE_FORMAT:
            raise StoreFormat(f"Expected store format {STORE_FORMAT} at {self.path}")
        self._installation.recheck()
        if _required_profile_row(db) != self._installation.required_digest:
            raise StoreFormat("Store execution profile requirement differs from the installed profile")
        cookie = db.execute("PRAGMA schema_version").fetchone()[0]
        if not cache_shape or cookie != self._schema_cookie:
            if shape_digest(db) != self._installation.write_shape:
                raise StoreFormat("Store schema differs from the required writable shape")
        self._check_words(db)
        if cache_shape:
            self._schema_cookie = cookie

    def _bind_requirement(self, profile):
        self._db.execute("INSERT INTO store_requirement (id, profile) VALUES (1, ?)", (profile,))
        self._db.execute(f"PRAGMA user_version = {STORE_FORMAT}")

    @staticmethod
    def _apply_transition(prepared, confirmation):
        """Run the fixed controller's rebinding and replay under one owner."""
        from .transition import (Refusal, _pinned_file, _rebind_locked, _selected_path,
                                 _source_access, _standalone_digest)

        path = _selected_path(prepared)
        identity = _file_identity(path)
        if identity[0] != _pinned_file(prepared):
            raise Refusal("Selected store file differs from its custody record")
        with closing(_owner_lock(path, exclusive=True)), _writer_lock(path):
            standalone = _standalone_digest(prepared)
            access = _source_access(path, standalone=standalone)
            if _file_identity(path) != identity:
                raise Refusal("Selected store file changed before apply")
            with closing(_connect(path, mode="ro", immutable=access.mode == "immutable")) as db, db:
                db.execute("PRAGMA query_only=1")
                db.execute("BEGIN")
                fmt = _format(db)
                if fmt == STORE_FORMAT:
                    locked = _rebind_locked(db, path, prepared, confirmation)
                    Store._check_locked(db, path, identity, locked, STORE_FORMAT, "no_change")
                    current = _source_access(path, standalone=standalone)
                    if current.identity != access.identity:
                        raise Refusal("Selected store files changed during current-format checks")
                    return "current"
                raise Refusal(f"Format {fmt} cannot be upgraded to format {STORE_FORMAT}")

    @staticmethod
    def _check_locked(db, path, identity, locked, fmt, effect):
        from .transition import Refusal

        tip = db.execute("SELECT seq, hash FROM event ORDER BY seq DESC LIMIT 1").fetchone()
        if (_file_identity(path) != identity or _format(db) != fmt or locked.source_format != fmt
                or locked.effect != effect or tip is None or tuple(tip) != locked.tip):
            raise Refusal("Locked upgrade scope differs from the store and requested effect")
        locked.target.recheck()
        if fmt == STORE_FORMAT and (_required_profile_row(db) != locked.target.required_digest
                                    or shape_digest(db) != locked.target.write_shape):
            raise Refusal("Current store differs from the pinned profile or schema")

    def present_tables(self):
        ""

        names = {r[0] for r in self._db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        return [t for t in _TABLES if t in names]

    @property
    def db(self):
        return self._db

    def _check_words(self, db):
        recorded = _bootstrap_words(db)
        self.events_read += 1
        if recorded is not None and words_digest(self.words) != recorded:
            raise ValueError("Initial words snapshot digest mismatch")

    @contextmanager
    def _lock(self):
        # Memory stores have one connection. BEGIN IMMEDIATE owns the write.
        with (_writer_lock(self.path) if self.repo is not None else nullcontext()):
            self.ctx.writer_locked = True
            try:
                yield
            finally:
                self.ctx.writer_locked = False

    def close(self):
        try:
            if self.exporter is not None:
                self.exporter.close()
        finally:
            try:
                if self._db is not None:
                    self._db.close()
                    self._db = None
            finally:
                if self._owner is not None:
                    self._owner.close()
                    self._owner = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _tip(self, db):
        row = db.execute("SELECT seq, hash FROM event ORDER BY seq DESC LIMIT 1").fetchone()
        if row is not None:
            self.events_read += 1
        return _EMPTY if row is None else tuple(row)

    @staticmethod
    def _checkpoint(db, tip):
        """An anchor is usable only at its own physical chain position."""
        names = {r[0] for r in db.execute(
            "SELECT name FROM sqlite_schema WHERE type IN ('table','trigger')")}
        guards = _GUARDS if STORE_FORMAT >= RETENTION_FORMAT else _GUARDS - {_PHYSICAL_GUARD}
        if not names.issuperset(guards):
            raise ValueError("Missing event append guard")
        if not names.issuperset(_TABLES):
            return None
        marker = db.execute("SELECT seq, event_hash FROM verified_tip").fetchone()
        if marker is None or marker["seq"] > tip[0]:
            return None
        if tuple(marker) == _EMPTY:
            return _EMPTY
        if marker["seq"] == tip[0]:
            return tip if marker["event_hash"] == tip[1] else None
        row = db.execute("SELECT hash FROM event WHERE seq=?", (marker["seq"],)).fetchone()
        return tuple(marker) if row and row["hash"] == marker["event_hash"] else None

    def _publish(self, tip):
        self._db.execute("DELETE FROM verified_tip")
        self._db.execute("INSERT INTO verified_tip VALUES (?, ?)", tip)

    @contextmanager
    def _transaction(self, *, rebuild=False):
        persistent = self.repo is not None
        if persistent and not self.disk_owner():
            raise StoreFormat("Disk mutation requires the active appointed owner session")
        if persistent:
            self._check_file()
        with self._db as db:
            db.execute("BEGIN IMMEDIATE")
            if persistent:
                self._check_file()
                self._check_admission(db, cache_shape=True)
            tip = self._tip(db)
            anchor = None if rebuild else self._checkpoint(db, tip)
            if anchor is not None and anchor != tip:
                db.execute("SAVEPOINT catch_up")
                try:
                    self._catch_up(anchor)
                except (ValueError, sqlite3.IntegrityError):
                    db.execute("ROLLBACK TO catch_up")
                    anchor = None
                db.execute("RELEASE catch_up")
            if anchor is None:
                self._restore()
            if anchor != tip:
                self._publish(tip)
            yield

    def _event_rows(self, start, end):
        while start <= end:
            rows = self._db.execute(
                "SELECT * FROM event WHERE seq BETWEEN ? AND ? ORDER BY seq LIMIT 256",
                (start, end)).fetchall()
            if not rows:
                break
            self.events_read += len(rows)
            yield from rows
            start = rows[-1]["seq"] + 1

    def _verified_rows(self, anchor):
        start, previous = anchor
        end = self._db.execute("SELECT max(seq) FROM event").fetchone()[0]
        for n, row in enumerate(self._event_rows(start + 1, -1 if end is None else end), start + 1):
            event = _stored(row)
            saved = event.pop("hash")
            if event["seq"] != n or event["prev_hash"] != previous or digest(event) != saved:
                raise ValueError(f"Broken event chain at {n}")
            _check_envelope(event)
            if event["to_digest"] != _destination(self._db, event):
                raise ValueError(f"Incorrect destination digest at {n}")
            previous = saved
            event["hash"] = saved
            yield event

    def _catch_up(self, anchor):
        events = list(self._verified_rows(anchor))
        if any(e["kind"] == "rollback" for e in events):
            raise ValueError("Rollback in the suffix")
        for e in events:

            if e["kind"] in ("assembly_recorded", "task_created") and "snapshot" in e["body"]:
                assembly.catch_up(self._db, self.ctx, e["body"])
            if STORE_FORMAT >= RETENTION_FORMAT:
                source_objects.index_event(self._db, e["kind"], e["body"])
            self._project(e, fill=False)

    @staticmethod
    def active_ranges(db, after=-1, upto=None):
        ""
        ranges = []
        end = db.execute("SELECT max(seq) FROM event").fetchone()[0] if upto is None else upto
        while end is not None and end > after:
            last = db.execute(
                "SELECT seq, body FROM event WHERE kind='rollback' AND seq>? AND seq<=? "
                "ORDER BY seq DESC LIMIT 1", (after, end)).fetchone()
            if last is None:
                ranges.append((after + 1, end))
                break
            if last["seq"] < end:
                ranges.append((last["seq"] + 1, end))
            end = loads(last["body"])["target"]
        return list(reversed(ranges))

    def _restore(self):
        """Verify the whole chain, then project the effective events."""
        required, roots = {}, set()
        for event in self._verified_rows(_EMPTY):
            kind, body = event["kind"], event["body"]
            required.update(assembly.event_roots(kind, body))
            if STORE_FORMAT >= RETENTION_FORMAT:
                roots.update(source_objects.history_refs(kind, body))
        if STORE_FORMAT < RETENTION_FORMAT:
            self._reproject((required, values.retained(self._db, required), {}))
            return
        roots.update(required.items())
        inventory = source_objects.Inventory(self._db, roots).require()
        self._reproject((required, inventory.raw, inventory.kinds), preserve_objects=True)

    def _reproject(self, holdings, upto=None, *, preserve_objects=False):
        _reset_tables(self._db, holdings, preserve_objects=preserve_objects)
        self.ctx.reset()
        for start, end in self.active_ranges(self._db, upto=upto):
            for row in self._event_rows(start, end):
                self._project(_stored(row), fill=False)

    def _head(self, key):
        row = self._db.execute(
            "SELECT digest FROM subject_head WHERE stream=? AND subject=?", key).fetchone()
        return None if row is None else row["digest"]

    def head(self, stream, subject):
        return self._head((stream, subject))

    def _project(self, e, *, fill):
        key = (e["stream"], e["subject"])
        if self._head(key) != e["from_digest"]:
            raise ValueError(f"Stale from_digest for {key}")    # replay: a broken chain
        projections.apply(self._db, e, self.ctx, fill=fill)
        self._db.execute("""INSERT INTO subject_head VALUES (?, ?, ?)
                            ON CONFLICT(stream, subject) DO UPDATE SET digest=excluded.digest""",
                         (*key, e["to_digest"]))

    def _insert_event(self, event):
        self._pending = event["hash"]
        try:
            self._db.execute(_INSERT, dict(event, body=canonical_bytes(event["body"]).decode()))
        finally:
            self._pending = None

    def rebuild(self):
        """Verify all events and replace exactly the derived tables."""
        if self.read_only:
            raise StoreNotUpgraded(self.path, self.format)
        with self._lock(), self._transaction(rebuild=True):
            pass

    def append(self, *events, plan=None, allow_empty=False):
        ""








        if self.read_only:
            raise StoreNotUpgraded(self.path, self.format)
        if bool(events) == (plan is not None):
            raise ValueError("Supply one event batch or one plan")
        with self._lock():
            accepted, batch = self._append(events, plan, allow_empty)
            if self.repo is not None and accepted:
                self.exporter.submit(batch)
        return accepted

    def _append(self, events, plan, allow_empty=False, record=None):
        accepted = []
        newly_required = {}
        with self._transaction():
            self.ctx.objects, self.ctx.moves, self.ctx.value_blobs = {}, {}, {}
            self.ctx.methods = {}       # no other writer until this transaction ends
            start = self._tip(self._db)
            self._db.execute("SAVEPOINT batch")
            last, previous = start
            seq = last + 1
            requests = iter(events if plan is None else plan(self))
            rollback = False
            for request in requests:
                if type(request) is not Event or type(request.body) is not dict:
                    raise ValueError("Expected an Event with an object body")
                if type(request.by_hand) is not bool:
                    raise ValueError("by_hand must be boolean")
                e = _event_record(request, seq, previous)
                logical = e["body"]
                if e["kind"] == "rollback":
                    e["to_digest"] = _destination(self._db, e)
                    inside = _inside_batch(self._db, e["body"]["target"])
                    if inside is not None:
                        raise projections.Refused(
                            projections.ROLLBACK_INSIDE_BATCH,
                            f"Rollback target {e['body']['target']} lies inside the batch "
                            f"{list(inside)} of command {inside[2]}; a target is a batch end",
                            "params/target")
                else:
                    key = (e["stream"], e["subject"])
                    if self._head(key) != e["from_digest"]:
                        raise projections.StaleWrite(f"Stale from_digest for {key}")
                    logical = projections.apply(self._db, e, self.ctx, fill=True)
                    e["to_digest"] = _destination(self._db, e)
                    self._db.execute("""INSERT INTO subject_head VALUES (?, ?, ?)
                        ON CONFLICT(stream, subject) DO UPDATE SET digest=excluded.digest""",
                                     (*key, e["to_digest"]))
                e["hash"] = digest(e)
                self._insert_event(e)
                if e["kind"] == "rollback":
                    self._restore()
                    rollback = True
                elif rollback and STORE_FORMAT >= RETENTION_FORMAT:
                    source_objects.index_event(self._db, e["kind"], e["body"])
                accepted.append(dict(e, body=logical))
                seq, previous = seq + 1, e["hash"]
            if not accepted:
                if record is not None:
                    record(accepted)
                if allow_empty:
                    return [], None
                raise ValueError("Empty plan")
            if not rollback:
                newly_required = self._replay_check(start)
            self._publish((seq - 1, previous))
            receipt = None
            if record is not None:      # it accounts for the events in place of a receipt
                record(accepted)
            else:
                receipt = self.receipt if self.receipt is not None else _direct_receipt(self._db, accepted)
            if receipt is not None:
                command_id, request_digest, result = receipt
                row = dict(command_id=command_id, request_digest=request_digest,
                           first_seq=accepted[0]["seq"], last_seq=accepted[-1]["seq"],
                           result=canonical_bytes(result(accepted)).decode())
                self._db.execute("INSERT INTO receipt VALUES (?,?,?,?,?)", tuple(row.values()))
                ledger_add(self._db, "receipt", command_id, row, (seq - 1, previous))
        refs = {r: m[1] for r, m in self.ctx.moves.items()}
        objects = self.ctx.objects | newly_required
        return accepted, (start, (seq - 1, previous), objects, refs, rollback)

    def record_refusal(self, row, follows):
        """The record of a refused hand-back, in the ledger, and in the same transaction the events that
        follow from it (plan `follows`): none, or the failure of the step at its declared number, which
        the record then names. The refused command has no receipt."""
        def record(accepted):
            n, (seq, hash_) = ledger_tip(self._db)[0] + 1, (
                (accepted[-1]["seq"], accepted[-1]["hash"]) if accepted else (None, None))
            kept = dict(row, n=n, at=datetime.now(timezone.utc).isoformat(), failed_seq=seq, failed_hash=hash_)
            self._db.execute(f"INSERT INTO refusal ({', '.join(kept)}) VALUES (:{', :'.join(kept)})", kept)
            ledger_add(self._db, "refusal", str(n), kept, self._tip(self._db))
        self.ctx.refused = row["checkpoint"] if row["counted"] else None
        try:
            with self._lock():
                accepted, batch = self._append((), follows, allow_empty=True, record=record)
                if self.repo is not None and accepted:
                    self.exporter.submit(batch)
        finally:
            self.ctx.refused = None

    def _replay_check(self, start):
        ""







        rows = [dict(r) for r in self._db.execute(
            "SELECT * FROM event WHERE seq > ? ORDER BY seq", (start[0],))]
        self._db.execute("ROLLBACK TO batch")
        # The savepoint also undid new source blobs. Restore just those
        # bytes inside this same transaction before replaying their events.
        library.store_objects(self._db, self.ctx.value_blobs)
        previous = start[1]
        newly_required = {}
        try:
            for n, row in enumerate(rows, start[0] + 1):
                event = _stored(row)
                saved = event.pop("hash")
                if event["seq"] != n or event["prev_hash"] != previous or digest(event) != saved:
                    raise ValueError(f"Broken event chain at {n}")
                _check_envelope(event)
                if event["to_digest"] != _destination(self._db, event):
                    raise ValueError(f"Incorrect destination digest at {n}")
                event["hash"] = saved
                self._pending = saved
                try:
                    self._db.execute(_INSERT, row)
                finally:
                    self._pending = None
                self._project(event, fill=False)
                if STORE_FORMAT >= RETENTION_FORMAT:
                    checked = source_objects.index_event(self._db, event["kind"], event["body"])
                    newly_required.update(checked)
                previous = saved
        except (ValueError, RecursionError, sqlite3.Error) as exc:
            raise projections.Refused(
                projections.NOT_REPLAYABLE,
                f"The batch would not replay as committed: {type(exc).__name__}: {exc}") from None
        return newly_required


    @property
    def export_error(self):
        return None if self.repo is None else self.exporter.error

    def export_state(self, *, wait=30.0):
        """{"behind", "exported", "tip", "error", "pending"}: waits (bounded)
        for the batches this connection handed over, then reads the marker
        file (no Git). Not on the path of any command."""
        if self.repo is not None:
            self.exporter.drain(wait)
        with self.snapshot():
            tip = self._tip(self._db)
        marker = None if self.repo is None else exporter.read_marker(self.repo)
        return {"behind": marker != tip, "exported": marker, "tip": tip,
                "error": self.export_error,
                "pending": 0 if self.repo is None else self.exporter.pending()}

    def export(self):
        ""

        self._check_export_admission()
        self.exporter.drain()
        with exporter.export_lock(self.path):
            self._check_export_admission()
            try:
                exporter.full_from_snapshot(self.path, self.repo)
                self.exporter.error = None
            except Exception as exc:
                self.exporter.error = exporter._message(exc)
        return self.export_state()

    def submit_startup_export(self):
        self._check_export_admission()
        self.exporter.submit_startup()

    def _check_export_admission(self):
        if self.read_only:
            raise StoreNotUpgraded(self.path, self.format)
        if self.exporter is None or self._db.in_transaction:
            raise StoreFormat("Export requires an admitted persistent store outside a transaction")
        with self.snapshot():
            self._check_file()
            self._check_admission(self._db, cache_shape=True)


    @contextmanager
    def snapshot(self):
        """A read transaction: every query inside sees one database state."""
        if self._db.in_transaction:
            yield
            return
        self._db.execute("BEGIN")
        try:
            self._db.execute("SELECT 1 FROM event LIMIT 1").fetchone()
            yield
        finally:
            if self._db.in_transaction:
                self._db.execute("COMMIT")

    # -- audit support --------------------------------------------------
    def replay_copy(self, on_publication=None, on_record=None):
        ""






        copy = Store(":memory:", memory=True)
        copy._db.execute("DROP TRIGGER append_only_writer")
        rows = self._db.execute("SELECT * FROM event ORDER BY seq").fetchall()
        copy._db.executemany(_INSERT, [dict(r) for r in rows])
        copy._db.executescript(
            "CREATE TRIGGER append_only_writer BEFORE INSERT ON event "
            "WHEN NEW.hash IS NOT rf_kernel_pending_hash() "
            "BEGIN SELECT RAISE(ABORT, 'use Store.append'); END;")
        targets = {loads(r["body"])["target"] for r in rows if r["kind"] == "rollback"}
        copy.ctx.on_publication = on_publication
        copy.ctx.on_record = on_record
        copy.replayed = 0
        db = copy._db
        db.execute("BEGIN")
        try:
            required, roots = {}, set()
            retains_history = self.format >= RETENTION_FORMAT
            checks_history = STORE_FORMAT >= RETENTION_FORMAT
            for row in rows:
                field = values.FIELDS.get(row["kind"])
                if row["kind"] in ("assembly_recorded", "task_created") or (
                        field and f'"{field}":[' in row["body"]):
                    required.update(assembly.event_roots(row["kind"], loads(row["body"])))
                if checks_history and row["kind"] in source_objects.HISTORY_KINDS:
                    roots.update(source_objects.history_refs(row["kind"], loads(row["body"])))
            if checks_history:
                roots.update(required.items())
                inventory = source_objects.Inventory(self._db, roots).require()
            if retains_history:
                holdings = required, inventory.raw, inventory.kinds
            else:
                holdings = required, values.retained(self._db, required), {}
            _reset_tables(db, holdings)
            line = []           # savepoints on the stack, in order
            for e in copy._verified_rows(_EMPTY):
                copy.replayed += 1
                if e["kind"] == "rollback":
                    t = e["body"]["target"]
                    if t in line:
                        db.execute(f"ROLLBACK TO t{t}")
                        line = line[:line.index(t) + 1]
                    else:
                        if line:
                            db.execute(f"RELEASE t{line[0]}")
                            line = []
                        before = copy.events_read
                        copy._reproject(holdings, upto=t)
                        copy.replayed += copy.events_read - before
                else:
                    copy._project(e, fill=False)
                if e["seq"] in targets:
                    db.execute(f"SAVEPOINT t{e['seq']}")
                    line.append(e["seq"])
            if line:
                db.execute(f"RELEASE t{line[0]}")
            copy._publish(copy._tip(db))
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            copy.close()
            raise
        return copy

    def guards(self):
        """{trigger name: SQL} of the append guards present in the database."""
        return {r[0]: r[1] for r in self._db.execute(
            "SELECT name, sql FROM sqlite_schema WHERE type='trigger'") if r[0] in _GUARDS}

    @staticmethod
    def expected_guards():
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(_SCHEMA)
            return {name: sql for name, sql in db.execute(
                "SELECT name, sql FROM sqlite_schema WHERE type='trigger'")}

    def table(self, name):
        return sorted(map(tuple, self._db.execute(f'SELECT * FROM "{name}"')), key=repr)

    @staticmethod
    def derived_tables():
        return _TABLES
