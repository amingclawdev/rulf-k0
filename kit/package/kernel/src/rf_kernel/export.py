""










import fcntl
import os
import queue
import shutil
import sqlite3
import stat
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import gitlib, source_objects, values

MARKER = "rf-kernel-exported"
_MARKER_LIMIT = 128
TMP_PREFIX = "rf-kernel-tmp-"
_CONFIG = (b"[core]\n\trepositoryformatversion = 1\n\tfilemode = true\n\tbare = true\n"
           b"[extensions]\n\tobjectformat = sha256\n")
_HEAD = f"ref: {gitlib.MAIN}\n".encode()


def read_marker(repo):
    """(seq, hash) the export last reached, or None (no export, unreadable)."""
    try:
        return _marker(repo)
    except OSError:
        return None


def _marker(repo):
    try:
        fd = os.open(repo / MARKER, os.O_RDONLY | os.O_NONBLOCK)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise OSError("export marker is not a regular file")
            data = os.read(fd, _MARKER_LIMIT + 1)
        finally:
            os.close(fd)
        if len(data) > _MARKER_LIMIT:
            return None
        seq, h = data.decode("ascii").split()
        return int(seq), h
    except (FileNotFoundError, ValueError):
        return None


def _write(repo, rel, data):
    """Write `rel` inside the repository as one rename: a ref or a symbolic
    ref found there is replaced by this file, never followed."""
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    tmp = repo / (TMP_PREFIX + rel.replace("/", "_"))
    with open(tmp, "wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, path)


def write_marker(repo, tip):
    _write(repo, MARKER, f"{tip[0]} {tip[1]}\n".encode("ascii"))


def _skeleton(repo):
    """A bare SHA-256 repository, written as files (no `git init`)."""
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "objects").mkdir(exist_ok=True)
    (repo / "refs" / "heads").mkdir(parents=True, exist_ok=True)
    _write(repo, "config", _CONFIG)
    _write(repo, "HEAD", _HEAD)


def _skeleton_present(repo):
    """Check the fixed repository paths without inspecting their contents."""
    return ((repo / "objects").is_dir() and (repo / "refs" / "heads").is_dir()
            and (repo / "config").is_file() and (repo / "HEAD").is_file())


def incremental(repo, objects, refs):
    """The objects and the moved refs of one batch, on an export that is
    at the batch's start."""
    gitlib.install(repo, objects)
    for ref, oid in sorted(refs.items()):
        _write(repo, ref, f"{oid}\n".encode("ascii"))


def _retains_history(db):
    return db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' "
                      "AND name='physical_object'").fetchone() is not None


def expected_refs(db, inventory=None):
    """Effective heads, physical value roots and otherwise unreachable commit tips."""
    out = {}
    pub = db.execute("SELECT commit_oid FROM publication ORDER BY seq DESC LIMIT 1").fetchone()
    if pub:
        out[gitlib.MAIN] = pub[0]
    for ref, oid in db.execute("SELECT ref, oid FROM branch WHERE oid IS NOT NULL"):
        out[ref] = oid
    if db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='value_ref'").fetchone():
        for oid, kind in db.execute("SELECT oid, kind FROM value_ref"):
            out[values.export_ref(oid, kind)] = oid
    if _retains_history(db):
        if inventory is None:
            inventory = source_objects.history(db)
        covered = set(out.values()) | inventory.parents
        for oid, kind in inventory.kinds.items():
            if kind == "commit" and oid not in covered:
                out[f"refs/rf-kernel/history/{oid}"] = oid
    return out


def full(repo, db):
    """Re-export from one database read snapshot of events and stored objects.
    Write every stored object and each expected ref (as a plain file),
    remove other refs and packed refs, and set HEAD to main."""
    # Invalidate completion before a full attempt, including a repair at the
    # same tip. A stopped attempt leaves this marker absent.
    (repo / MARKER).unlink(missing_ok=True)
    inventory = source_objects.history(db).require() if _retains_history(db) else None
    expected = expected_refs(db, inventory)
    _skeleton(repo)
    rows = db.execute("SELECT oid, raw FROM object")
    while True:
        part = rows.fetchmany(2000)
        if not part:
            break
        gitlib.install(repo, dict(part), replace_damaged=True)
    (repo / "packed-refs").unlink(missing_ok=True)
    refs = repo / "refs"
    for path in sorted(refs.rglob("*"), reverse=True):
        rel = path.relative_to(repo).as_posix()
        if path.is_symlink() or path.is_file():
            if rel not in expected:
                path.unlink()
        elif path.is_dir() and path != refs / "heads" and not any(path.iterdir()):
            path.rmdir()
    for ref, oid in sorted(expected.items()):
        _write(repo, ref, f"{oid}\n".encode("ascii"))




