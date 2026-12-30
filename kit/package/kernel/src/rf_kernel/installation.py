"""Read an independently pinned installation and verify its loaded runtime.

The package, interpreter, dependencies, deployment descriptor and catalog are
controlled by the installer. Ordinary library state, task history and stores
are outside this inventory. The transaction check uses file identity and
change metadata plus the effective runtime values. These checks assume the
controlled owner and immutable deployment, including its system libraries.
They do not isolate arbitrary Python execution or a concurrent raw writer.
"""

import _imp
import builtins
from contextlib import closing
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
from importlib import import_module
from importlib._bootstrap_external import _compile_bytecode
from importlib.machinery import SourceFileLoader
from importlib.util import MAGIC_NUMBER, cache_from_source, source_hash
import marshal
import os
from pathlib import Path
import platform
import re
import shutil
import sqlite3
import stat
import sys
import sysconfig
from threading import Lock
from types import CodeType, FunctionType

from .canonical import canonical_bytes, digest, loads


_DESCRIPTOR = "rf-kernel-installation/2"
_LEGACY_DESCRIPTOR = "rf-kernel-installation/1"
_MANIFEST = "rf-kernel-release/1"
_CAPTURE = "rf-kernel-installation-capture/1"
_PROBE = "rf-kernel-installation-probe/1"
_IMPLEMENTATION_PROBE = "rf-kernel-installation-probe/2"
_IMPLEMENTATION = "rf-kernel-implementation/1"
_HISTORY = "rf-kernel-history-review/1"
_APPEND = "rf-kernel-append-witness/1"
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_TOKEN = re.compile(r"[ -~]{1,96}\Z")
_MAX_FILES = 512
_MAX_RECORD_BYTES = 2 ** 20
_MAX_NAT = 2 ** 53 - 1
_CACHE_COMPARISONS = {}
_CACHE_COMPARISON_LOCK = Lock()
_MAX_CACHE_COMPARISONS = 64
_MARKERS = ("form", "run_form", "requirement")
_EVENT_COMPONENTS = ("schema.py", "projections.py", "store.py", "schema.sql", "canonical.py")
_APPEND_COMPONENTS = ("store.py", "export.py", "source_objects.py", "gitlib.py")
_RUNTIME = ("canonical", "executor", "index", "kernel", "loader", "projections",
            "runner", "schema", "service", "store")
# The application uses the standard library. Record the selected runtime-facing
# Python and extension modules in addition to the interpreter itself.
_DEPENDENCIES = ("_datetime", "_hashlib", "_json", "_posixsubprocess", "_sqlite3",
                 "ast", "fcntl", "hashlib", "http.server", "json", "json.decoder",
                 "json.encoder", "pathlib", "platform", "resource", "sqlite3",
                 "sqlite3.dbapi2", "subprocess", "tempfile", "zlib")


class InstallationRefusal(ValueError):
    """The expected deployment is unavailable or differs from the loaded host."""


def _require(ok, message):
    if not ok:
        raise InstallationRefusal(message)


def _hex(value):
    return type(value) is str and _HEX.fullmatch(value) is not None


def _token(value):
    return type(value) is str and _TOKEN.fullmatch(value) is not None


def _positive(value):
    return type(value) is int and 0 < value <= _MAX_NAT


def _keys(value, expected, label):
    _require(type(value) is dict and value.keys() == set(expected.split()),
             f"Malformed installation {label}")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _signature(info):
    _require(stat.S_ISREG(info.st_mode), "Installation inventory requires regular files")
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def _read(path, watches, *, strict=True, limit=None):
    path = Path(path)
    resolved = path.resolve(strict=True)
    _require(not strict or path == resolved, f"Aliased installation file {path}")
    with resolved.open("rb") as stream:
        before = _signature(os.fstat(stream.fileno()))
        _require(limit is None or before[3] <= limit,
                 f"Installation artifact exceeds the byte limit: {path}")
        if limit is None:
            h = hashlib.sha256()
            for block in iter(lambda: stream.read(1 << 18), b""):
                h.update(block)
            result = h.hexdigest()
        else:
            result = stream.read(limit + 1)
            _require(len(result) <= limit, f"Installation record grew while reading {path}")
    after = _signature(resolved.stat())
    _require(before == after and path.resolve(strict=True) == resolved,
             f"Installation file changed while reading {path}")
    stamp = (resolved, after)
    _require(watches.setdefault(path, stamp) == stamp, f"Installation file changed: {path}")
    return result


def _record(raw):
    value = loads(raw)
    _require(type(value) is dict and canonical_bytes(value) == raw,
             "Installation records must be canonical JSON objects")
    return value


def _original(directory, identity, watches, *, raw=False):
    _require(_hex(identity), "Invalid installation artifact identity")
    path = directory / (identity if raw else f"{identity}.json")
    if raw:
        _require(_read(path, watches) == identity, f"Divergent installation original {path}")
        return None
    data = _read(path, watches, limit=_MAX_RECORD_BYTES)
    _require(_sha(data) == identity, f"Divergent installation original {path}")
    return _record(data)


def event_form(kind, body):
    """The closed selector used by both registered and observed event forms."""
    _require(_token(kind) and type(body) is dict, "Malformed recorded event form")
    markers = {key: (True if key == "requirement" else body[key])
               for key in _MARKERS if key in body}
    return {"kind": kind, "markers": markers}


