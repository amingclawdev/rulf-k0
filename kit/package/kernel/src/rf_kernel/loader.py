""




import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from . import dependencies, member_ports, parallel_definition, schema, word_records
from .canonical import MAX_DEPTH, digest, loads
from .wrappers import WRAPPERS


UNREADABLE_JSON = "unreadable_json"
NOT_AN_OBJECT = "not_an_object"
UNKNOWN_FIELD = "unknown_field"
MISSING_FIELD = "missing_field"
BAD_VALUE = "bad_value"
ID_MISMATCH = "id_mismatch"
DUPLICATE_MEMBER = "duplicate_member"
PUBLIC_NOT_MEMBER = "public_not_member"
MISSING_MEMBER_FILE = "missing_member_file"
MISSING_MEMBER_DIRECTORY = "missing_member_directory"
UNLISTED_FILE = "unlisted_file"
UNLISTED_DIRECTORY = "unlisted_directory"
DUPLICATE_STEP_ID = "duplicate_step_id"
DANGLING_REFERENCE = "dangling_reference"
WRONG_REFERENCE_KIND = "wrong_reference_kind"
NOT_PUBLIC = "not_public"
NO_PROTOCOL = "no_protocol"
RESERVED_STEP_ID = "reserved_step_id"
UNKNOWN_ROUTE_ENDPOINT = "unknown_route_endpoint"
UNRESOLVED_SOURCE = "unresolved_source"
UNRESOLVED_EXPORT = "unresolved_export"
PORT_MISMATCH = "port_mismatch"
BAD_ID = "bad_id"
CALL_ROUTE = "call_route"
MARK_CONTRADICTS = "mark_contradicts"
BAD_PARALLEL = parallel_definition.BAD_PARALLEL
BAD_REFUSAL_LIMIT = "bad_refusal_limit"
# Named load warnings.
UNKNOWN_TRANSLATION_KEY = "unknown_translation_key"
MARK_MISSING = "mark_missing"
MARK_PENDING = "mark_pending"

UNPUBLISHABLE = (MARK_MISSING, MARK_PENDING)
EXPANSION_VALUES = ("pending", "rule", "call", "act")

PROCESS_SUFFIX = ".process.json"
RULE_SUFFIX = ".rule.json"
I18N_DIR = "i18n"
MAX_PATH_PARTS = 32


@dataclass(frozen=True)
class Finding:
    code: str
    path: str
    detail: str = ""

    def __str__(self):
        return f"{self.code} {self.path}" + (f": {self.detail}" if self.detail else "")


@dataclass(frozen=True)
class Protocol:
    path: str
    id: str
    parent: object          # parent protocol path or None
    data: object            # the declaration, frozen
    digest: str
    members: tuple          # paths of listed members that loaded
    interface: object = None
    interface_digest: str = ""


@dataclass(frozen=True)
class Process:
    path: str
    protocol: str
    id: str
    data: object            # whole file, frozen
    digest: str
    interface: object
    interface_digest: str
    steps: tuple            # step addresses in order


@dataclass(frozen=True)
class Step:
    address: str            # "<process path>#<step id>"
    process: str
    id: str
    data: object            # the step entry, frozen
    digest: str
    interface: object
    interface_digest: str


@dataclass(frozen=True)
class Rule:
    path: str
    protocol: str
    id: str
    data: object
    digest: str
    interface: object
    interface_digest: str


def exit_names(definition):
    ""


    ex = definition.get("exits", [])
    if isinstance(ex, (list, tuple)) and all(isinstance(x, str) for x in ex):
        return list(ex)
    return None


def freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({k: freeze(v) for k, v in value.items()})
    if isinstance(value, list):
        return tuple(freeze(v) for v in value)
    return value


