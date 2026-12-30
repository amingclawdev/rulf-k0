""












import os
import sqlite3
import stat
import time
from collections.abc import Mapping
from contextlib import contextmanager
from functools import wraps
from inspect import signature
from pathlib import Path

from . import (assembly, executor, export as exporter, fork_join, gitlib, library, member_ports, native,
               parallel_definition, projections, runner, tool_cases, tool_dispatch,
               tool_receipts, values)
from . import reverify as rv
from .executor import StartRefused
from . import index as index_module
from .index import read_index
from .loader import (PROCESS_SUFFIX, call_ports, carrier_source, load_files, port_mismatch,
                     record_source, shape_findings, source_refs, thaw)
from .projections import dump  # noqa: F401  (the text of a host-made file)
from . import store as store_module
from . import canonical
from .canonical import loads
from .store import Event, Store


SUPPORTED = {"language": ("python",), "entry": ("run",), "interpreter": (runner.INTERPRETER,)}


def runnable(content):
    ""
    runner.check(content.decode("utf-8"))      # UnicodeDecodeError is a ValueError


def _binding(report, i, contents):
    """Pin or attach the same checked line. Only a file method carries source."""
    entry = report.entries[i]
    if "native" in entry:
        n = entry["native"]
        return {"digest": n["digest"], "language": native.LANGUAGE,
                "entry": f"{n['module']}.{n['function']}", "interpreter": runner.INTERPRETER}
    if (i, "method") not in report.artifacts:
        return None
    m = entry["method"]
    contents[m["digest"]] = report.artifacts[(i, "method")].decode("utf-8")
    return {"digest": m["digest"], "language": m["language"], "entry": m["entry"],
            "interpreter": m.get("interpreter", runner.INTERPRETER)}


def refusal_of(exc):
    """(code, path, message) under which a command answers this refusal; the service answers with the
    first line of the message, except of a stale read or a malformed request."""
    if isinstance(exc, projections.StaleWrite):
        return "stale_read", "read", str(exc)
    if isinstance(exc, projections.UnknownTask):
        return "unknown_task", "task_id", str(exc)
    if isinstance(exc, projections.Malformed):
        return exc.code, exc.field, str(exc)
    if isinstance(exc, (projections.Refused, values.Finding)):
        return exc.code, exc.path, str(exc)
    if isinstance(exc, executor.MethodRefused):
        return projections.METHOD_FAILED, "", str(exc)
    return "refused", "hand_back", f"{type(exc).__name__}: {exc}"


def _names(ports):
    return {p.get("name") for p in ports or () if isinstance(p, Mapping)}


def _outside(value, field):
    ""

    try:
        canonical.check_depth(value)
    except canonical.TooDeep as exc:
        raise projections.Malformed(field, str(exc), "too_deep") from None
    except ValueError as exc:
        raise projections.Malformed(field, str(exc), "not_json") from None


def _half(exc, given):
    """The refusal of a text with half of a surrogate pair, by the argument it stands in. Looked for only after
    the writing of a command has failed for it."""
    for field, value in given.items():
        try:
            canonical.canonical_bytes(value)
        except UnicodeEncodeError:
            return projections.Malformed(f"params/{field}", "A text holds half of a surrogate pair, which has no UTF-8 form", "not_json")
        except ValueError:
            pass
    return exc


def _command(method):
    @wraps(method)
    def run(self, *args, **more):
        try:
            return method(self, *args, **more)
        except UnicodeEncodeError as exc:
            raise _half(exc, dict(list(signature(method).bind(self, *args, **more).arguments.items())[1:])) from None
    return run


class Started(list):
    ""


    @property
    def task(self):
        return self[0]["subject"]


_TRIAL_LOCK = 'memory-tool.owner'


def _private_lock_file(info):
    return (stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
            and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1
            and info.st_size == 0)


def _tool_trial_store(trial):
    """Open the owner-configured memory tool trial under its private native lock."""
    raw = os.fspath(trial) if isinstance(trial, (str, Path)) else None
    if (not isinstance(raw, str) or not os.path.isabs(raw)
            or raw != str(Path(raw).resolve(strict=True))):
        raise ValueError('The tool trial must name its existing canonical absolute directory')
    info = os.lstat(raw)
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError('The tool trial must be a private directory owned by this user')
    entries = os.listdir(raw)
    if entries not in ([], [_TRIAL_LOCK]):
        raise ValueError('The tool trial directory must hold nothing but its owner lock')
    path = os.path.join(raw, _TRIAL_LOCK)
    if not entries:
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                         | os.O_CLOEXEC, 0o600)
        except FileExistsError:
            pass
        else:
            try:
                os.fchmod(fd, 0o600)
            finally:
                os.close(fd)
    info = os.lstat(path)
    if not _private_lock_file(info):
        raise ValueError('The tool trial owner lock must be a private empty regular file')
    lock = store_module._owner_lock(Path(raw) / 'memory-tool', exclusive=True)
    try:
        held = os.fstat(lock.fileno())
        if ((held.st_dev, held.st_ino) != (info.st_dev, info.st_ino)
                or not _private_lock_file(held)):
            raise ValueError('The tool trial owner lock changed while it was opened')
        store = Store(':memory:', memory=True)
    except BaseException:
        lock.close()
        raise
    store._owner = lock
    return store


@contextmanager
def _reported(diff, part):
    """A part of the audit that cannot be read is a finding, not an error."""
    try:
        yield
    except Exception as exc:
        if type(exc) in (ValueError, sqlite3.ProgrammingError, sqlite3.InterfaceError):    # its own word; closed
            raise
        diff.append(f"{part} cannot be read: {exc}")