def _history(entry):
    _keys(entry, "definition events semantics", "history entry")
    _require(_token(entry["definition"]), "Missing historical definition identity")
    _keys(entry["semantics"], "reader reducer", "history semantics")
    _require(all(map(_hex, entry["semantics"].values())), "Invalid history semantics")
    events = entry["events"]
    _require(type(events) is list and 0 < len(events) <= 256, "Invalid history forms")
    for event in events:
        _keys(event, "kind markers", "history form")
        markers = event["markers"]
        _require(_token(event["kind"]) and type(markers) is dict
                 and set(markers) <= set(_MARKERS)
                 and all(value is True if key == "requirement" else _positive(value)
                         for key, value in markers.items()), "Invalid historical marker")
    forms = [canonical_bytes(form) for form in events]
    _require(forms == sorted(set(forms)), "History forms must be unique and sorted")
    return digest(entry)


def _paths(inventory):
    _require(type(inventory) is dict and 0 < len(inventory) <= _MAX_FILES,
             "Missing or oversized installation inventory")
    for name, identity in inventory.items():
        _require(type(name) is str and _hex(identity), "Invalid installation inventory entry")
        relative = Path(name)
        _require(not relative.is_absolute() and relative.as_posix() == name
                 and all(part not in (".", "..", "__pycache__", "installation-artifacts")
                         for part in relative.parts)
                 and relative.name != "installation.json",
                 f"Invalid installation inventory path {name}")
    return inventory


def _inventory(package, names, watches):
    return {name: _read(package / name, watches) for name in names}


def _binding_files(files, watches):
    _require(type(files) is dict and len(files) <= _MAX_FILES,
             "Invalid fixed installation bindings")
    for name, path in files.items():
        _require(_token(name) and type(path) is str and Path(path).is_absolute(),
                 "Invalid fixed installation binding path")
    return {name: {"path": path, "sha256": _read(Path(path), watches)}
            for name, path in files.items()}


def _modules(legacy):
    result = {name: import_module(f"rf_kernel.{name}") for name in _RUNTIME}
    try:
        result["native"] = import_module("rf_kernel.native")
    except ModuleNotFoundError as exc:
        if not legacy or exc.name != "rf_kernel.native":
            raise
    return result


def _module_origin(module):
    spec = module.__spec__
    _require(spec is not None and spec.origin is not None,
             f"Missing loaded module origin: {module.__name__}")
    file = Path(module.__file__).absolute()
    origin = Path(spec.origin).absolute()
    _require(origin == file or origin.resolve(strict=True) == file.resolve(strict=True),
             f"Divergent loaded module origin: {module.__name__}")
    return file


def _nested_code(code):
    yield code
    for item in code.co_consts:
        if type(item) is CodeType:
            yield from _nested_code(item)


def _functions(namespace, module, seen):
    for item in tuple(namespace.values()):
        if isinstance(item, (staticmethod, classmethod)):
            item = item.__func__
        if isinstance(item, property):
            yield from _functions({"get": item.fget, "set": item.fset, "del": item.fdel},
                                  module, seen)
        if isinstance(item, FunctionType) and item.__globals__ is vars(module):
            if item not in seen:
                seen.add(item)
                yield item
        if isinstance(item, type) and item.__module__ == module.__name__ and item not in seen:
            seen.add(item)
            yield from _functions(vars(item), module, seen)


def _loaded_modules():
    # Include the -m entry module if present, as well as ordinary imports.
    for module in tuple(sys.modules.values()):
        if module is None:
            continue
        spec = getattr(module, "__spec__", None)
        name = "" if spec is None else spec.name
        if name != "rf_kernel" and not name.startswith("rf_kernel."):
            continue
        # The external collector loads its own copy of this module under a
        # reserved name solely while collecting a frozen predecessor.
        if name == "rf_kernel._measurement":
            continue
        yield module, spec, name


def _module_source(module, name, package, inventory):
    spelling = _module_origin(module)
    if spelling.is_relative_to(package) and spelling.relative_to(package).as_posix() in inventory:
        origin = spelling
    else:
        origin = spelling.resolve(strict=True)
    _require(origin.is_relative_to(package), f"Unexpected loaded module {name}: {origin}")
    relative = origin.relative_to(package).as_posix()
    _require(relative in inventory and origin.suffix == ".py",
             f"Loaded module is outside the installation inventory: {name}")
    return spelling, origin, relative


def _audit_modules(package, inventory, watches):
    for module, spec, name in _loaded_modules():
        _, origin, relative = _module_source(module, name, package, inventory)
        data = _read(origin, watches, limit=_MAX_RECORD_BYTES)
        _require(_sha(data) == inventory[relative], f"Source changed while measuring {name}")
        source_code = compile(data, str(origin), "exec", dont_inherit=True)
        if type(spec.loader) is SourceFileLoader:
            _require(spec.loader.get_code(name) == source_code,
                     f"Cached or loaded source differs for {name}")
        _check_source_functions(module, name, source_code)


def _check_source_functions(module, name, source_code):
    codes = set(_nested_code(source_code))
    for function in _functions(vars(module), module, set()):
        code = function.__code__
        if code.co_filename.startswith("<"):
            # Dataclass-generated functions originate in this interpreter.
            # Their generators live in the pinned runtime, outside the package.
            continue
        _require(code in codes, f"Loaded function differs: {name}.{function.__qualname__}")