def leftovers(repo):
    """Temporary files an export left (a stop between write and rename)."""
    out = gitlib.temporary_files(repo)
    out.extend(p.name for p in repo.glob(TMP_PREFIX + "*"))
    return sorted(out)


def check(repo, db, tip):
    """Compare the export with the caller's read snapshot of the database
    (events and stored objects). Runs `git` and returns a report."""
    repo = Path(repo)
    report = dict(A=None, B=None, C=None, marker=None, tip=tuple(tip),
                  differences=[], ref_differences={}, symbolic_refs=[],
                  missing_objects=[], other_objects=[], required_missing=[],
                  source_errors=[], notices=[], leftovers=[])
    diff, unavailable = report["differences"], []
    try:
        report["marker"] = _marker(repo)
        report["A"] = report["marker"] == report["tip"]
        if not report["A"]:
            diff.append("export behind")
    except OSError as exc:
        unavailable.append(f"export marker: {_message(exc)}")

    inventory = source_objects.history(db)
    report["source_errors"] = sorted(set(inventory.errors))
    if report["source_errors"]:
        diff.extend(f"source: {error}" for error in report["source_errors"])

    setup = []
    if not (repo / "HEAD").is_file():
        setup.append("no export")
    try:
        setup.extend(gitlib.repository_checks(repo))
    except (OSError, ValueError) as exc:
        unavailable.append(f"git repository: {_message(exc)}")
    try:
        head = gitlib.head(repo)
        if head != gitlib.MAIN:
            setup.append(f"git HEAD is {head}, not {gitlib.MAIN}")
    except OSError as exc:
        unavailable.append(f"git HEAD: {_message(exc)}")
    try:
        refs, symbolic = gitlib.references(repo, symbolic=True)
        expected = expected_refs(db, inventory)
        # Git can omit broken loose refs from for-each-ref.
        for path in (repo / "refs").rglob("*"):
            if path.is_symlink() or path.is_file():
                ref = path.relative_to(repo).as_posix()
                if ref not in refs:
                    refs[ref] = "unresolved"
        report["ref_differences"] = {r: (refs.get(r), expected.get(r))
                                     for r in sorted(set(refs) | set(expected))
                                     if refs.get(r) != expected.get(r)}
        if report["ref_differences"]:
            setup.append("git refs")
        report["symbolic_refs"] = symbolic
        if symbolic:
            setup.append(f"symbolic refs: {', '.join(sorted(symbolic))}")
    except (OSError, ValueError) as exc:
        unavailable.append(f"git: refs: {_message(exc)}")
    diff.extend(setup)

    present = None
    try:
        present = gitlib.all_object_ids(repo)
    except (OSError, ValueError) as exc:
        unavailable.append(f"git object inventory: {_message(exc)}")

    objects = dict(db.execute("SELECT oid, raw FROM object"))
    required = {oid: kind for oid, kind in inventory.kinds.items()
                if isinstance(oid, str) and gitlib.NAME.fullmatch(oid)}
    names = {oid for oid in objects if isinstance(oid, str) and gitlib.NAME.fullmatch(oid)}
    names.update(required)
    # cat-file can supply bytes for objects Git does not physically store.
    # When available, the inventory determines membership in both comparisons.
    inspect = names if present is None else names & present
    actual, loose, damaged, errors = gitlib.read_exported(repo, inspect)
    missing = {oid for oid, raw in actual.items() if raw is None}
    other = set() if present is None else present - objects.keys()
    wrong = set(damaged) | {oid for oid, raw in actual.items()
                            if raw is not None and oid in objects and raw != objects[oid]}
    if present is not None:
        for oid in missing & present:
            errors[oid] = "listed by Git but unavailable for retrieval"
        missing = (objects.keys() | required.keys()) - present
    report["missing_objects"] = sorted(missing & objects.keys(), key=str)
    report["other_objects"] = sorted(other)
    report["required_missing"] = sorted(missing & required.keys())
    wrong_required = set(damaged) & required.keys()
    for oid, kind in required.items():
        raw = actual.get(oid)
        if raw is None:
            continue
        try:
            gitlib.links(oid, raw, kind)
            if oid in inventory.raw and raw != inventory.raw[oid]:
                wrong_required.add(oid)
        except gitlib.ObjectError:
            wrong_required.add(oid)
    report["required_damaged"] = sorted(wrong_required)
    if report["required_missing"] or wrong_required:
        report["B"] = False
        if report["required_missing"]:
            diff.append(f"git required objects missing: {', '.join(report['required_missing'])}")
        if wrong_required:
            diff.append(f"git required objects damaged: {', '.join(report['required_damaged'])}")
    elif (not inventory.errors and not errors.keys() & required.keys()
          and (present is not None or required.keys() <= loose)):
        report["B"] = True

    if report["missing_objects"] or other or wrong & objects.keys():
        report["C"] = False
    elif present is not None and not errors.keys() & objects.keys():
        report["C"] = True
    if report["missing_objects"]:
        diff.append(f"git objects missing: {len(report['missing_objects'])}")
    if other:
        diff.append(f"git extra objects: {len(other)}")
    if wrong & objects.keys():
        diff.append(f"git objects differ: {', '.join(sorted(wrong & objects.keys()))}")
    unavailable.extend(f"git object {oid}: {error.splitlines()[0]}"
                       for oid, error in sorted(errors.items()))


    try:
        report["leftovers"] = leftovers(repo)
    except OSError as exc:
        unavailable.append(f"git temporary files: {_message(exc)}")
    diff.extend(unavailable)
    report["ok"] = (report["A"] is True and report["B"] is True
                    and report["C"] is not None and not setup and not unavailable
                    and not report["source_errors"])
    if report["ok"] and report["C"] is False:
        report["notices"].append("The export is usable. Its complete object set differs from SQLite.")
    return report




