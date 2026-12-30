""





import errno
import hashlib
import os
import stat
from dataclasses import dataclass

from . import native
from .canonical import MAX_DEPTH, loads
from .loader import Finding

INDEX_FORMAT = 1
INDEX_FIELDS = ("format", "project", "entries")
ENTRY_FIELDS = ("rule", "interface_digest", "method", "cases")
NATIVE_ENTRY_FIELDS = ("rule", "interface_digest", "native", "cases")
NATIVE_FIELDS = ("module", "function", "digest")
PROCESS_ENTRY_FIELDS = ("process", "subtree_digest", "cases")
METHOD_FIELDS = ("language", "location", "entry", "digest", "author", "interpreter")
METHOD_REQUIRED = ("language", "location", "entry", "digest")
CASES_FIELDS = ("location", "digest")

INDEX_UNREADABLE = "index_unreadable"
MALFORMED_INDEX = "malformed_index"
MALFORMED_ENTRY = "malformed_entry"
DUPLICATE_ENTRY = "duplicate_entry"
UNKNOWN_RULE = "unknown_rule"
UNKNOWN_PROCESS = "unknown_process"
SUBTREE_DIGEST_MISMATCH = "subtree_digest_mismatch"
INTERFACE_DIGEST_MISMATCH = "interface_digest_mismatch"
METHOD_LOCATION_MISSING = "method_location_missing"
METHOD_DIGEST_MISMATCH = "method_digest_mismatch"
CASES_LOCATION_MISSING = "cases_location_missing"
CASES_DIGEST_MISMATCH = "cases_digest_mismatch"
UNSUPPORTED_METHOD = "unsupported_method"
CONFLICTING_DIGEST = "conflicting_digest"
METHOD_NOT_RUNNABLE = "method_not_runnable"
ARTIFACT_TOO_LARGE = "artifact_too_large"
READ_LIMIT = 2 ** 20


PART_LIMITS = {"method": 2 ** 16, "cases": 2 ** 24}



@dataclass(frozen=True)
class IndexReport:
    path: str
    project: object
    entries: tuple
    findings: tuple
    usable: tuple = ()      # rule / process paths whose entry has no finding
    digest: str = None
    artifacts: dict = None  # {(entry position, "method"|"cases"): the bytes checked}
    reads: int = 0
    lines: dict = None      # {rule / process path: entry positions naming it as its key}
    accepted: dict = None

    @property
    def ok(self):
        return not self.findings

    def is_usable(self, path):
        ""
        return path in self.usable

    def line(self, path):
        ""

        return (self.accepted or {}).get(path)


def _closed(obj, allowed, required, where, findings):
    for k in obj:
        if k not in allowed:
            findings.append(Finding(MALFORMED_ENTRY, where, f"unknown field {k}"))
    for k in required:
        if k not in obj:
            findings.append(Finding(MALFORMED_ENTRY, where, f"missing field {k}"))


def _native(spec, rule, where, findings, digest):
    """Check a binding. Only a known function names this host's source file."""
    if not isinstance(spec, dict):
        findings.append(Finding(MALFORMED_ENTRY, where, "not an object"))
        return False
    _closed(spec, NATIVE_FIELDS, NATIVE_FIELDS, where, findings)
    fn = native.BINDINGS.get(rule)
    if (fn is None or spec.get("module") != fn.__module__
            or spec.get("function") != fn.__name__):
        findings.append(Finding(UNSUPPORTED_METHOD, where, f"no such native binding for {rule}"))
        return False
    if digest is None or digest != native.LOADED:
        findings.append(Finding(METHOD_DIGEST_MISMATCH, where,
                                f"{native.SOURCE} ({native.RESTART})"))
    elif spec.get("digest") != digest:
        findings.append(Finding(METHOD_DIGEST_MISMATCH, where, str(native.SOURCE)))
    return True


class LinkInPath(ValueError):
    ""