def _code_digest(code, origin, filenames, memo):
    identity = id(code)
    if identity in memo:
        return memo[identity]
    filename = code.co_filename
    if filename not in filenames:
        filenames[filename] = Path(filename).resolve(strict=True)
    _require(filenames[filename] == origin, f"Unexpected code origin: {filename}")

    def constant(value):
        kind = type(value)
        if kind is CodeType:
            return ("code", _code_digest(value, origin, filenames, memo))
        if kind is tuple:
            return ("tuple", tuple(map(constant, value)))
        if kind is frozenset:
            return ("frozenset", tuple(sorted(marshal.dumps(constant(item), 2) for item in value)))
        if kind is slice:
            return ("slice", constant(value.start), constant(value.stop), constant(value.step))
        _require(kind in (type(None), type(Ellipsis), bool, int, float, complex, bytes, str),
                 "Unsupported constant in installation code")
        return value

    fields = (code.co_name, code.co_qualname, code.co_argcount, code.co_posonlyargcount,
              code.co_kwonlyargcount, code.co_nlocals, code.co_stacksize, code.co_flags,
              code.co_firstlineno, code.co_code, code.co_linetable, code.co_exceptiontable,
              code.co_names, code.co_varnames, code.co_freevars, code.co_cellvars,
              tuple(map(constant, code.co_consts)))
    # Marshal only our primitive tuple representation. Version 2 does not
    # preserve reference sharing, which can differ between code objects.
    result = memo[identity] = _sha(marshal.dumps(fields, 2))
    return result


def _active_cache(loader, origin, watches):
    """Return the bytecode cache snapshot when CPython would consider it."""
    path = Path(cache_from_source(loader.path)).absolute()
    try:
        raw = _read(path, watches, strict=False, limit=4 * _MAX_RECORD_BYTES)
    except (FileNotFoundError, IsADirectoryError, PermissionError):
        return None
    if len(raw) < 16 or raw[:4] != MAGIC_NUMBER:
        return None
    flags = int.from_bytes(raw[4:8], "little")
    if flags & ~3:
        return None
    if flags & 1:
        mode = _imp.check_hash_based_pycs
        if mode != "never" and (flags & 2 or mode == "always"):
            data = _read(origin, watches, limit=_MAX_RECORD_BYTES)
            if raw[8:16] != source_hash(data):
                return None
    else:
        info = origin.stat()
        if (int.from_bytes(raw[8:12], "little") != int(info.st_mtime) & 0xffffffff
                or int.from_bytes(raw[12:16], "little") != info.st_size & 0xffffffff):
            return None
    return path, memoryview(raw)[16:]


def _compare_active_cache(module, name, origin, source_hash, path, payload, payload_hash, watches):
    key = (watches[origin], source_hash, watches[path], payload_hash, sys.flags.optimize)
    with _CACHE_COMPARISON_LOCK:
        if key in _CACHE_COMPARISONS:
            return

    data = _read(origin, watches, limit=_MAX_RECORD_BYTES)
    _require(_sha(data) == source_hash, f"Source changed while measuring {name}")
    source_code = compile(data, str(origin), "exec", dont_inherit=True)
    # Use the same decoder as SourceFileLoader.get_code with the validated
    # cache snapshot. The loader's source fallback can write a new cache.
    try:
        cached_code = _compile_bytecode(payload, name=name, bytecode_path=str(path),
                                        source_path=str(origin))
    except (EOFError, ImportError, TypeError, ValueError) as exc:
        raise InstallationRefusal(f"Cannot verify the bytecode cache for {name}: {exc}") from exc
    _require(cached_code == source_code, f"Cached or loaded source differs for {name}")
    _check_source_functions(module, name, source_code)

    with _CACHE_COMPARISON_LOCK:
        if len(_CACHE_COMPARISONS) >= _MAX_CACHE_COMPARISONS:
            _CACHE_COMPARISONS.pop(next(iter(_CACHE_COMPARISONS)))
        _CACHE_COMPARISONS[key] = None


def _check_implementations(package, inventory, implementations, watches):
    for module, spec, name in _loaded_modules():
        spelling, origin, relative = _module_source(module, name, package, inventory)
        if spelling != origin:
            watches[spelling] = watches[origin]
        _require(watches[origin][1][3] <= _MAX_RECORD_BYTES,
                 f"Installation source exceeds the byte limit: {origin}")
        expected = implementations[relative]
        loader = spec.loader
        if type(loader) is SourceFileLoader:
            _require(loader.name == name and Path(loader.path).resolve(strict=True) == origin,
                     f"Divergent source loader: {name}")
            active = _active_cache(loader, origin, watches)
            if active is not None:
                cache_path, payload = active
                payload_hash = _sha(payload)
                if payload_hash not in expected["cache"]:
                    _compare_active_cache(module, name, origin, inventory[relative],
                                          cache_path, payload, payload_hash, watches)
        else:
            _require(name == "rf_kernel.values" and loader is sys.modules["rf_kernel"]._loader,
                     f"Unexpected loaded module loader: {name}")
        codes = set(expected["codes"])
        filenames, memo = {str(origin): origin}, {}
        for function in _functions(vars(module), module, set()):
            code = function.__code__
            if not code.co_filename.startswith("<"):
                _require(_code_digest(code, origin, filenames, memo) in codes,
                         f"Loaded function differs: {name}.{function.__qualname__}")


def _milliseconds(seconds):
    _require(type(seconds) in (float, int), "Invalid execution time limit")
    try:
        value = Decimal(str(seconds)) * 1000
        _require(value.is_finite() and value == value.to_integral_value()
                 and 0 < value <= _MAX_NAT, "Execution limits require exact positive milliseconds")
        return int(value)
    except InvalidOperation as exc:
        raise InstallationRefusal("Invalid execution time limit") from exc