EXPORT_LOCK_SUFFIX = ".export"


@contextmanager
def export_lock(database, *, stop=None, cli_exit=None):
    """The export's own lock (a file beside the database): one exporter at
    a time across threads and processes; the store's writer lock is never
    taken by the export. A stop event lets startup abandon lock acquisition.
    CLI workers can instead use a shared deadline for lock acquisition."""
    with Path(str(database) + EXPORT_LOCK_SUFFIX).open("ab") as f:
        if cli_exit is not None:
            cli_exit.acquire(f.fileno())
        elif stop is None:
            fcntl.flock(f, fcntl.LOCK_EX)
        else:
            while not stop.is_set():
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    stop.wait(0.05)
            if stop.is_set():
                raise InterruptedError("shutdown before startup export could begin")
        yield


@contextmanager
def read_snapshot(database):
    """A connection of the export's own, holding one read snapshot."""
    db = sqlite3.connect(str(database), isolation_level=None)
    try:
        db.execute("BEGIN")
        row = db.execute("SELECT seq, hash FROM event ORDER BY seq DESC LIMIT 1").fetchone()
        yield db, (tuple(row) if row else None)
    finally:
        if db.in_transaction:
            db.execute("COMMIT")
        db.close()


def full_from_snapshot(database, repo, *, only_when_needed=False):
    """Re-export from one SQLite read snapshot under the caller's export lock."""
    with read_snapshot(database) as (db, tip):
        if (only_when_needed and tip is not None and read_marker(repo) == tip
                and _skeleton_present(repo)):
            return tip
        full(repo, db)
    write_marker(repo, tip)
    return tip


def _message(exc):
    text = str(exc).splitlines()[0] if str(exc) else ""
    return f"{type(exc).__name__}: {text}"


STARTUP = object()


class _CliLockCancelled(InterruptedError):
    """This CLI worker reached its exit deadline before acquiring the lock."""


class _CliExit:
    def __init__(self, lock_wait):
        self._lock_wait = lock_wait
        self._deadline = None
        self._condition = threading.Condition()
        self.cancellation = None
        self.first_error = None

    def begin(self):
        deadline = time.monotonic() + self._lock_wait
        with self._condition:
            if self._deadline is None:
                self._deadline = deadline
                self._condition.notify()

    def acquire(self, fd):
        with self._condition:
            while True:
                delay = 0.05
                if self._deadline is not None:
                    remaining = self._deadline - time.monotonic()
                    if remaining <= 0:
                        raise _CliLockCancelled("CLI export canceled while waiting for the export lock")
                    delay = min(delay, remaining)
                # The cutoff and the nonblocking attempt share this condition.
                # A successful attempt hands over the lock for the entire job.
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    self._condition.wait(delay)
                else:
                    return