class Kernel:
    def __init__(self, var_dir, *, host_dir=None, words=None, owner=False,
                 upgrade_writers=None, tool_trial=None, permission_contracts=False,
                 outside=None, outside_ceilings=None, record_ceilings=None):
        is_memory = type(var_dir) is str and var_dir == ':memory:'
        if record_ceilings is not None and (
                owner is not True or type(record_ceilings) is not dict
                or set(record_ceilings) != {'limit', 'bytes'}
                or any(type(n) is not int or n < 1 for n in record_ceilings.values())):
            raise ValueError('record_ceilings: the owner\'s {limit, bytes}, whole numbers from 1')
        if tool_trial is not None and (not is_memory or owner is not True or words is not None
                                       or upgrade_writers is not None):
            raise ValueError('The tool trial requires a memory owner kernel without words '
                             'or upgrade writers')
        if type(permission_contracts) is not bool:
            raise ValueError('permission_contracts must be a bool')
        if (outside is not None or outside_ceilings is not None) and owner is not True:
            raise ValueError('Outside adapters and ceilings are configured by the owner')
        self.outside = executor.outside_adapters(outside, outside_ceilings)
        from .upgrade_writes import appointments
        if is_memory:
            if permission_contracts and (owner is not True or words is not None):
                raise ValueError('Permission contracts require an owner kernel without words')
            policy = appointments(upgrade_writers)
            memory = bool(policy)
            if tool_trial is None and not memory and not permission_contracts:
                raise ValueError('A memory kernel requires a tool trial, upgrade writers or '
                                 'permission contracts')
        else:
            if str(var_dir) == ':memory:':
                raise ValueError('Memory kernels must be named by the exact text :memory:')
            if (owner is not True or permission_contracts is not True or words is not None
                    or type(upgrade_writers) is not dict or not upgrade_writers):
                raise ValueError('Disk kernels require owner=True, permission_contracts=True, '
                                 'upgrade writer appointments and no words')
            policy = None
            memory = False
        self.host_dir = None if host_dir is None else Path(host_dir)
        self.index_path = None if host_dir is None else self.host_dir / "index.json"
        self._trees = {}
        self.loads = 0
        self.last_index = None
        if tool_trial is not None:
            self.store = _tool_trial_store(tool_trial)
        elif is_memory:
            self.store = Store(":memory:", memory=True)
        else:
            var = Path(var_dir)
            self.store = Store(var / "events.sqlite3", repo=var / "library.git", owner=True,
                               permission_contracts=True, upgrade_writers=upgrade_writers)
        try:
            self._tool_owner = (os.getpid(), self.store._owner) if owner is True else None
            if is_memory:
                self.store.ctx.upgrade_writers = policy
                self.store.ctx.permission_contracts = permission_contracts
            elif self.store.read_only:
                raise store_module.StoreNotUpgraded(self.store.path, self.store.format)
            elif not self.store.disk_owner():
                raise ValueError('The disk store is not an active owner session')
            if record_ceilings is not None:
                self.store.ctx.record_ceilings = dict(record_ceilings)
            self.store.ctx.load_check = self._load_errors
            self._reads, self._opened = {}, self.store._tip(self.db)[0]     # reads made for open checkpoints
            self.store.ctx.load_tree = lambda db, oid: self.tree(oid, db)
            self.store.ctx.load_verified_tree = lambda db, oid: self.tree(oid, db, verify=True)
        except BaseException:
            self.store.close()
            raise

    def close(self):
        self.store.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    @property
    def db(self):
        return self.store.db


    def tree(self, tree_oid, db=None, *, verify=False):
        if tree_oid not in self._trees:
            if len(self._trees) > 4:
                self._trees.pop(next(iter(self._trees)))
            self._trees[tree_oid] = load_files(library.files(db or self.db, tree_oid), strict=True)
            self.loads += 1
        elif verify:
            library.files(db or self.db, tree_oid)
        return self._trees[tree_oid]

    def _load_errors(self, db, tree_oid):
        return list(self.tree(tree_oid, db).errors)


    def pin(self, tree, process, carried=True):
        """(index digest, {rule: method}, {digest: content}) for `process`,
        or StartRefused naming every reason at once. Checked: every step
        that binds a rule has that rule's ports; every projection a source
        names can be computed; every system step's rule has a usable index
        entry whose method the host can run. The index and each file it
        names are read once; the bytes checked are the bytes pinned."""
        refusals = {}


        reach = assembly.reach(tree, process)
        owned = [(p, tree.steps[a]) for p in reach for a in tree.processes[p].steps]
        steps = [st for _p, st in owned]


        shape = {st.address: shape_findings(st.data, st.address + "/") for st in steps}

        by_id = {}
        for p, st in owned:
            if not shape[st.address]:
                by_id.setdefault(p, {})[st.id] = st.data
        system = {}
        for p_of, st in owned:
            d = st.data
            rule = d.get("rule")
            called = projections.invocation(d)
            for target in parallel_definition.tool_rules(d):
                system.setdefault(target, st)
            if d.get("role") == "system":
                if isinstance(rule, str):
                    system.setdefault(rule, st)
                elif not isinstance(called, str):
                    refusals[st.address] = "system step binds no rule"
            if isinstance(called, str) and not shape[st.address]:
                p = tree.processes.get(called)
                if p is None:
                    refusals[st.address] = f"calls {called}, not in the pinned tree"
                else:
                    side = port_mismatch(d, call_ports(p.data["definition"]))
                    if side:
                        refusals[st.address] = (f"step and called process {called} {side} "
                                                "differ (names, types, required-ness)")
            if shape[st.address]:
                refusals[st.address] = "; ".join(f"{p}: {why}" for p, why in shape[st.address])
                continue
            if isinstance(rule, str):
                r = tree.rules.get(rule)
                rule_shape = [] if r is None else shape_findings(r.data.get("definition"),
                                                                 rule + "#")
                if r is None:
                    refusals[st.address] = f"binds {rule}, not in the pinned tree"
                elif rule_shape:
                    refusals[st.address] = f"bound rule {rule}: " + "; ".join(
                        f"{p}: {why}" for p, why in rule_shape)
                else:
                    side = port_mismatch(d, r.data["definition"])
                    if side:
                        refusals[st.address] = (f"step and bound rule {rule} {side} differ "
                                                "(names, types, required-ness)")
            for port, source in (d.get("sources") or {}).items():
                if carrier_source(source) is not None and not carried:
                    refusals[f"{st.address}/sources/{port}"] = (
                        "reads the task's carrier, and the task is started without one")
                r = record_source(source)
                for k, n in self.store.ctx.record_ceilings.items() if r else ():
                    if r.get(k, 0) > n:
                        refusals[f"{st.address}/sources/{port}"] = (
                            f"declares {k} {r[k]}, above the owner's ceiling {n}")
                for ref in source_refs(source, True):     # shape passed: a list
                    head, sep, name = ref.rpartition(".projection.")
                    mine = by_id.get(p_of, {})
                    if sep and head in mine and name in _names(mine[head].get("projection")) \
                            and name not in _names(mine[head].get("outputs")):

                        refusals[f"{st.address}/sources/{port}"] = (
                            f"projection {name} of step {head} is a text the host cannot "
                            f"compute; only a projection named after an output is read")
        index, methods, contents = None, {}, {}
        self.last_index = None
        if system:
            report, why = self._index(tree)
            if report is None:
                for rule in system:
                    refusals[rule] = why
                if why != "no index":
                    raise StartRefused(refusals)
            else:
                self.last_index = report
                index = report.digest
                for rule in system:
                    named = (report.lines or {}).get(rule, ())
                    mine = [f"{f.code} at {f.path.split('#', 1)[-1]}" for f in report.findings
                            for i in named
                            if f.path.endswith(f"#entries/{i}") or f"#entries/{i}/" in f.path]
                    i = report.line(rule)
                    if not named:
                        refusals[rule] = "no index entry"
                    elif i is None:
                        refusals[rule] = "index entry not usable: " + "; ".join(mine)
                    else:
                        methods[rule] = _binding(report, i, contents)
                        if methods[rule] is None:
                            refusals[rule] = "index entry has no method"
        if refusals:
            raise StartRefused(refusals)
        return index, methods, contents

    def _index(self, tree):
        ""


        if self.index_path is None or not os.path.lexists(self.index_path):
            return None, "no index"
        try:
            here = self.host_dir.resolve()
            with index_module.open_inside(str(here), str(here / "index.json")) as f:
                data = f.read(index_module.READ_LIMIT + 1)
        except (OSError, index_module.LinkInPath) as exc:
            return None, f"index unreadable: {exc}"
        if len(data) > index_module.READ_LIMIT:
            return None, "index larger than its read limit"
        return read_index(str(self.index_path), tree, data=data, supported=SUPPORTED,
                          runnable=runnable, outside=self.outside), None

    # -- commands ----------------------------------------------------------
    def _prepare(self, tree, process, params, carried=True):
        if not isinstance(process, str):
            raise projections.Malformed("params/process", "Expected a process path")
        if tree is None or process not in tree.processes:
            raise projections.Refused(projections.UNKNOWN_PROCESS,
                                      f"Unknown process {process} in the pinned publication",
                                      "params/process")
        index, methods, contents = self.pin(tree, process, carried)
        executor.check_compilers(methods, tree, self.outside, self.db)
        executor.no_variable(self.outside, tree, assembly.reach(tree, process), methods.get)
        snap = assembly.compose(tree, process, params, methods)
        if getattr(self.store.ctx, 'permission_contracts', False) is True:
            from . import appointments as permission_appointments
            snap = permission_appointments.pin(tree, snap)
        from . import task_requirements
        task_requirements._check_refs(self.db, snap.get("task_requirements", ()))


        report = self.last_index
        if report is None:
            report, _ = self._index(tree)
        cases = {}
        if report is not None:
            for path in snap["members"]:
                i = report.line(path)
                if i is not None and "cases" in report.entries[i]:
                    cases[path] = report.entries[i]["cases"]["digest"]
        assembly.require_tool_evidence(self.db, snap, methods, cases)
        return snap, index, methods, contents, cases

    @_command
    def record_words(self, record, *, actor, owner, authorized=()):
        """Owner-only Python port. Recorder appointments come from the trusted caller."""
        from . import word_records
        return word_records.record(self.store, record, actor=actor, owner=owner, authorized=authorized)

    def word(self, identifier):
        from . import word_records
        with self.store.snapshot():
            return word_records.get(self.db, identifier)

    @_command
    def assemble(self, process, parameters=None, *, publication, series_id=None, name=None,
                 description=None, actor="system"):
        """Return a digest. A name creates a series, an id extends one."""
        _outside(parameters, "params/parameters")
        series = {k: v for k, v in (("series_id", series_id), ("name", name),
                                    ("description", description)) if v is not None}
        projections.check_series_fields(series)
        if series_id is not None and (name is not None or description is not None):
            raise projections.Malformed("params/series_id", "Use update_series to edit attributes")
        if description is not None and name is None:
            raise projections.Malformed("params/description", "Supply a name to create a series")

        def plan(store):
            pub = library.current(store.db)
            if (pub["commit_oid"] if pub else None) != publication:
                raise projections.StaleWrite(f"Publication moved from {publication}")
            tree = self.tree(pub["tree"]) if pub else None
            snap, _, methods, _, cases = self._prepare(tree, process, assembly.parameters(parameters))
            body = assembly.keep(store.db, store.ctx, snap)
            body.update(process=process, parameters=assembly.keep_members(store.db, store.ctx, parameters), methods=methods, cases=cases, **series)
            subject = "assembly:" + body["snapshot"]
            yield Event("assembly_recorded", subject, subject, body, actor=actor,
                        from_digest=store.head("runs", subject))

        return self.store.append(plan=plan)[0]["body"]["snapshot"]

    @_command
    def update_series(self, series_id, *, publication, name=None, description=None, actor="system"):
        """Change either attribute without registering another version."""
        body = {"series_id": series_id}
        if name is not None:
            body["name"] = name
        if description is not None:
            body["description"] = description
        projections.check_series_fields(body)

        def plan(store):
            pub = library.current(store.db)
            if (pub["commit_oid"] if pub else None) != publication:
                raise projections.StaleWrite(f"Publication moved from {publication}")
            subject = "series:" + series_id
            yield Event("series_changed", subject, subject, body, actor=actor,
                        from_digest=store.head("runs", subject))

        return self.store.append(plan=plan)[0]

    def snapshot(self, digest, *, task_id=None):
        with self.store.snapshot():
            if not projections.holds(self.store, "assembly", "task_snapshot"):   # format 3
                raise projections.Refused("unknown_snapshot", f"No assembly {digest}", "snapshot")
            return assembly.describe(self.db, digest, task_id)

    def value(self, name):
        """The value behind a reference `{"kind": "value", "name": name}` that a reading gave."""
        with self.store.snapshot():
            row = self.db.execute("SELECT 1 FROM value_ref WHERE oid=? AND kind='blob'", (name,)).fetchone()
            if row is None:
                given = fork_join.held_value(self.db, name)
                if given is not None:
                    return dict(given, name=name)
                raise projections.Refused("absent_value", f"No event of this store holds a value {name}", "name")
            return {"name": name, "value": values.resolve(self.db, [{}, {"value": {"kind": "value", "name": name}}])["value"]}

    def snapshot_series(self, digest=None):
        """All series in creation order, or those containing this version
        in the order they registered it."""
        with self.store.snapshot():
            if not projections.holds(self.store, "assembly_series", "assembly_version"):
                return []
            query = "SELECT series_id, name, description FROM assembly_series"
            if digest is None:
                rows = self.db.execute(query + " ORDER BY seq")
            else:
                rows = self.db.execute(query + " JOIN assembly_version v USING(series_id) "
                                       "WHERE v.digest=? ORDER BY v.seq", (digest,))
            return [dict(row) for row in rows]

    def snapshot_versions(self, series_id):
        with self.store.snapshot():
            if not projections.holds(self.store, "assembly_version"):
                return []
            return [r[0] for r in self.db.execute(
                "SELECT digest FROM assembly_version WHERE series_id=? ORDER BY seq", (series_id,))]

    def task_snapshot(self, task):
        with self.store.snapshot():
            projections.task_row(self.db, task)
            return self.store.ctx.snapshot_id(self.db, task)

    @_command
    def start(self, label=None, process=None, inputs=None, *, actor="system", publication,
              wrappers=None, carrier=None, snapshot=None, parameters=None, requirement=None):
        ""




















        _outside(inputs, "params/inputs")
        if carrier is not None and not (
                isinstance(carrier, dict) and set(carrier) == {"task", "head"}
                and isinstance(carrier["task"], str)
                and (carrier["head"] is None or isinstance(carrier["head"], str))):
            raise projections.Malformed("read/carrier", "A carrier is {task, head}")
        _outside(wrappers, "params/wrappers")
        _outside(parameters, "params/parameters")
        if snapshot is not None and (not isinstance(snapshot, str) or process is not None
                                     or wrappers is not None or parameters is not None):
            raise projections.Malformed("params/snapshot", "A snapshot fixes the process and gates")
        if parameters is not None and process is None:
            raise projections.Malformed("params/parameters", "Assembly requires a process")
        runs = process is not None or snapshot is not None
        if requirement is not None:
            _outside(requirement, "params/requirement")
            found = projections.requirement_finding(requirement)
            if found is not None:
                raise projections.Malformed(
                    "params/requirement" + (f"/{found[0]}" if found[0] else ""),
                    f"Requirement: {found[1]}")
            if not runs:
                raise projections.Malformed("params/requirement",
                                            "A start without a process takes no requirement")

        def created(store):
            pub = library.current(store.db)


            if (pub["commit_oid"] if pub else None) != publication:
                raise projections.StaleWrite(
                    f"Publication moved from {publication} to {pub['commit_oid'] if pub else None}")
            if carrier is not None:
                row = projections.task_row(store.db, carrier["task"])
                branch = store.db.execute("SELECT oid FROM branch WHERE task=?",
                                          (carrier["task"],)).fetchone()
                current = branch[0] if branch else row["publication"]
                if current != carrier["head"]:
                    raise projections.StaleWrite(
                        f"Carrier {carrier['task']} moved from {carrier['head']} to {current}")
            if runs:
                projections._run_requirement(
                    {"body": {} if requirement is None else {"requirement": requirement}}, True)
            body = {"process": process, "inputs": {} if inputs is None else inputs}
            if carrier is not None:
                body["carrier"] = dict(carrier)
            if label is not None:
                body["label"] = label
            if wrappers is not None:
                body["wrappers"] = wrappers
            seq, previous = store._tip(store.db)
            tid = projections.task_id(seq + 1, previous)
            tree = self.tree(pub["tree"], store.db) if pub else None
            if process is not None or snapshot is not None:
                if snapshot is not None:
                    pinned = assembly.read(store.db, snapshot)
                    entry, params = pinned["entry"], assembly.saved_parameters(store.db, snapshot)
                    body["process"] = entry
                    try:
                        prepared = self._prepare(tree, entry, params)
                        if canonical.digest(prepared[0]) != snapshot:
                            fresh = prepared[0]["members"]
                            old = pinned["members"]
                            changed = sorted(path for path in fresh.keys() | old.keys()
                                             if fresh.get(path) != old.get(path))
                            raise ValueError("Changed members: " + ", ".join(changed))
                    except ValueError as exc:
                        raise projections.Refused("snapshot_stale", f"{snapshot}: {exc}",
                                                  "params/snapshot") from None
                    if carrier is None:
                        assembly.require_no_carrier(pinned)
                else:
                    params = assembly.parameters(parameters, wrappers)
                    prepared = self._prepare(tree, process, params, carrier is not None)
                    # task_created doubles as the implicit assembly event.
                    body["parameters"] = parameters
                snap, index, methods, contents, cases = prepared
                body["inputs"] = member_ports.start(snap, body["inputs"])
                if requirement is not None:


                    actual = canonical.digest(snap)
                    if requirement.get("snapshot", actual) != actual:
                        raise projections.Refused(
                            projections.REQUIREMENT_CONFLICT,
                            f"The requirement was confirmed for {requirement['snapshot']}; "
                            f"this start is {actual}", "params/requirement/snapshot")
                    body["requirement"] = dict(requirement, snapshot=actual)
                body.update(assembly.keep(store.db, store.ctx, snap))
                if "parameters" in body:
                    body["parameters"] = assembly.keep_members(store.db, store.ctx, parameters)
                if cases:
                    body["cases"] = cases
                if index is not None:
                    body["index"] = index
                if methods:
                    body["methods"] = methods
                new = {d: c for d, c in contents.items() if not store.db.execute(
                    "SELECT 1 FROM artifact WHERE digest=?", (d,)).fetchone()}
                if new:
                    body["artifacts"] = new
            return Event("task_created", tid, tid, body, actor=actor,
                         from_digest=store.head("runs", tid))
        return Started(self.store.append(plan=executor.walk(self, None, first=(created,))))

    def run_branches(self, task, *, lanes=2, history=None):
        """Dispatch open tools. History is explicit per reusable calculation only."""
        return tool_dispatch.run_branches(self, task, lanes=lanes, history=history)

    @_command
    def retry_branch(self, task, failure, *, actor):
        """Authorize the next attempt of the branch at this failure sequence."""
        return tool_dispatch.retry_branch(self, task, failure, actor=actor)

    @_command
    def hand_back(self, task, checkpoint, outputs, *, actor):
        """`checkpoint`: the one the caller read; a closed one is StaleWrite."""
        taken = []
        try:
            _outside(outputs, "params/outputs")
            accepted = self.store.append(plan=executor.hand_back(self, task, checkpoint, outputs, actor, taken))
        except store_module.STORE_REFUSALS:     # this store writes nothing now
            raise
        except ValueError as exc:
            if isinstance(exc, UnicodeEncodeError):
                exc = _half(exc, {"outputs": outputs})
            code, path, message = refusal_of(exc)
            command, detail = (self.store.receipt or (None, None))[:2], ""
            first = (message.splitlines() or [code])[0]
            if command[0] and first != message and not isinstance(exc, (projections.StaleWrite, projections.Malformed)):
                message, detail = first, message
            self.refused_hand_back(task, checkpoint, outputs, actor, code, path, message, bool(taken),
                                   *command, detail=detail)
            raise exc
        self._reads.pop(checkpoint, None)
        return accepted

    def refused_hand_back(self, task, checkpoint, outputs, actor, code, path, message, taken,
                          command_id=None, request_digest=None, detail=""):
        """Leave the record of a refused hand-back to a checkpoint an agent or a person was given.
        `taken`: the answer itself was accepted, what followed was not. Nothing of the task changes,
        except that at the number its step declares the step fails, by an event."""
        with self.store.snapshot():
            at = projections.answered_checkpoint(self.db, task, checkpoint)
            if at is None or command_id is not None and self.db.execute(
                    "SELECT 1 FROM refusal WHERE command_id=? AND request_digest IS ? AND code=?",
                    (command_id, request_digest, code)).fetchone():
                return
        try:
            answer = canonical.digest(outputs)
        except ValueError:
            answer = None
        actor = actor if type(actor) is str else ""         # refused for that; there is no name to keep
        holds = actor == at["holder"] or ":" not in at["holder"] and actor.startswith(at["holder"] + ":")
        self.store.record_refusal(dict(
            task_id=task, checkpoint=checkpoint, step=at["step"], execution=at["execution"], actor=actor,
            command_id=command_id, request_digest=request_digest, code=code, path=path,
            message=message[:1000], detail=detail[:1000], answer=answer,
            counted=int(at["open"] and holds and not taken and (
                type(outputs) is not dict or path.removeprefix("params/").partition("/")[0] == "outputs"))),
            lambda store: self._refusals_reached(store, task, checkpoint))

    @staticmethod
    def _refusals_reached(store, task, checkpoint):
        """The failure of a step at the declared number of refused answers, or nothing."""
        db = store.db
        ev = projections._evidence(db, task)
        cp = db.execute("SELECT * FROM checkpoint WHERE task_id=? AND state='open'", (task,)).fetchone()
        if store.ctx.refused != checkpoint or ev is None or ev["paused"] is not None or cp is None or cp["id"] != checkpoint:
            return
        most = projections.refusal_limit(db, store.ctx, projections.task_row(db, task), cp)
        if most is not None and projections.refused_answers(db, checkpoint) + 1 >= most[0]:     # with this one
            count = f"{most[1]} answers" if type(most[1]) is int else "As many answers as the step's parameter allows"
            yield Event("run_failed", task, task, {
                "code": projections.REFUSAL_LIMIT, "reason": f"{count} to checkpoint {checkpoint} were refused"},
                from_digest=store.head("runs", task))

    def refusals(self, task, checkpoint=None):
        """The refused hand-backs of a task, how many count at each checkpoint, and where the step
        has failed for them and was not retried."""
        with self.store.snapshot():
            projections.task_row(self.db, task)
            rows = [dict(r) for r in self.db.execute(
                "SELECT * FROM refusal WHERE task_id=? AND (? IS NULL OR checkpoint=?) ORDER BY n",
                (task, checkpoint, checkpoint))]
            counted = {}
            for r in rows:
                if r["counted"]:
                    counted[r["checkpoint"]] = counted.get(r["checkpoint"], 0) + 1
            stopped = [r[0] for r in self.db.execute(
                "SELECT x.checkpoint FROM run_evidence e JOIN run_exception x ON x.seq=e.paused "
                "WHERE e.task=? AND x.kind=?", (task, projections.REFUSAL_LIMIT))]
            return {"refusals": rows, "counted": counted, "stopped": stopped}

    def read_for_step(self, task, checkpoint, kind, args, answer):
        """Note one interface read an agent or person made for its open checkpoint. In memory
        until the hand-back lists it: a read writes nothing."""
        with self.store.snapshot():
            cp = self.db.execute("SELECT * FROM checkpoint WHERE task_id=? AND state='open'",
                                 (task,)).fetchone()
            if cp is None or cp["id"] != checkpoint or cp["holder"] == "system" \
                    or fork_join.issued(self.db, task, checkpoint) is not None or self.db.execute(
                        "SELECT 1 FROM wrapper_checkpoint WHERE id=?", (checkpoint,)).fetchone():
                raise projections.Refused(projections.NO_OPEN_CHECKPOINT,
                                          f"No open checkpoint {checkpoint} of an agent's or person's "
                                          f"step of {task}", "checkpoint")
            if len(self._reads) > 256:          # those of checkpoints closed another way
                still = {r[0] for r in self.db.execute("SELECT id FROM checkpoint WHERE state='open'")}
                self._reads = {c: r for c, r in self._reads.items() if c in still}
            noted = self._reads.setdefault(checkpoint, [])
            if len(noted) >= projections.RECORD_BOUNDS["limit"]:
                raise projections.Refused(projections.RECORD_RANGE, "More reads than one step may list",
                                          "checkpoint")
            note = {"kind": kind, "args": args, "answer": canonical.digest(answer),
                    "after": self.store._tip(self.db)[0]}
            if kind == "file" and answer["text"] is not None:
                note["object"] = gitlib.object_id("blob", answer["text"].encode())[0]
            if kind == "snapshot":
                pinned = self.task_snapshot(task)
                own = assembly.by_reference(assembly.read(self.db, pinned))
                if canonical.digest({k: v for k, v in answer.items() if k != "evidence"}) != canonical.digest(own):
                    note["unlike"] = projections.answered_unlike(own["members"], answer.get("members"))
            noted.append(note)

    def step_reads_of(self, cp):
        """What the hand-back of `cp` lists, or None: the reads that named it, whoever made them.
        Not `since_opening` when the checkpoint is older than this kernel: what was read before is lost."""
        noted = self._reads.get(cp["id"])
        return None if not noted else {"list": list(noted), "since_opening": cp["issued_seq"] > self._opened}

    def step_reads(self, task, last=None):
        """The reads of a task's steps (see projections.step_reads). Writes nothing."""
        with self.store.snapshot():
            tip = self.store._tip(self.db)[0]
            return projections.step_reads(self.db, task, tip if last is None else min(last, tip),
                                          projections.RECORD_BOUNDS)

    @_command
    def retry(self, task, failure, *, actor):
        ""







        if type(failure) is not int or failure <= 0:
            raise projections.Malformed("read/failure", "The seq of the failure read (an integer > 0)")
        if not isinstance(actor, str) or actor.partition(":")[0] not in ("agent", "person"):
            raise projections.Malformed("actor", "A retry is an agent's or person's command")
        return self.store.append(plan=executor.retry(self, task, failure, actor))

    def _library(self, task, kind, body, actor):
        def plan(store):
            yield Event(kind, task, task, body, stream="library", actor=actor, by_hand=True,
                        from_digest=store.head("library", task))
        return self.store.append(plan=plan)[0]

    @_command
    def write(self, task, path, text, *, actor, head, for_=None):
        ""



        projections.check_path(path)
        body = {"path": path, "text": text, "head": head}
        if for_ is not None:
            body["for"] = for_
        return self._library(task, "node_written", body, actor)

    @_command
    def write_step(self, task, path, definition, *, actor, head, before, for_=None):
        """One step inside a process file. `head` and `before` (the step's
        digest) are what the caller read; either moved is StaleWrite."""
        projections.check_path(path)
        if not path.endswith(PROCESS_SUFFIX):
            raise projections.Malformed("params/path", "A step lives in a process file", "bad_path")
        if not isinstance(definition, dict):
            raise projections.Malformed("params/definition", "A step definition is an object")
        _outside(definition, "params/definition")
        body = {"path": path, "step": definition.get("id"), "definition": definition,
                "head": head, "before": before}
        if for_ is not None:
            body["for"] = for_
        return self._library(task, "node_written", body, actor)

    @_command
    def publish(self, task, *, actor, head, base):
        ""



        return self._library(task, "snapshot_assembled", {"head": head, "base": base}, actor)


    def _candidate(self, store, task, head):
        """(candidate tree oid, loaded tree) after the stale check of `head`."""
        row = projections.task_row(store.db, task)
        branch = store.db.execute("SELECT oid, tree FROM branch WHERE task=?", (task,)).fetchone()
        current, tree = (branch[0], branch[1]) if branch else (row["publication"], row["tree"])
        if head != current:
            raise projections.StaleWrite(f"Branch of {task} moved from {head} to {current}")
        return tree, self.tree(tree, store.db)

    @_command
    def attach(self, task, path, *, actor, head):
        ""



        projections.check_path(path)

        def plan(store):
            tree_oid, tree = self._candidate(store, task, head)
            if getattr(store.ctx, 'permission_contracts', False) is True:
                from . import command_access
                command_access.precheck(store, task, actor, 'attach', path)
            if path not in tree.rules and path not in tree.processes:
                raise projections.Refused(projections.NOT_A_NODE,
                                          f"{path} is no rule or process of the candidate",
                                          "params/path")

            projections.require_idle_carrier(store.db, task, path)
            files = {path}
            if path in tree.processes:
                for address in tree.processes[path].steps:
                    step = tree.steps[address].data
                    files.update(parallel_definition.tool_rules(step))
                    called = projections.invocation(step)
                    if called in tree.processes:
                        files.add(called)
            library.check_files(store.db, tree_oid, files)
            report, why = self._index(tree)
            if report is None:
                raise projections.Refused(projections.INDEX_ENTRY, why, "params/path")
            key = "rule" if path in tree.rules else "process"
            named = (report.lines or {}).get(path, ())
            mine = [f"{f.code}: {f.detail}" for f in report.findings for n in named
                    if f.path.endswith(f"#entries/{n}") or f"#entries/{n}/" in f.path]
            i = report.line(path)
            contents = {}
            method = _binding(report, i, contents) if i is not None and key == "rule" else None
            if i is None or (i, "cases") not in report.artifacts or (key == "rule" and not method):
                raise projections.Refused(
                    projections.INDEX_ENTRY,
                    f"No usable index entry with method and cases for {path}"
                    + (": " + "; ".join(mine) if mine else ""), "params/path")
            cases = report.artifacts[(i, "cases")].decode("utf-8")
            executor.check_case_shapes(executor.read_cases(cases, path), tree, path)
            entry = report.entries[i]
            contents[entry["cases"]["digest"]] = cases
            body = {"path": path, "head": head, "cases": entry["cases"]["digest"],
                    "locations": {part: entry[part]["location"] for part in ("method", "cases")
                                  if part in entry}}
            if method:
                body["method"] = method
            new = {d: c for d, c in contents.items() if not store.db.execute(
                "SELECT 1 FROM artifact WHERE digest=?", (d,)).fetchone()}
            if new:
                body["artifacts"] = new
            yield store_module.Event("node_attached", task, task, body, stream="library",
                                     actor=actor, by_hand=True,
                                     from_digest=store.head("library", task))
        return self.store.append(plan=plan)[0]

    @_command
    def verify(self, task, path, *, actor, head):
        ""


        projections.check_path(path.partition("#")[0])

        def plan(store):
            db = store.db
            tree_oid, branch_tree = self._candidate(store, task, head)
            if getattr(store.ctx, 'permission_contracts', False) is True:
                from . import command_access
                command_access.precheck(store, task, actor, 'verify', path)
            view = projections.View(db, task, candidate=True)
            row = view.row(path)
            if row is None:
                raise projections.Refused(projections.NOT_A_NODE,
                                          f"{path} is no member of the candidate", "params/path")

            def content(d):
                return db.execute("SELECT content FROM artifact WHERE digest=?", (d,)).fetchone()[0]

            def attached(address):
                att = view.attach(address)
                if att is None or att["cases"] is None or (
                        row["kind"] != "process" and att["method"] is None):
                    raise projections.Refused(projections.NOT_ATTACHED,
                                              f"Nothing attached to {address}", "params/path")
                return att
            budget = executor.Budget()
            body = {"path": path, "head": head}
            tools = None
            if row["kind"] in ("rule", "step"):
                rule = path
                if row["kind"] == "step":
                    library.check_files(db, tree_oid, (path.partition("#")[0],))
                    step = branch_tree.steps[path].data
                    rule = step.get("rule") if step.get("role") == "system" else None
                    if not isinstance(rule, str):
                        raise projections.Refused(
                            projections.NOT_VERIFIABLE,
                            f"{path} is not a system step binding a rule", "params/path")
                library.check_files(db, tree_oid, (rule,))
                att = attached(rule)
                if row["kind"] == "step":
                    executor.no_variable(self.outside, branch_tree, (path.partition("#")[0],),
                                         view.tool_binding, (path,))


                declared = (step.get("outputs", []) if row["kind"] == "step"
                            else thaw(branch_tree.rules[rule].data)["definition"].get("outputs", []))
                source = executor.implementation(db, rule, loads(att["method"]),
                                                 self.outside, view)
                if isinstance(source, executor.Outside):
                    executor.ready(view, source.adapter, rule)
                origin = view.module(loads(att["method"]))
                executor.same_build(origin, rule, lambda p: (view.row(p) or {"digest": None})["digest"])
                budget.admit([source])
                cases = executor.module_cases(
                    db, origin, executor.read_cases(content(att["cases"]), rule))
                mine = branch_tree.rules[rule].data["definition"]
                cases = [executor.member_case(rule, mine, c) for c in cases]
                compared = [c for c in cases if self.outside and "runs" in c]
                if compared:
                    cases = [c for c in cases if "runs" not in c]
                body["results"] = executor.verify_rule(source, cases, budget, path, thaw(declared))
                if isinstance(source, executor.Outside):
                    source.again(cases, body["results"], budget.deadline - time.monotonic())
                body["results"] += [executor.differential(
                    db, view, rule, source, c, thaw(declared), self.outside, budget)
                    for c in compared]
            else:
                if path in branch_tree.processes:
                    processes = assembly.reach(branch_tree, path)
                    files = set(processes)
                    for process in processes:
                        for address in branch_tree.processes[process].steps:
                            step = branch_tree.steps[address].data
                            files.update(parallel_definition.tool_rules(step))
                            rule = step.get("rule")
                            if (step.get("role") == "system" and isinstance(rule, str)
                                    and not projections.invocation(step)):
                                files.add(rule)
                    library.check_files(db, tree_oid, files)
                    executor.no_variable(self.outside, branch_tree, processes, view.tool_binding)
                    tools = tool_cases.prepare(view, branch_tree, path)
                att = attached(path)
                program = None
                if tools is None and path in branch_tree.processes:
                    program = executor.program(db, view, branch_tree, processes, path,
                                               self.outside)
                obj = store.ctx.process(db, tree_oid, path)
                sources = {}
                for st in obj.get("steps", []):
                    if isinstance(st, dict) and st.get("role") == "system" \
                            and not projections.invocation(st):
                        if tools is not None and "parallel" in st:
                            continue  # checked control sources are in the plan
                        ratt = view.attach(st.get("rule"))
                        if ratt is None or ratt["method"] is None:
                            raise projections.Refused(
                                projections.NOT_ATTACHED,
                                f"No method attached to {st.get('rule')}", "params/path")
                        sources[st["rule"]] = executor.implementation(
                            db, st["rule"], loads(ratt["method"]), self.outside, view)
                if program is None:     # an executor's methods were built with it
                    budget.admit(sources.values())
                if tools is None:
                    cases = executor.read_cases(content(att["cases"]), path)
                    executor.check_call_exits(cases, branch_tree, path)
                else:
                    cases = executor.read_cases(tool_cases.artifact(view, att["cases"], path), path)
                    executor.check_case_shapes(cases, branch_tree, path)
                body["results"] = [executor.run_process_case(obj, path, c, sources, budget,
                                                             tools=tools)
                                   for c in cases] if program is None else program.verify(cases)
            event = Event("verification_recorded", task, task, body, stream="library",
                          actor=actor, by_hand=True, from_digest=store.head("library", task))
            if tools is None:
                yield event
            else:
                # The command remains attributable to its caller. Only the
                # results of this walk are authorized for the paired record.
                with tool_receipts.owner_event(store.ctx, event):
                    yield event
        return self.store.append(plan=plan)[0]

    def verification(self, task, path):
        ""


        with self.store.snapshot():
            view = projections.View(self.db, task, candidate=task is not None)
            row, att = view.row(path), view.attach(path)
            ok, why = view.verified(path)
            seq, record = view.counted(path)
            modules = view.modules(path) if row else None
            return {**({"modules": modules} if modules else {}), "path": path, "kind": row["kind"] if row else None,
                    "stored": row["state"] if row else None,
                    "state": projections.VERIFIED if ok else (row["state"] if row else None),
                    "method": loads(att["method"]) if att and att["method"] else None,
                    "cases": att["cases"] if att else None,
                    "record": record, "record_seq": seq,
                    "counts": ok, "reason": why}

    @_command
    def abandon(self, task, *, actor):
        ""



        def plan(store):
            projections.task_row(store.db, task)        # undone or unknown id first
            yield Event("task_ended", task, task,
                        {"exit": projections.ABANDONED, "abandon": True}, actor=actor,
                        by_hand=True, from_digest=store.head("runs", task))
        return self.store.append(plan=plan)[0]

    @_command
    def rollback(self, target, *, actor, tip):
        """`tip`: the hash of the last event the caller read (`tip()`)."""
        return self.store.append(Event("rollback", "store", "store", {"target": target},
                                       actor=actor, from_digest=tip))[0]


    def tip(self):
        with self.store.snapshot():
            return self.store._tip(self.db)

    def task(self, task):
        with self.store.snapshot():
            row = self.db.execute("SELECT * FROM task WHERE id=?", (task,)).fetchone()
            if row is None or not row["inputs"].startswith("["):
                return row
            # Preserve the Python API's sqlite3.Row with JSON text in inputs. Members by reference (S14).
            inputs = canonical.canonical_bytes(member_ports.shown(
                self.db, task, "task_created", None, {"inputs": loads(row["inputs"])})["inputs"])
            return self.db.execute(
                "SELECT id, process, publication, publication_seq, tree, index_digest, "
                "? AS inputs, state, position, exit, created_seq, ended_seq, label "
                "FROM task WHERE id=?", (inputs.decode(), task)).fetchone()

    def checkpoint(self, task):
        """Return the open checkpoint, including issued evidence for interval work."""
        return self._checkpoint(task, with_inputs=False)

    def _checkpoint(self, task, *, with_inputs):
        with self.store.snapshot():
            row = self.db.execute("SELECT * FROM checkpoint WHERE task_id=? AND state='open'",
                                  (task,)).fetchone()
            if row is None:
                return fork_join.aggregate(self.db, task)
            cp = dict(row)
            # Bind evidence to this issue even after a restart or a later return to the same step.
            issued = self.db.execute("SELECT body FROM event WHERE seq=?", (row["issued_seq"],)).fetchone()
            body = loads(issued[0]) if issued else {}
            if "redo" in body:
                cp["redo"] = body["redo"]
            if "task_requirements" in body:
                cp["task_requirements"] = body["task_requirements"]
            if with_inputs or "redo" in body or "interval" in (body.get("seen") or {}):
                if row["holder"] == "system" and body.get("inputs") is not None:    # nobody is given it to answer
                    body = member_ports.shown(self.db, task, "checkpoint_issued", row["step"], body)
                    cp["inputs"] = body["inputs"]
                else:
                    cp["inputs"] = values.resolve(self.db, body.get("inputs"))
                if "seen" in body:
                    cp["seen"] = body["seen"]
            return cp

    def branches(self, task):
        ""

        with self.store.snapshot():
            projections.task_row(self.db, task)
            if not projections.holds(self.store, "branch_group", "branch_issue"):
                return None
            return fork_join.read(self.db, task)

    def tasks_with_requirement(self, digest):
        """Ids of tasks whose pinned task requirements include `digest` (read-only)."""
        from . import task_requirements
        with self.store.snapshot():
            return task_requirements.tasks(self.db, digest)

    def _pinned_tree(self, task):
        """Read the tree id in the caller's snapshot without resolving task inputs."""
        return self.db.execute("SELECT tree FROM task WHERE id=?", (task,)).fetchone()[0]

    def states(self, task=None):
        """Latest published states, or those of the publication the task pinned."""
        with self.store.snapshot():
            if task is None:
                return projections.states(self.db)

            members = projections.tree_members(self.tree(self._pinned_tree(task)))
            return projections.states(self.db, task, members=members)

    def module_kinds(self, task=None, candidate=False):
        """Beside states() or candidate_states(): {address: {rule: kind}} of the nodes that stand
        on executable modules (T0275 S10)."""
        with self.store.snapshot():
            found = projections.states(self.db, task, candidate=candidate) if task is None \
                or candidate else self.states(task)
            view = projections.View(self.db, task, candidate=candidate)
            return {a: k["modules"] for a in found if (k := view.module_kinds(a))}

    def candidate_states(self, task):
        ""

        with self.store.snapshot():
            return projections.states(self.db, task, candidate=True)

    def relations(self, task, parent):
        ""


        with self.store.snapshot():
            row = projections.task_row(self.db, task)
            b = self.db.execute("SELECT oid, tree FROM branch WHERE task=?", (task,)).fetchone()
            head, tree = (b[0], b[1]) if b else (row["publication"], row["tree"])
            return projections.tree_relations(self.db, tree, parent.strip("/"), head or "")

    def scope(self, task, path, head=None):
        ""








        with self.store.snapshot():
            row = projections.task_row(self.db, task)
            if row["process"] is not None:      # a process run, even one on a carrier
                raise projections.Refused(
                    rv.NOT_A_LIBRARY_TASK, f"Task {task} is a run of {row['process']}, "
                    "not a library task; name the library task whose candidate to read",
                    "task_id")
            b = self.db.execute("SELECT oid, tree FROM branch WHERE task=?", (task,)).fetchone()
            now, tree = (b[0], b[1]) if b else (row["publication"], row["tree"])
            if head is not None and head != now:
                raise projections.StaleWrite(f"Carrier {task} moved from {head} to {now}")
            return projections.tree_scope(self.db, tree, path, now or "")

    def outputs(self, task):
        ""

        with self.store.snapshot():
            return projections.task_outputs(self.db, self.store.ctx, task)

    def earlier(self, task, process, port, done):
        ""


        with self.store.snapshot():
            pub = library.current(self.db)      # rules_now: at the latest publication
            return projections.earlier_run(self.db, task, process, port, list(done),
                                           now_tree=None if pub is None else pub["tree"])

    def review(self, task):
        ""

        with self.store.snapshot():
            return projections.run_review(self.db, task)

    def certification(self, digest):
        ""



        with self.store.snapshot():
            if projections.holds(self.store, "run_evidence", "run_exception"):
                return projections.certification(self.db, digest)
            before = (self.db.execute("SELECT count(*) FROM task_snapshot WHERE digest=?",
                                      (digest,)).fetchone()[0]
                      if projections.holds(self.store, "task_snapshot") else 0)
            return {"form": projections.EVIDENCE_FORM, "digest": digest, "status": "not_run",
                    "certified_by": None, "cancelled_by": None,
                    "counts": {"runs": 0, "open": 0, "declared": 0, "exceptional": 0,
                               "ineligible": 0, "before_requirements": before}}

    def reverify(self, base, *, target=None, task=None, required=()):
        ""








        rv.check_seq(base, "base")
        if (target is None) == (task is None):
            raise projections.Malformed("target", "Exactly one of a target publication or a task")
        if target is not None:
            rv.check_seq(target, "target")
        elif not isinstance(task, str) or not task:
            raise projections.Malformed("task_id", "A task id")
        required = rv.check_required(required)
        with self.store.snapshot():
            if not projections.holds(self.store, "publication", "published_state",
                                     "published_attach", "verification", "candidate_state"):
                raise projections.Refused(rv.REVERIFY_UNAVAILABLE,
                                          "This store holds no verification tables", "base")
            db = self.db
            b = rv.publication(db, base, "base")
            if target is not None:
                t = rv.publication(db, target, "target")
                if t["seq"] < b["seq"]:
                    raise projections.Refused(rv.BASE_AFTER_TARGET, f"Publication {base} comes "
                                              f"after the target {target}", "base")
                head = {"kind": "publication", "seq": t["seq"], "commit": t["commit_oid"],
                        "tree": t["tree"], "task_id": t["task"]}
                spec = {"kind": "publication", "row": t}
            else:
                row = projections.task_row(db, task)        # UnknownTask / StaleWrite (undone)
                if row["process"] is not None:      # a process run, even one on a carrier
                    raise projections.Refused(
                        rv.NOT_A_LIBRARY_TASK, f"Task {task} is a run of {row['process']}, "
                        "not a library task; name the library task whose candidate to read",
                        "task_id")
                branch = db.execute("SELECT oid, tree FROM branch WHERE task=?", (task,)).fetchone()
                commit, tree = (branch[0], branch[1]) if branch else (row["publication"], row["tree"])
                base_seq = projections.candidate_base(db, task)
                if base_seq is None or base_seq < b["seq"]:
                    raise projections.Refused(
                        rv.BASE_AFTER_TARGET, f"The candidate of {task} is based on "
                        f"{base_seq if base_seq is not None else 'no publication'}, before "
                        f"publication {base}", "base")
                based = db.execute("SELECT commit_oid FROM publication WHERE seq=?",
                                   (base_seq,)).fetchone()
                head = {"kind": "candidate", "task_id": task, "head": commit, "tree": tree,
                        "base_seq": base_seq, "base_commit": based[0] if based else None,
                        "task_state": row["state"]}
                spec = {"kind": "candidate", "task": task, "tree": tree, "base_seq": base_seq}
            found = rv.compare(db, self.store.ctx, b, spec, required)
            out = {"form": found.pop("form"),
                   "base": {"kind": "publication", "seq": b["seq"], "commit": b["commit_oid"],
                            "tree": b["tree"], "task_id": b["task"]},
                   "target": head, "read_at": list(self.store._tip(db))}
            out.update(found)
            return out

    def run_evidence(self, task):
        ""



        with self.store.snapshot():
            return projections.run_evidence(self.db, self.store.ctx, task)

    def publication_review(self, task):
        ""


        with self.store.snapshot():
            projections.task_row(self.db, task)
            return projections.publication_review(self.db, task)

    def changes(self, task, parent):
        ""


        with self.store.snapshot():
            return projections.carrier_changes(self.db, task, parent.strip("/"))

    def publication_digest(self, seq):
        """The kernel's statement of the publication at event `seq` (see
        projections.publication_statement). Reads only."""
        rv.check_seq(seq, "seq")
        with self.store.snapshot():
            if seq > self.store._tip(self.db)[0]:
                raise projections.Refused(rv.UNKNOWN_PUBLICATION, f"No event {seq}", "seq")
            return projections.publication_statement(self.db, seq)

    def published(self):
        with self.store.snapshot():
            return library.current(self.db)

    def read(self, task, path):
        ""
        projections.check_path(path, "path")
        with self.store.snapshot():
            oid = library.tree_at(self.db, self._pinned_tree(task), path)
            return None if oid is None else library.read_file(self.db, oid)

    def candidate_head(self, task):
        ""
        with self.store.snapshot():
            row = self.db.execute("SELECT oid, tree FROM branch WHERE task=?", (task,)).fetchone()
            if row is None:
                row = self.db.execute("SELECT publication, tree FROM task WHERE id=?",
                                      (task,)).fetchone()
            return row[0], row[1]

    def candidate_base(self, task):
        """The publication commit the task's candidate is based on (what a
        publication carries as `base`)."""
        with self.store.snapshot():
            row = self.db.execute("SELECT base FROM branch WHERE task=?", (task,)).fetchone()
            return row[0] if row is not None else projections.task_row(self.db, task)["publication"]

    def read_candidate(self, task, path):
        ""

        projections.check_path(path, "path")
        with self.store.snapshot():
            head, tree = self.candidate_head(task)
            oid = library.tree_at(self.db, tree, path)
            return (None if oid is None else library.read_file(self.db, oid)), head


    def audit(self):
        ""





        store = self.store
        diff, seen = [], set()

        members = {}

        def on_publication(db, e):
            if e["seq"] in seen:     # re-projected after a redo: seen once
                return
            seen.add(e["seq"])
            tree = load_files(library.files(db, e["body"]["tree"]), strict=True,
                              check_gates="gate_format" in e["body"])
            members[e["seq"]] = projections.tree_members(tree)
            if tree.errors:
                diff.append(f"publication {e['seq']}: {len(tree.errors)} load errors")
            if {t: tree.subtree[t] for t in tree.tops} != e["body"]["roots"]:
                diff.append(f"publication {e['seq']}: roots")

        readings = {}

        def on_record(db, e, port, source, given, value):
            # Replay trusts the recorded value; the audit asks again, as of the issue.
            try:
                now = projections.record_live(db, port, source, given, e["task_id"], e["seq"] - 1,
                                              receipts=store.db)
                same = canonical.canonical_bytes(now) == canonical.canonical_bytes(value)
            except ValueError:
                same = False
            readings[(e["seq"], port)] = same

        store.db.total_changes      # a closed kernel raises; all else is reported
        report = {"differences": diff, "store_format": store.format, "ledger": None}
        with _reported(diff, "store"), store.snapshot():
            if store.read_only:
                report["read_only"] = True
            with _reported(diff, "file"):       # the replay and the ledger read no index
                diff += [f"file: {found}" for found, in store.db.execute("PRAGMA integrity_check") if found != "ok"]
            with _reported(diff, "ledger"):
                report["ledger"] = list(store_module.ledger_tip(store.db))
                diff += store_module.ledger_differences(store.db)
            with _reported(diff, "events"):
                self._audit_events(report)
            tip = store._tip(store.db)
            try:
                copy = store.replay_copy(on_publication, on_record)
            except Exception as exc:
                if type(exc) is ValueError:         # the kernel's own word on the chain, as at a rebuild
                    raise
                diff.append(f"replay refused: {exc}")
                report.update(events=tip[0] + 1, publications=len(seen), ok=False)
                return report
            try:
                report.update(events=copy._tip(copy.db)[0] + 1, replayed=copy.replayed)
                if copy._tip(copy.db) != tip:
                    diff.append("tip")
                wrong = sorted(at for at, same in readings.items() if not same)
                if wrong:
                    report["record_inputs_differ"] = wrong
                    diff.append(f"recorded readings that differ from the record: {wrong}")


                for name in (store.present_tables() if store.read_only
                             else store.derived_tables()):
                    if name == "object" and store.format >= store_module.RETENTION_FORMAT:
                        # Replay checks the required source closure and independently
                        # generates its own incidental objects. A retained incidental
                        # object can be absent from the effective projection.
                        actual = dict(store.table(name))
                        equal = all(actual.get(oid) == raw for oid, raw in copy.table(name))
                    else:
                        equal = copy.table(name) == store.table(name)
                    if not equal:
                        diff.append(name)


                strays = set()



                present = {r[0] for r in store.db.execute("SELECT seq FROM publication")}
                for seq, tree_members in members.items():
                    if seq not in present:
                        continue
                    for a, kind in store.db.execute(
                            "SELECT address, kind FROM published_state WHERE from_seq <= ? "
                            "AND (to_seq IS NULL OR to_seq > ?)", (seq, seq)):
                        if tree_members.get(a) != kind:
                            strays.add((seq, a))
                if strays:
                    report["not_members"] = sorted(strays)
                    diff.append(f"published states of no member: {len(strays)}")

                end, bad = -1, 0
                tip_seq = store._tip(store.db)[0]
                for first, last in store.db.execute(
                        "SELECT first_seq, last_seq FROM receipt ORDER BY first_seq"):
                    if not (end < first <= last <= tip_seq):
                        bad += 1
                    end = max(end, last)
                if bad:
                    diff.append(f"receipts outside the chain or overlapping: {bad}")
                present = store.guards()
                for name, sql in sorted(Store.expected_guards().items()):
                    if store.format < 2 and name == "store_format_2":
                        continue
                    if (store.format < store_module.RETENTION_FORMAT
                            and name == "protect_physical_object"):
                        continue
                    if present.get(name) != sql:
                        diff.append(f"append guard {name} missing or changed")
            finally:
                copy.close()
        report["publications"] = len(seen)
        report["ok"] = not diff
        return report

    def _audit_events(self, report):
        ""



        db, diff = self.db, report["differences"]
        holders, by_hand_system = {}, []
        for row in db.execute("SELECT seq, kind, actor, by_hand, body FROM event "
                              "WHERE kind IN ('checkpoint_issued', 'step_output') ORDER BY seq"):
            body = loads(row["body"])
            if row["kind"] == "checkpoint_issued":
                holders[body.get("checkpoint")] = body.get("holder")
                continue
            holder = holders.get(body.get("checkpoint"))

            if holder in ("system", projections.CALL) and (row["by_hand"]
                                                         or row["actor"] != "system"):
                by_hand_system.append(row["seq"])
            elif holder not in (None, "system", projections.CALL) and not row["by_hand"]:
                by_hand_system.append(row["seq"])

        by_hand_system += [r[0] for r in db.execute(
            "SELECT seq FROM event WHERE kind=? AND (by_hand=0 OR actor='system') ORDER BY seq",
            (fork_join.RECEIPT_EVENT,))]
        by_hand_system += [r[0] for r in db.execute(
            "SELECT seq FROM event WHERE kind IN ('tool_returned','tool_failed','tool_retried') "
            "AND (by_hand<>0 OR actor<>'system') ORDER BY seq")]
        if by_hand_system:
            report["system_outputs_by_hand"] = by_hand_system
            diff.append(f"step outputs not from their holder: {by_hand_system}")
        into = []
        for row in db.execute("SELECT seq, body FROM event WHERE kind='rollback' ORDER BY seq"):
            target = loads(row["body"]).get("target")
            inside = store_module._inside_batch(db, target) if isinstance(target, int) else None
            if inside is not None and inside[1] < row["seq"]:
                into.append((row["seq"], target, list(inside[:2])))
        if into:
            report["rollbacks_into_batches"] = into
            diff.append(f"rollbacks into a batch: {into}")


        unreleased = []
        try:
            for row in db.execute("SELECT seq, task_id, body FROM event "
                                  "WHERE kind='snapshot_assembled' ORDER BY seq"):
                if "release" in loads(row["body"]):
                    continue
                if db.execute("SELECT 1 FROM task_carrier c JOIN run_form r ON r.task=c.task "
                              "JOIN task t ON t.id=c.task WHERE c.carrier=? AND r.declared=1 "
                              "AND t.created_seq<? LIMIT 1",
                              (row["task_id"], row["seq"])).fetchone():
                    unreleased.append(row["seq"])
        except sqlite3.OperationalError:
            unreleased = []
        if unreleased:
            report["publications_without_review"] = unreleased
            diff.append(f"publications of a declared entry's carrier without its review: "
                        f"{unreleased}")
        self._audit_runs(report)
        theirs = projections.refused_failures(db)
        for found, words in (
                ([r[0] for r in db.execute("SELECT n FROM refusal WHERE failed_seq IS NOT NULL OR failed_hash IS NOT NULL ORDER BY n")
                  if r[0] not in {x["n"] for _, x in theirs}], "refusals naming an event that is not theirs"),
                ([r[0] for r in db.execute("SELECT seq FROM event WHERE kind='run_failed' AND json_extract(body, '$.code')=? ORDER BY seq",
                                           (projections.REFUSAL_LIMIT,)) if r[0] not in {seq for seq, _ in theirs}],
                 "failures for refused answers without their record")):
            if found:
                diff.append(f"{words}: {found}")
        ranges = [tuple(r) for r in db.execute("SELECT first_seq, last_seq FROM receipt ORDER BY first_seq")]
        if ranges:
            ranges = sorted(ranges + [(seq, seq) for seq, _ in theirs if seq > ranges[0][0]])
            outside, nxt = [], ranges[0][0]
            for first, last in ranges:
                if first > nxt:
                    outside.append([nxt, first - 1])
                nxt = max(nxt, last + 1)
            tip_seq = self.store._tip(db)[0]
            if tip_seq >= nxt:
                outside.append([nxt, tip_seq])
            if outside:
                report["outside_receipts"] = outside
                diff.append(f"events after the first receipt outside every receipt: {outside}")

    def _audit_runs(self, report):
        ""





        db, diff = self.db, report["differences"]
        events = db.execute(
            "SELECT seq, kind, task_id, body FROM event WHERE kind IN ('run_failed', "
            "'run_retried', 'task_ended') OR (kind='task_created' AND (instr(body, "
            "'\"requirement\":') > 0 OR instr(body, '\"verified\":') > 0)) ORDER BY seq").fetchall()
        if not events:
            return
        effective = Store.active_ranges(db)
        marked, library_runs, unmarked, mismatched = set(), [], [], []
        pause = {}          # task -> the open failure seq, on the effective history
        for row in events:
            live = any(a <= row["seq"] <= b for a, b in effective)
            if row["kind"] == "task_ended":
                if live:
                    pause.pop(row["task_id"], None)
                continue
            body = loads(row["body"])
            if row["kind"] == "task_created":
                if body.get("process") is None:
                    if "requirement" in body or "verified" in body:
                        library_runs.append(row["seq"])
                elif "requirement" in body:
                    marked.add(row["task_id"])
                continue
            if row["task_id"] not in marked:
                unmarked.append(row["seq"])
                continue
            if not live:
                continue
            if row["kind"] == "run_failed":
                pause[row["task_id"]] = row["seq"]
            elif pause.pop(row["task_id"], None) != body.get("failure"):
                mismatched.append(row["seq"])
        for name, found, words in (
                ("requirements_without_process", library_runs,
                 "a requirement or creation evidence on a task without a process"),
                ("failures_of_unmarked_runs", unmarked,
                 "run_failed or run_retried on a run started without a requirement"),
                ("retries_not_matching_pause", mismatched,
                 "retries that do not name the open pause of their run")):
            if found:
                report[name] = found
                diff.append(f"{words}: {found}")


    def export_state(self):
        """Whether the export is behind the events (reads one marker file)."""
        return self.store.export_state()

    def export_wait(self, timeout=30.0):
        ""

        return self.store.exporter.drain(timeout)

    def export(self):
        """Rebuild `var/library.git` from one SQLite read snapshot of the
        events and stored objects to repair "export behind"."""
        return self.store.export()

    def check_export(self):
        """Compare the export with one SQLite read snapshot of events and
        stored objects. Runs `git` off the command path to check the marker,
        form, HEAD, refs and their kind, objects and leftover temporary files."""
        with exporter.export_lock(self.store.path), self.store.snapshot():
            return exporter.check(self.store.repo, self.db, self.store._tip(self.db))