def _settings(modules, legacy):
    c, e, k, p, r, s = (modules[name] for name in
                         ("canonical", "executor", "kernel", "projections", "runner", "store"))
    depth_aliases = {name: modules[name].MAX_DEPTH for name in
                     ("executor", "index", "loader", "projections", "runner", "service")}
    main = sys.modules.get("__main__")
    if getattr(getattr(main, "__spec__", None), "name", None) == "rf_kernel.service":
        depth_aliases["service.__main__"] = main.MAX_DEPTH
    depth_aliases["canonical.check_depth"] = c.check_depth.__defaults__[0]
    _require(all(type(value) is int and value == c.MAX_DEPTH for value in depth_aliases.values()),
             "Divergent loaded JSON depth limits")
    _require(e.CALL_DEPTH == p.CALL_DEPTH and _positive(e.CALL_DEPTH) and _positive(p.CALL_DEPTH),
             "Divergent loaded call depth limits")
    internal = c.INTERNAL_DEPTH
    _require(_positive(internal) and internal >= c.MAX_DEPTH
             and c.loads.__defaults__ == (internal,)
             and c.canonical_bytes.__defaults__ == (internal,),
             "Divergent loaded internal JSON depth limits")
    version = platform.python_version()
    implementation = sys.implementation.name
    interpreter = f"CPython {version}"
    _require(implementation == "cpython" and r.INTERPRETER == interpreter
             and k.SUPPORTED["interpreter"] == (interpreter,),
             "Divergent loaded Method interpreter")
    _require(r.run.__kwdefaults__ == {"timeout": None}, "Divergent Method runner default")
    retention = getattr(s, "RETENTION_FORMAT", None)
    if retention is None:
        _require(legacy and s.STORE_FORMAT < 8
                 and "protect_physical_object" not in s._SCHEMA,
                 "Missing effective retention threshold")
    _require(type(s.STORE_FORMAT) is int and 0 <= s.STORE_FORMAT <= _MAX_NAT
             and (retention is None or _positive(retention)), "Invalid loaded store formats")
    _require(_token(modules["schema"].FORMAT) and s.FORMAT == modules["schema"].FORMAT
             and p.FORMAT == s.FORMAT, "Divergent loaded definition format")
    budgets = {"system_runs": e.SYSTEM_RUNS, "command_ms": _milliseconds(e.COMMAND_SECONDS),
               "call_depth": e.CALL_DEPTH, "method_ms": _milliseconds(r.TIMEOUT),
               "case_ms": _milliseconds(e.CASE_SECONDS),
               "verify_ms": _milliseconds(e.VERIFY_SECONDS), "verify_runs": e.VERIFY_RUNS,
               "method_bytes": r.SOURCE_LIMIT, "output_bytes": r.LIMIT, "json_depth": r.MAX_DEPTH}
    _require(all(map(_positive, budgets.values())), "Invalid effective execution budget")
    # The frozen format-6 writer predates the separate physical-retention
    # threshold. Its observation remains distinguishable from a loaded value.
    return {"store_format": s.STORE_FORMAT, "retention_format": retention or 0,
            "definition_format": s.FORMAT, "budgets": budgets}, {
                "depth": c.MAX_DEPTH, "internal_json_depth": internal,
                "retention_threshold_observed": retention is not None,
                "interpreter": interpreter, "optimization": sys.flags.optimize,
                "recursion": sys.getrecursionlimit(), "sqlite": sqlite3.sqlite_version,
                "prefix": sys.prefix, "base_prefix": sys.base_prefix}


def _functions_and_policy(modules):
    c, r = modules["canonical"], modules["runner"]
    function_names = r.BUILTINS.split()
    expected = {name: getattr(builtins, name) for name in function_names}
    expected["digest"] = c.digest
    _require(r.FUNCTIONS == expected and r.canonical_bytes is c.canonical_bytes
             and r.check_depth is c.check_depth and r.loads is c.loads,
             "Divergent Method runner bindings")
    selected = {f"runner:{key}": value for key, value in r.FUNCTIONS.items()}
    selected.update({f"runner:{key}": getattr(r, key) for key in ("run", "check", "worker")})
    native = modules.get("native")
    if native is not None:
        values = import_module("rf_kernel.values")
        package = import_module("rf_kernel")
        loader = package._loader
        _require(native.BINDINGS is loader.bindings and loader.module is values
                 and loader.name == "rf_kernel.values" and values.__spec__.loader is loader
                 and native.SOURCE == Path(loader.path)
                 and native.LOADED == values._source_digest and _hex(native.LOADED),
                 "Divergent loaded native source")
        _require(all(isinstance(fn, FunctionType) and getattr(values, fn.__name__, None) is fn
                     and fn.__globals__ is vars(values) for fn in native.BINDINGS.values()),
                 "Divergent loaded native functions")
        selected.update({f"native:{key}": value for key, value in native.BINDINGS.items()})
    # Monitor the actual consumed entry points even where no settings are bound
    # in function defaults. Keep loaded objects out of the persisted evidence.
    _require(r.sys is sys and r.subprocess is sys.modules.get("subprocess")
             and r.resource is sys.modules.get("resource"), "Divergent Method worker environment")
    watched = {**selected, "canonical:loads": c.loads, "canonical:check_depth": c.check_depth,
               "canonical:canonical_bytes": c.canonical_bytes,
               "executor:walk": modules["executor"].walk, "executor:run": modules["executor"]._run,
               "executor:verify_rule": modules["executor"].verify_rule,
               "store:append": modules["store"].Store.append,
               "store:schema": modules["store"]._SCHEMA, "sqlite:connect": sqlite3.connect,
               "process:run": r.subprocess.run, "resource:limit": r.resource.setrlimit}
    policy = {"method_names": function_names, "attributes": sorted(r.ATTRS),
              "syntax": [node.__name__ for node in r.ALLOWED],
              "native_source": None if native is None else native.LOADED,
              "functions": {name: f"{fn.__module__}.{fn.__qualname__}"
                            for name, fn in selected.items()}}
    # Code object identity detects assignment into an existing function object.
    return policy, {name: (obj, getattr(obj, "__code__", None)) for name, obj in watched.items()}