class Worker:
    ""





    def __init__(self, database, repo, *, owner=False):
        self.database, self.repo = Path(database), Path(repo)
        self.owner = owner
        self.queue = queue.Queue()
        self._error = None           # why the export did not reach the tip, if it did not
        self._thread = None
        self._start_lock = threading.Lock()
        self._stop_startup = threading.Event()
        self._cli_exit = None

    def use_cli_exit_policy(self, *, lock_wait):
        """Select the CLI acquisition policy before submitting export work."""
        self._cli_exit = _CliExit(lock_wait)

    def begin_cli_exit(self):
        """Start the single lock-acquisition allowance for this CLI exit."""
        if self._cli_exit is not None:
            self._cli_exit.begin()

    @property
    def error(self):
        return self._error

    @error.setter
    def error(self, message):
        # An explicit repair can also set error. Keep the first failure even
        # if a later job clears error or reaches the CLI cutoff.
        if message is not None and self._cli_exit is not None and self._cli_exit.first_error is None:
            self._cli_exit.first_error = message
        self._error = message

    def cli_exit_outcome(self):
        """The CLI cutoff cancellation and first other export error, if observed."""
        if self._cli_exit is None:
            return None, None
        return self._cli_exit.cancellation, self._cli_exit.first_error

    def _record_export_exception(self, exc):
        if isinstance(exc, _CliLockCancelled):
            self._error = f"InterruptedError: {exc}"
            self._cli_exit.cancellation = self._error
        else:
            self.error = _message(exc)

    def submit(self, batch):
        with self._start_lock:
            if self._thread is None:
                try:
                    thread = threading.Thread(target=self._run, name="rf-kernel-export",
                                              daemon=True)
                    thread.start()
                except Exception as exc:
                    self.error = _message(exc)
                    return
                self._thread = thread
        self.queue.put(batch)

    def submit_startup(self):
        """Queue the service's startup readiness check."""
        self.submit(STARTUP)

    def _run(self):
        while True:
            batch = self.queue.get()
            try:
                if batch is None:
                    return
                if batch is STARTUP:
                    self._startup()
                else:
                    self._one(*batch)
            finally:
                self.queue.task_done()

    def _startup(self):
        try:
            with export_lock(self.database, stop=self._stop_startup, cli_exit=self._cli_exit):
                full_from_snapshot(self.database, self.repo, only_when_needed=True)
            self.error = None
        except Exception as exc:
            self._record_export_exception(exc)

    def _one(self, start, tip, objects, refs, rollback):
        ""




        try:
            lock = (export_lock(self.database) if self._cli_exit is None
                    else export_lock(self.database, cli_exit=self._cli_exit))
            with lock:
                marker = read_marker(self.repo)
                if marker == tip or (marker is not None and marker[0] > tip[0]):
                    return              # a later export from a snapshot covered it
                if marker == start and not rollback:
                    incremental(self.repo, objects, refs)
                    write_marker(self.repo, tip)
                elif rollback or self.owner or (marker is None and start == (-1, "0" * 64)):
                    full_from_snapshot(self.database, self.repo)
                else:
                    self.error = "export was behind before this write"
                    return
            self.error = None
        except Exception as exc:
            self._record_export_exception(exc)

    def pending(self):
        return self.queue.unfinished_tasks

    def drain(self, timeout=30.0):
        """Wait until every batch handed over so far is exported (or
        failed); False if the time ran out."""
        deadline = time.monotonic() + timeout
        while self.queue.unfinished_tasks:
            if time.monotonic() > deadline:
                return False
            time.sleep(0.002)
        return True

    def close(self, timeout=2.0):
        """Give queued work a bounded time and stop waiting for startup's lock."""
        self.begin_cli_exit()
        self.drain(timeout)
        self._stop_startup.set()
        if self._thread is not None:
            self.queue.put(None)
            self._thread.join(timeout)
            self._thread = None