def open_inside(here, full):
    """Open `full` (inside the project directory `here`) for reading, one
    path part at a time from `here`, never following a symbolic link
    (O_NOFOLLOW at every part, relative to the directory already opened):
    the file opened is the one inside the project, also if an agent swaps
    a part for a link meanwhile. A link in the path is `LinkInPath`."""
    parts = os.path.relpath(full, here).split(os.sep)
    fd = os.open(here, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for n, part in enumerate(parts):
            last = n == len(parts) - 1


            flags = os.O_RDONLY | os.O_NOFOLLOW | (os.O_NONBLOCK if last else os.O_DIRECTORY)
            try:
                nxt = os.open(part, flags, dir_fd=fd)
            except OSError as exc:
                if exc.errno in (errno.ELOOP, errno.ENOTDIR) and os.path.islink(
                        os.path.join(here, *parts[:n + 1])):
                    raise LinkInPath(f"symbolic link in the path: {'/'.join(parts[:n + 1])}")
                raise
            os.close(fd)
            fd = nxt
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise LinkInPath(f"not a regular file: {'/'.join(parts)}")
        f = os.fdopen(fd, "rb")
        fd = None
        return f
    finally:
        if fd is not None:
            os.close(fd)


def _adapter(outside, method):
    """The owner's adapter for a method entry of an outside language, or None."""
    language = method.get("language") if isinstance(method, dict) else None
    return outside.get(language) if outside and isinstance(language, str) else None


def read_index(index_path, tree, *, data=None, supported=None, runnable=None, outside=None):
    ""








    findings = []
    artifacts = {}
    contents = {}           # normalized path -> bytes, or None when unreadable
    declared = {}           # normalized path -> {digest: [(entry, key, where)]}
    try:
        if data is None:
            with open(index_path, "rb") as f:
                data = f.read(READ_LIMIT + 1)
            if len(data) > READ_LIMIT:
                raise ValueError(f"index larger than {READ_LIMIT} bytes")
        raw = data
        data = loads(raw, MAX_DEPTH)
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        return IndexReport(index_path, None, (), (Finding(INDEX_UNREADABLE, index_path, str(exc)),))
    if (not isinstance(data, dict) or data.get("format") != INDEX_FORMAT
            or not isinstance(data.get("entries"), list) or set(data) - set(INDEX_FIELDS)):
        return IndexReport(index_path, None, (), (Finding(MALFORMED_INDEX, index_path),))
    here = os.path.dirname(os.path.abspath(index_path))
    limits = {}
    for e in data["entries"]:
        for part, limit in PART_LIMITS.items():
            sub = e.get(part) if isinstance(e, dict) else None
            loc = sub.get("location") if isinstance(sub, dict) else None
            if isinstance(loc, str) and loc and "\0" not in loc and not os.path.isabs(loc):
                full = os.path.normpath(os.path.join(here, loc))
                adapter = _adapter(outside, sub) if part == "method" else None
                limit = limit if adapter is None else adapter.method_limit
                limits[full] = max(limits.get(full, 0), limit)
    seen = set()
    flagged, rules, lines = set(), [], {}
    checked_native = False
    for i, e in enumerate(data["entries"]):
        where = f"{index_path}#entries/{i}"
        before = len(findings)
        if not isinstance(e, dict):
            findings.append(Finding(MALFORMED_ENTRY, where, "not an object"))
            continue
        if "process" in e and "rule" not in e:
            _closed(e, PROCESS_ENTRY_FIELDS, PROCESS_ENTRY_FIELDS, where, findings)
            key = e.get("process")
            node = tree.processes.get(key) if isinstance(key, str) else None
            if "process" in e and not (isinstance(key, str) and key):
                findings.append(Finding(MALFORMED_ENTRY, f"{where}/process", "not a path"))
            elif node is None:
                findings.append(Finding(UNKNOWN_PROCESS, where, str(key)))
            elif e.get("subtree_digest") != tree.subtree[key]:
                findings.append(Finding(SUBTREE_DIGEST_MISMATCH, where,
                                        f"{key}: index {e.get('subtree_digest')}, tree {tree.subtree[key]}"))
        else:
            key = e.get("rule")
            if "native" in e:
                _closed(e, NATIVE_ENTRY_FIELDS, NATIVE_ENTRY_FIELDS, where, findings)
                if not checked_native:
                    native_digest = native.source_digest()
                    checked_native = True
                rule = key if isinstance(key, str) else None
                if _native(e["native"], rule, where + "/native", findings, native_digest):
                    declared.setdefault(str(native.SOURCE), {}).setdefault(
                        repr(e["native"].get("digest")), []).append((i, rule, where + "/native"))
            else:
                _closed(e, ENTRY_FIELDS, ("rule", "interface_digest"), where, findings)
            node = tree.rules.get(key) if isinstance(key, str) else None
            if "rule" in e and not (isinstance(key, str) and key):
                findings.append(Finding(MALFORMED_ENTRY, f"{where}/rule", "not a path"))
            elif node is None:
                findings.append(Finding(UNKNOWN_RULE, where, str(key)))
            elif e.get("interface_digest") != node.interface_digest:
                findings.append(Finding(INTERFACE_DIGEST_MISMATCH, where,
                                        f"{key}: index {e.get('interface_digest')}, tree {node.interface_digest}"))
        if not isinstance(key, str):
            key = None
        if key is not None and key in seen:
            findings.append(Finding(DUPLICATE_ENTRY, where, str(key)))
            flagged.add(key)
        if key is not None:
            seen.add(key)
        for part, fields, required, missing, mismatch in (
                ("method", METHOD_FIELDS, METHOD_REQUIRED, METHOD_LOCATION_MISSING, METHOD_DIGEST_MISMATCH),
                ("cases", CASES_FIELDS, CASES_FIELDS, CASES_LOCATION_MISSING, CASES_DIGEST_MISMATCH)):
            if part not in e:
                continue
            sub = e[part]
            if not isinstance(sub, dict):
                findings.append(Finding(MALFORMED_ENTRY, f"{where}/{part}", "not an object"))
                continue
            _closed(sub, fields, required, f"{where}/{part}", findings)
            adapter = _adapter(outside, sub) if part == "method" else None
            limit = PART_LIMITS[part] if adapter is None else adapter.method_limit
            loc = sub.get("location")
            if not isinstance(loc, str) or not loc:
                if "location" in sub:   # absent is already "missing field location"
                    findings.append(Finding(MALFORMED_ENTRY, f"{where}/{part}/location",
                                            "empty" if loc == "" else "not a string"))
                continue
            if part == "method" and supported:
                allow = supported
                if adapter is not None:     # no default: the pinned environment is named
                    allow = {"language": (sub["language"],), "entry": ("run",),
                             "interpreter": (adapter.interpreter,)}
                    if "interpreter" not in sub:
                        findings.append(Finding(UNSUPPORTED_METHOD, f"{where}/{part}/interpreter",
                                                "an outside method names its interpreter"))
                for field, allowed in allow.items():
                    if field in sub and sub[field] not in allowed:
                        findings.append(Finding(UNSUPPORTED_METHOD, f"{where}/{part}/{field}",
                                                repr(sub[field])))

            bad = ("contains NUL" if "\0" in loc else "absolute" if os.path.isabs(loc)
                   else "a '..' part" if ".." in loc.replace("\\", "/").split("/") else None)
            full = None if bad else os.path.normpath(os.path.join(here, loc))
            if full is not None and os.path.commonpath([here, full]) != here:
                bad = "outside the project"
            if bad:
                findings.append(Finding(MALFORMED_ENTRY, f"{where}/{part}/location", bad))
                continue
            if full not in contents:
                try:
                    with open_inside(here, full) as f:
                        contents[full] = f.read(limits[full] + 1)   # bounded, not whole
                except LinkInPath as exc:
                    contents[full] = exc
                except (OSError, ValueError):
                    contents[full] = None
            content = contents[full]
            if isinstance(content, LinkInPath):
                findings.append(Finding(MALFORMED_ENTRY, f"{where}/{part}/location", str(content)))
                continue
            if content is not None and len(content) > limit:
                declared.setdefault(full, {}).setdefault(repr(sub.get("digest")), []).append(
                    (i, key if isinstance(key, str) else None, f"{where}/{part}"))
                findings.append(Finding(ARTIFACT_TOO_LARGE, f"{where}/{part}",
                                        f"{loc}: more than {limit} bytes"))
                continue
            declared.setdefault(full, {}).setdefault(repr(sub.get("digest")), []).append(
                (i, key if isinstance(key, str) else None, f"{where}/{part}"))
            if content is None:
                findings.append(Finding(missing, f"{where}/{part}", loc))
                continue
            if hashlib.sha256(content).hexdigest() != sub.get("digest"):
                findings.append(Finding(mismatch, f"{where}/{part}", loc))
                continue
            if part == "method" and runnable is not None:
                try:
                    (runnable if adapter is None else adapter.check)(content)
                except Exception as exc:
                    if adapter is None and not isinstance(exc, ValueError):
                        raise
                    findings.append(Finding(METHOD_NOT_RUNNABLE, f"{where}/{part}", str(exc)
                                            if isinstance(exc, ValueError) else type(exc).__name__))
                    continue
            artifacts[(i, part)] = content
        r = key
        if isinstance(r, str):
            lines.setdefault(r, []).append(i)
            rules.append(r)
            if len(findings) > before:
                flagged.add(r)
    for full, by_digest in declared.items():
        if len(by_digest) > 1:
            for named in by_digest.values():
                for i, key, where in named:
                    findings.append(Finding(CONFLICTING_DIGEST, where,
                                            f"{len(by_digest)} digests declared for one file"))
                    artifacts.pop((i, where.rsplit("/", 1)[1]), None)
                    if key is not None:
                        flagged.add(key)
    # a rule with two entries is flagged on both (duplicate_entry)
    usable = tuple(r for r in dict.fromkeys(rules) if r not in flagged)

    accepted = {r: lines[r][0] for r in usable if len(lines[r]) == 1}
    usable = tuple(r for r in usable if r in accepted)
    return IndexReport(index_path, data.get("project"), tuple(data["entries"]),
                       tuple(findings), usable, hashlib.sha256(raw).hexdigest(), artifacts,
                       len(contents) + checked_native,
                       {r: tuple(v) for r, v in lines.items()}, accepted)