def _runtime_paths(modules, *, expected_search=None):
    worker = _module_origin(modules["runner"]).resolve(strict=True)
    search = os.environ.get("PATH", "")
    _require(expected_search is None or search == expected_search,
             "Git dependency search path changed")
    git = shutil.which("git", path=search)
    _require(git is not None and sys.executable, "Missing interpreter or Git dependency")
    # Git runs with cwd set to the export directory. Relative search entries
    # before the selected executable could choose an export-local binary.
    for entry in search.split(os.pathsep):
        _require(Path(entry).is_absolute(), "Relative directory precedes the measured Git executable")
        if os.path.join(entry, "git") == git:
            break
    return {"executable": str(Path(sys.executable).absolute()),
            "worker": str(worker), "git": str(Path(git).absolute()), "git_search": search}


def _dependency_origin(name):
    module = import_module(name)
    if module.__spec__.origin in ("built-in", "frozen"):
        return module.__spec__.origin, None
    return "file", _module_origin(module)


def _write_shape(store, legacy):
    if not legacy:
        return store.expected_shape()
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(store._SCHEMA)
        receipt_index = getattr(store, "_RECEIPT_INDEX", None)
        if receipt_index:
            db.execute(receipt_index)
        rows = db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema "
                          "WHERE substr(name,1,7) <> 'sqlite_' ORDER BY type,name,tbl_name")
        return digest([list(row) for row in rows])


def _measure(package, names, fixed_files, collector, *, legacy, watches,
             implementations=None, full_audit=False):
    inventory = _inventory(package, names, watches)
    _paths(inventory)
    modules = _modules(legacy)
    carried = _interpreter(package, watches, full_audit)
    settings, environment = _settings(modules, legacy)
    policy, live_objects = _functions_and_policy(modules)
    _require(modules["store"]._SCHEMA == (package / "schema.sql").read_text(encoding="utf-8"),
             "Loaded store schema differs from installed source")
    if implementations is not None:
        _check_implementations(package, inventory, implementations, watches)
    if implementations is None or full_audit:
        _audit_modules(package, inventory, watches)
    native = modules.get("native")
    _require(native is None or (native.SOURCE.resolve(strict=True) == package / "values.py"
                                and native.LOADED == inventory["values.py"]),
             "Loaded native source differs from installed source")
    origins = _runtime_paths(modules)
    executable = _read(Path(origins["executable"]), watches, strict=False)
    git = _read(Path(origins["git"]), watches, strict=False)
    worker = _read(Path(origins["worker"]), watches)
    _require(origins["worker"] == str(package / "runner.py") and worker == inventory["runner.py"],
             "Divergent actual Method worker path")
    runtime = {"implementation": "CPython", "version": platform.python_version(),
               "executable": executable, "worker": worker, "sqlite": sqlite3.sqlite_version,
               "platform": f"{platform.system()} {platform.release()} {platform.machine()}"}
    _require(all(_token(runtime[field]) for field in
                 ("implementation", "version", "sqlite", "platform")), "Invalid platform identity")
    dependencies = {}
    for name in _DEPENDENCIES:
        origin, path = _dependency_origin(name)
        dependencies[name] = {"origin": origin, "path": None if path is None else str(path),
                              "sha256": None if path is None else _read(path, watches, strict=False)}
    with closing(sqlite3.connect(":memory:")) as db:
        sqlite_id = db.execute("SELECT sqlite_source_id()").fetchone()[0]
        sqlite_options = sorted(row[0] for row in db.execute("PRAGMA compile_options"))
    dependency_record = {"environment": {**environment, **carried}, "modules": dependencies,
                         "runtime": runtime, "paths": origins, "git": git,
                         "sqlite_id": sqlite_id, "sqlite_options": sqlite_options,
                         "executable_file": str(Path(origins["executable"]).resolve(strict=True)),
                         "git_file": str(Path(origins["git"]).resolve(strict=True)),
                         "prefix": sys.prefix, "base_prefix": sys.base_prefix}
    bindings = {"policy": policy, "fixed": _binding_files(fixed_files, watches)}
    result = {"schema": _PROBE, "collector": collector, "legacy": legacy, "inventory": inventory,
              "settings": settings, "dependencies": dependency_record, "bindings": bindings,
              "write_shape": _write_shape(modules["store"], legacy)}
    live = (modules, settings, environment, policy, live_objects, origins)
    _check_watches(watches)
    return result, live


def _system_image(name):
    """Whether a library loaded into this process is the operating system's (STAGE-F8.md, section 4)."""
    if sys.platform == "darwin":
        return name.startswith(("/usr/lib/", "/System/"))
    return re.fullmatch(r"(ld-linux[-\w]*|libc|libm|libdl|libpthread|librt|libutil|libresolv)([-.][\d.]+)?\.so[.\d]*",
                        Path(name).name) is not None


def _images():
    """The files of the executable and of every library loaded into this process."""
    if sys.platform == "darwin":
        import ctypes
        dyld = ctypes.CDLL(None)
        dyld._dyld_get_image_name.restype = ctypes.c_char_p
        found = (dyld._dyld_get_image_name(n) for n in range(dyld._dyld_image_count()))
        return {os.fsdecode(name) for name in found if name}
    _require(sys.platform == "linux", "No way to list the loaded libraries on this system")
    with open("/proc/self/maps", encoding="utf-8") as maps:
        rows = [line.rstrip("\n").split(None, 5) for line in maps]
    return {row[5] for row in rows if len(row) == 6 and "x" in row[1] and row[5].startswith("/")}