def thaw(value):
    if isinstance(value, MappingProxyType) or isinstance(value, dict):
        return {k: thaw(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [thaw(v) for v in value]
    return value


_ID = re.compile(r"[a-z][a-z0-9_]*\Z")
DECLARATION_FILE = "protocol.json"


def valid_id(value):
    ""



    return isinstance(value, str) and _ID.match(value) is not None


def path_error(path):
    ""






    if not isinstance(path, str):
        return "not a string"
    parts = path.split("/")
    if len(parts) < 2:
        return "not inside a protocol directory"
    if len(parts) > MAX_PATH_PARTS:
        return f"more than {MAX_PATH_PARTS} parts"
    *dirs, name = parts
    if dirs[-1] == I18N_DIR:
        if len(dirs) < 2:
            return "a translation folder belongs to a protocol"
        dirs = dirs[:-1]
        if not (name.endswith(".json") and valid_id(name[:-5])):
            return f"translation file {name!r} is not <lang>.json"
    elif name != DECLARATION_FILE and not any(
            name.endswith(sfx) and valid_id(name[:-len(sfx)])
            for sfx in (PROCESS_SUFFIX, RULE_SUFFIX)):
        return f"file name {name!r} is not protocol.json, <id>.process.json or <id>.rule.json"
    for d in dirs:
        if not valid_id(d) or d == I18N_DIR:
            return f"directory {d!r} is not a protocol id"
    return None


def visible(path):
    ""





    return not any(part.startswith(".") for part in path.split("/"))


def member_file(path):
    ""





    parts = path.split("/")
    return (visible(path) and len(parts) >= 2 and I18N_DIR not in parts[:-1]
            and (path.endswith(PROCESS_SUFFIX) or path.endswith(RULE_SUFFIX)))


def carrier_source(source):
    ""







    if not isinstance(source, Mapping) or "carrier" not in source:
        return None
    if set(source) == {"carrier"} and source["carrier"] == "head":
        return ("head", None, None)
    if set(source) == {"carrier", "of"} and source["carrier"] in ("library", "files", "relations",
                                                                    "changes", "scope", "reach") \
            and isinstance(source["of"], str):
        return (source["carrier"], source["of"], None)
    if set(source) == {"carrier", "for"} and source["carrier"] == "written" \
            and valid_id(source["for"]):
        return ("written", None, source["for"])
    if source.get("carrier") == "earlier" and set(source) == {"carrier", "process", "port",
                                                                "done"} \
            and isinstance(source["process"], str) and source["process"].endswith(PROCESS_SUFFIX) \
            and isinstance(source["port"], str) and isinstance(source["done"], (list, tuple)) \
            and all(isinstance(x, str) for x in source["done"]):

        return ("earlier", None, {"process": source["process"], "port": source["port"],
                                   "done": list(source["done"])})
    return None


# What one reading of the event record may hold when its source declares nothing else.
# The owner's ceiling (Kernel record_ceilings) starts at the same numbers.
RECORD_BOUNDS = {"limit": 1024, "bytes": 16 * 2 ** 20}


RECORD_FORMS = {            # record: (refs it must have, what else it may have)
    "events": (("from",), {"to", "task", "scope", "limit", "bytes"}),
    "publication": (("seq",), {"bytes"}),
    "receipts": (("from",), {"to", "scope", "limit", "bytes"}),
    "reads": ((), {"to", "task", "limit", "bytes"})}


def record_source(source):
    """A step source the executor reads from the station's record, or None:
    {record: events, from: ref, to: ref}, of the step's own task, of one other with
    task: ref, of all with scope: station; without `to`, up to the last event before
    the step's issue; {record: publication, seq: ref}; {record: receipts, from: ref,
    scope: station}, to as above; {record: reads}, of one task, task and to as above.
    Returns {record, refs, bytes} and but for a publication also limit and scope."""
    if not isinstance(source, Mapping):
        return None
    names, optional = RECORD_FORMS.get(source.get("record"), (None, ()))
    if names is None:
        return None
    if set(source) - optional != {"record", *names} or "task" in source and "scope" in source \
            or source.get("scope", "station") != "station" \
            or source["record"] == "receipts" and "scope" not in source:
        return None
    refs = {k: source[k] for k in (*names, "to", "task") if k in source}
    bounds = {k: source.get(k, v) for k, v in RECORD_BOUNDS.items() if k in optional}
    if not all(isinstance(ref, str) for ref in refs.values()) \
            or any(type(n) is not int or n < 1 for n in bounds.values()):
        return None
    out = dict(bounds, record=source["record"], refs=refs)
    if source["record"] != "publication":
        out["scope"] = "task" if "task" in source else source.get("scope", "own")
    return out


def record_readings(files):
    """{step address: {input: what it reads of the station's record}} over parsed files."""
    out = {}
    for path, data in files.items():
        for step in data.get("steps", ()) if path.endswith(PROCESS_SUFFIX) else ():
            for port, source in (step.get("sources") or {}).items():
                r = record_source(source)
                if r is not None:
                    out.setdefault(f"{path}#{step['id']}", {})[port] = {
                        k: v for k, v in r.items() if k != "refs"}
    return out


def source_refs(source, step=False):
    ""





    if isinstance(source, str):
        return []
    if not isinstance(source, Mapping):
        return None
    if step and "carrier" in source:
        c = carrier_source(source)
        return None if c is None else ([] if c[1] is None else [c[1]])
    if step and "record" in source:
        r = record_source(source)
        return None if r is None else list(r["refs"].values())
    if "ref" in source:
        return [source["ref"]] if set(source) == {"ref"} and isinstance(source["ref"], str) \
            else None
    return list(source.get("refs", ())) if schema.is_text(source) else None


SOURCE_SHAPE = ("source shape: not a string, {ref} or {text, refs: [strings]} (a step's "
                "sources also {carrier: head}, {carrier: library, of: ref}, {carrier: files, "
                "of: ref}, {carrier: written, for: step id}, {carrier: relations | changes | "
                "scope | reach, of: ref} or {carrier: earlier, process, port, done})")
RECORD_SHAPE = ("record source shape: {record: events, from: ref} with an optional to: ref, "
                "task: ref or scope: station, limit and bytes (whole numbers from 1), {record: "
                "publication, seq: ref} with an optional bytes, {record: receipts, from: ref, "
                "scope: station} with an optional to, limit and bytes, or {record: reads} with "
                "an optional task: ref, to, limit and bytes, in a step's sources only")
SOURCE_FIELDS = ("sources", "exports", "output_sources")


def _ports_shape(ports, where):
    if not isinstance(ports, (list, tuple)):
        return [(where, "ports: not a list")]
    out = []
    for i, p in enumerate(ports):
        w = f"{where}/{i}"
        if not isinstance(p, Mapping):
            out.append((w, "port: not an object"))
            continue
        for f in ("name", "type"):
            if not (isinstance(p.get(f), str) and p.get(f)):
                out.append((f"{w}/{f}", f"port {f}: not a non-empty string"))
        if "required" in p and not isinstance(p["required"], bool):
            out.append((f"{w}/required", "port required: not true or false"))
    seen = set()
    for i, p in enumerate(ports):            # A port name appears only once per side.
        n = p.get("name") if isinstance(p, Mapping) else None
        if isinstance(n, str) and n:
            if n in seen:
                out.append((f"{where}/{i}/name", "port name: used twice on one side"))
            seen.add(n)
    return out


def _sources_shape(sources, where, step=False):
    if not isinstance(sources, Mapping):
        return [(where, "not an object {port: source}")]
    return [(f"{where}/{name}", RECORD_SHAPE if isinstance(v, Mapping) and "record" in v
             else SOURCE_SHAPE) for name, v in sources.items()
            if source_refs(v, step) is None]


def shape_findings(d, prefix):
    ""





    if not isinstance(d, Mapping):
        return [(prefix.rstrip("/"), "definition: not an object")]
    out = [(prefix + f, f"{f}: not a string") for f in ("role", "rule", "call")
           if f in d and not isinstance(d[f], str)]          # repair: looked up as keys
    for f in ("inputs", "outputs"):
        if f in d:
            out += _ports_shape(d[f], prefix + f)
    for f in SOURCE_FIELDS:
        if f in d:
            out += _sources_shape(d[f], prefix + f, f == "sources")
    if "projection" in d:
        proj = d["projection"]
        if not isinstance(proj, (list, tuple)):
            out.append((prefix + "projection", "not a list"))
        else:
            out += [(f"{prefix}projection/{i}", "projection: not an object with a name")
                    for i, x in enumerate(proj)
                    if not (isinstance(x, Mapping) and isinstance(x.get("name"), str))]
    return out


def effective_ports(ports):
    ""


    return [(p["name"], p["type"], p.get("required", True) is not False) for p in ports or ()]


def port_mismatch(step, rule):
    ""


    for side in ("inputs", "outputs"):
        if effective_ports(step.get(side)) != effective_ports(rule.get(side)):
            return side
    return None


def call_ports(process):
    ""



    outs = [{"name": "exit", "type": "text"}]
    for p in process.get("outputs") or ():
        if isinstance(p, Mapping):
            q = dict(p)
            q["required"] = False
            outs.append(q)
    return {"inputs": process.get("inputs"), "outputs": outs}


def step_address(process_path, step_id):
    return f"{process_path}#{step_id}"


def derive_interface(kind, definition):
    """Interface = the INTERFACE_FIELDS of a definition with every text replaced
    by its refs ({"refs": [...]}, or {} when it has none)."""
    texts = {p: v for p, v in schema.text_positions(kind, definition)}

    def copy(value, path):
        if path in texts:
            refs = value.get("refs") if isinstance(value, dict) else None
            return {"refs": list(refs)} if refs else {}
        if isinstance(value, dict):
            return {k: copy(v, path + (k,)) for k, v in value.items()}
        if isinstance(value, list):
            return [copy(v, path + (i,)) for i, v in enumerate(value)]
        return value

    return {f: copy(definition[f], (f,)) for f in schema.INTERFACE_FIELDS
            if f in definition}


def text_pointer(data, path):
    """Translation key of a text inside one definition: a JSON Pointer
    (RFC 6901, "~" -> "~0", "/" -> "~1"). Object keys as they are; a list
    item is named by its `name` when it is an object with a string name, else
    by its index. Member and step ids are not part of the key: they are the
    nesting levels of the i18n file, so ids with dots stay unambiguous."""
    out, cur = [], data
    for seg in path:
        if isinstance(seg, int):
            item = cur[seg]
            if isinstance(item, Mapping) and isinstance(item.get("name"), str):
                key = item["name"]
            else:
                key = str(seg)
        else:
            key = seg
        out.append(key.replace("~", "~0").replace("/", "~1"))
        cur = cur[seg]
    return "/" + "/".join(out)


def text_pointers(kind, data):
    return {text_pointer(data, p) for p, _ in schema.text_positions(kind, data)}


class Tree:
    """Read-only result of a load."""

    def __init__(self, base, protocols, processes, steps, rules, relations,
                 reverse, i18n, errors, warnings, tops, subtree):
        self.base = base
        self.subtree = MappingProxyType(subtree)
        self.tops = tuple(tops)
        self.protocols = MappingProxyType(protocols)
        self.processes = MappingProxyType(processes)
        self.steps = MappingProxyType(steps)
        self.rules = MappingProxyType(rules)
        self.relations = tuple(relations)
        self.reverse = MappingProxyType(reverse)
        self.i18n = MappingProxyType(i18n)
        self.errors = tuple(errors)
        self.warnings = tuple(warnings)

    def node(self, path):
        for table in (self.rules, self.processes, self.steps, self.protocols):
            if path in table:
                return table[path]
        return None

    def referrers(self, path):
        """Who refers to `path`: tuple of (relation kind, source). One dict lookup."""
        return self.reverse.get(path, ())

    def counts(self):
        return {"protocols": len(self.protocols), "processes": len(self.processes),
                "steps": len(self.steps), "rules": len(self.rules)}


class _DiskFS:
    """Files under a directory. Paths are relative, '/'-separated."""

    def __init__(self, base):
        self.base = base

    def _abs(self, rel):
        return os.path.join(self.base, *rel.split("/"))

    def read(self, rel):
        with open(self._abs(rel), "rb") as f:
            return f.read()

    def listdir(self, rel):
        return os.listdir(self._abs(rel))

    def isdir(self, rel):
        return os.path.isdir(self._abs(rel))

    def isfile(self, rel):
        return os.path.isfile(self._abs(rel))


class MapFS:
    ""


    def __init__(self, files):
        self.files = files
        self.dirs = {}
        for path in files:
            parts = path.split("/")
            for i in range(1, len(parts)):
                self.dirs.setdefault("/".join(parts[:i]), set()).add(parts[i])
        self.dirs.setdefault("", set()).update(p.split("/")[0] for p in files)

    def read(self, rel):
        try:
            return self.files[rel]
        except KeyError:
            raise OSError(f"no file {rel}") from None

    def listdir(self, rel):
        if rel not in self.dirs:
            raise OSError(f"no directory {rel}")
        return list(self.dirs[rel])

    def isdir(self, rel):
        return rel in self.dirs

    def isfile(self, rel):
        return rel in self.files


def declaration_lists(path, data):
    ""


    check = _Loader("", MapFS({path: data}))
    decl = check.read_json(path)
    if decl is None:
        return None
    lists = check.check_declaration(decl, path)
    return None if check.errors else lists


class _Loader:
    def __init__(self, base, fs=None, *, check_gates=True):
        self.base = base
        self.fs = fs if fs is not None else _DiskFS(base)
        self.resolve_gates = check_gates
        self.errors, self.warnings = [], []
        self.protocols, self.processes, self.steps, self.rules = {}, {}, {}, {}
        self.raw_decl = {}
        self.i18n_raw = {}   # protocol path -> {lang: (file path, dict)}
        self.bad_shape = set()
        self.paired = set()

    # -- helpers
    def err(self, code, path, detail=""):
        self.errors.append(Finding(code, path, detail))

    def warn(self, code, path, detail=""):
        self.warnings.append(Finding(code, path, detail))

    def read_json(self, rel):
        try:
            value = loads(self.fs.read(rel), MAX_DEPTH)
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            self.err(UNREADABLE_JSON, rel, str(exc))
            return None
        if not isinstance(value, dict):
            self.err(NOT_AN_OBJECT, rel)
            return None
        return value

    def fields(self, obj, allowed, required, where):
        for k in obj:
            if k not in allowed:
                self.err(UNKNOWN_FIELD, where, k)
        for k in required:
            if k not in obj:
                self.err(MISSING_FIELD, where, k)

    def lowered(self, ports, obj, rel):
        """The file with its members as ports. Digests stay those of the file's own text."""
        before = len(self.errors)
        out = ports(obj, rel, self.err)
        if len(self.errors) > before:
            self.bad_shape.add(rel)
        return out

    def shape(self, d, prefix, node):
        ""

        found = shape_findings(d, prefix)
        for path, detail in found:
            self.err(BAD_VALUE, path, detail)
        if found:
            self.bad_shape.add(node)

    def head(self, obj, kind, rel):

        if obj.get("format") == dependencies.V2.get(kind) and kind in dependencies.V2:
            if "word_refs" in obj:
                try:
                    word_records.validate_refs(obj["word_refs"])
                except ValueError as exc:
                    self.err("invalid_word_reference", rel, str(exc))
        elif "format" in obj and obj["format"] != schema.FORMAT:
            self.err(BAD_VALUE, rel, f"format {obj['format']!r}")
        if "kind" in obj and obj["kind"] != kind:
            self.err(BAD_VALUE, rel, f"kind {obj['kind']!r}, expected {kind!r}")

    def check_definition(self, kind, d, where):
        self.fields(d, schema.DEFINITION_FIELDS[kind], ("id",), where)
        if "id" in d and not (isinstance(d["id"], str) and d["id"]):
            self.err(BAD_VALUE, where, "id")
        for port_field in ("inputs", "outputs"):
            if isinstance(d.get(port_field), list):
                for i, port in enumerate(d[port_field]):
                    if isinstance(port, dict):
                        self.fields(port, schema.PORT_FIELDS, ("name", "type"),
                                    f"{where}/{port_field}/{i}")
        if kind == "process" and exit_names(d) is None:
            self.err(BAD_VALUE, where, "exits: a list of texts")


        policy, flag = schema.PUBLICATION_REVIEW
        if kind == "process" and self.resolve_gates and isinstance(d.get(policy), dict) \
                and flag in d[policy] and type(d[policy][flag]) is not bool:
            self.err(BAD_VALUE, f"{where}/{policy}/{flag}", "true or false")
        if "routes" in d:
            if not isinstance(d["routes"], list):
                self.err(BAD_VALUE, where, "routes")
            else:
                for i, r in enumerate(d["routes"]):
                    w = f"{where}/routes/{i}"
                    if not isinstance(r, dict):
                        self.err(BAD_VALUE, w)
                        continue
                    self.fields(r, schema.ROUTE_FIELDS, ("from", "to"), w)
        # Text objects are closed too: {"text", "refs"}.
        for pattern in schema.TEXT_POSITIONS[kind]:
            for path, value in schema._match(d, pattern, ()):
                if isinstance(value, dict) and isinstance(value.get("text"), str):
                    for k in value:
                        if k not in schema.TEXT_OBJECT_FIELDS:
                            self.err(UNKNOWN_FIELD, where + "/" + "/".join(map(str, path)), k)
        for ref_field in ("rule", "call"):
            if ref_field in d and not (isinstance(d[ref_field], str) and d[ref_field]):
                self.err(BAD_VALUE, where, ref_field)

    # -- protocols
    def check_declaration(self, decl, decl_rel):
        ""



        dirname = decl_rel.rsplit("/", 2)[-2]
        allowed = schema.PROTOCOL_FIELDS
        if decl.get("format") == dependencies.V2["protocol"]:
            allowed += ("requires", "word_refs")
        self.fields(decl, allowed, schema.PROTOCOL_FIELDS, decl_rel)
        self.head(decl, "protocol", decl_rel)
        pid = decl.get("id")
        if not valid_id(pid):
            self.err(BAD_ID, decl_rel, f"id {pid!r} is not [a-z][a-z0-9_]*")
        if pid != dirname:
            self.err(ID_MISMATCH, decl_rel, f"id {pid!r}, directory {dirname!r}")
        if "version" in decl and (type(decl["version"]) is not int):
            self.err(BAD_VALUE, decl_rel, "version")
        for t in ("name", "meaning"):
            if t in decl and not schema.is_text(decl[t]):
                self.err(BAD_VALUE, decl_rel, t)
        lists = {}
        for lf in ("protocols", "processes", "rules", "public"):
            v = decl.get(lf, [])
            if not isinstance(v, list):
                self.err(BAD_VALUE, decl_rel, lf)
                v = []
            for x in v:
                if not valid_id(x):
                    self.err(BAD_ID, decl_rel, f"{lf}: {x!r} is not [a-z][a-z0-9_]*")
            v = [x for x in v if valid_id(x)]
            seen = set()
            for x in v:
                if x in seen:
                    self.err(DUPLICATE_MEMBER, decl_rel, f"{lf}: {x}")
                seen.add(x)
            lists[lf] = list(dict.fromkeys(v))
        if I18N_DIR in lists["protocols"]:
            self.err(BAD_VALUE, decl_rel, f"protocols: {I18N_DIR!r} is reserved")
        members = set(lists["protocols"]) | set(lists["processes"]) | set(lists["rules"])
        for x in lists["public"]:
            if x not in members:
                self.err(PUBLIC_NOT_MEMBER, decl_rel, x)
        return lists

    def load_protocol(self, rel, parent):
        decl_rel = f"{rel}/protocol.json"
        decl = self.read_json(decl_rel)
        if decl is None:
            return None
        lists = self.check_declaration(decl, decl_rel)
        pid, dirname = decl.get("id"), rel.rsplit("/", 1)[-1]
        self.raw_decl[rel] = (decl, lists, parent)
        entries = sorted(e for e in self.fs.listdir(rel) if visible(e))
        procs, rules = set(lists["processes"]), set(lists["rules"])
        subs = set(lists["protocols"])
        for e in entries:
            erel = f"{rel}/{e}"
            if e == "protocol.json":
                continue
            if self.fs.isdir(erel):
                if e == I18N_DIR:
                    self.load_i18n(rel, erel)
                elif e not in subs:
                    self.err(UNLISTED_DIRECTORY, erel)
            elif e.endswith(PROCESS_SUFFIX) and e[:-len(PROCESS_SUFFIX)] in procs:
                pass
            elif e.endswith(RULE_SUFFIX) and e[:-len(RULE_SUFFIX)] in rules:
                pass
            else:
                self.err(UNLISTED_FILE, erel)
        loaded = []
        for sub in lists["protocols"]:
            srel = f"{rel}/{sub}"
            if not self.fs.isfile(f"{srel}/protocol.json"):
                self.err(MISSING_MEMBER_DIRECTORY, srel, "no directory with protocol.json")
                continue
            if self.load_protocol(srel, rel) is not None:
                loaded.append(srel)
        for pid_ in lists["processes"]:
            prel = f"{rel}/{pid_}{PROCESS_SUFFIX}"
            if not self.fs.isfile(prel):
                self.err(MISSING_MEMBER_FILE, prel)
                continue
            if self.load_process(prel, rel, pid_):
                loaded.append(prel)
        for rid in lists["rules"]:
            rrel = f"{rel}/{rid}{RULE_SUFFIX}"
            if not self.fs.isfile(rrel):
                self.err(MISSING_MEMBER_FILE, rrel)
                continue
            if self.load_rule(rrel, rel, rid):
                loaded.append(rrel)
        self.protocols[rel] = Protocol(rel, pid if isinstance(pid, str) else dirname,
                                       parent, freeze(decl), digest(decl), tuple(loaded))
        return rel

    def load_i18n(self, prel, irel):
        langs = {}
        for e in sorted(self.fs.listdir(irel)):
            if not visible(e):
                continue
            frel = f"{irel}/{e}"
            if not e.endswith(".json") or self.fs.isdir(frel):
                self.err(UNLISTED_FILE, frel)
                continue
            value = self.read_json(frel)
            if value is None:
                continue
            langs[e[:-5]] = (frel, value)
        self.i18n_raw[prel] = langs

    # -- members
    def load_process(self, rel, prel, fid):
        obj = self.read_json(rel)
        if obj is None:
            return False
        allowed = schema.PROCESS_FILE_FIELDS
        if obj.get("format") == dependencies.V2["process"]:
            allowed += ("word_refs",)
        self.fields(obj, allowed, schema.PROCESS_FILE_FIELDS, rel)
        self.head(obj, "process", rel)
        d = obj.get("definition")
        if not isinstance(d, dict):
            if "definition" in obj:
                self.err(BAD_VALUE, rel, "definition")
            return False
        raw, obj = obj, self.lowered(member_ports.process, obj, rel)
        d = obj["definition"]
        self.check_definition("process", d, rel + "#")
        self.shape(d, rel + "#", rel)
        if d.get("id") != fid:
            self.err(ID_MISMATCH, rel, f"id {d.get('id')!r}, file {fid!r}")
        steps = obj.get("steps", [])
        if not isinstance(steps, list):
            self.err(BAD_VALUE, rel, "steps")
            steps = []
        addrs, ids = [], set()
        frozen = {}
        for i, entry in enumerate(steps):
            where = f"{rel}#steps/{i}"
            if not isinstance(entry, dict):
                self.err(BAD_VALUE, where)
                continue
            sd = entry
            self.check_definition("step", sd, where)
            sid = sd.get("id")
            if not isinstance(sid, str) or not sid:
                continue
            if not valid_id(sid):
                self.err(BAD_ID, where, f"step id {sid!r} is not [a-z][a-z0-9_]*")
                continue
            if sid in schema.RESERVED_STEP_IDS or sid.startswith(schema.EXIT_PREFIX):
                self.err(RESERVED_STEP_ID, rel, sid)
            if sid in ids:
                self.err(DUPLICATE_STEP_ID, rel, sid)
                continue
            ids.add(sid)
            addr = step_address(rel, sid)
            self.shape(sd, addr + "/", addr)
            itf = derive_interface("step", sd)
            frozen[i] = freeze(entry)
            self.steps[addr] = Step(addr, rel, sid, frozen[i], digest(raw["steps"][i]),
                                    freeze(itf), digest(itf))
            addrs.append(addr)
        step_ids = [e.get("id") if isinstance(e, dict) else None for e in steps]
        head = {k: v for k, v in raw.items() if k != "steps"}
        head["steps"] = step_ids
        itf = derive_interface("process", d)
        data = {k: freeze(v) for k, v in obj.items() if k != "steps"}
        if "steps" in obj:
            data["steps"] = tuple(frozen[i] if i in frozen else freeze(e)
                                  for i, e in enumerate(steps))
        self.processes[rel] = Process(rel, prel, fid, MappingProxyType(data), digest(head),
                                      freeze(itf), digest(itf), tuple(addrs))
        self.check_flow(rel, d, steps)
        self.check_parallel(rel, d, steps)
        self.check_refusal_limits(rel, d, steps)
        return True

    def check_refusal_limits(self, rel, d, steps):
        """The number of refused answers after which an agent's or person's step stops."""
        whole = {m["name"] for m in d.get("members") or () if isinstance(m, dict)
                 and m.get("kind") == member_ports.PARAMETER and m.get("type") == "integer"}
        for s in steps:
            if not isinstance(s, dict) or "refusal_limit" not in s:
                continue
            n, why = s["refusal_limit"], None
            if s.get("role") not in ("agent", "human", "person") or "parallel" in s or "wrapper" in d:
                why = "only a step an agent or a person does, of no pair and of no wrapper, has one"
            elif isinstance(n, dict):
                if set(n) != {"parameter"} or not isinstance(n["parameter"], str) or n["parameter"] not in whole:
                    why = "{parameter: the name of an integer parameter of the process}"
            elif type(n) is not int or n < 1:
                why = "a whole number from 1, or {parameter: name}"
            if why:
                self.err(BAD_REFUSAL_LIMIT, f"{rel}#{s.get('id')}/refusal_limit", why)

    def check_parallel(self, rel, d, steps):
        ""

        found, declares = parallel_definition.process_findings(rel, d, steps)
        for code, path, detail in found:
            self.err(code, path, detail)
        if declares:
            self.paired.add(rel)

    def check_flow(self, rel, d, steps):
        ""










        pid = d.get("id")
        sdefs = {s.get("id"): s for s in steps if isinstance(s, dict) and isinstance(s.get("id"), str)}
        exits = exit_names(d) or []
        for i, r in enumerate(d.get("routes", []) if isinstance(d.get("routes"), list) else []):
            if not isinstance(r, dict):
                continue
            for end in ("from", "to"):
                e = r.get(end)
                ok = isinstance(e, str) and (e in sdefs or e in (schema.ROUTE_START, schema.ROUTE_END)
                      or (e == schema.ROUTE_SLOT and "slot" in d)
                      or (isinstance(e, str) and e.startswith(schema.EXIT_PREFIX)
                          and e[len(schema.EXIT_PREFIX):] in exits))
                if not ok:
                    self.err(UNKNOWN_ROUTE_ENDPOINT, f"{rel}#routes/{i}", f"{end}: {e!r}")
        if d.get("entry") is not None and not (isinstance(d["entry"], str) and d["entry"] in sdefs):
            self.err(UNKNOWN_ROUTE_ENDPOINT, f"{rel}#entry", repr(d["entry"]))

        def names(port_list):

            return ({p["name"] for p in port_list if isinstance(p, dict)
                     and isinstance(p.get("name"), str)} if isinstance(port_list, list) else set())

        inputs = names(d.get("inputs"))

        def resolves(ref):
            if not isinstance(ref, str):
                return False
            for sep, kind in ((".outputs.", "out"), (".projection.", "proj"), (".inputs.", "in")):
                start = 0
                while True:
                    k = ref.find(sep, start)
                    if k < 0:
                        break
                    head, port = ref[:k], ref[k + len(sep):]
                    if kind == "in" and head == pid and port in inputs:
                        return True
                    if kind == "out" and head in sdefs and port in names(sdefs[head].get("outputs")):
                        return True
                    if (kind == "proj" and head in sdefs and port in names(sdefs[head].get("projection"))
                            and port in names(sdefs[head].get("outputs"))):


                        return True
                    start = k + 1
            return False

        def check(v, code, where, step=False):
            refs = source_refs(v, step)
            for ref in refs or ():
                if not resolves(ref):
                    self.err(code, where, repr(ref))

        for field, code in (("exports", UNRESOLVED_EXPORT), ("output_sources", UNRESOLVED_EXPORT)):
            if isinstance(d.get(field), dict):
                for name, v in d[field].items():
                    check(v, code, f"{rel}#{field}/{name}")
        for sid, sd in sdefs.items():
            if isinstance(sd.get("sources"), dict):
                for name, v in sd["sources"].items():
                    check(v, UNRESOLVED_SOURCE, f"{step_address(rel, sid)}/sources/{name}",
                          True)
                    c = carrier_source(v)
                    if c is not None and c[0] == "written" and c[2] not in sdefs:
                        self.err(UNRESOLVED_SOURCE, f"{step_address(rel, sid)}/sources/{name}",
                                 repr(c[2]))

    def load_rule(self, rel, prel, fid):
        obj = self.read_json(rel)
        if obj is None:
            return False
        allowed = schema.RULE_FILE_FIELDS
        if obj.get("format") == dependencies.V2["rule"]:
            allowed += ("word_refs",)
        self.fields(obj, allowed, schema.RULE_FILE_FIELDS, rel)
        self.head(obj, "rule", rel)
        d = obj.get("definition")
        if not isinstance(d, dict):
            if "definition" in obj:
                self.err(BAD_VALUE, rel, "definition")
            return False
        raw, obj = obj, self.lowered(member_ports.rule, obj, rel)
        d = obj["definition"]
        self.check_definition("rule", d, rel + "#")
        self.shape(d, rel + "#", rel)
        if d.get("id") != fid:
            self.err(ID_MISMATCH, rel, f"id {d.get('id')!r}, file {fid!r}")
        itf = derive_interface("rule", d)
        self.rules[rel] = Rule(rel, prel, fid, freeze(obj), digest(raw), freeze(itf), digest(itf))
        return True


    def check_mark(self, addr, d):
        """`pending`: neither rule nor call; `rule`: rule, not call; `call`:
        call, not rule; `act`: neither, role agent or person. An absent or
        pending mark is a warning here and a refusal at publication."""
        mark = d.get("expansion")
        if mark is None:
            self.warn(MARK_MISSING, addr, "no expansion mark")
            return
        if mark not in EXPANSION_VALUES:
            self.err(BAD_VALUE, addr, f"expansion: {mark!r} is none of "
                     + ", ".join(EXPANSION_VALUES))
            return
        has_rule, has_call = "rule" in d, "call" in d
        why = None
        if mark in ("pending", "act") and (has_rule or has_call):
            why = f"a step marked {mark} has neither rule nor call"
        elif mark == "rule" and (not has_rule or has_call):
            why = "a step marked rule has a rule and no call"
        elif mark == "call" and (not has_call or has_rule):
            why = "a step marked call has a call and no rule"
        elif mark == "call" and d.get("role") != "system":
            why = "a step marked call is run by the system"
        elif mark == "act" and d.get("role") not in ("agent", "human", "person"):
            why = "a step marked act is done by an agent or a person"
        if why:
            self.err(MARK_CONTRADICTS, addr, why)
        elif mark == "pending":
            self.warn(MARK_PENDING, addr, "structure not decided (expansion pending)")

    def check_gates(self, step, src_protocol):
        ""


        for side in ("before", "after"):
            gates = step.data.get(side, ())
            path = f"{step.address}/{side}"
            if not isinstance(gates, tuple):  # frozen JSON list
                self.err(BAD_VALUE, path, "expected a list of wrapper declarations")
                continue
            for i, gate in enumerate(gates):
                where = f"{path}/{i}"
                if not isinstance(gate, Mapping):
                    self.err(BAD_VALUE, where, "expected {wrapper, process}")
                    continue
                self.fields(gate, schema.GATE_FIELDS, schema.GATE_FIELDS, where)
                kind = gate.get("wrapper")
                if "wrapper" in gate and (not isinstance(kind, str) or kind not in WRAPPERS):
                    self.err(BAD_VALUE, where, f"unknown wrapper {kind!r}")
                if "process" not in gate:
                    continue
                target = gate["process"]
                if not isinstance(target, str) or not target:
                    self.err(BAD_VALUE, where, "process: expected a non-empty path")
                elif not target.endswith(PROCESS_SUFFIX):
                    self.err(WRONG_REFERENCE_KIND, where, f"{target}: expected a process")
                elif target not in self.processes:
                    self.err(DANGLING_REFERENCE, where, f"{target}: no such loaded process")
                else:
                    node = self.processes[target]
                    link = self.public_chain(src_protocol, node.protocol, node.id)
                    if link:
                        self.err(NOT_PUBLIC, where, f"{target}: {link}")

    def check_root_only(self, step):
        ""

        why = "a process with a fork/join pair runs only on the root run"
        target = step.data.get("call")
        if isinstance(target, str) and target in self.paired:
            self.err(BAD_PARALLEL, step.address, f"call: {target}: {why}")
        for side in ("before", "after"):
            gates = step.data.get(side)
            for i, gate in enumerate(gates if isinstance(gates, tuple) else ()):
                p = gate.get("process") if isinstance(gate, Mapping) else None
                if isinstance(p, str) and p in self.paired:
                    self.err(BAD_PARALLEL, f"{step.address}/{side}/{i}", f"{p}: {why}")

    # -- after all files
    def link(self):
        relations = []
        for prel, (decl, lists, parent) in self.raw_decl.items():
            for m in self.protocols[prel].members:
                relations.append(("contains", prel, m))
        for path, proc in self.processes.items():
            for addr in proc.steps:
                relations.append(("contains", path, addr))
        for addr, step in self.steps.items():
            d = step.data
            src_protocol = self.processes[step.process].protocol
            self.check_mark(addr, d)
            if self.resolve_gates:
                self.check_gates(step, src_protocol)
            self.check_root_only(step)
            for name, target, port in member_ports.earlier(d, carrier_source):
                node = self.processes.get(target)
                if node is not None and port in member_ports.names(node.data["definition"]):
                    self.err(member_ports.UNDECLARED, addr, f"sources/{name}: {port} is a member of {target}: "
                             "only its own steps, and those it is handed over to, reach it")
            for i, target in enumerate(parallel_definition.tool_rules(d)):
                field = f"parallel/branches/{i}/rule"
                if path_error(target) or not target.endswith(RULE_SUFFIX):
                    self.err(WRONG_REFERENCE_KIND, addr, f"{field}: {target}: expected a rule path")
                    continue
                node = self.rules.get(target)
                if node is None:
                    self.err(DANGLING_REFERENCE, addr, f"{field}: {target}: no listed rule")
                    continue
                link = self.public_chain(src_protocol, node.protocol, node.id)
                if link:
                    self.err(NOT_PUBLIC, addr, f"{field}: {target}: {link}")
                definition = node.data["definition"]
                if not definition.get("inputs") or not definition.get("outputs"):
                    self.err(BAD_PARALLEL, addr, f"{field}: {target}: named inputs and outputs required")
                if definition.get("access"):
                    self.err(BAD_PARALLEL, addr, f"{field}: {target}: tool requires access")
                if why := member_ports.branch_link(d, d["parallel"]["branches"][i]["name"], definition):
                    self.err(why[0], addr, f"{field}: {target}: {why[1]}")
                relations.append(("binds", addr, target))
            for field, suffix, table, rel_kind in (
                    ("rule", RULE_SUFFIX, self.rules, "binds"),
                    ("call", PROCESS_SUFFIX, self.processes, "calls")):
                target = d.get(field)
                if not isinstance(target, str) or not target:
                    continue
                if not target.endswith(suffix):
                    self.err(WRONG_REFERENCE_KIND, addr,
                             f"{field}: {target}: a `{field}` names a *{suffix} file")
                    continue
                node = table.get(target)
                if node is None:
                    why = ("file present but not loaded as a listed member"
                           if self.fs.isfile(target)
                           else "no such member in the tree")
                    self.err(DANGLING_REFERENCE, addr, f"{field}: {target}: {why}")
                    continue
                link = self.public_chain(src_protocol, node.protocol, node.id)
                if link:
                    self.err(NOT_PUBLIC, addr, f"{field}: {target}: {link}")
                if not {addr, target, step.process} & self.bad_shape and (why := member_ports.link(
                        d, node.data["definition"], self.processes[step.process].data["definition"])):
                    self.err(why[0], addr, f"{field}: {target}: {why[1]}")
                    continue
                if field == "rule" and addr not in self.bad_shape and target not in self.bad_shape:
                    side = port_mismatch(d, node.data["definition"])
                    if side:
                        self.err(PORT_MISMATCH, addr, f"{side} differ from {target}: "
                                 "names, types and required-ness")
                if field == "call" and addr not in self.bad_shape and target not in self.bad_shape:
                    side = port_mismatch(d, call_ports(node.data["definition"]))
                    if side:
                        self.err(PORT_MISMATCH, addr, f"{side} differ from {target}: "
                                 "names, types and required-ness (outputs are exit, "
                                 "then the process's outputs, optional)")
                    routes = self.processes[step.process].data["definition"].get("routes")

                    out = [r for r in routes or () if isinstance(r, Mapping)
                           and r.get("from") == step.id] \
                        if routes is None or isinstance(routes, tuple) else None   # frozen list
                    if out is not None and (len(out) != 1 or "value" in out[0]):
                        self.err(CALL_ROUTE, addr, f"{len(out)} route(s) out"
                                 + (" with a value" if any("value" in r for r in out) else "")
                                 + ": a call step requires exactly one outgoing route without a value")
                relations.append((rel_kind, addr, target))
        reverse = {}
        for kind, src, tgt in relations:
            reverse.setdefault(tgt, []).append((kind, src))
        return relations, {k: tuple(v) for k, v in reverse.items()}

    def public_chain(self, src, q, member):
        return dependencies.public_error(src, q, member, lambda path: self.raw_decl[path][1]["public"])

    def protocol_interfaces(self):
        done = {}

        def itf(prel):
            if prel in done:
                return done[prel]
            decl, lists, _ = self.raw_decl[prel]
            out = {}
            for name in lists["public"]:
                for path, table in ((f"{prel}/{name}{PROCESS_SUFFIX}", self.processes),
                                    (f"{prel}/{name}{RULE_SUFFIX}", self.rules)):
                    if path in table:
                        out[path] = thaw(table[path].interface)
                sub = f"{prel}/{name}"
                if sub in self.raw_decl:
                    out[sub] = itf(sub)
            done[prel] = out
            return out

        for prel in list(self.protocols):
            p = self.protocols[prel]
            i = itf(prel)
            self.protocols[prel] = Protocol(p.path, p.id, p.parent, p.data, p.digest,
                                            p.members, freeze(i), digest(i))

    def i18n(self):
        """i18n/<lang>.json: {"protocol": {pointer: text},
        "processes": {id: {"texts": {pointer: text}, "steps": {step id: {pointer: text}}}},
        "rules": {id: {pointer: text}}}. Unknown member, step or pointer = warning."""
        result = {}
        for prel, langs in self.i18n_raw.items():
            decl, lists, _ = self.raw_decl[prel]
            out = {}
            for lang, (frel, table) in langs.items():
                self.check_translations(prel, frel, table, decl)
                out[lang] = freeze(table)
            result[prel] = MappingProxyType(out)
        return result

    def _texts(self, frel, where, table, valid):
        if not isinstance(table, dict):
            self.err(BAD_VALUE, frel, f"{where} is not an object")
            return
        for ptr, text in table.items():
            if not isinstance(text, str):
                self.err(BAD_VALUE, frel, f"{where}{ptr}: translation is not a string")
            elif valid is not None and ptr not in valid:
                self.warn(UNKNOWN_TRANSLATION_KEY, frel, f"{where}{ptr}")

    def check_translations(self, prel, frel, table, decl):
        self.fields(table, ("protocol", "processes", "rules"), (), frel)
        if "protocol" in table:
            self._texts(frel, "protocol", table["protocol"], text_pointers("protocol", decl))
        procs = table.get("processes", {})
        if not isinstance(procs, dict):
            self.err(BAD_VALUE, frel, "processes")
            procs = {}
        for pid, entry in procs.items():
            path = f"{prel}/{pid}{PROCESS_SUFFIX}"
            proc = self.processes.get(path)
            where = f"processes/{pid}"
            if not isinstance(entry, dict):
                self.err(BAD_VALUE, frel, where)
                continue
            self.fields(entry, ("texts", "steps"), (), f"{frel}#{where}")
            if proc is None:
                self.warn(UNKNOWN_TRANSLATION_KEY, frel, where)
                continue
            if "texts" in entry:
                self._texts(frel, where + "/texts", entry["texts"],
                            text_pointers("process", proc.data["definition"]))
            steps = entry.get("steps", {})
            if not isinstance(steps, dict):
                self.err(BAD_VALUE, frel, where + "/steps")
                continue
            for sid, texts in steps.items():
                step = self.steps.get(step_address(path, sid))
                if step is None:
                    self.warn(UNKNOWN_TRANSLATION_KEY, frel, f"{where}/steps/{sid}")
                    continue
                self._texts(frel, f"{where}/steps/{sid}", texts,
                            text_pointers("step", step.data))
        rules = table.get("rules", {})
        if not isinstance(rules, dict):
            self.err(BAD_VALUE, frel, "rules")
            rules = {}
        for rid, texts in rules.items():
            rule = self.rules.get(f"{prel}/{rid}{RULE_SUFFIX}")
            if rule is None:
                self.warn(UNKNOWN_TRANSLATION_KEY, frel, f"rules/{rid}")
                continue
            self._texts(frel, f"rules/{rid}", texts, text_pointers("rule", rule.data["definition"]))

    def subtree_digests(self):
        ""


        sub = {}
        for addr, st in self.steps.items():
            sub[addr] = st.digest
        for path, r in self.rules.items():
            sub[path] = r.digest
        for path, p in self.processes.items():
            sub[path] = digest({"own": p.digest,
                                "steps": [[self.steps[a].id, self.steps[a].digest] for a in p.steps]})

        def proto(prel):
            p = self.protocols[prel]
            members = {"protocols": {}, "processes": {}, "rules": {}}
            for m in p.members:
                if m in self.protocols:
                    members["protocols"][self.protocols[m].id] = proto(m)
                elif m in self.processes:
                    members["processes"][self.processes[m].id] = sub[m]
                elif m in self.rules:
                    members["rules"][self.rules[m].id] = sub[m]
            sub[prel] = digest({"own": p.digest, "members": members})
            return sub[prel]

        for prel, p in self.protocols.items():
            if p.parent is None:
                proto(prel)
        return sub


def _roots(ld, fs, entries, strict, root):
    ""



    tops = []
    for e in sorted(entries):
        if not visible(e):
            continue
        if e == I18N_DIR:       # Reserved and never a protocol root.
            ld.err(BAD_ID, e, f"{I18N_DIR!r} is reserved")
            continue
        if fs.isfile(f"{e}/protocol.json"):
            tops.append(e)
        elif strict:
            ld.err(UNLISTED_DIRECTORY if fs.isdir(e) else UNLISTED_FILE, e,
                   "no protocol.json: not a protocol root")
    return tops


def load_files(files, base="<memory>", *, strict, check_gates=True):
    ""



    fs = MapFS(files)
    ld = _Loader(base, fs, check_gates=check_gates)
    tops = _roots(ld, fs, fs.listdir("") if files else [], strict, base)
    return _finish(ld, tops, base)


def load(root, *, strict):
    ""




    root = os.path.abspath(root)
    if not visible(os.path.basename(root)):
        ld = _Loader(os.path.dirname(root))
        ld.err(NO_PROTOCOL, root, "a dot-named directory is never a protocol")
        return _finish(ld, [], None)
    if os.path.isfile(os.path.join(root, "protocol.json")):
        return _finish(_Loader(os.path.dirname(root)), [os.path.basename(root)], root)
    ld = _Loader(root)
    tops = _roots(ld, ld.fs, os.listdir(root), strict, root)
    return _finish(ld, tops, root)


def _finish(ld, tops, root):
    base = ld.base
    if not tops and root is not None:
        ld.err(NO_PROTOCOL, root, "no protocol.json at the root or in its sub-directories")
    for top in tops:
        ld.load_protocol(top, None)
    relations, reverse = ld.link()
    ld.protocol_interfaces()
    i18n = ld.i18n()
    subtree = ld.subtree_digests()
    tree = Tree(base, ld.protocols, ld.processes, ld.steps, ld.rules, relations,
                reverse, i18n, ld.errors, ld.warnings, tops, subtree)
    if any(p.data.get("format") == dependencies.V2["protocol"] for p in tree.protocols.values()):
        _, errors = dependencies.resolve(tree)
        tree.errors += tuple(errors)
    return tree