def _interpreter_disk(folder):
    """(files with their digests, executable files, links) of the package's interpreter as it is on the disk;
    refused, as by rebuild.py: rights of group and others to write, special bits, an empty folder."""
    files, executables, links = {}, [], {}
    for at, folders, names in os.walk(folder):
        _require(folders or names, f"An empty folder in the package's interpreter: {at}")
        _require(not os.lstat(at).st_mode & 0o7022, f"Mode of a folder in the package's interpreter: {at}")
        for name in folders + names:
            path = Path(at, name)
            relative, info = path.relative_to(folder).as_posix(), path.lstat()
            if stat.S_ISLNK(info.st_mode):
                links[relative] = os.readlink(path)
            elif not stat.S_ISDIR(info.st_mode):
                _require(not info.st_mode & 0o7022, f"Mode of a file in the package's interpreter: {path}")
                files[relative] = _read(path, {})
                if info.st_mode & 0o111:
                    executables.append(relative)
    return files, sorted(executables), links


def _interpreter(package, watches, full_audit):
    """A package that carries its interpreter runs in it and in nothing else (T0281 F8). What the
    measurement records of it: the digests of the package's manifest and of the interpreter."""
    path, folder = package.parent.parent / "MANIFEST.json", package.parent.parent / "interpreter"
    raw = _read(path, watches, limit=4 * _MAX_RECORD_BYTES) if path.is_file() else b"{}"
    record = loads(raw)
    carries = type(record) is dict and record.get("schema") == "candidate-source/2"
    if not carries and not os.path.lexists(folder):
        return {}
    _require(carries, "The package has a folder interpreter, and its manifest, which must describe it, "
             + ("is missing" if raw == b"{}" else "does not"))
    _require(folder.is_dir() and not folder.is_symlink(),
             "The package's manifest describes an interpreter, and the folder interpreter is missing")
    _require(sys.flags.isolated and sys.flags.no_site,
             "The package's interpreter must be started isolated and without site: with -I -S")
    said, version = record["interpreter"], platform.python_version()
    with closing(sqlite3.connect(":memory:")) as db:
        source_id = db.execute("SELECT sqlite_source_id()").fetchone()[0]
    actual = {"implementation": platform.python_implementation(), "version": version,
              "build": " ".join(sys.version.split()), "platform": sysconfig.get_platform(),
              "architecture": platform.machine(),
              "sqlite": {"version": sqlite3.sqlite_version, "source_id": source_id}}
    for name, value in actual.items():
        _require(said[name] == value, f"The running interpreter is not the package's: {name}")
    files = {name.partition("/")[2]: identity for name, identity in record["files"].items()
             if name.startswith("interpreter/")}

    seen = set()

    def inside(name, what, watches):
        real = Path(name).resolve(strict=True)
        if real in seen:
            return
        seen.add(real)
        _require(real.is_relative_to(folder), f"Outside the package's interpreter: {what} {real}")
        if watches is not None:
            _require(_read(real, watches) == files.get(real.relative_to(folder).as_posix()),
                     f"Differs from the package's manifest: {what} {real}")
    inside(sys.executable, "executable", watches)
    for prefix in (sys.prefix, sys.base_prefix):
        inside(prefix, "prefix", None)
    for name, module in tuple(sys.modules.items()):
        spec = getattr(module, "__spec__", None)
        if spec is None or not spec.has_location:
            continue
        if name.partition(".")[0] in sys.stdlib_module_names or Path(spec.origin).is_relative_to(folder):
            inside(spec.origin, "module", {})
            if spec.cached and os.path.lexists(spec.cached):        # what runs is the compiled file
                inside(spec.cached, "compiled module", {})
    for name in sorted(_images()):
        if not _system_image(name):
            inside(name, "library", watches)
    if full_audit:
        _require(_interpreter_disk(folder) == (files, said["executables"], said["links"]),
                 "The package's interpreter differs from its manifest")
    return {"interpreter": {"manifest": _sha(raw), "digest": said["digest"]}}


def _check_watches(watches):
    for path, (resolved, previous) in watches.items():
        current = resolved if path == resolved else path.resolve(strict=True)
        _require(current == resolved and _signature(current.lstat()) == previous,
                 f"Installation file changed: {path}. Restart or reinstall the host.")


def _implementation_inputs(probe):
    original = {key: value for key, value in probe.items() if key != "implementation"}
    original["schema"] = _PROBE
    return original


def _implementation_record(value, probe):
    _keys(value, "schema inputs modules", "implementation inventory")
    _require(value["schema"] == _IMPLEMENTATION
             and value["inputs"] == digest(_implementation_inputs(probe)),
             "Implementation inventory disagrees with the approved measurement")
    modules = value["modules"]
    names = {name for name in probe["inventory"] if Path(name).suffix == ".py"}
    _require(type(modules) is dict and modules.keys() == names,
             "Incomplete installation implementation inventory")
    for entry in modules.values():
        _keys(entry, "codes cache", "implementation entry")
        for items in entry.values():
            _require(type(items) is list and items and all(map(_hex, items))
                     and items == sorted(set(items)), "Invalid implementation fingerprints")
    return modules


def _profile(manifest, probe, witness):
    fields = "schema collector legacy inventory settings dependencies bindings write_shape"
    implementation = probe.get("schema") == _IMPLEMENTATION_PROBE
    _keys(probe, fields + (" implementation" if implementation else ""), "probe")
    _require((probe["schema"] == _PROBE or
              (implementation and probe["legacy"] is False and _hex(probe["implementation"])))
             and type(probe["legacy"]) is bool
             and probe["collector"] == manifest["collector"]
             and _paths(probe["inventory"]) == manifest["inventory"]
             and _hex(probe["write_shape"]) and probe["write_shape"] == manifest["write_shape"],
             "Probe disagrees with its pinned release")
    settings = probe["settings"]
    _keys(settings, "store_format retention_format definition_format budgets", "settings")
    _require(all(type(settings[key]) is int and 0 <= settings[key] <= _MAX_NAT
                 for key in ("store_format", "retention_format"))
             and _token(settings["definition_format"]), "Invalid installation settings")
    _keys(settings["budgets"],
          "system_runs command_ms call_depth method_ms case_ms verify_ms verify_runs "
          "method_bytes output_bytes json_depth", "budgets")
    _require(all(map(_positive, settings["budgets"].values())), "Invalid installation budgets")
    _keys(probe["dependencies"], "environment modules runtime paths git sqlite_id sqlite_options "
          "executable_file git_file prefix base_prefix", "dependencies")
    runtime = probe["dependencies"]["runtime"]
    _keys(runtime, "implementation version executable worker sqlite platform", "Python runtime")
    _require(runtime["implementation"] == "CPython"
             and all(_token(runtime[key]) for key in ("version", "sqlite", "platform"))
             and all(_hex(runtime[key]) for key in ("executable", "worker")),
             "Invalid pinned Python runtime")
    _keys(probe["bindings"], "policy fixed", "bindings")
    _require(probe["bindings"]["fixed"] == manifest["fixed"],
             "Probe disagrees with the fixed installation bindings")

    def components(names):
        return {name: manifest["inventory"][name] for name in names
                if name in manifest["inventory"]}

    histories = sorted(_history(entry) for entry in manifest["histories"])
    _require(0 < len(histories) <= 16 and len(set(histories)) == len(histories),
             "Missing or duplicate history interpretation")
    forms = [canonical_bytes(event) for entry in manifest["histories"] for event in entry["events"]]
    _require(len(set(forms)) == len(forms), "Ambiguous history interpretation")
    return {**settings, "events": digest(components(_EVENT_COMPONENTS)),
            "append": digest({"components": components(_APPEND_COMPONENTS),
                              "behavior": witness["behavior"]}),
            "histories": histories, "python": runtime, "bindings": digest(probe["bindings"]),
            "dependencies": digest({"runtime": probe["dependencies"],
                                    "host_sources": probe["inventory"]})}


@dataclass(frozen=True)
class _Archive:
    manifest: str
    capture: str
    required_digest: str
    write_shape: str
    _manifest_bytes: bytes
    _capture_bytes: bytes
    _profile_bytes: bytes

    @property
    def manifest_record(self):
        return loads(self._manifest_bytes)

    @property
    def capture_record(self):
        return loads(self._capture_bytes)

    @property
    def profile(self):
        return loads(self._profile_bytes)

    def facts(self, words=None):
        facts = {"manifest": self.manifest, "capture": self.capture,
                 "profile": self.profile, "write_shape": self.write_shape}
        if words is not None:
            _require(type(words) is dict and
                     (words == {"kind": "none"}
                      or (words.keys() == {"kind", "digest"} and words["kind"] == "sha256"
                          and _hex(words["digest"]))), "Invalid installation words observation")
            facts["words"] = dict(words)
        return facts


def _archive(directory, manifest_hash, capture_hash, watches):
    manifest = _original(directory, manifest_hash, watches)
    _keys(manifest, "schema release release_evidence collector inventory fixed histories "
          "history_review append write_shape", "manifest")
    _require(manifest["schema"] == _MANIFEST and _token(manifest["release"])
             and _hex(manifest["collector"]) and _hex(manifest["write_shape"])
             and type(manifest["histories"]) is list and 0 < len(manifest["histories"]) <= 16,
             "Invalid installation manifest")
    _paths(manifest["inventory"])
    _original(directory, manifest["collector"], watches, raw=True)
    _original(directory, manifest["release_evidence"], watches, raw=True)
    review = _original(directory, manifest["history_review"], watches)
    _keys(review, "schema release inventory histories evidence", "history review")
    inventory_digest = digest(manifest["inventory"])
    _require(review["schema"] == _HISTORY and review["release"] == manifest["release"]
             and review["inventory"] == inventory_digest and review["histories"] == manifest["histories"],
             "History review disagrees with its pinned release")
    _original(directory, review["evidence"], watches, raw=True)
    witness = _original(directory, manifest["append"], watches)
    _keys(witness, "schema release behavior inventory evidence", "append witness")
    _require(witness["schema"] == _APPEND and witness["release"] == manifest["release"]
             and witness["inventory"] == inventory_digest
             and witness["behavior"] in ("include-first-reference", "omit-first-reference"),
             "Append witness disagrees with its pinned release")
    _original(directory, witness["evidence"], watches, raw=True)

    capture = _original(directory, capture_hash, watches)
    _keys(capture, "schema manifest probe profile", "capture")
    _require(capture["schema"] == _CAPTURE and capture["manifest"] == manifest_hash,
             "Original capture does not belong to the pinned manifest")
    probe = _original(directory, capture["probe"], watches)
    profile = _profile(manifest, probe, witness)
    _require(canonical_bytes(profile) == canonical_bytes(capture["profile"]),
             "Original capture disagrees with its measured profile")
    archive = _Archive(manifest_hash, capture_hash, digest(profile), manifest["write_shape"],
                       canonical_bytes(manifest), canonical_bytes(capture), canonical_bytes(profile))
    return archive, probe


def archived_installation(directory, manifest, capture):
    """Resolve a preselected historical original without loading its writer."""
    try:
        root = Path(directory).absolute()
        watches = {}
        archive, probe = _archive(root, manifest, capture, watches)
        _require(probe["legacy"] is True, "Expected an independently measured predecessor")
        _check_watches(watches)
        return archive
    except InstallationRefusal:
        raise
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        raise InstallationRefusal(f"Cannot resolve the archived installation: {exc}") from exc


@dataclass(frozen=True)
class InstalledProfile(_Archive):
    descriptor_path: Path
    _watches: tuple
    _live: tuple

    def _transition_policy(self):
        """Read the exact fixed file measured for scoped transition authority."""
        fixed = self.manifest_record["fixed"]
        _require("transition_policy" in fixed, "Missing measured transition policy")
        binding = fixed["transition_policy"]
        _keys(binding, "path sha256", "transition policy binding")
        _require(type(binding["path"]) is str and Path(binding["path"]).is_absolute()
                 and _hex(binding["sha256"]), "Malformed transition policy binding")
        path = Path(binding["path"])
        watches = dict(self._watches)
        fixed_paths = {label: Path(item["path"]) for label, item in fixed.items()}
        _require(all(fixed_path in watches for fixed_path in fixed_paths.values()),
                 "Unmeasured transition policy or fixed binding")
        resolved, signature = watches[path]
        _require(binding["path"] == str(resolved), "Noncanonical transition policy binding path")
        physical_id = signature[:2]
        _require(all(label == "transition_policy" or watches[fixed_path][1][:2] != physical_id
                     for label, fixed_path in fixed_paths.items()),
                 "Ambiguous transition policy binding")
        try:
            raw = _read(path, watches, limit=1024)
            _check_watches({fixed_path: watches[fixed_path] for fixed_path in fixed_paths.values()})
            _require(_sha(raw) == binding["sha256"], "Transition policy bytes differ")
            policy = _record(raw)
        except (OSError, RuntimeError, ValueError) as exc:
            raise InstallationRefusal("Cannot verify the measured transition policy") from exc
        _keys(policy, "schema review_scope decision_sha256 retained_origin", "transition policy")
        _require(policy["schema"] == "rf-kernel-transition-policy/1"
                 and _hex(policy["decision_sha256"]), "Malformed transition policy")
        for name, size in (("review_scope", 96), ("retained_origin", 128)):
            token = policy[name]
            _require(type(token) is str and len(token) <= size
                     and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", token) is not None,
                     f"Invalid transition policy {name}")
        return policy

    def recheck(self):
        """Compare bounded loaded values and filesystem change signals."""
        try:
            modules, settings, environment, policy, bound, paths = self._live
            _require(all(sys.modules.get(module.__name__) is module for module in modules.values()),
                     "A loaded installation module was replaced")
            _require(_settings(modules, False) == (settings, environment),
                     "Effective installation settings changed")
            current_policy, current = _functions_and_policy(modules)
            _require(current_policy == policy and current.keys() == bound.keys()
                     and all(current[key][0] is obj and current[key][1] is code
                             for key, (obj, code) in bound.items()),
                     "Loaded installation bindings changed")
            _require(_runtime_paths(modules, expected_search=paths["git_search"]) == paths,
                     "Effective interpreter or worker path changed")
            _check_watches(dict(self._watches))
        except (InstallationRefusal, OSError, RuntimeError, TypeError,
                AttributeError, ValueError, KeyError, IndexError) as exc:
            raise InstallationRefusal(f"Installation changed. Restart or reinstall the host. {exc}") from exc


def _installed_profile(*, full_audit):
    try:
        descriptor = Path(__file__).resolve(strict=True).with_name("installation.json")
        package = descriptor.parent
        watches = {}
        pin = _record(_read(descriptor, watches, limit=_MAX_RECORD_BYTES))
        _keys(pin, "schema manifest capture profile write_shape implementation", "descriptor")
        _require(pin["schema"] == _DESCRIPTOR, "Unsupported installation descriptor")
        catalog = package / "installation-artifacts"
        archive, expected = _archive(catalog, pin["manifest"], pin["capture"], watches)
        _require(expected["schema"] == _IMPLEMENTATION_PROBE
                 and pin["implementation"] == expected["implementation"],
                 "Installation implementation disagrees with its descriptor")
        implementations = _implementation_record(
            _original(catalog, pin["implementation"], watches), expected)
        _require(not expected["legacy"] and pin["profile"] == archive.required_digest
                 and pin["write_shape"] == archive.write_shape,
                 "Installation profile or shape disagrees with its descriptor")
        manifest = archive.manifest_record
        fixed = {name: record["path"] for name, record in manifest["fixed"].items()}
        actual, live = _measure(package, manifest["inventory"], fixed, manifest["collector"],
                                legacy=False, watches=watches, implementations=implementations,
                                full_audit=full_audit)
        _require(canonical_bytes(actual) == canonical_bytes(_implementation_inputs(expected)),
                 "Actual installation differs from its independent capture")
        return InstalledProfile(archive.manifest, archive.capture, archive.required_digest,
                                archive.write_shape, archive._manifest_bytes, archive._capture_bytes,
                                archive._profile_bytes, descriptor, tuple(watches.items()), live)
    except InstallationRefusal:
        raise
    except (OSError, sqlite3.Error, RuntimeError, ImportError, AttributeError, SyntaxError,
            TypeError, ValueError, KeyError, IndexError) as exc:
        raise InstallationRefusal(f"Cannot verify the installed profile: {exc}") from exc


def installed_profile():
    """Verify the trusted installation before a writable Store opens."""
    return _installed_profile(full_audit=False)


def audit_installed_profile():
    """Verify the trusted installation and explicitly recompile loaded sources."""
    return _installed_profile(full_audit=True)
