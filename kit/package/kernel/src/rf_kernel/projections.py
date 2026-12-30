""









import hashlib
import json
import sqlite3
from functools import cache
from collections.abc import Mapping

from . import assembly, fork_join, gitlib, library, native, schema, values as step_values
from . import interval_review, member_ports, scope as host_scope, tool_receipts
from . import canonical
from .canonical import MAX_DEPTH, TooDeep, canonical_bytes, digest, loads
from .interfaces import check_output, choose_route
from .loader import (UNPUBLISHABLE, I18N_DIR, PROCESS_SUFFIX, RULE_SUFFIX, Finding, carrier_source, load_files, member_file,
                     RECORD_BOUNDS, path_error, record_readings, record_source, source_refs, step_address, valid_id)
from .wrappers import WRAPPERS
from .schema import EXIT_PREFIX, FORMAT, ROUTE_END, ROUTE_START

from . import dependencies, upgrade_writes, word_records

STREAMS = {"words_recorded": "words", "bootstrap": "runs", "assembly_recorded": "runs", "series_changed": "runs",
           "task_created": "runs", "checkpoint_issued": "runs",
           "step_output": "runs", "task_ended": "runs",
           "node_written": "library", "snapshot_assembled": "library",
           "node_attached": "library", "verification_recorded": "library",     # step 3
           "run_failed": "runs", "run_retried": "runs",
           "branch_returned": "runs",
           **{kind: "runs" for kind in tool_receipts.KINDS}}
STEP_KINDS = ("checkpoint_issued", "step_output")
HOLDERS = {"system": "system", "agent": "agent", "human": "person", "person": "person"}


def invocation(step):
    ""




    called = step.get("call")
    return called if isinstance(called, str) and step.get("role") == "system" else None
SEMANTIC, INTERFACE, VERIFIED = "Semantic", "Interface", "Verified"
NOT_A_MEMBER = "not_a_member"
REMOVED = "removed"     # candidate scope only: a node the task's write removed
SEPARATORS = (".outputs.", ".projection.", ".inputs.")
METHOD_FIELDS = {"digest", "language", "entry", "interpreter"}


class PublicationRefused(ValueError):
    def __init__(self, errors):
        super().__init__(f"Publication refused: {len(errors)} load errors")
        self.errors = errors


class Refused(ValueError):
    ""




    def __init__(self, code, message, path=""):
        super().__init__(message)
        self.code, self.path = code, path



NOTHING_TO_PUBLISH = "nothing_to_publish"
TASK_ENDED = "task_ended"
CARRIER_BUSY = "carrier_busy"
NOT_PROPOSED = "not_proposed"
NOT_A_PERSON = "not_a_person"
ABANDONED = "abandoned"
TASK_NOT_RUNNING = "task_not_running"
UNKNOWN_PROCESS = "unknown_process"
MISSING_INPUT = "missing_input"
NOT_HOLDER = "not_holder"
NO_OPEN_CHECKPOINT = "no_open_checkpoint"
SYSTEM_OUTPUT_BY_HAND = "system_output_by_hand"
ROLLBACK_INSIDE_BATCH = "rollback_inside_batch"
OUTPUTS_NOT_DECLARED = "outputs_not_declared"
REFUSAL_LIMIT = "refusal_limit"
NO_ROUTE = "no_route"
NO_FILE = "no_file"
NO_STEP = "no_step"
NOT_A_FILE = "not_a_file"
METHOD_FAILED = "method_failed"
KIND_MISMATCH = "kind_mismatch"
TOO_DEEP = "too_deep"
NOT_JSON = "not_json"
WRONG_KIND = "wrong_kind"
SYSTEM_BUDGET = "system_budget"
NOT_REPLAYABLE = "not_replayable"
ROLLBACK_TARGET = "rollback_target"                 # not an earlier event
UNKNOWN_ROLE = "unknown_role"
NOT_A_NODE = "not_a_node"                           # step 3: no such member in the candidate
NOT_INTERFACE = "not_interface"
NOT_ATTACHED = "not_attached"
NOT_VERIFIABLE = "not_verifiable"
STEPS_NOT_VERIFIED = "steps_not_verified"
INDEX_ENTRY = "index_entry"
BAD_CASES = "bad_cases"
BAD_WRAPPER = "bad_wrapper"
BAD_DECISION = "bad_decision"
REVIEWER_IS_ACTOR = "reviewer_is_actor"
PAIRED_PLACEMENT = "paired_placement"

STOPPED = "stopped"         # the exit a supervision `stop` ends a task at





CALL = "call"
CALL_DEPTH = 16
CALL_DEPTH_EXIT = "call_depth"
CALLS_NOT_VERIFIED = "calls_not_verified"



RUN_FORM = 1
CARRIED_RUN_FORM = 2
SEEN_FORM = 1
NONCONVERGENT = "nonconvergent"
MAX_RETURNS = 3
REVIEW_REQUIRED = "review_required"
CONTENT_REVIEWS = ("independent_review", "person_review")



NO_REQUIREMENT = "no_requirement"
REQUIREMENT_CONFLICT = "requirement_conflict"
NO_PAUSE = "no_pause"
REQUIREMENT_LISTS = ("acceptance", "cited_words")
REQUIREMENT_FIELDS = ("requirement", "acceptance", "cited_words", "confirmation", "snapshot", "word_refs")
FAILURE_CODES = (METHOD_FAILED, SYSTEM_BUDGET, REFUSAL_LIMIT)
END_DECLARED, END_ROUTE = "declared", "end"
REMINDER = "repair the rules or the assembly"
EVIDENCE_FORM = 1


def declares_review(definition):
    ""

    policy, flag = schema.PUBLICATION_REVIEW
    value = definition.get(policy)
    return isinstance(value, Mapping) and value.get(flag) is True


class Malformed(ValueError):
    ""



    def __init__(self, field, message, code="bad_value"):
        super().__init__(message)
        self.field, self.code = field, code


def check_path(path, field="params/path"):
    ""

    why = path_error(path)
    if why is not None:
        raise Malformed(field, f"Bad library path {path!r}: {why}", "bad_path")


class MissingInput(Refused):
    ""

    def __init__(self, message, path=""):
        super().__init__(MISSING_INPUT, message, path)


class StaleWrite(ValueError):
    ""




def dump(obj):
    """The text of a host-made file (2-space JSON, as kernel/)."""
    return canonical.text(obj, indent=2) + "\n"


def holds(store, *tables):
    ""


    if not store.read_only:
        return True
    present = set(store.present_tables())
    return all(t in present for t in tables)


class Context:
    """Per-store state of the reducers: Git objects to install, the ref
    moves of the append, parsed process files by blob id, the full-load
    check, and (audit only) a hook on every publication replayed."""

    def __init__(self, store):
        self.store = store
        self.objects = {}
        self.value_blobs = {}
        self.moves = {}
        self.processes = {}
        self.snapshots = {}
        self.file_digests = {}      # of the definitions held above, by snapshot or blob and path
        self.pending_tool = None
        self.methods = None         # {digest: text} of the pinned methods read in this transaction
        self.refused = None         # the checkpoint whose refused answer is being recorded
        self.writer_locked = False
        self.load_check = None      # set by the kernel: (db, tree) -> load errors
        self.on_publication = None  # audit: (db, event) -> None
        self.load_tree = None       # (db, tree) -> loaded tree
        self.on_record = None       # audit: (db, event, port, source, bounds, value) -> None
        self.record_ceilings = dict(RECORD_BOUNDS)      # the owner's, for new issues only
        self.load_verified_tree = None  # optional loader that also checks the source on cache hits
        self._trees = {}

    def reset(self):
        self.processes = {}
        self.snapshots = {}
        self.file_digests = {}
        self._trees = {}
        self.methods = None

    def tree(self, db, tree_oid, *, verify=False):
        """The loaded tree of a tree object (the kernel's cache when set)."""
        if verify and self.load_verified_tree is not None:
            return self.load_verified_tree(db, tree_oid)
        if self.load_tree is not None:
            if verify:
                library.files(db, tree_oid)
            return self.load_tree(db, tree_oid)
        if tree_oid not in self._trees:
            if len(self._trees) > 4:
                self._trees.pop(next(iter(self._trees)))
            self._trees[tree_oid] = load_files(library.files(db, tree_oid), strict=True)
        elif verify:
            library.files(db, tree_oid)
        return self._trees[tree_oid]

    def move(self, ref, old, new):
        first = self.moves[ref][0] if ref in self.moves else old
        self.moves[ref] = (first, new)

    def snapshot_id(self, db, task):
        if not holds(self.store, "task_snapshot"):  # format 3 has no assembly tables
            return None
        row = db.execute("SELECT digest FROM task_snapshot WHERE task=?", (task,)).fetchone()
        return row[0] if row else None

    def cache_snapshot(self, key, snap):
        if len(self.snapshots) >= 8:
            self.snapshots.pop(next(iter(self.snapshots)))
            self.file_digests = {}
        self.snapshots[key] = snap

    def loads(self, db, task, process, obj, rule):
        """What a system step is run from: the definitions as held in memory, and the method
        text as the store gives it now."""
        key = self.snapshot_id(db, task["id"])
        held = {process: obj}
        if key is not None and rule in self.snapshots[key]["members"]:
            held[rule] = self.snapshots[key]["members"][rule]["file"]
        if len(self.file_digests) > 512:
            self.file_digests = {}
        out = {}
        for path, file in held.items():
            if (key, id(file)) not in self.file_digests:
                self.file_digests[key, id(file)] = file, digest(file)
            out[path] = self.file_digests[key, id(file)][1]
        m = pinned_method(db, task["id"], rule)
        method = None if m is None else m["digest"]
        if m is not None and m["language"] != native.LANGUAGE:
            self.method(db, method, rule)
        more = {"file": out[rule]} if rule in out else {}
        return {"process": {"path": process, "file": out[process]}, "rule": {"path": rule, **more, "method": method}}

    def method(self, db, pinned, rule):
        """The text of a pinned method, read and hashed once in a transaction that appends."""
        if self.methods is not None and pinned in self.methods:
            return self.methods[pinned]
        text = db.execute("SELECT content FROM artifact WHERE digest=?", (pinned,)).fetchone()
        found = None if text is None else hashlib.sha256(text[0].encode()).hexdigest()
        if found != pinned:
            raise Refused(INDEX_ENTRY, f"The stored method of {rule} is {found}, pinned is {pinned}", rule)
        if self.methods is not None:
            self.methods[pinned] = text[0]
        return text[0]

    def definition(self, db, task, path):
        """Only pre-assembly runs read their process from the publication."""
        key = self.snapshot_id(db, task["id"])
        if key is None:
            return self.process(db, task["tree"], path)
        if key not in self.snapshots:
            self.cache_snapshot(key, assembly.read(db, key))
        else:
            oid = assembly.value_oid(db, key)
            library.get(db, oid, "blob")
        return self.snapshots[key]["members"][path]["file"]

    def process(self, db, tree, path):
        oid = library.tree_at(db, tree, path)
        if oid is None:
            raise ValueError(f"No process file {path} in the pinned tree")
        if oid not in self.processes:
            if len(self.processes) > 256:
                self.processes.clear()
            self.processes[oid] = member_ports.process(loads(library.read_file(db, oid)), path, _refuse)
        else:
            library.get(db, oid, "blob")
        return self.processes[oid]


def _refuse(code, path, detail=""):
    raise ValueError(f"{code} {path}: {detail}")


def _claim(e, fill, name, value):
    if fill and name not in e["body"]:
        e["body"][name] = value
    elif e["body"].get(name) != value:
        if fill:
            raise ValueError(f"Supplied {name} differs from the computed value")
        raise ValueError(f"Recorded {name} differs from the replayed value at {e['seq']}")


class UnknownTask(ValueError):
    ""


def task_id(seq, prev_hash):
    ""



    return f"t{seq}-{prev_hash[:12]}"


def _task(db, task_id):
    ""


    row = db.execute("SELECT * FROM task WHERE id=?", (task_id,)).fetchone()
    if row is None:
        if db.execute("SELECT 1 FROM event WHERE stream='runs' AND subject=? "
                      "AND kind='task_created' LIMIT 1", (task_id,)).fetchone():
            raise StaleWrite(f"Task {task_id} was undone by a rollback")
        raise UnknownTask(f"Unknown task {task_id}")
    return row


task_row = _task


def checkpoint_existed(db, task_id, checkpoint, upto=None):
    ""












    if not isinstance(checkpoint, str):
        return False
    if db.execute("SELECT 1 FROM checkpoint WHERE id=? AND task_id=?",
                  (checkpoint, task_id)).fetchone() is not None:
        return True
    if upto is None:
        upto = db.execute("SELECT max(seq) FROM event").fetchone()[0]
    row = db.execute("SELECT created_seq FROM task WHERE id=?", (task_id,)).fetchone()
    after = -1 if row is None else row[0] - 1
    if upto is None or upto <= after:
        return False
    gaps, start = [], after + 1
    for a, b in sorted(_line_ranges(db, upto, after)):
        if a > start:
            gaps.append((start, a - 1))
        start = b + 1
    if start <= upto:
        gaps.append((start, upto))
    if not gaps:        # no rollback undid any of this task's events
        return False
    try:
        pair = db.execute("SELECT fork FROM branch_run WHERE task=?", (task_id,)).fetchone()
    except sqlite3.OperationalError as err:
        fork_join._absent_or_raise(db, "branch_run", err)
        pair = None
    fork = None if pair is None else pair[0]    # None: `step=NULL` matches no output
    for first, last in gaps:
        for kind, text in db.execute(
                "SELECT kind, body FROM event WHERE stream='runs' AND subject=? "
                "AND seq BETWEEN ? AND ? AND (kind='checkpoint_issued' "
                "OR (kind='step_output' AND step=?)) ORDER BY seq",
                (task_id, first, last, fork)):
            body = loads(text)
            if not isinstance(body, dict):
                continue
            if kind == "checkpoint_issued":
                if body.get("checkpoint") == checkpoint:
                    return True
            elif isinstance(body.get("issue"), list) and any(
                    isinstance(x, dict) and x.get("checkpoint") == checkpoint
                    for x in body["issue"]):
                return True
    return False


def answered_checkpoint(db, task_id, checkpoint):
    """{step, execution, holder, open} of a checkpoint that was issued in this task to an agent or a
    person, of a branch too, or None. A rolled-back one is found by the event that issued it."""
    if not isinstance(checkpoint, str) or not isinstance(task_id, str):
        return None
    cp = db.execute("SELECT c.step, c.execution, coalesce(w.holder, c.holder), c.state FROM checkpoint c "
                    "LEFT JOIN wrapper_checkpoint x ON x.id=c.id LEFT JOIN task_wrapper w ON w.task=x.task "
                    "AND w.n=x.n WHERE c.id=? AND c.task_id=?", (checkpoint, task_id)).fetchone()
    if cp is None:
        cp = db.execute("SELECT g.fork_step, i.grp, i.actor, i.state FROM branch_issue i JOIN branch_group g "
                        "ON g.grp=i.grp WHERE i.checkpoint=? AND i.task=?", (checkpoint, task_id)).fetchone()
    if cp is None:
        for e in db.execute("SELECT step, execution, body FROM event WHERE task_id=? AND kind IN "
                            "('checkpoint_issued', 'step_output') AND instr(body, ?) ORDER BY seq",
                            (task_id, json.dumps(checkpoint))):
            b = loads(e["body"])
            issued = [b] if "holder" in b else b.get("issue") or ()
            for x in issued:
                if x.get("checkpoint") == checkpoint:
                    cp = e["step"], e["execution"], x.get("holder") or x.get("actor"), "undone"
    if cp is None or cp[2] in ("system", CALL):
        return None
    return {"step": cp[0], "execution": cp[1], "holder": cp[2], "open": cp[3] == "open"}


def refusal_limit(db, ctx, task, cp):
    """After how many refused answers the step of an open checkpoint stops, and how a record says that
    number: itself, or by reference when a parameter gives it. None: no stop."""
    if db.execute("SELECT 1 FROM wrapper_checkpoint WHERE id=?", (cp["id"],)).fetchone():
        return None
    at = here_of(db, task, cp["frame"])
    said = most = _steps(ctx.definition(db, task, at["process"])).get(cp["step"], {}).get("refusal_limit")
    if isinstance(most, dict):      # a parameter came with the inputs of the process
        most = step_values.resolve(db, loads(at["inputs"])).get(most["parameter"])
        said = member_ports.reference(most)
    return (most, said) if type(most) is int and most > 0 else None


def _answers(db, body):
    """The number that a failure for refused answers names, itself or by reference, or None."""
    said = body.get("answers")
    try:
        said = step_values.resolve(db, [{}, {"n": said}])["n"] if isinstance(said, dict) else said
    except (ValueError, KeyError, TypeError):
        return None
    return said if type(said) is int else None


def refused_answers(db, checkpoint):
    """The counted refusals at an open checkpoint, since the last retry of a failure there."""
    return db.execute(
        "SELECT count(*) FROM refusal r JOIN ledger l ON l.n=r.n WHERE r.checkpoint=? AND r.counted=1 AND r.task_id="
        "(SELECT task_id FROM checkpoint WHERE id=?) AND l.event_seq >= (SELECT coalesce(max(retried_seq), 0) "
        "FROM run_exception WHERE checkpoint=?)", (checkpoint, checkpoint, checkpoint)).fetchone()[0]


def refused_failures(db, first=0, last=None):
    """[(seq, refusal)]: the failures of a range that the record of a refused answer accounts for. Such a
    record accounts for the one event it caused and for nothing else (STAGE-2A.md, S13)."""
    out = []
    for r in db.execute("SELECT * FROM refusal WHERE failed_seq >= ? AND (? IS NULL OR failed_seq <= ?) "
                        "ORDER BY failed_seq", (first, last, last)).fetchall():
        r = dict(r)
        seq, cp = r["failed_seq"], r["checkpoint"]
        held = db.execute("SELECT content, event_seq, event_hash FROM ledger WHERE n=? AND kind='refusal'", (r["n"],)).fetchone()
        e = db.execute("SELECT * FROM event WHERE seq=?", (seq,)).fetchone()
        if (held is None or e is None or tuple(held) != (digest(r), seq, e["hash"]) or r["failed_hash"] != e["hash"]
                or (e["kind"], e["actor"], e["task_id"], r["counted"]) != ("run_failed", "system", r["task_id"], 1)):
            continue
        body = loads(e["body"])
        if (body.get("code"), body.get("checkpoint")) != (REFUSAL_LIMIT, cp):
            continue
        retried = 0
        for a, z in _line_ranges(db, seq):      # as the history was then
            for at, text in db.execute("SELECT seq, body FROM event WHERE task_id=? AND kind='run_retried' "
                                       "AND seq BETWEEN ? AND ?", (r["task_id"], a, z)):
                of = db.execute("SELECT body FROM event WHERE seq=?", (loads(text)["failure"],)).fetchone()
                if of is not None and loads(of[0]).get("checkpoint") == cp:
                    retried = max(retried, at)
        counted = db.execute("SELECT count(*) FROM refusal r JOIN ledger l ON l.n=r.n WHERE r.checkpoint=? AND r.task_id=? "
                             "AND r.counted=1 AND r.n<=? AND l.event_seq>=?", (cp, r["task_id"], r["n"], retried)).fetchone()[0]
        most = _answers(db, body)
        if most is not None and counted >= most:
            out.append((seq, r))
    return out


def _steps(obj):
    return {s["id"]: s for s in obj.get("steps", []) if isinstance(s, dict) and "id" in s}


def _position(obj, to):
    """A route end or the entry, as a task position."""
    d = obj["definition"]
    if to == ROUTE_START:
        if isinstance(d.get("entry"), str):
            return d["entry"]
        return choose_route(d.get("routes", []), ROUTE_START, {})["to"]
    return to


def _refs(source):
    ""


    return source_refs(source) or []


def here(db, task):
    ""


    f = db.execute("SELECT * FROM frame WHERE task=? AND state='running' "
                   "ORDER BY depth DESC LIMIT 1", (task["id"],)).fetchone()
    if f is None:
        return {"frame": "", "process": task["process"], "position": task["position"],
                "inputs": task["inputs"], "inputs_seq": task["created_seq"], "depth": 0}
    return {"frame": f["id"], "process": f["process"], "position": f["position"],
            "inputs": f["inputs"], "inputs_seq": f["inputs_seq"], "depth": f["depth"]}


def event_body(db, text):
    """Read the logical body of a task, checkpoint or step output event."""
    body = loads(text)
    for field in ("inputs", "outputs"):
        if field in body:
            body[field] = step_values.resolve(db, body[field])
    return body


def _resolver(db, task, at, sources, pid):
    """Fetch the source rows of one step together. Share a read of each
    selected blob and file across all the step's input ports."""
    if at is None:
        at = {"frame": "", "inputs": task["inputs"], "inputs_seq": task["created_seq"]}
    requested = {ref for source in sources.values() for ref in source_refs(source, step=True) or []}
    heads = {ref.partition(sep)[0] for ref in requested for sep in (".outputs.", ".projection.")
             if sep in ref}

    def ports(text):
        # Pass the address of each stored port through the same resolve_ref
        # that verification uses. Decode payloads only for selected ports.
        record = loads(text)
        inline, refs = record if isinstance(record, list) else (record, {})
        return {name: (inline.get(name), refs.get(name)) for name in inline.keys() | refs.keys()}

    rows = {}
    if heads:
        rows = {step: (seq, ports(text)) for step, seq, text in db.execute(
            "SELECT step, seq, outputs FROM step_value WHERE task_id=? AND frame=? "
            "AND step IN (SELECT value FROM json_each(?))",
            (task["id"], at["frame"], json.dumps(sorted(heads))))}
    seed = ports(at["inputs"]) if any(".inputs." in ref for ref in requested) else {}
    seqs, literals, refs = {}, {}, {}
    for ref in sorted(requested):
        match = resolve_ref(ref, pid, seed, at["inputs_seq"], rows.get)
        if match is not None:
            seqs[ref], (value, reference) = match
            if reference is None:
                literals[ref] = value
            else:
                refs[ref] = reference
    resolved = step_values.resolve(db, [literals, refs]) if refs else literals

    def resolve(pid, ref):
        if ref in seqs:
            return seqs[ref], resolved[ref], refs.get(ref)
        return None
    return resolve


def resolve_ref(ref, pid, task_inputs, inputs_seq, outputs):
    ""


    for sep in SEPARATORS:
        start = 0
        while (k := ref.find(sep, start)) >= 0:
            head, port = ref[:k], ref[k + len(sep):]
            start = k + 1
            if sep == ".inputs.":
                if head == pid and port in task_inputs:
                    return inputs_seq, task_inputs[port]
                continue
            row = outputs(head)
            if row is not None and port in row[1]:
                return row[0], row[1][port]
    return None


RELATIONS_FORM = 1


RELATIONS_UNKNOWN = ("methods", "cases", "wrappers", "index")
_RELATION_TREES = {}


def _loaded(db, tree_oid, check_gates=True, *, checked=None):
    """Reuse parsed definitions after checking their objects in this snapshot."""
    if checked is None:
        checked = set()
    key = (tree_oid, check_gates)
    cached = _RELATION_TREES.get(key)
    if cached is None:
        names = {}
        tree = load_files(library.files(db, tree_oid, names=names), strict=True,
                          check_gates=check_gates)
        if len(_RELATION_TREES) > 3:
            _RELATION_TREES.pop(next(iter(_RELATION_TREES)))
        _RELATION_TREES[key] = tree, names
        checked.update(names.items())
    else:
        tree, names = cached
        library.check_objects(db, names, checked)
    return tree


CHANGES_FORM = 1


def carrier_changes(db, carrier, parent, *, check_gates=True):
    ""







    row = task_row(db, carrier)
    b = db.execute("SELECT oid, tree FROM branch WHERE task=?", (carrier,)).fetchone()
    head, tree_oid = (b[0], b[1]) if b else (row["publication"], row["tree"])
    seq = candidate_base(db, carrier)
    pub = None if seq is None else db.execute(
        "SELECT commit_oid, tree FROM publication WHERE seq=?", (seq,)).fetchone()
    checked = set()
    now = _loaded(db, tree_oid, check_gates, checked=checked)
    before = _loaded(db, pub[1], checked=checked) if pub else None

    def under(address):
        return parent == "" or address == parent or address.startswith(parent + "/")

    def members(tree):
        out = {}
        if tree is not None:
            for kind, table in (("protocol", tree.protocols), ("process", tree.processes),
                                ("rule", tree.rules)):
                for address, node in table.items():
                    if under(address):
                        out[address] = (kind, node.digest)
        return out

    a, z = members(before), members(now)
    view = View(db, carrier, candidate=True)
    made = []
    for path in sorted(set(z) - set(a)):
        att = view.attach(path)
        made.append({"path": path, "kind": z[path][0],
                     "attached": {"method": bool(att is not None and att["method"]),
                                  "cases": bool(att is not None and att["cases"])}})
    why = sorted(str(f.code) + " " + str(f.path) for f in now.errors)
    return {"form": CHANGES_FORM, "head": head or "", "base": pub[0] if pub else None,
            "parent": parent, "made": made,
            "changed": sorted(p for p in set(a) & set(z) if a[p] != z[p]),
            "removed": sorted(set(a) - set(z)), "complete": not why, "why": why}


def tree_relations(db, tree_oid, parent, head=None, *, check_gates=True):
    ""







    tree = _loaded(db, tree_oid, check_gates)

    def under(address):
        return parent != "" and (address == parent or address.startswith(parent + "/"))

    refused = set()     # (step, target) the loader judged not_public.
    for f in tree.errors:
        if f.code == "not_public":
            parts = f.detail.split(": ", 2)
            if len(parts) == 3:
                refused.add((f.path, parts[1]))
    uses = {}
    for kind, src, tgt in tree.relations:
        if kind in ("binds", "calls"):
            uses.setdefault(src, []).append([kind, tgt])

    def direct(address):
        return sorted((src, rel) for rel, src in tree.referrers(address)
                      if rel in ("binds", "calls"))

    def public(kind, address):
        if kind == "protocol":
            node = tree.protocols[address]
            if node.parent is None:
                return None
            return node.id in tree.protocols[node.parent].data.get("public", ())
        if kind in ("rule", "process"):
            node = tree.rules.get(address) or tree.processes.get(address)
            return node.id in tree.protocols[node.protocol].data.get("public", ())
        return None

    kinds = (("protocol", tree.protocols), ("process", tree.processes), ("step", tree.steps),
             ("rule", tree.rules))
    members = {}
    for kind, table in kinds:
        for address in table:
            if not under(address):
                continue
            owner = sorted(src for rel, src in tree.referrers(address) if rel == "contains")
            first = direct(address)
            users = [{"step": src, "relation": rel, "outside": not under(src),
                      "allowed": (src, address) not in refused} for src, rel in first]
            # up the call chain: the callers of every process holding a user
            seen, indirect, recursion = {src for src, _ in first}, [], set()
            todo = sorted({tree.steps[src].process for src, _ in first if src in tree.steps})
            done = set()
            for src, _ in first:
                if src in tree.steps and tree.steps[src].process == address:
                    recursion.add("self")
            while todo:
                proc = todo.pop()
                if proc in done:
                    continue
                done.add(proc)
                for src, rel in direct(proc):
                    if rel != "calls" or src not in tree.steps:
                        continue
                    caller = tree.steps[src].process
                    if caller == address and proc != address:
                        recursion.add("cycle")
                    if src not in seen:
                        seen.add(src)
                        indirect.append({"step": src, "outside": not under(src)})
                    if caller not in done:
                        todo.append(caller)
            members[address] = {"kind": kind, "owner": owner[0] if owner else None,
                                "public": public(kind, address), "users": users,
                                "indirect": sorted(indirect, key=lambda u: u["step"]),
                                "recursion": sorted(recursion),
                                "uses": sorted(uses.get(address, []))}
    why = sorted(str(f.code) + " " + str(f.path) for f in tree.errors)
    return {"form": RELATIONS_FORM, "head": head, "tree": tree_oid, "parent": parent,
            "members": dict(sorted(members.items())), "complete": not why, "why": why,
            "unknown": list(RELATIONS_UNKNOWN)}


def _tree_scope(db, tree_oid, path, head, check_gates):
    """(scope, reach, evidence) of a change of `path` at the tree
    `tree_oid` read at `head`: one computation (scope.compute on the
    loaded tree, cached by its id as for `relations`), then one selection
    of its paths from that tree, byte-faithful, giving the scope's file
    evidence (values.record proves the scope a file selection)."""
    tree = _loaded(db, tree_oid, check_gates)
    found = host_scope.compute(tree, path)
    source = step_values.selection(db, tree_oid, found["paths"])
    scope, reach = host_scope.finish(found, tree.errors, head=head, tree_oid=tree_oid,
                                     files=source["files"], absent=source["absent"])
    return scope, reach, {"tree": tree_oid, "files": scope, "absent": []}


def tree_scope(db, tree_oid, path, head="", *, check_gates=True):
    ""






    scope, reach, _ = _tree_scope(db, tree_oid, path, head, check_gates)
    return {"scope": scope, "reach": reach}


def carrier_read(db, task, kind, of, frame="", evidence=None):
    ""









    body = loads(db.execute("SELECT body FROM event WHERE seq=?",
                            (task["created_seq"],)).fetchone()[0])
    carrier = body.get("carrier")
    if not isinstance(carrier, dict):
        raise MissingInput(f"Task {task['id']} has no carrier to read")
    row = db.execute("SELECT oid, tree FROM branch WHERE task=?", (carrier["task"],)).fetchone()
    if row is None:
        row = task_row(db, carrier["task"])
        row = (row["publication"], row["tree"])
    if kind == "head":
        return row[0] or ""
    if kind == "earlier":
        if frame and marked(db, task["id"]) is not None:


            return earlier_call(db, carrier["task"], task, frame, of["process"], of["port"],
                                of["done"])

        return earlier_run(db, carrier["task"], of["process"], of["port"], of["done"],
                           current=task["id"], now_tree=task["tree"])
    if kind == "written":
        rf = body.get("run_form")
        if type(rf) is int and rf == CARRIED_RUN_FORM:
            cp = db.execute("SELECT id FROM checkpoint WHERE task_id=? AND step=? AND frame=? "
                            "AND NOT EXISTS (SELECT 1 FROM wrapper_checkpoint w "
                            "WHERE w.id=checkpoint.id) ORDER BY issued_seq DESC LIMIT 1",
                            (task["id"], of, frame)).fetchone()
        else:
            cp = db.execute("SELECT id FROM checkpoint WHERE task_id=? AND step=? AND frame=? "
                            "AND NOT EXISTS (SELECT 1 FROM wrapper_checkpoint w "
                            "WHERE w.id=checkpoint.id AND w.n<0) ORDER BY issued_seq DESC LIMIT 1",
                            (task["id"], of, frame)).fetchone()
        return [] if cp is None else [
            {"seq": r[0], "path": r[1], "after": r[2]} for r in db.execute(
                "SELECT seq, path, after FROM write_for WHERE checkpoint=? ORDER BY seq",
                (cp[0],))]
    def selected(paths, *, json_only=False):
        source = step_values.selection(db, row[1], paths, json_only=json_only)
        if evidence is not None:
            evidence.update(source)
        return {**source["files"], **dict.fromkeys(source["absent"])}

    if kind == "files":

        writes = of.get("writes") if isinstance(of, dict) else None
        paths = {w["path"] for w in writes if isinstance(w, dict)
                 and path_error(w.get("path")) is None} if isinstance(writes, list) else set()
        return selected(sorted(paths))
    if kind in ("scope", "reach"):
        path = of.get("path") if isinstance(of, dict) else None
        scope, reach, source = _tree_scope(db, row[1], path, row[0] or "",
                                           "snapshot" in body)
        if kind == "reach":
            return reach
        if evidence is not None:
            evidence.update(source)
        return scope
    parent = of.get("parent") if isinstance(of, dict) else None
    parent = parent.strip("/") if isinstance(parent, str) else ""
    if kind == "changes":
        return carrier_changes(db, carrier["task"], parent, check_gates="snapshot" in body)
    if kind == "relations":
        return tree_relations(db, row[1], parent, row[0] or "", check_gates="snapshot" in body)

    path = parent + "/protocol.json"
    declaration = selected([path] if parent else [], json_only=True)
    decl = declaration.get(path)
    if not isinstance(decl, dict):
        return {}
    paths = set()
    forms = (("rules", "{}/{}.rule.json"), ("processes", "{}/{}.process.json"),
             ("protocols", "{}/{}/protocol.json"))
    for field, form in forms:
        ids = decl.get(field)
        for i in ids if isinstance(ids, list) else ():
            if isinstance(i, str):
                paths.add(form.format(parent, i))



    for field, form in forms:
        entries = of.get(field)
        for e in entries if isinstance(entries, list) else ():
            if not isinstance(e, dict):
                continue
            i = e.get("id") if field == "protocols" else (
                e["definition"].get("id") if isinstance(e.get("definition"), dict) else None)
            path = form.format(parent, i) if valid_id(i) else None
            if path is not None:
                paths.add(path)
    out = selected(sorted(paths), json_only=True)
    out.update(declaration)
    if evidence is not None:
        evidence["files"] = out
    return out


RECORD_RANGE = "record_range"


def publication_statement(db, seq):
    """What the publication at event `seq` published: per file the digest of its definition
    and, for a rule, of the method attached under it; what its steps read of the station's
    record. `digest` is the canonical digest of all other fields."""
    from . import reverify
    pub = reverify.publication(db, seq, "seq")
    members, parsed = {}, {p: loads(t) for p, t in library.files(db, pub["tree"]).items()}
    for path, data in parsed.items():
        att = _published_row(db, "published_attach", path, seq)
        members[path] = {"file": digest(data), "method": loads(att["method"])["digest"]
                         if att and att["method"] else None}
    out = {"form": 1, "seq": seq, "publication": pub["commit_oid"], "tree": pub["tree"],
           "members": members, "readings": record_readings(parsed)}
    return dict(out, digest=digest(out))


def record_events(db, first, last, task, source):
    """The events of a range as stored: rolled-back ones included, references kept. Stops
    as soon as the declared bounds are passed; the caller then refuses."""
    out, size = [], 0
    for r in db.execute("SELECT * FROM event WHERE seq BETWEEN ? AND ?"
                        + ("" if task is None else " AND task_id=?") + " ORDER BY seq LIMIT ?",
                        (first, last, *(() if task is None else (task,)), source["limit"] + 1)):
        out.append(dict(r, body=loads(r["body"])))
        size += len(r["body"])
        if size > source["bytes"]:
            break
    return out


def record_receipts(db, first, last, tip, source):
    """The receipts of committed commands that cover part of a range, as of the event `tip`.
    `begun`: the first event any receipt covers; the kernel leaves no hole after it. A failure that the
    record of a refused answer accounts for has a row of the same form, which says so."""
    begun = db.execute("SELECT min(first_seq) FROM receipt WHERE last_seq<=?", (tip,)).fetchone()[0]
    rows = db.execute("SELECT * FROM receipt WHERE first_seq<=? AND last_seq>=? AND last_seq<=? "
                      "ORDER BY first_seq LIMIT ?", (last, first, tip, source["limit"] + 1))
    found = [dict(r, result=loads(r["result"])) for r in rows]
    for seq, r in refused_failures(db, first, min(last, tip)):
        found.append({"command_id": "rf-refusal/v1/" + "/".join(digest(r[k]) for k in ("task_id", "failed_hash", "n")),
                      "request_digest": r["request_digest"], "first_seq": seq, "last_seq": seq,
                      "result": {"result": "Refused", "refusal": r["n"], "command_id": r["command_id"]}})
    found.sort(key=lambda r: r["first_seq"])
    return {"begun": begun, "receipts": found[:source["limit"] + 1]}


STEP_READS = {"since_opening", "list"}


def _answered(name, found):
    """Stands for the file of an answer that is no definition the store can show."""
    return {"answered": name, "found": found}


def answered_unlike(pinned, given):
    """The members of a snapshot answer that are not as pinned, with the digests as answered."""
    given, out = given if type(given) is dict else {}, {}
    for path in sorted(set(pinned) | set(given)):
        m = given.get(path)
        if m != pinned.get(path):
            m = m if type(m) is dict else {}
            method = m.get("method")
            out[path] = {"file": digest(m["file"]) if "file" in m else None,
                         "method": method if method is None or type(method) is str else digest(method)}
    return out


def _answered_file(db, name):
    if name is None:
        return _answered(None, "nothing")
    try:
        text = library.read_file(db, name)
    except gitlib.ObjectError:
        return _answered(name, "not in the store")
    try:
        out = loads(text)
    except ValueError:
        out = None
    return out if type(out) is dict else _answered(name, "no definition")


def step_reads(db, task, last, source):
    """Reads of a task's own definitions by its steps, up to the event `last`: {after, path,
    file} and for a rule `method`, but for one published with a method that the task does not run; `step`, `execution` and `by` say for whom. `after` is the
    last event before the reading. `by: kernel`: for a system step what its input event records
    as loaded (`loads`), shown by the snapshot's definition where that has the recorded digest;
    for another step, derived: what the kernel should have read. `by: agent`: what was answered to the reads that named
    the step's checkpoint; a `file` {answered, found} stands for an answer that is no definition
    in the store. A definition is shown as it was written, also where the snapshot holds the
    one its members were made ports in. Physical history; review gates are left out."""
    out, frames, members, loaded, tree, created = [], {}, None, {}, None, None

    def add(e, after, path, by="kernel", **more):
        m = members.get(path)
        if m is not None:
            file, found = written(path), loaded.get(e["execution"], {}).get(path)
            if found is not None and "file" in found and found["file"] != pinned(path):
                file = _answered(found["file"], "not as pinned")
            out.append(dict({"after": after, "path": path, "file": file, "by": by,
                             "step": e["step"], "execution": e["execution"]}, **more))

    @cache
    def pinned(path):
        return digest(members[path]["file"])

    @cache
    def written(path):
        file = members[path]["file"]
        if "members" not in file.get("definition", ()) and not any(
                "members" in s for s in file.get("steps", ())):
            return file
        return loads(library.read_file(db, library.tree_at(db, tree, path)))

    @cache
    def said(path):
        """Whether the answer says something of the method. A rule whose method this task does not run, like
        a compiler contract, has none in the snapshot, whether it was published with one or not."""
        return members[path]["method"] is not None or (_published_row(
            db, "published_attach", path, created) or {"method": None})["method"] is None
    everything = {"limit": last + 1, "bytes": float("inf")}
    for e in record_events(db, 0, last, task, everything):
        b, before = e["body"], e["seq"] - 1
        if e["kind"] == "task_created" and "value" in b:
            members = assembly.read(db, b["snapshot"], b["value"])["members"]
            frames[""], tree, created = b["process"], task_row(db, task)["tree"], e["seq"]
        if members is None or e["kind"] not in ("checkpoint_issued", "step_output") or "wrapper" in b:
            continue
        process = frames.get(b.get("frame") or "")
        if process is None:
            continue
        if e["kind"] == "checkpoint_issued":
            loaded[e["execution"]] = {x["path"]: x for x in b.get("loads", {}).values()}
            add(e, before, process)
            if "call" in b:
                frames[e["execution"]] = b["call"]
                add(e, before, b["call"])
            continue
        for r in b.get("reads", {}).get("list", ()):
            rows = {}
            if r["kind"] == "file" and r["args"]["path"] in members:
                rows = {r["args"]["path"]: {"file": _answered_file(db, r.get("object"))}}
            elif r["kind"] == "snapshot":
                rows = {path: {"file": written(path), **({"method": m["method"]} if said(path) else {})}
                        for path, m in members.items()}
                for path, m in r.get("unlike", {}).items():
                    if path in members and m["file"] == digest(members[path]["file"]):
                        rows[path]["method"] = m["method"]
                    else:
                        rows[path] = {"file": _answered(m["file"], "not as pinned" if m["file"] else "nothing"),
                                      "method": m["method"]}
            for path, m in rows.items():
                if not path.endswith(RULE_SUFFIX):
                    m.pop("method", None)
                out.append(dict(m, after=r["after"], path=path, by="agent",
                                step=e["step"], execution=e["execution"]))
        add(e, before, process)
        if "method" in b:
            rule = next(s for s in members[process]["file"]["steps"] if s["id"] == e["step"])["rule"]
            add(e, before, rule, method=loaded.get(e["execution"], {}).get(rule, b)["method"])
        if len(out) > source["limit"]:
            break
    return sorted(out, key=lambda r: r["after"])


def check_step_reads(found):
    """The form of the `reads` of a hand-back."""
    if type(found) is not dict or set(found) != STEP_READS or type(found["since_opening"]) is not bool \
            or type(found["list"]) is not list or not found["list"] or any(
                type(r) is not dict or set(r) - {"object", "unlike"} != {"kind", "args", "answer", "after"}
                or type(r["args"]) is not dict or type(r["after"]) is not int for r in found["list"]):
        raise ValueError("Invalid list of reads")


def record_value(name, source, given, own, tip, read, *, recorded=None, ceilings=None):
    """The value of one record source, or Refused: never a shortened one. `read` holds a
    reader per form. With `recorded` (replay) none is called: the value the issue recorded
    is held to the declaration and returned."""
    def refuse(why):
        raise Refused(RECORD_RANGE, f"Record input {name}: {why}", f"sources/{name}")
    for k, n in given.items():
        if k != "task" and (type(n) is not int or n < 0):
            refuse(f"{k} {n!r} is no event number")
        if k != "task" and n > tip:
            refuse(f"{k} {n} is after the last event {tip}")
    for k, n in (ceilings or {}).items():
        if source.get(k, 0) > n:
            refuse(f"{k} {source[k]} is above the owner's ceiling {n}")
    if source["record"] == "publication":
        value = read["publication"](given["seq"]) if recorded is None else recorded
        if recorded is not None and (type(value) is not dict or value.get("seq") != given["seq"]
                or value.get("digest") != digest({k: v for k, v in value.items() if k != "digest"})):
            refuse("the recorded statement is not of this publication")
    else:
        first, last = given.get("from", 0), given.get("to", tip)
        task = {"own": own, "task": given.get("task"), "station": None}[source["scope"]]
        if first > last:
            refuse(f"from {first} is after to {last}")
        if source["scope"] != "station" and type(task) is not str:
            refuse(f"task {task!r} is no task id")
        value, rows = recorded, None
        if source["record"] == "receipts":
            if recorded is None:
                value = read["receipts"](first, last, tip, source)
            rows = value["receipts"]
            wrong = any(r["last_seq"] > tip or r["first_seq"] > last or r["last_seq"] < first for r in rows)
        elif source["record"] == "reads":
            if recorded is None:
                value = read["reads"](task, last, source)
            rows = value
            wrong = any(r["after"] > last for r in rows)
        else:
            if recorded is None:
                value = read["events"](first, last, task, source)
            rows, numbers = value, [e["seq"] for e in value]
            wrong = numbers != sorted(set(numbers)) or any(
                not first <= e["seq"] <= last or task not in (None, e["task_id"]) for e in value)
        if wrong:
            refuse(f"{source['record']} outside the declared range")
        if len(rows) > source["limit"]:
            refuse(f"more than the declared {source['limit']} {source['record']}")
    if len(canonical_bytes(value)) > source["bytes"]:
        refuse(f"more than the declared {source['bytes']} bytes")
    return value


def _record_reader(db, ctx, e, task, fill):
    """How the issue `e` gets its record inputs: reads them, or on replay takes them from
    its own body. Only the audit's hook then compares them with the record."""
    def read(name, source, given):
        recorded = None
        if not fill:
            recorded = e["body"].get("inputs", {}).get(name)
            if recorded is None:
                raise ValueError(f"No recorded value of the record input {name} at {e['seq']}")
        value = record_live(db, name, source, given, task["id"], e["seq"] - 1, recorded=recorded,
                            ceilings=ctx.record_ceilings if fill else None)
        if not fill and ctx.on_record is not None:
            ctx.on_record(db, e, name, source, given, value)
        return value
    return read


def record_live(db, name, source, given, own, tip, *, receipts=None, **more):
    """`receipts`: the store that has them, when `db` is a replay of its events."""
    return record_value(name, source, given, own, tip, {
        "events": lambda *a: record_events(db, *a),
        "publication": lambda seq: publication_statement(db, seq),
        "receipts": lambda *a: record_receipts(receipts or db, *a),
        "reads": lambda *a: step_reads(db, *a)}, **more)


def step_inputs(db, task, step, obj, resolve=None, at=None, carrier=None, origins=None,
                record=None):
    ""





    pid = obj["definition"].get("id")
    sources = step.get("sources") if isinstance(step.get("sources"), dict) else {}
    if resolve is None:
        resolve = _resolver(db, task, at, {**sources, **member_ports.branch_sources(step)}, pid)
    out = {}
    for port in step.get("inputs") if isinstance(step.get("inputs"), list) else []:
        if not isinstance(port, dict) or not isinstance(port.get("name"), str):
            continue
        name = port["name"]
        c = carrier_source(sources.get(name))
        if c is not None:
            of = None
            if c[1] is not None:
                r = resolve(pid, c[1])
                if r is None:
                    raise MissingInput(f"Missing {c[1]} for the carrier input {name} of step "
                                       f"{step.get('id')}")
                of = r[1]
            kind = c[0]
            arg = c[2] if kind in ("written", "earlier") else of
            if carrier is not None:
                out[name] = carrier(kind, arg)
            elif db is None:
                raise MissingInput("No carrier to read in this run")
            else:
                evidence = {}
                out[name] = carrier_read(db, task, kind, arg, (at or {}).get("frame") or "",
                                         evidence)
                if origins is not None and evidence:
                    origins[name] = evidence
            continue
        r = record_source(sources.get(name))
        if r is not None:
            given = {k: resolve(pid, ref) for k, ref in r["refs"].items()}
            if None in given.values():
                if port.get("required") is False:
                    continue
                raise MissingInput(f"Missing a bound of the record input {name} of step "
                                   f"{step.get('id')}")
            if record is None:
                raise MissingInput("No event record to read in this run")
            out[name] = record(name, r, {k: v[1] for k, v in given.items()})
            continue
        found = [r for r in (resolve(pid, ref) for ref in _refs(sources.get(name))) if r]
        if not found:
            if port.get("required") is False:
                continue
            raise MissingInput(f"Missing required input {name} of step {step.get('id')}")
        latest = max(r[0] for r in found)
        matches = [r for r in found if r[0] == latest]
        values = [r[1] for r in matches]
        if any(v != values[0] for v in values):
            raise MissingInput(f"Ambiguous input {name} of step {step.get('id')}")
        out[name] = values[0]
        if origins is not None and len(matches[0]) == 3:
            ref = matches[0][2]
            if ref and ref["kind"] == "file":
                origins[name] = {"tree": ref["tree"], "absent": ref["absent"],
                                 "files": {p: values[0][p] for p in ref["paths"]}}
    member_ports.branch_inputs(step, out, resolve, pid)
    return out


OUTPUTS_FORM = 1


def task_outputs(db, ctx, task_id):
    ""










    task = _task(db, task_id)
    out = {"form": OUTPUTS_FORM, "task": task_id, "process": task["process"],
           "state": task["state"], "exit": task["exit"], "outputs": {}, "steps": []}
    if not task["process"]:
        return out
    obj = ctx.definition(db, task, task["process"])
    d = obj["definition"]
    ports = [dict(p, required=False) for p in d.get("outputs") or [] if isinstance(p, dict)]
    srcs = d.get("output_sources") if isinstance(d.get("output_sources"), dict) else {}
    try:
        values = step_inputs(db, task, {"id": "exit", "inputs": ports, "sources": srcs}, obj)
    except MissingInput:
        values = {}
    if task["state"] == "ended":
        values["exit"] = task["exit"]
    out["outputs"] = values
    procs = {"": task["process"]}
    for r in db.execute("SELECT id, process FROM frame WHERE task=?", (task_id,)):
        procs[r[0]] = r[1]
    wrapped = {}
    for r in db.execute("SELECT c.id, w.wrapper FROM wrapper_checkpoint c JOIN task_wrapper w "
                        "ON w.task = c.task AND w.n = c.n WHERE c.task=?", (task_id,)):
        wrapped[r[0]] = r[1]
    invalidated = {}
    for r in db.execute("SELECT step, frame, execution, holder, state, issued_seq, closed_seq, id "
                        "FROM checkpoint WHERE task_id=? ORDER BY issued_seq", (task_id,)):
        body = {}
        if r[6] is not None:
            row = db.execute("SELECT body FROM event WHERE seq=?", (r[6],)).fetchone()
            body = member_ports.shown(db, task_id, "step_output", r[0], loads(row[0])) if row else {}
        if body.get("checkpoint") != r[7]:  # supervision can close enclosing calls
            body = {}
        if "redirect" in body:
            invalidated.update((a["seq"], r[6]) for a in body["redirect"]["affected"])
        out["steps"].append({"step": r[0], "process": procs.get(r[1] or ""), "frame": r[1] or "",
                             "execution": r[2], "holder": r[3], "state": r[4],
                             "issued_seq": r[5], "closed_seq": r[6], "to": body.get("to"),
                             "outputs": body.get("outputs"), "wrapper": wrapped.get(r[7])})
    if invalidated:
        for record in out["steps"]:
            if record["closed_seq"] in invalidated:
                record["invalidated_by"] = invalidated[record["closed_seq"]]
    return out


EARLIER_FORM = 1
_BRANCH_KINDS = ("node_written", "node_attached", "verification_recorded")


def _line_ranges(db, upto, after=-1):
    ""


    ranges, end = [], upto
    while end is not None and end > after:
        last = db.execute("SELECT seq, body FROM event WHERE kind='rollback' AND seq>? AND "
                          "seq<=? ORDER BY seq DESC LIMIT 1", (after, end)).fetchone()
        if last is None:
            ranges.append((after + 1, end))
            break
        if last[0] < end:
            ranges.append((last[0] + 1, end))
        end = loads(last[1])["target"]
    return ranges


def carrier_head_at(db, carrier, seq):
    """The carrier's head just before event `seq`: the commit of its latest
    branch commit (write, attachment, verification) on the present line
    before `seq`, else the publication it pinned. Read backwards by the
    events_by_task index; usually the first row."""
    ranges = _line_ranges(db, seq - 1)
    for r in db.execute("SELECT seq, body FROM event WHERE task_id=? AND seq<? AND kind IN "
                        "(?,?,?) ORDER BY seq DESC", (carrier, seq) + _BRANCH_KINDS):
        if any(a <= r[0] <= b for a, b in ranges):
            git = loads(r[1]).get("git")
            if isinstance(git, dict) and isinstance(git.get("commit"), str):
                return git["commit"]
    return task_row(db, carrier)["publication"] or ""


def _member_names(db, tree_oid, process):
    """The members of a process as the tree of a run declares them."""
    oid = library.tree_at(db, tree_oid, process)
    try:
        obj = None if oid is None else loads(library.read_file(db, oid))
    except (ValueError, TooDeep, library.NotAFile):
        obj = None
    return member_ports.names(obj.get("definition")) if isinstance(obj, dict) else set()


def _port_value(db, run, port, process=None, at=None):
    ""



    try:
        oid = library.tree_at(db, run["tree"], process or run["process"])
        obj = None if oid is None else member_ports.process(loads(library.read_file(db, oid)), run["process"], _refuse)
    except gitlib.ObjectError:
        raise
    except (ValueError, KeyError, TooDeep, library.NotAFile):
        obj = None
    d = obj.get("definition") if isinstance(obj, dict) else None
    if not isinstance(d, dict):
        return None
    if port in member_ports.names(d):       # a member is no output another process may read
        return None
    srcs = d.get("output_sources") if isinstance(d.get("output_sources"), dict) else {}
    if port not in srcs or carrier_source(srcs[port]) is not None:
        return False, None

    if at is None and marked(db, run["id"]) is not None:
        pending = interval_review.pending(db, run["id"])
        if any(ref.startswith((step + ".outputs.", step + ".projection."))
               for ref in _refs(srcs[port]) for step in pending):
            return False, None

    def no_carrier(kind, of):
        raise MissingInput("an output is not read from a carrier")
    try:
        values = step_inputs(db, run, {"id": "exit", "inputs": [
            {"name": port, "type": "any", "required": False}], "sources": {port: srcs[port]}},
            obj, at=at, carrier=no_carrier)
    except MissingInput:
        return False, None
    return port in values, values.get(port)


def rules_closure(db, tree_oid, process):
    ""




    tree = _loaded(db, tree_oid)
    if process not in tree.processes:
        return None
    out, todo = {}, [process]
    while todo:
        p = todo.pop()
        if p in out:
            continue
        out[p] = tree.subtree.get(p)
        for a in tree.processes[p].steps:
            d = tree.steps[a].data
            for k in ("rule", "call"):
                t = d.get(k)
                if not isinstance(t, str) or t in out:
                    continue
                if t in tree.processes:
                    todo.append(t)
                else:
                    out[t] = tree.subtree.get(t) if t in tree.rules else None
    return dict(sorted(out.items()))


def earlier_run(db, carrier, process, port, done, current=None, now_tree=None):
    ""











    out = {"form": EARLIER_FORM, "carrier": carrier, "process": process, "port": port,
           "task": None, "exit": None, "ended": None, "head_before": None, "base": None,
           "plan": None, "rules_then": None, "rules_now": None, "complete": True, "why": []}
    task_row(db, carrier)
    rows = db.execute("SELECT t.* FROM task_carrier c JOIN task t ON t.id = c.task WHERE "
                      "c.carrier=? AND t.process=? ORDER BY t.created_seq DESC",
                      (carrier, process)).fetchall()
    for run in rows:
        if run["id"] == current:
            continue
        if run["state"] != "ended":
            out.update(complete=False, why=["run_open " + run["id"]])
            return out
        if run["exit"] in done:
            return out
        found = _port_value(db, run, port)
        if found is None:
            out.update(complete=False, why=["unreadable " + run["id"]])
            return out
        if found[0] and found[1] not in (None, "", [], {}):
            out.update(task=run["id"], exit=run["exit"], ended=run["ended_seq"],
                       head_before=carrier_head_at(db, carrier, run["created_seq"]),
                       base=run["publication"], plan=found[1],
                       rules_then=rules_closure(db, run["tree"], process),
                       rules_now=None if now_tree is None else rules_closure(db, now_tree,
                                                                             process))
            return out
    return out



def marked(db, task_id):
    ""
    try:
        return db.execute("SELECT * FROM run_form WHERE task=?", (task_id,)).fetchone()
    except sqlite3.OperationalError:
        return None


def _run_form(e, fill):
    """Stamp or validate run_form on a process task; 2 only for carried tasks."""
    b = e["body"]
    carried = b.get("carrier") is not None
    if "run_form" in b and type(b["run_form"]) is not int:
        raise ValueError("run_form must be an integer")
    if fill:
        _claim(e, fill, "run_form", CARRIED_RUN_FORM if carried else RUN_FORM)
        return True
    if "run_form" in b:
        v = b["run_form"]
        if v == RUN_FORM or (v == CARRIED_RUN_FORM and carried):
            return True
        raise ValueError(f"Recorded run_form {v!r} is invalid at {e['seq']}")
    return False


def requirement_finding(r):
    ""




    def text(v):
        return type(v) is str and bool(v.strip())
    if type(r) is not dict:
        return "", "a confirmed requirement is an object"
    extra = sorted(set(r) - set(REQUIREMENT_FIELDS))
    if extra:
        return extra[0], "not a field of a confirmed requirement"
    for name in REQUIREMENT_FIELDS[:4]:
        if name not in r:
            return name, "missing"
    if not text(r["requirement"]):
        return "requirement", "a non-blank text"
    for name in REQUIREMENT_LISTS:
        if type(r[name]) is not list or not r[name] or not all(text(v) for v in r[name]):
            return name, "a non-empty list of non-blank texts"
    c = r["confirmation"]
    if type(c) is not dict or set(c) != {"words", "at"} or not text(c["words"]) \
            or not text(c["at"]):
        return "confirmation", "{words, at}, both non-blank texts"
    if "word_refs" in r:
        try:
            word_records.validate_refs(r["word_refs"])
        except Refused as exc:
            return exc.path, str(exc)
    s = r.get("snapshot", "0" * 64)
    if type(s) is not str or len(s) != 64 or s.strip("0123456789abcdef"):
        return "snapshot", "the 64 lowercase hex digest of the execution version"
    return None


def _run_requirement(e, fill):
    ""






    b = e["body"]
    if not (fill or "requirement" in b):
        return False
    if "requirement" not in b:
        raise Refused(NO_REQUIREMENT, "A process start needs the person's confirmed "
                      "requirement (requirement, acceptance, cited_words, confirmation)",
                      "params/requirement")
    found = requirement_finding(b["requirement"])
    if found is not None:
        field = "params/requirement" + (f"/{found[0]}" if found[0] else "")
        if fill:
            raise Malformed(field, f"Requirement: {found[1]}")
        raise ValueError(f"Recorded requirement {found[0]}: {found[1]}")
    return True


def _evidence(db, task_id):
    ""
    try:
        return db.execute("SELECT * FROM run_evidence WHERE task=?", (task_id,)).fetchone()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        return None


def _paused_check(ev):
    ""
    if ev is not None and ev["paused"] is not None:
        raise ValueError(f"The run is paused at the failure {ev['paused']}; only a retry "
                         "continues it")


def creation_verified(db, snap):
    ""







    return _creation_verified(db, snap, _CreationView(db))


def creation_verified_oracle(db, snap):
    ""

    return _creation_verified(db, snap, View(db, replay=True))


def _creation_verified(db, snap, view):
    members = snap["members"]
    attached = {}

    def method_of(path):
        if path not in attached:
            att = view.attach(path)
            attached[path] = (loads(att["method"])["digest"]
                              if att is not None and att["method"] else None)
        return attached[path]
    out = {}
    for path, m in sorted(members.items()):
        ok = view.verified(path)[0]
        if ok and m.get("method") is not None:
            ok = method_of(path) == m["method"]
        if ok and path.endswith(PROCESS_SUFFIX):
            for st in m["file"].get("steps", []):
                rule = st.get("rule") if isinstance(st, dict) else None
                if (isinstance(rule, str) and st.get("role") == "system" and not invocation(st)
                        and (rule not in members or method_of(rule) != members[rule]["method"])):
                    ok = False
                    break
                if isinstance(st, dict) and any(
                        tool not in members or method_of(tool) != members[tool]["method"]
                        for tool in fork_join.tool_rules(st)):
                    ok = False
                    break
        out[path] = view.counted(path)[0] if ok else None
    return out


def _exception(db, ev, seq, task, kind, frame, step, checkpoint, work, reason):
    db.execute("INSERT INTO run_exception VALUES (?,?,?,?,?,?,?,?,?,NULL)",
               (seq, task, ev["digest"], kind, frame or "", step, checkpoint, work, reason))


def _work_of(db, checkpoint):
    row = db.execute("SELECT key FROM work WHERE checkpoint=?", (checkpoint,)).fetchone()
    return None if row is None else row[0]


def _claim_recorded(e, fill, name, value):
    """`_claim`, and on replay the recorded field must be there (also null)."""
    if not fill and name not in e["body"]:
        raise ValueError(f"Recorded {name} missing at {e['seq']}")
    _claim(e, fill, name, value)


def _run_failed(db, e, ctx, fill):
    ""







    task = _task(db, e["task_id"])
    b = e["body"]
    ev = _evidence(db, task["id"])
    if ev is None:
        raise ValueError("Only a run started with a confirmed requirement records a failure")
    if e["by_hand"] or e["actor"] != "system":
        raise ValueError("A run failure is the executor's record")
    if set(b) - {"code", "reason", "frame", "step", "checkpoint", "work", "gate",
                 *(("answers",) if b.get("code") == REFUSAL_LIMIT else ())} \
            or b.get("code") not in FAILURE_CODES or type(b.get("reason")) is not str \
            or not b["reason"].strip():
        raise ValueError("A run failure is {code, reason} and what the host claims")
    _paused_check(ev)
    answers = b["code"] == REFUSAL_LIMIT        # the refused answers of an agent's or person's step
    if task["state"] != ("waiting" if answers else "running") or task["process"] is None:
        raise ValueError("Only a running process task records a failure")
    cp = db.execute("SELECT * FROM checkpoint WHERE task_id=? AND state='open'",
                    (task["id"],)).fetchone()
    if cp is not None:
        if (cp["holder"] == "system") == answers or db.execute(
                "SELECT 1 FROM wrapper_checkpoint WHERE id=?", (cp["id"],)).fetchone():
            raise ValueError("A run fails at a system step's checkpoint or before a call")
        if answers:
            most = refusal_limit(db, ctx, task, cp)
            if most is None or fill and (ctx.refused != cp["id"] or refused_answers(db, cp["id"]) + 1 < most[0]):
                raise ValueError("A step fails for refused answers at its declared number of them")
            _claim_recorded(e, fill, "answers", most[1])
        frame, step, checkpoint, work = cp["frame"], cp["step"], cp["id"], _work_of(db, cp["id"])
    else:
        at = here(db, task)
        sdef = _steps(ctx.definition(db, task, at["process"])).get(at["position"], {})
        if b["code"] != SYSTEM_BUDGET or not invocation(sdef) or _gate(db, task["id"]):
            raise ValueError("A run failure without a checkpoint is a budget stop before a call")
        frame, step, checkpoint = at["frame"], at["position"], None
        work = next_work(db, task["id"], frame, step)[0] if marked(db, task["id"]) else None
    for name, value in (("frame", frame), ("step", step), ("checkpoint", checkpoint),
                        ("work", work), ("gate", _gate(db, task["id"]))):
        _claim_recorded(e, fill, name, value)
    _exception(db, ev, e["seq"], task["id"], b["code"], frame, step, checkpoint, work, b["reason"])
    db.execute("UPDATE run_evidence SET paused=? WHERE task=?", (e["seq"], task["id"]))
    if answers:                 # nobody is waited for until a retry
        db.execute("UPDATE task SET state='running' WHERE id=?", (task["id"],))


def _run_retried(db, e, ctx, fill):
    ""




    task = _task(db, e["task_id"])
    b = e["body"]
    if set(b) != {"failure"} or type(b["failure"]) is not int or b["failure"] <= 0:
        raise Malformed("read/failure", "A retry names the failure it read (a seq)")
    if not e["by_hand"] or e["actor"] == "system":
        raise ValueError("A retry is an agent's or person's command, by hand")
    ev = _evidence(db, task["id"])
    if ev is None or ev["paused"] is None:
        raise Refused(NO_PAUSE, f"Task {task['id']} is not paused after a failure", "read/failure")
    if ev["paused"] != b["failure"]:
        raise StaleWrite(f"Task {task['id']} is paused at the failure {ev['paused']}, "
                         f"not {b['failure']}")
    x = db.execute("SELECT * FROM run_exception WHERE seq=?", (ev["paused"],)).fetchone()
    cp = db.execute("SELECT id FROM checkpoint WHERE task_id=? AND state='open'",
                    (task["id"],)).fetchone()
    at = here(db, task)
    if task["state"] != "running" or (cp[0] if cp else None) != x["checkpoint"] or (
            cp is None and (at["frame"], at["position"]) != (x["frame"], x["step"])):
        raise ValueError("The paused position does not match its failure record")
    db.execute("UPDATE run_evidence SET paused=NULL WHERE task=?", (task["id"],))
    db.execute("UPDATE run_exception SET retried_seq=? WHERE seq=?", (e["seq"], x["seq"]))
    if x["kind"] == REFUSAL_LIMIT:
        db.execute("UPDATE task SET state='waiting' WHERE id=?", (task["id"],))


def invocation_key(db, task, frame):
    ""

    if not frame:
        return ""
    row = db.execute("SELECT key FROM work WHERE task=? AND execution=?",
                     (task, frame)).fetchone()
    return None if row is None else row[0]


def next_work(db, task, frame, step):
    ""






    row = db.execute("SELECT key FROM work_redo WHERE task=? AND frame=? AND step=?",
                     (task, frame, step)).fetchone()
    if row is not None:
        return row[0], 0
    prefix = f"{invocation_key(db, task, frame)}/{step}#"
    last = db.execute("SELECT key FROM work WHERE task=? AND frame=? AND step=? AND fresh=1 "
                      "ORDER BY seq DESC LIMIT 1", (task, frame, step)).fetchone()
    n = 0 if last is None else _fresh_n(last[0], prefix)
    return f"{prefix}{n + 1}", 1


def _fresh_n(key, prefix):
    """n of a fresh key `<prefix><n>`. Any other form means the work table was
    not made by next_work: refused, never guessed or recounted."""
    n = key[len(prefix):] if key.startswith(prefix) else ""
    if not (n.isascii() and n.isdigit() and n[0] != "0"):
        raise ValueError(f"Work key {key!r} is not a fresh key under {prefix!r}")
    return int(n)


def _issue_work(db, task, frame, step, cid, execution, seq, work):
    key, fresh = work
    db.execute("INSERT INTO work VALUES (?,?,?,?,?,?,?,?)",
               (cid, task, frame, step, execution, key, fresh, seq))
    db.execute("DELETE FROM work_redo WHERE task=? AND frame=? AND step=?", (task, frame, step))


def _carrier_of(db, task):
    row = db.execute("SELECT carrier FROM task_carrier WHERE task=?", (task,)).fetchone()
    return None if row is None else row[0]


def carrier_head(db, carrier):
    """(head, base) of a carrier's candidate now, as `candidate_head` and
    `candidate_base` read them."""
    b = db.execute("SELECT oid, base FROM branch WHERE task=?", (carrier,)).fetchone()
    if b is not None:
        return b[0] or "", b[1]
    pub = task_row(db, carrier)["publication"]
    return pub or "", pub


def covered_work(db, task, key):
    ""







    out = []
    for cid, step, frame, execution, seq in db.execute(
            "SELECT checkpoint, step, frame, execution, seq FROM work INDEXED BY work_by_key "
            "WHERE task=? AND key=? UNION ALL "
            "SELECT checkpoint, step, frame, execution, seq FROM work INDEXED BY work_by_key "
            "WHERE task=? AND key>=? AND key<? ORDER BY seq",
            (task, key, task, key + "/", key + "0")):
        cp = db.execute("SELECT holder, closed_seq FROM checkpoint WHERE id=?", (cid,)).fetchone()
        actor = None
        if cp is not None and cp["closed_seq"] is not None and cp["holder"] not in ("system", CALL):
            ev = db.execute("SELECT actor, by_hand FROM event WHERE seq=? AND kind='step_output' "
                            "AND step=? AND execution=?", (cp["closed_seq"], step, execution)
                            ).fetchone()
            if ev is not None and ev["by_hand"]:
                actor = ev["actor"]
        writes = [{"seq": r[0], "path": r[1], "after": r[2], "actor": r[3], "checkpoint": cid}
                  for r in db.execute("SELECT f.seq, f.path, f.after, e.actor FROM write_for f "
                                      "JOIN event e ON e.seq=f.seq WHERE f.checkpoint=? "
                                      "ORDER BY f.seq", (cid,))]
        out.append({"checkpoint": cid, "step": step, "frame": frame, "execution": execution,
                    "seq": seq, "actor": actor, "writes": writes})
    return out


def seen_record(db, task, frame, p, key, attempt, current=None):
    ""






    carrier = _carrier_of(db, task)
    if current is not None:
        covered = sorted((c for ref in current for c in covered_work(db, task, ref["work"])),
                         key=lambda c: c["seq"])
    else:
        covered = covered_work(db, task, key) if p["at"] == "after" else []
    missing = []
    head = base = basis = changes = None
    if carrier is None:
        missing.append("carrier")
    else:
        head, base = carrier_head(db, carrier)
        changes = carrier_changes(db, carrier, "", check_gates=True)
        if covered:
            basis = carrier_head_at(db, carrier, covered[0]["seq"])
    if not covered:
        missing.append("covered")
    writes = [w for c in covered for w in c["writes"]]
    return {"form": SEEN_FORM, "run": task, "placement": p["n"], "wrapper": p["wrapper"],
            "frame": frame, "invocation": invocation_key(db, task, frame), "step": p["step"],
            "at": p["at"], "work": key, "attempt": attempt, "carrier": carrier, "head": head,
            "base": base, "basis": basis, "changes": changes,
            "covered": [{k: c[k] for k in ("checkpoint", "step", "frame", "execution", "seq",
                                           "actor")} for c in covered],
            "writes": writes, "writers": sorted({w["actor"] for w in writes}),
            "actors": sorted({c["actor"] for c in covered if c["actor"]}), "missing": missing}


def _ends_here(position):
    """The top invocation's next position is an exit: no further step runs."""
    return position == ROUTE_END or (position or "").startswith(EXIT_PREFIX)


def run_authors(db, task):
    """The sorted distinct actual writers and hand-back actors of every step
    execution of run `task` so far, at any depth and in any attempt."""
    out = set()
    for c in covered_work(db, task, ""):
        out.update(w["actor"] for w in c["writes"])
        if c["actor"]:
            out.add(c["actor"])
    return sorted(out)


def _returns(db, task, n, key):
    return db.execute("SELECT count(*) FROM review WHERE task=? AND n=? AND key=? "
                      "AND decision='return'", (task, n, key)).fetchone()[0]


def _gate_key(db, task, frame, p):
    """The work a gate is placed on: after, the reviewed (latest) execution
    of the wrapped step in this invocation; before, the one about to run."""
    if p["at"] == "after":
        row = db.execute("SELECT key FROM work WHERE task=? AND frame=? AND step=? "
                         "ORDER BY seq DESC LIMIT 1", (task, frame, p["step"])).fetchone()
        if row is not None:
            return row[0]
    return next_work(db, task, frame, p["step"])[0]


def earlier_call(db, carrier, task, frame, process, port, done):
    ""












    key = invocation_key(db, task["id"], frame)
    out = {"form": EARLIER_FORM, "carrier": carrier, "process": process, "port": port,
           "task": None, "exit": None, "ended": None, "head_before": None, "base": None,
           "plan": None, "rules_then": None, "rules_now": None, "complete": True, "why": [],
           "frame": None, "call": key, "returned": None}
    own = db.execute("SELECT process FROM frame WHERE task=? AND id=?",
                     (task["id"], frame)).fetchone()
    if key is None or own is None or own[0] != process:


        out.update(complete=False, why=["not_own_call " + process])
        return out
    rows = db.execute("SELECT t.* FROM task_carrier c JOIN task t ON t.id = c.task WHERE "
                      "c.carrier=? AND t.process=? ORDER BY t.created_seq DESC",
                      (carrier, task["process"])).fetchall()
    for run in rows:
        if run["id"] == task["id"]:
            continue
        if run["state"] != "ended":
            out.update(complete=False, why=["run_open " + run["id"]])
            return out
        w = db.execute("SELECT checkpoint, execution FROM work WHERE task=? AND key=? "
                       "ORDER BY seq DESC LIMIT 1", (run["id"], key)).fetchone()
        f = None if w is None else db.execute("SELECT * FROM frame WHERE task=? AND id=?",
                                              (run["id"], w["execution"])).fetchone()
        if f is None or f["process"] != process:
            continue
        returned = None
        cp = db.execute("SELECT closed_seq FROM checkpoint WHERE id=?", (w["checkpoint"],)
                        ).fetchone()
        if cp is not None and cp[0] is not None:
            ev = db.execute("SELECT body FROM event WHERE seq=? AND kind='step_output'",
                            (cp[0],)).fetchone()
            body = event_body(db, ev[0]) if ev else {}
            if body.get("checkpoint") == w["checkpoint"] and isinstance(body.get("outputs"),
                                                                         dict):
                inner = _member_names(db, run["tree"], process)
                returned = {n: v for n, v in body["outputs"].items() if n not in inner}
        if returned is not None and returned.get("exit") in done:
            return out
        at = {"frame": f["id"], "inputs": f["inputs"], "inputs_seq": f["inputs_seq"]}
        found = _port_value(db, run, port, process, at)
        if found is None:
            out.update(complete=False, why=["unreadable " + run["id"]])
            return out
        if found[0] and found[1] not in (None, "", [], {}):
            out.update(task=run["id"], frame=f["id"], returned=returned,
                       exit=None if returned is None else returned.get("exit"),
                       ended=run["ended_seq"],
                       head_before=carrier_head_at(db, carrier, f["inputs_seq"]),
                       base=run["publication"], plan=found[1],
                       rules_then=rules_closure(db, run["tree"], process),
                       rules_now=rules_closure(db, task["tree"], process))
            return out
    return out


def run_review(db, task_id):
    ""

    task = task_row(db, task_id)
    form = marked(db, task_id)
    out = {"form": 1, "task": task_id, "marked": form is not None,
           "required": bool(form is not None and form["declared"]), "state": task["state"],
           "exit": task["exit"], "stop": None, "gates": []}
    if form is None:
        return out
    for r in db.execute("SELECT * FROM review WHERE task=? ORDER BY issued_seq", (task_id,)):
        out["gates"].append({
            "checkpoint": r["checkpoint"], "wrapper": r["wrapper"], "placement": r["n"],
            "frame": r["frame"], "step": r["step"], "at": r["at"], "work": r["key"],
            "issued_seq": r["issued_seq"], "head": r["head"], "authors": loads(r["authors"]),
            "decision": r["decision"], "decided_seq": r["decided_seq"],
            "decided_head": r["decided_head"],
            "moved": r["decision"] is not None and r["decided_head"] != r["head"],
            "returns": r["returns"]})
        detail = interval_review.enrich(db, r)
        if detail:
            out["gates"][-1].update(detail)
    if task["exit"] in (NONCONVERGENT, STOPPED):
        decided = "return" if task["exit"] == NONCONVERGENT else "stop"
        last = [g for g in out["gates"] if g["decision"] == decided
                or g.get("redirect", {}).get("hold")]
        if last:
            g = last[-1]
            out["stop"] = {"reason": task["exit"], "checkpoint": g["checkpoint"],
                           "wrapper": g["wrapper"], "placement": g["placement"],
                           "frame": g["frame"], "step": g["step"], "at": g["at"],
                           "work": g["work"], "returns": g["returns"], "seq": g["decided_seq"]}
            if g.get("redirect", {}).get("hold"):
                out["stop"].update(hold=g["redirect"]["hold"],
                                   unsafe_writes=g["redirect"]["unsafe_writes"])
    elif task["exit"] == ABANDONED:
        out["stop"] = {"reason": ABANDONED, "seq": task["ended_seq"]}
    return out


def publication_review(db, carrier):
    ""








    head, _ = carrier_head(db, carrier)
    out = {"form": 1, "carrier": carrier, "required": False, "run": None, "head": head,
           "eligible": True, "why": [], "release": None}
    try:
        db.execute("SELECT 1 FROM run_form LIMIT 1")
    except sqlite3.OperationalError:
        return out
    run = db.execute("SELECT t.id, t.state, t.exit FROM task_carrier c JOIN run_form r "
                     "ON r.task = c.task JOIN task t ON t.id = c.task WHERE c.carrier=? "
                     "AND r.declared=1 ORDER BY t.created_seq DESC LIMIT 1", (carrier,)).fetchone()
    if run is None:
        return out
    why = []
    out.update(required=True, run=run["id"])
    if run["state"] != "ended":
        why.append("run_open " + run["id"])
    elif run["exit"] in (STOPPED, ABANDONED, NONCONVERGENT):
        why.append(run["exit"])
    gates = db.execute("SELECT * FROM review WHERE task=? ORDER BY issued_seq",
                       (run["id"],)).fetchall()
    final = None
    for i, g in enumerate(gates):
        if g["decision"] is None:
            why.append("review_open " + g["checkpoint"])
        if g["wrapper"] in CONTENT_REVIEWS and g["decision"] == "accept" and g["frame"] == "":
            final = i
        if g["decision"] == "return" and assembly.interval_for(db, run["id"], g["n"]):
            final = None
    if final is None:
        why.append("no_final_review")
    else:
        a = gates[final]
        out["release"] = {"checkpoint": a["checkpoint"], "wrapper": a["wrapper"],
                         "step": a["step"], "at": a["at"], "work": a["key"], "head": a["head"],
                         "decided_seq": a["decided_seq"]}
        if any(g["decision"] in ("return", "stop") for g in gates[final + 1:]):
            why.append("returned_after_review")
        if db.execute("SELECT 1 FROM work WHERE task=? AND seq>? LIMIT 1",
                      (run["id"], a["decided_seq"])).fetchone():
            why.append("work_after_review")
        # every content acceptance after the run's last step execution (the
        # final review, e.g. independent then person review) holds for the
        # head it was bound to only: one moved during review, or bound to
        # another head, releases nothing, whichever gate came last (SHAPE)
        last = db.execute("SELECT max(seq) FROM work WHERE task=?", (run["id"],)).fetchone()[0]
        held = [g for g in gates if g["wrapper"] in CONTENT_REVIEWS and g["decision"] == "accept"
                and g["frame"] == "" and (last is None or g["issued_seq"] > last)] or [a]
        if any(g["decided_head"] != g["head"] for g in held + [a]):
            why.append("head_moved_during_review")
        if any(g["head"] != head for g in held + [a]):
            why.append("head_changed")
    out.update(eligible=not why, why=why)
    return out


def _bootstrap(db, e, ctx, fill):
    if e["body"].get("format") != FORMAT or set(e["body"]) - {"format", "words"}:
        raise ValueError("Bootstrap records the format name and the words digest only")


def open_runs(db, carrier):
    ""


    return [r[0] for r in db.execute(
        "SELECT t.id FROM task_carrier c JOIN task t ON t.id = c.task "
        "WHERE c.carrier=? AND t.state IN ('running', 'waiting') ORDER BY t.created_seq",
        (carrier,))]


def require_idle_carrier(db, carrier, path):
    ""
    busy = open_runs(db, carrier)
    if busy:
        raise Refused(CARRIER_BUSY, f"Carrier {carrier} has a run that has not ended: {busy[0]}",
                      path)


def _issued_proposal(db, cid):
    ""



    cp = db.execute("SELECT * FROM checkpoint WHERE id=?", (cid,)).fetchone()
    if cp is None:
        return None, None, None
    body = event_body(db, db.execute("SELECT body FROM event WHERE seq=?",
                                     (cp["issued_seq"],)).fetchone()[0])
    # Terminal outputs delivered for interval review are evidence only.
    # A writes list in them never authorizes a write for the review checkpoint.
    if "wrapper" in body and assembly.interval_for(db, cp["task_id"], body["wrapper"]) is not None:
        return cp, body, None
    lists = [v["writes"] for v in (body.get("inputs") or {}).values()
             if isinstance(v, dict) and isinstance(v.get("writes"), list)]
    return cp, body, (lists[0] if len(lists) == 1 else None)


def issued_writes(db, cid):
    cp, _, writes = _issued_proposal(db, cid)
    return cp, writes


def _write_path(e, fill):
    ""



    if fill or "write_path" in e["body"]:
        _claim(e, fill, "write_path", 1)
        return True
    return False


def _check_for(db, e, ctx, fill, task, path, new):
    ""




    b = e["body"]
    if not _write_path(e, fill):
        if "for" in b:
            raise ValueError("`for` is recorded only under the write path")
        return None
    busy = open_runs(db, task["id"])
    if "for" not in b:
        if busy:
            raise Refused(CARRIER_BUSY, f"Task {task['id']} carries a run that has not ended "
                          f"({busy[0]}); write with `for` naming its open write checkpoint, "
                          "or after it ends", "params/for")
        return None
    f = b["for"]
    if not isinstance(f, dict) or set(f) != {"task", "checkpoint"} \
            or not all(isinstance(f[k], str) for k in f):
        raise ValueError("`for` is {task, checkpoint}")
    cp, issued, writes = _issued_proposal(db, f["checkpoint"])
    why = None
    if cp is None or cp["task_id"] != f["task"] or cp["state"] != "open":
        why = "no open checkpoint of that task"
    elif (db.execute("SELECT carrier FROM task_carrier WHERE task=?", (f["task"],)).fetchone()
          or [None])[0] != task["id"]:
        why = f"the run {f['task']} does not carry {task['id']}"
    elif (_evidence(db, f["task"]) or {"paused": None})["paused"] is not None:

        why = f"the run {f['task']} is paused after a failure; only a retry continues it"
    elif writes is None:
        why = "the checkpoint was issued with no single write list"
    else:
        try:
            content = None if new is None else loads(new)
        except ValueError:
            content = ()
        if not any(isinstance(w, dict) and w.get("path") == path and "content" in w
                   and content != () and canonical_bytes(w["content"]) == canonical_bytes(content)
                   for w in writes):
            why = f"{path} with this content is not in the issued write list"
    if why is not None:
        raise Refused(NOT_PROPOSED, f"Write not proposed: {why}", "params/for")
    upgrade_writes.check(db, ctx, e, fill, cp, issued, writes, path, content)
    return f["checkpoint"]


def check_series_fields(b):
    if "series_id" in b and (type(b["series_id"]) is not str or not 1 <= len(b["series_id"]) <= 200):
        raise Malformed("params/series_id", "Expected a series id")
    if "name" in b and (type(b["name"]) is not str or not 1 <= len(b["name"]) <= 200):
        raise Malformed("params/name", "Expected a name of 1..200 characters")
    if "description" in b and type(b["description"]) is not str:
        raise Malformed("params/description", "Expected text")


def _series(db, series_id):
    row = db.execute("SELECT * FROM assembly_series WHERE series_id=?", (series_id,)).fetchone()
    if not row:
        raise Refused("unknown_series", f"No series {series_id}", "params/series_id")
    return row


def _series_changed(db, e, ctx, fill):
    b = e["body"]
    check_series_fields(b)
    if ("series_id" not in b or set(b) - {"series_id", "name", "description"}
            or e["subject"] != "series:" + b["series_id"] or e["task_id"] != e["subject"]):
        raise ValueError("Invalid series event")
    if not {"name", "description"}.intersection(b):
        raise Malformed("params/update_series", "Supply a name or description")
    row = _series(db, b["series_id"])
    db.execute("UPDATE assembly_series SET name=?, description=? WHERE series_id=?",
               (b.get("name", row["name"]), b.get("description", row["description"]), b["series_id"]))


def _assembly_recorded(db, e, ctx, fill):
    b = e["body"]
    pub = library.current(db)
    if (not pub or "parameters" not in b or set(b) - {
            "snapshot", "value", "process", "parameters", "methods", "cases", "publication",
            "name", "description", "series_id"}
            or e["subject"] != "assembly:" + b["snapshot"] or e["task_id"] != e["subject"]):
        raise ValueError("Invalid assembly event")
    _claim(e, fill, "publication", pub["commit_oid"])
    check_series_fields(b)
    if "name" in b:
        _claim(e, fill, "series_id", f"s{e['seq']}-{e['prev_hash'][:12]}")
        db.execute("INSERT INTO assembly_series VALUES (?,?,?,?)",
                   (b["series_id"], b["name"], b.get("description", ""), e["seq"]))
    elif "description" in b:
        raise Malformed("params/description", "Supply a name to create a series")
    elif "series_id" in b:
        _series(db, b["series_id"])
    if "series_id" in b:
        db.execute("INSERT OR IGNORE INTO assembly_version VALUES (?,?,?)",
                   (b["series_id"], b["snapshot"], e["seq"]))
    pinned = assembly.register(db, ctx, e, pub["tree"], fill)
    from . import task_requirements
    task_requirements.bind(db, e, fill, pinned)


def check_methods(methods):
    if not isinstance(methods, dict) or any(
            not isinstance(m, dict) or set(m) != METHOD_FIELDS for m in methods.values()):
        raise ValueError("Invalid pinned methods")


def _task_created(db, e, ctx, fill):
    b = e["body"]
    if set(b) - {"label", "process", "inputs", "index", "methods", "artifacts", "publication",
                 "tree", "wrappers", "carrier", "write_path", "snapshot", "value", "upgrade_writers",
                 "parameters", "cases", "run_form", "requirement", "verified", "parallel",
                 "permission_binding", "requirements_seq"}:
        raise ValueError("Unexpected task field")

    form = b.get("process") is not None and _run_form(e, fill)
    if "run_form" in b and not form:
        raise ValueError("Only a process task records run_form")

    confirmed = b.get("process") is not None and _run_requirement(e, fill)
    if confirmed and "word_refs" in b["requirement"]:
        word_records.check_refs(db, b["requirement"]["word_refs"], "params/requirement/word_refs")
    if ("requirement" in b or "verified" in b) and not confirmed:
        raise ValueError("Only a process task records a requirement and its evidence")
    if confirmed and "snapshot" not in b:
        raise ValueError("A run with a requirement is started from an execution version")

    if e["subject"] != task_id(e["seq"], e["prev_hash"]):
        raise ValueError("A task's id is given by the system from its creation event")
    if e["subject"] != e["task_id"]:
        raise ValueError("A task is its own subject")
    if "label" in b and not isinstance(b["label"], str):
        raise ValueError("A task label is a text")
    pub = library.current(db)
    if pub is None:
        oid, raw = library.empty_tree()
        library.store_objects(db, {oid: raw})
        ctx.objects[oid] = raw
        commit, tree, seq = None, oid, None
    else:
        commit, tree, seq = pub["commit_oid"], pub["tree"], pub["seq"]

    _claim(e, fill, "publication", commit)
    _claim(e, fill, "tree", tree)
    inputs = b.get("inputs", {})
    if not isinstance(inputs, dict):
        raise ValueError("Task inputs must be an object")
    position = None
    snap = None
    if "snapshot" in b:
        snap = assembly.register(db, ctx, e, tree, fill)
        ctx.cache_snapshot(b["snapshot"], snap)
        member_ports.started(snap, inputs)
    elif fill and b.get("process") is not None:
        raise ValueError("A new process task requires a snapshot")
    from . import task_requirements
    task_requirements.bind(db, e, fill, snap)
    if b.get("process") is not None:
        obj = snap["members"][b["process"]]["file"] if snap else ctx.process(db, tree, b["process"])
        if not snap and any(fork_join.tool_rules(step) for step in obj.get("steps", [])
                            if isinstance(step, dict)):
            raise ValueError("Tool runs require a pinned execution version")
        position = _position(obj, ROUTE_START)
    carrier = b.get("carrier")
    upgrade_writes.bind(b, snap, ctx, fill)
    from . import command_access
    command_access.bind(db, e, ctx, fill, tree, snap)
    if snap and any("interval" in gate for sites in snap["gates"].values()
                    for sides in sites.values() for gates in sides.values() for gate in gates):
        if not form:
            raise ValueError("An interval requires a bound run form")
        if carrier is not None and not declares_review(obj["definition"]):
            raise Refused(REVIEW_REQUIRED, "An interval with a carrier requires the entry's "
                          "gate_policy.publication_review", "read/carrier")
    if carrier is not None:
        if not isinstance(carrier, dict) or not isinstance(carrier.get("task"), str):
            raise ValueError("A carrier names a task")
        if _write_path(e, fill):
            require_idle_carrier(db, carrier["task"], "read/carrier")
        db.execute("INSERT INTO task_carrier VALUES (?,?)", (e["subject"], carrier["task"]))
    stored = _record(db, e, ctx, fill, (snap or {}).get("parameters", ()))
    db.execute("INSERT INTO task VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,?)",
               (e["subject"], b.get("process"), commit, seq, tree, b.get("index"),
                canonical_bytes(stored).decode(), "running" if position else "library",
                position, None, e["seq"], b.get("label")))
    if b.get("process") is None:
        # A library task can be abandoned, but never runs or waits. Rollback
        # restores the count by replaying the same starts as the task projection.
        updated = db.execute("UPDATE library_task_count SET total = total + 1 WHERE id = 1")
        if updated.rowcount != 1:
            raise sqlite3.IntegrityError("Missing derived library task count")


    methods = b.get("methods") or {}
    if snap is None:
        check_methods(methods)
    new = sorted({m["digest"] for m in methods.values() if m["language"] != native.LANGUAGE
                  and not db.execute("SELECT 1 FROM artifact WHERE digest=?", (m["digest"],)).fetchone()})
    carried = b.get("artifacts") or {}
    if not isinstance(carried, dict) or sorted(carried) != new:
        raise ValueError("A task carries exactly the pinned contents not stored before")
    for d, content in carried.items():
        if not isinstance(content, str) or hashlib.sha256(content.encode()).hexdigest() != d:
            raise ValueError(f"Pinned content {d} is not its own digest")
        db.execute("INSERT INTO artifact VALUES (?,?)", (d, content))
    for rule, m in methods.items():
        db.execute("INSERT INTO task_method VALUES (?,?,?,?,?,?)",
                   (e["subject"], rule, m["digest"], m["language"], m["entry"], m["interpreter"]))
    if snap is not None:
        assembly.install_gates(db, e["subject"], snap)
    elif "wrappers" in b:
        _wrappers(db, ctx, e["subject"], tree, b.get("process"), b["wrappers"])
    if form:

        entry = snap["members"][b["process"]]["file"] if snap else obj
        declared = declares_review(entry.get("definition", {}))
        db.execute("INSERT INTO run_form VALUES (?,?)", (e["subject"], int(declared)))
    if confirmed:



        bound = b["requirement"].get("snapshot")
        if bound is None:
            raise ValueError("A recorded requirement names the execution version started")
        if bound != b["snapshot"]:
            if fill:
                raise Refused(REQUIREMENT_CONFLICT, f"The requirement was confirmed for {bound}, "
                              f"not {b['snapshot']}", "params/requirement/snapshot")
            raise ValueError("The recorded requirement names another execution version")
        verified = creation_verified(db, snap)
        _claim_recorded(e, fill, "verified", verified)
        unverified = sorted(p for p, m in snap["members"].items()
                            if m.get("method") is not None and verified.get(p) is None)
        db.execute("INSERT INTO run_evidence VALUES (?,?,?,?,?,NULL,NULL,NULL,NULL,NULL,NULL,NULL)",
                   (e["subject"], b["snapshot"], e["seq"], canonical_bytes(verified).decode(),
                    canonical_bytes(unverified).decode()))

    fork_join.created(db, e, fill, snap, confirmed)
    if position is not None:
        _set_gate(db, e["subject"], b["process"], "", "before", position)


def _checkpoint_issued(db, e, ctx, fill):
    task = _task(db, e["task_id"])
    if task["state"] != "running" or task["process"] is None:
        raise Refused(TASK_NOT_RUNNING, "Task is not running", "task_id")
    if db.execute("SELECT 1 FROM checkpoint WHERE task_id=? AND state='open'",
                  (task["id"],)).fetchone():
        raise ValueError("Task already has an open checkpoint")
    at = here(db, task)
    gate = _gate(db, task["id"])
    if "wrapper" in e["body"] or gate:
        return _wrapper_issued(db, e, ctx, fill, task, gate, at["frame"])
    if e["step"] != at["position"]:
        raise ValueError("Step is not next")
    obj = ctx.definition(db, task, at["process"])
    step = _steps(obj).get(e["step"])
    if step is None:
        raise ValueError(f"No step {e['step']} in the pinned process")
    called = invocation(step)
    holder = CALL if called else HOLDERS.get(step.get("role"))
    if holder is None:
        raise Refused(UNKNOWN_ROLE, f"Step {e['step']} has no role the executor can dispatch",
                      step_address(at["process"], e["step"]))
    cid = e["body"].get("checkpoint")
    if type(cid) is not str or not cid or set(e["body"]) - {"checkpoint", "holder", "inputs",
                                                             "frame", "call", "depth", "redo",
                                                             "task_requirements", "loads"}:
        raise ValueError("Invalid checkpoint id")
    _frame_claim(e, fill, at["frame"])
    _claim(e, fill, "holder", holder)
    if holder == "system" and isinstance(step.get("rule"), str):
        _claim_recorded(e, fill, "loads", ctx.loads(db, task, at["process"], obj, step["rule"]))
    elif "loads" in e["body"]:
        raise ValueError("Only a system step that binds a rule records its loads")
    work = None
    redo = None
    if marked(db, task["id"]) is not None:
        work = next_work(db, task["id"], at["frame"], e["step"])
        if not at["frame"] and not work[1]:
            redo = interval_review.redo(db, task["id"], work[0])
    interval_review.claim(e, fill, "redo", redo)
    pair_kind = None if at["frame"] else fork_join.role(db, task["id"], e["step"])
    if pair_kind is None:
        inputs = step_inputs(db, task, step, obj, at=at, origins=e["origins"],
                             record=_record_reader(db, ctx, e, task, fill))
    else:
        inputs = fork_join.runtime_inputs(
            db, ctx, task, e, step, pair_kind,
            step_inputs(db, task, fork_join.ordinary(step), obj, at=at, origins=e["origins"]))
        if "version" in step["parallel"] and "inputs" in e["body"] and (
                canonical_bytes(e["body"]["inputs"]) != canonical_bytes(inputs)):
            raise ValueError("Tool control inputs differ from the issued values")
    _claim(e, fill, "inputs", inputs)
    from . import task_requirements
    reqs = (task_requirements.select(db, task["id"], at["process"], e["step"])
            if not called and pair_kind is None
            and holder == "agent"
            else [])
    interval_review.claim(e, fill, "task_requirements", reqs or None)
    stored = _record(db, e, ctx, fill, member_ports.held(obj, step, "inputs"))
    if called:
        depth = at["depth"] + 1
        if depth > (most := call_bound(db, task["id"])):
            raise ValueError(f"A call deeper than {most} invocations")
        _paused_check(_evidence(db, task["id"]))
        _claim(e, fill, "call", called)
        _claim(e, fill, "depth", depth)
        sub = ctx.definition(db, task, called)
        db.execute("INSERT INTO checkpoint (id, task_id, step, execution, holder, state, "
                   "issued_seq, closed_seq, frame) VALUES (?,?,?,?,?,'calling',?,NULL,?)",
                   (cid, task["id"], e["step"], e["execution"], holder, e["seq"], at["frame"]))
        if work is not None:
            _issue_work(db, task["id"], at["frame"], e["step"], cid, e["execution"], e["seq"], work)
        first = _position(sub, ROUTE_START)
        db.execute("INSERT INTO frame VALUES (?,?,?,?,?,?,?,?,'running',NULL)",
                   (task["id"], e["execution"], at["frame"], called,
                    canonical_bytes(stored).decode(), e["seq"], depth,
                    first))
        _set_gate(db, task["id"], called, e["execution"], "before", first)
        return
    if "call" in e["body"] or "depth" in e["body"]:
        raise ValueError("Only a call step's checkpoint names a call")
    db.execute("INSERT INTO checkpoint (id, task_id, step, execution, holder, state, "
               "issued_seq, closed_seq, frame) VALUES (?,?,?,?,?,'open',?,NULL,?)",
               (cid, task["id"], e["step"], e["execution"], holder, e["seq"], at["frame"]))
    if work is not None:
        _issue_work(db, task["id"], at["frame"], e["step"], cid, e["execution"], e["seq"], work)
    db.execute("UPDATE task SET state=? WHERE id=?",
               ("running" if holder == "system" else "waiting", task["id"]))


def _frame_claim(e, fill, frame):
    ""

    if frame:
        _claim(e, fill, "frame", frame)
    elif "frame" in e["body"]:
        raise ValueError("An event of the top process names no frame")


def _move(db, task, frame, to):
    """The position after a step of invocation `frame` ('' the top)."""
    if frame:
        db.execute("UPDATE frame SET position=? WHERE task=? AND id=?", (to, task["id"], frame))
        db.execute("UPDATE task SET state='running' WHERE id=?", (task["id"],))
    else:
        db.execute("UPDATE task SET position=?, state='running' WHERE id=?", (to, task["id"]))


def _call_return(db, e, ctx, fill, task, call):
    ""


    f = db.execute("SELECT * FROM frame WHERE task=? AND id=?",
                   (task["id"], call["execution"])).fetchone()
    at = here(db, task)
    b = e["body"]
    if _gate(db, task["id"]) or f is None or at["frame"] != f["id"] or e["step"] != call["step"] \
            or e["execution"] != call["execution"]:
        raise Refused(NO_OPEN_CHECKPOINT, "No matching open checkpoint", "checkpoint")
    if e["by_hand"] or e["actor"] != "system":
        raise Refused(SYSTEM_OUTPUT_BY_HAND,
                      f"Checkpoint {call['id']} is a call step's: its output is the executor's",
                      "checkpoint")
    pos = f["position"]
    if not (pos == ROUTE_END or pos.startswith(EXIT_PREFIX)):
        raise ValueError("The invocation is not at an exit")
    if set(b) - {"checkpoint", "outputs", "to", "frame"}:
        raise ValueError("Invalid step output")
    sub = ctx.definition(db, task, f["process"])
    d = sub["definition"]
    ports = [dict(p, required=False) for p in d.get("outputs") or [] if isinstance(p, dict)]
    srcs = d.get("output_sources") if isinstance(d.get("output_sources"), dict) else {}
    outs = {"exit": pos if pos == ROUTE_END else pos[len(EXIT_PREFIX):]}
    outs.update(step_inputs(db, task, {"id": "exit", "inputs": ports, "sources": srcs}, sub,
                            at=at, origins=e["origins"]))
    _frame_claim(e, fill, call["frame"])
    _claim(e, fill, "outputs", outs)
    parent = here_of(db, task, call["frame"])
    obj = ctx.definition(db, task, parent["process"])
    step = _steps(obj)[e["step"]]
    try:
        check_output(step.get("outputs", []), outs)
    except ValueError as exc:
        raise Refused(OUTPUTS_NOT_DECLARED, str(exc), "outputs") from None
    try:
        route = choose_route(obj["definition"].get("routes", []), e["step"], outs)
    except ValueError as exc:
        raise Refused(NO_ROUTE, str(exc), "outputs") from None
    _claim(e, fill, "to", _position(obj, route["to"]))
    db.execute("UPDATE frame SET state='returned', exit=? WHERE task=? AND id=?",
               (outs["exit"], task["id"], f["id"]))
    db.execute("UPDATE checkpoint SET state='closed', closed_seq=? WHERE id=?",
               (e["seq"], call["id"]))
    _value(db, task, call["frame"], e["step"], e["seq"],
           _record(db, e, ctx, fill, member_ports.held(obj, step, "outputs")))
    _move(db, task, call["frame"], b["to"])
    _advance_gates(db, task, parent, e["step"], b["to"])


def here_of(db, task, frame):
    """`here` of invocation `frame` ('' the top process)."""
    if not frame:
        return {"frame": "", "process": task["process"], "position": task["position"],
                "inputs": task["inputs"], "inputs_seq": task["created_seq"], "depth": 0}
    f = db.execute("SELECT * FROM frame WHERE task=? AND id=?", (task["id"], frame)).fetchone()
    return {"frame": f["id"], "process": f["process"], "position": f["position"],
            "inputs": f["inputs"], "inputs_seq": f["inputs_seq"], "depth": f["depth"]}


def _value(db, task, frame, step, seq, outputs):
    db.execute("""INSERT INTO step_value (task_id, step, seq, outputs, frame) VALUES (?,?,?,?,?)
                  ON CONFLICT(task_id, frame, step)
                  DO UPDATE SET seq=excluded.seq, outputs=excluded.outputs""",
               (task["id"], step, seq, canonical_bytes(outputs).decode(), frame))


def pinned_method(db, task_id, rule):
    return db.execute("SELECT * FROM task_method WHERE task=? AND rule=?",
                      (task_id, rule)).fetchone()


def _step_output(db, e, ctx, fill):
    task = _task(db, e["task_id"])
    b = e["body"]
    if isinstance(b.get("checkpoint"), str):
        call = db.execute("SELECT * FROM checkpoint WHERE task_id=? AND id=? AND state='calling'",
                          (task["id"], b["checkpoint"])).fetchone()
        if call is not None:
            return _call_return(db, e, ctx, fill, task, call)
    cp = db.execute("SELECT * FROM checkpoint WHERE task_id=? AND state='open'",
                    (task["id"],)).fetchone()
    if (cp is None or cp["id"] != b.get("checkpoint")) and checkpoint_existed(
            db, task["id"], b.get("checkpoint"), e["seq"] - 1):

        raise StaleWrite(f"Checkpoint {b.get('checkpoint')} of {task['id']} is no longer open")
    if (cp is None or cp["id"] != b.get("checkpoint") or cp["step"] != e["step"]
            or cp["execution"] != e["execution"]):
        raise Refused(NO_OPEN_CHECKPOINT, "No matching open checkpoint", "checkpoint")
    holder = cp["holder"]
    placement = db.execute("SELECT w.* FROM wrapper_checkpoint c JOIN task_wrapper w "
                           "ON w.task=c.task AND w.n=c.n WHERE c.id=?", (cp["id"],)).fetchone()
    if placement is not None:
        return _wrapper_output(db, e, ctx, fill, task, cp, placement)


    if holder == "system" and (e["by_hand"] or e["actor"] != "system"):
        raise Refused(SYSTEM_OUTPUT_BY_HAND,
                      f"Checkpoint {cp['id']} is a system step's: its output is the executor's",
                      "checkpoint")
    if holder != "system" and (not e["by_hand"] or not e["actor"].startswith(holder + ":")):
        raise Refused(NOT_HOLDER, f"Actor {e['actor']} does not hold this checkpoint", "actor")
    if "reads" in b:
        if holder == "system":
            raise ValueError("A system step's reads are derived, not listed")
        check_step_reads(b["reads"])
    if set(b) - {"checkpoint", "outputs", "to", "method", "frame", "issue", "reads"} \
            or not isinstance(b.get("outputs"), dict):
        raise ValueError("Invalid step output")
    _frame_claim(e, fill, cp["frame"])
    at = here_of(db, task, cp["frame"])
    obj = ctx.definition(db, task, at["process"])
    step = _steps(obj)[e["step"]]
    pair_kind = None if cp["frame"] else fork_join.role(db, task["id"], e["step"])
    if pair_kind is None and "issue" in b:
        raise ValueError("Only a fork output issues branches")
    ev = None
    if holder == "system":

        m = pinned_method(db, task["id"], step.get("rule"))
        if m is None:
            raise ValueError(f"No pinned method for {step.get('rule')}")
        _claim(e, fill, "method", m["digest"])
        ev = _evidence(db, task["id"])
        _paused_check(ev)
    elif "method" in b:
        raise ValueError("Only a system step output names a method")
    else:
        _paused_check(_evidence(db, task["id"]))
    try:
        check_output(step.get("outputs", []), b["outputs"])
    except ValueError as exc:
        raise Refused(OUTPUTS_NOT_DECLARED, str(exc), "outputs") from None
    try:
        route = choose_route(obj["definition"].get("routes", []), e["step"], b["outputs"])
    except ValueError as exc:
        raise Refused(NO_ROUTE, str(exc), "outputs") from None
    _claim(e, fill, "to", _position(obj, route["to"]))
    db.execute("UPDATE checkpoint SET state='closed', closed_seq=? WHERE id=?", (e["seq"], cp["id"]))
    _value(db, task, cp["frame"], e["step"], e["seq"],
           _record(db, e, ctx, fill, member_ports.held(obj, step, "outputs")))
    _move(db, task, cp["frame"], b["to"])
    _advance_gates(db, task, at, e["step"], b["to"])
    if pair_kind is not None:
        issued_inputs = None
        if pair_kind == "fork" or "version" in step["parallel"]:
            issued_inputs = event_body(db, db.execute(
                "SELECT body FROM event WHERE seq=?", (cp["issued_seq"],)).fetchone()[0])["inputs"]
        fork_join.output(db, e, fill, task, cp, step, pair_kind, issued_inputs)
    if ev is not None and ev["unverified_seq"] is None and ev["unverified"] != "[]" \
            and step.get("rule") in loads(ev["unverified"]):

        db.execute("UPDATE run_evidence SET unverified_seq=?, unverified_rule=? WHERE task=?",
                   (e["seq"], step["rule"], task["id"]))


def _advance_gates(db, task, at, step, to):
    site = task["id"], at["process"], at["frame"]
    if not _set_gate(db, *site, "after", step):
        _set_gate(db, *site, "before", to)


def _wrappers(db, ctx, task, tree, process, placements):
    ""





    if process is None or type(placements) is not list:
        raise Refused(BAD_WRAPPER, "Wrappers are a list placed on a process task", "params/wrappers")
    steps = _steps(ctx.process(db, tree, process))
    names = {}
    for n, p in enumerate(placements):
        where = f"params/wrappers/{n}"
        if type(p) is not dict or set(p) != {"wrapper", "process", "step", "at", "holder"} \
                or not all(type(v) is str for v in p.values()):
            raise Refused(BAD_WRAPPER, "A placement is {wrapper, process, step, at, holder}", where)
        if p["wrapper"] not in WRAPPERS:
            raise Refused(BAD_WRAPPER, f"Unknown wrapper {p['wrapper']}", where)
        kind = WRAPPERS[p["wrapper"]][0]
        if p["step"] not in steps or p["at"] not in ("before", "after"):
            raise Refused(BAD_WRAPPER, f"No step {p['step']} {p['at']} which to place it", where)
        if not p["holder"].startswith(kind + ":") or len(p["holder"]) <= len(kind) + 1:
            raise Refused(BAD_WRAPPER, f"{p['wrapper']} is held by a {kind}", where)
        try:
            entry = _wrapper_step(db, ctx, tree, p["process"])
        except gitlib.ObjectError:
            raise
        except ValueError as exc:
            raise Refused(BAD_WRAPPER, f"{p['process']}: {exc}", where) from None
        if HOLDERS.get(entry.get("role")) != kind or "decision" not in {
                o.get("name") for o in entry.get("outputs", []) if isinstance(o, dict)}:
            raise Refused(BAD_WRAPPER, f"The entry step of {p['process']} is not a {kind} step "
                          "with a decision output", where)
        names.setdefault(p["wrapper"], set()).add(p["holder"])
        db.execute("INSERT INTO task_wrapper VALUES (?,?,?,?,?,?,?)",
                   (task, n, p["wrapper"], p["process"], p["step"], p["at"], p["holder"]))
    holders = [h for w in ("independent_review", "supervision", "person_review")
               for h in names.get(w, ())]
    if len(holders) != len(set(holders)):
        raise Refused(BAD_WRAPPER, "The three wrappers are held by three different names",
                      "params/wrappers")


def _wrapper_step(db, ctx, tree, process):
    obj = ctx.process(db, tree, process)
    return _steps(obj)[_position(obj, ROUTE_START)]


def _gate(db, task):
    r = db.execute("SELECT gate FROM task_gate WHERE task=?", (task,)).fetchone()
    return None if r is None else loads(r[0])


def _set_gate(db, task, process, frame, at, step):
    """Use the task's pin to choose the same gate source on append and replay."""
    if db.execute("SELECT 1 FROM task_snapshot WHERE task=?", (task,)).fetchone():
        row = db.execute("SELECT pending FROM gate_plan WHERE task=? AND process=? AND step=? "
                         "AND at=? AND top=?", (task, process, step, at, not frame)).fetchone()
        pending = loads(row[0]) if row else []
    elif frame:
        return False
    else:
        order = {kind: i for i, kind in enumerate(WRAPPERS)}
        rows = db.execute("SELECT n, wrapper FROM task_wrapper WHERE task=? AND step=? AND at=?",
                          (task, step, at))
        pending = [n for n, _ in sorted(rows, key=lambda r: (order[r[1]], r[0]))]
    if not pending:
        db.execute("DELETE FROM task_gate WHERE task=?", (task,))
        return False
    gate = {"at": at, "step": step, "pending": pending}
    if frame:
        gate["frame"] = frame
    db.execute("INSERT OR REPLACE INTO task_gate VALUES (?,?)",
               (task, canonical_bytes(gate).decode()))
    return True


def _wrapper_issued(db, e, ctx, fill, task, gate, frame):
    ""

    if not gate or e["body"].get("wrapper") != gate["pending"][0] or e["step"] != gate["step"]:
        raise ValueError("A wrapper checkpoint is the next pending placement")
    if gate.get("frame", "") != frame:
        raise ValueError("Wrong gate invocation")
    _frame_claim(e, fill, frame)
    p = db.execute("SELECT * FROM task_wrapper WHERE task=? AND n=?",
                   (task["id"], gate["pending"][0])).fetchone()
    cid = e["body"].get("checkpoint")
    if type(cid) is not str or not cid or set(e["body"]) - {"checkpoint", "wrapper", "holder",
                                                             "inputs", "frame", "seen",
                                                             "task_requirements"}:
        raise ValueError("Invalid checkpoint id")
    inputs = {"wrapper": p["wrapper"], "step": p["step"], "at": p["at"]}
    if p["at"] == "after":
        row = db.execute("SELECT outputs FROM step_value WHERE task_id=? AND frame=? "
                         "AND step=?", (task["id"], frame, p["step"])).fetchone()
        inputs["outputs"] = step_values.resolve(db, loads(row[0])) if row else None
    interval = (assembly.interval_for(db, task["id"], p["n"])
                if p["wrapper"] == "independent_review" else None)
    current = None
    if interval:
        if frame:
            raise ValueError("An interval must be reviewed in the entry invocation")
        interval_review.claim(e, fill, "wrapper", p["n"])
        current = interval_review.current(db, task["id"], interval, inputs)
    _claim(e, fill, "holder", p["holder"])
    if interval:
        interval_review.claim(e, fill, "inputs", inputs)
    else:
        _claim(e, fill, "inputs", inputs)
    form = marked(db, task["id"])
    if form is not None:

        key = _gate_key(db, task["id"], frame, p)
        returns = _returns(db, task["id"], p["n"], key)
        seen = seen_record(db, task["id"], frame, p, key, returns + 1, current)
        if interval:
            seen.update(interval=interval, current=current)
            interval_review.claim(e, fill, "seen", seen)
        else:
            _claim(e, fill, "seen", seen)
        authors = sorted(set(seen["writers"]) | set(seen["actors"]))
        if form["declared"] and not frame and p["at"] == "after" \
                and _ends_here(here_of(db, task, frame)["position"]):




            authors = run_authors(db, task["id"])
        db.execute("INSERT INTO review VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,NULL,NULL,?)",
                   (cid, task["id"], p["n"], p["wrapper"], frame, p["step"], p["at"], key,
                    e["seq"], seen["head"], canonical_bytes(authors).decode(), returns))
    elif "seen" in e["body"]:
        raise ValueError("Only a gate on a run with the bound review form records what it saw")
    from . import task_requirements
    reqs = task_requirements.select(db, task["id"], here_of(db, task, frame)["process"],
                                    p["step"], at=p["at"], interval=interval)
    if form is not None and (interval or p["at"] == "after"):
        reqs = task_requirements.received(db, task["id"], seen["covered"], reqs)
    interval_review.claim(e, fill, "task_requirements", reqs or None)
    _record(db, e, ctx, fill)
    db.execute("INSERT INTO checkpoint (id, task_id, step, execution, holder, state, "
               "issued_seq, closed_seq, frame) VALUES (?,?,?,?,?,'open',?,NULL,?)",
               (cid, task["id"], e["step"], e["execution"], p["holder"].partition(":")[0],
                e["seq"], frame))
    db.execute("INSERT INTO wrapper_checkpoint VALUES (?,?,?)", (cid, task["id"], p["n"]))
    db.execute("UPDATE task SET state='waiting' WHERE id=?", (task["id"],))


def _wrapper_output(db, e, ctx, fill, task, cp, p):
    ""




    b = e["body"]
    if not e["by_hand"] or e["actor"] != p["holder"]:
        raise Refused(NOT_HOLDER, f"Placement {p['wrapper']} at {p['step']} is held by "
                      f"{p['holder']}, not {e['actor']}", "actor")
    if set(b) - {"checkpoint", "outputs", "to", "frame", "redirect"} or not isinstance(
            b.get("outputs"), dict):
        raise ValueError("Invalid step output")
    frame = cp["frame"]
    _frame_claim(e, fill, frame)
    at = here_of(db, task, frame)
    obj = ctx.definition(db, task, p["process"])
    entry = _steps(obj)[_position(obj, ROUTE_START)]
    try:
        check_output(entry.get("outputs", []), b["outputs"])
    except ValueError as exc:
        raise Refused(OUTPUTS_NOT_DECLARED, str(exc), "outputs") from None
    decision = b["outputs"].get("decision")
    if decision not in WRAPPERS[p["wrapper"]][1]:
        raise Refused(BAD_DECISION, f"{p['wrapper']} decides one of "
                      f"{', '.join(WRAPPERS[p['wrapper']][1])}, not {decision!r}", "outputs")
    if p["wrapper"] == "independent_review" and p["at"] == "after":
        done = db.execute("SELECT actor FROM event WHERE seq=(SELECT seq FROM step_value "
                          "WHERE task_id=? AND frame=? AND step=?)",
                          (task["id"], frame, p["step"])).fetchone()
        if done is not None and done[0] == e["actor"]:
            raise Refused(REVIEWER_IS_ACTOR, f"{e['actor']} gave the outputs of {p['step']}",
                          "actor")
    bound = db.execute("SELECT * FROM review WHERE checkpoint=?", (cp["id"],)).fetchone()
    if bound is not None and p["wrapper"] == "independent_review" \
            and e["actor"] in loads(bound["authors"]):


        raise Refused(REVIEWER_IS_ACTOR, f"{e['actor']} wrote or handed back work under "
                      f"{bound['key']} that this review covers", "actor")
    gate = _gate(db, task["id"])
    if not gate or gate.get("frame", "") != frame or gate["pending"][0] != p["n"]:
        raise ValueError("Decision does not match the active gate")
    interval = (assembly.interval_for(db, task["id"], p["n"])
                if p["wrapper"] == "independent_review" else None)
    redirect = None
    if interval:
        carrier = _carrier_of(db, task["id"])
        head = None if carrier is None else carrier_head(db, carrier)[0]
        seen = interval_review.issued(db, task["id"], bound, interval, head)
        if decision == "return":
            redirect = interval_review.redirect(db, task["id"], e, seen)
    interval_review.claim(e, fill, "redirect", redirect)
    returns = None
    if decision == "accept":
        to, rest = at["position"], gate["pending"][1:]
    elif decision == "stop":
        to, rest = EXIT_PREFIX + STOPPED, []
    else:
        to = b["outputs"].get("step", p["step"]) if p["wrapper"] == "independent_review" \
            else p["step"]
        if redirect:
            to = redirect["target"]
        if p["n"] < 0 and to != p["step"]:
            raise Refused(BAD_DECISION, "A declared gate returns to its wrapped step", "outputs")
        if not isinstance(to, str) or to not in _steps(ctx.definition(db, task, at["process"])):
            raise Refused(BAD_DECISION, f"Return to {to!r}: not a step of the process", "outputs")
        if fill and not frame and fork_join.role(db, task["id"], to) == "join":




            raise Refused(BAD_DECISION, f"Return to {to!r}: the join of the run's fork/join "
                          "pair is closed; return to an ordinary step", "outputs")
        rest = []
        if bound is not None:


            returns = _returns(db, task["id"], p["n"], bound["key"]) + 1
            if returns >= MAX_RETURNS:
                to = EXIT_PREFIX + NONCONVERGENT
            elif redirect and redirect["unsafe_writes"]:
                to = EXIT_PREFIX + STOPPED
    _claim(e, fill, "to", to)
    _record(db, e, ctx, fill)
    db.execute("UPDATE checkpoint SET state='closed', closed_seq=? WHERE id=?", (e["seq"], cp["id"]))
    if bound is not None:
        carrier = _carrier_of(db, task["id"])
        db.execute("UPDATE review SET decision=?, decided_seq=?, decided_head=?, returns=? "
                   "WHERE checkpoint=?",
                   (decision, e["seq"], None if carrier is None else carrier_head(db, carrier)[0],
                    bound["returns"] if returns is None else returns, cp["id"]))
        if redirect:
            interval_review.invalidate(db, task["id"], redirect, to == redirect["target"])
        elif decision == "return" and to != EXIT_PREFIX + NONCONVERGENT:
            # the wrapped step's next execution in this invocation is this work redone
            db.execute("INSERT OR REPLACE INTO work_redo VALUES (?,?,?,?)",
                       (task["id"], frame, p["step"], bound["key"]))
    if to == EXIT_PREFIX + NONCONVERGENT or (redirect and redirect["unsafe_writes"]):
        decision = "stop"       # end where it stands, as a stop does; the exit differs
    if decision == "stop":
        ev = _evidence(db, task["id"])
        if ev is not None:
            kind = to[len(EXIT_PREFIX):]
            what = ("stopped the run" if kind == STOPPED
                    else "returned the same work a third time")
            if redirect and redirect["unsafe_writes"]:
                what += f"; cannot redo committed writes {redirect['unsafe_writes']}"
            _exception(db, ev, e["seq"], task["id"], kind, frame, p["step"], cp["id"],
                       None if bound is None else bound["key"],
                       f"{p['wrapper']} {what} at {p['step']} ({p['at']}), "
                       f"decided by {e['actor']}")
            db.execute("UPDATE run_evidence SET stop=? WHERE task=?", (kind, task["id"]))
    if decision == "stop" and frame:
        db.execute("UPDATE checkpoint SET state='closed', closed_seq=? WHERE task_id=? "
                   "AND state='calling'", (e["seq"], task["id"]))
        db.execute("UPDATE frame SET state='returned', exit=? WHERE task=? AND state='running'",
                   (to[len(EXIT_PREFIX):], task["id"]))     # stopped, or nonconvergent
        frame = ""
    _move(db, task, frame, to)
    if rest:
        db.execute("UPDATE task_gate SET gate=? WHERE task=?",
                   (canonical_bytes(dict(gate, pending=rest)).decode(), task["id"]))
    elif decision == "return" or (decision == "accept" and gate["at"] == "after"):
        _set_gate(db, task["id"], at["process"], frame, "before", to)
    else:
        db.execute("DELETE FROM task_gate WHERE task=?", (task["id"],))


def _abandon(db, e, task):
    ""





    b = e["body"]
    if set(b) != {"exit", "abandon"} or b["exit"] != ABANDONED or b["abandon"] is not True \
            or not e["by_hand"]:
        raise ValueError("An abandon is {exit: abandoned, abandon: true}, by hand")
    if not e["actor"].startswith("person:"):
        raise Refused(NOT_A_PERSON, "Abandon is a person's act", "actor")
    if task["state"] == "ended":
        raise Refused(TASK_ENDED, f"Task {task['id']} has ended", "task_id")
    ev = _evidence(db, task["id"])
    if ev is not None:
        at = here(db, task)
        cp = db.execute("SELECT id FROM checkpoint WHERE task_id=? AND state='open'",
                        (task["id"],)).fetchone()
        _exception(db, ev, e["seq"], task["id"], ABANDONED, at["frame"], at["position"],
                   cp[0] if cp else None, _work_of(db, cp[0]) if cp else None,
                   f"abandoned by {e['actor']}")
        db.execute("UPDATE run_evidence SET paused=NULL, end_kind=?, end_exit=?, end_seq=? "
                   "WHERE task=?", (ABANDONED, ABANDONED, e["seq"], task["id"]))
    db.execute("UPDATE checkpoint SET state='closed', closed_seq=? WHERE task_id=? "
               "AND state IN ('open', 'calling')", (e["seq"], task["id"]))
    db.execute("UPDATE frame SET state='returned', exit=? WHERE task=? AND state='running'",
               (ABANDONED, task["id"]))
    db.execute("DELETE FROM task_gate WHERE task=?", (task["id"],))
    fork_join.end_task(db, task["id"], e["seq"])
    db.execute("UPDATE task SET state='ended', exit=?, ended_seq=? WHERE id=?",
               (ABANDONED, e["seq"], task["id"]))


def _task_ended(db, e, ctx, fill):
    task = _task(db, e["task_id"])
    if "abandon" in e["body"]:
        return _abandon(db, e, task)
    pos = task["position"] or ""
    exit_name = pos[len(EXIT_PREFIX):] if pos.startswith(EXIT_PREFIX) else (
        ROUTE_END if pos == ROUTE_END else None)
    at = here(db, task)
    if at["frame"]:
        exit_name = None
    too_deep = False
    if e["body"].get("exit") == CALL_DEPTH_EXIT and task["state"] == "running":

        step = _steps(ctx.definition(db, task, at["process"])).get(at["position"], {})
        most = call_bound(db, task["id"])
        if invocation(step) and at["depth"] + 1 > most and not \
                db.execute("SELECT 1 FROM checkpoint WHERE task_id=? AND state='open'",
                           (task["id"],)).fetchone():
            exit_name, too_deep = CALL_DEPTH_EXIT, True
    if task["state"] != "running" or exit_name is None or set(e["body"]) != {"exit"} or _gate(db, task["id"]):
        raise ValueError("Task is not at an exit")
    if e["body"]["exit"] != exit_name:
        raise ValueError("Wrong exit")
    if fork_join.open_group(db, task["id"]) is not None:
        raise ValueError("A run with an open fork activation is not at an exit")
    db.execute("UPDATE task SET state='ended', exit=?, ended_seq=? WHERE id=?",
               (exit_name, e["seq"], task["id"]))
    ev = _evidence(db, task["id"])
    if ev is not None:


        _paused_check(ev)
        if too_deep:
            kind = CALL_DEPTH_EXIT
            _exception(db, ev, e["seq"], task["id"], kind, at["frame"], at["position"], None,
                       next_work(db, task["id"], at["frame"], at["position"])[0]
                       if marked(db, task["id"]) else None,
                       f"a call deeper than {most} invocations at {at['position']}")
        elif ev["stop"] is not None:
            kind = ev["stop"]
        else:
            kind = END_ROUTE if exit_name == ROUTE_END else END_DECLARED
        db.execute("UPDATE run_evidence SET end_kind=?, end_exit=?, end_seq=?, stop=NULL "
                   "WHERE task=?", (kind, exit_name, e["seq"], task["id"]))


DECLARATION = "protocol.json"


def is_declaration(path):
    ""

    parts = path.split("/")
    return parts[-1] == DECLARATION and len(parts) >= 2 and parts[-2] != I18N_DIR


def file_kind(path):
    ""

    if is_declaration(path):
        return "protocol"
    if path.endswith(PROCESS_SUFFIX):
        return "process"
    if path.endswith(RULE_SUFFIX):
        return "rule"
    return None


def check_file_text(path, text):
    ""




    try:
        obj = loads(text, MAX_DEPTH)
    except TooDeep as exc:
        raise Refused(TOO_DEEP, f"{path}: {exc}", "params/text") from None
    except ValueError as exc:
        raise Refused(NOT_JSON, f"{path}: not canonical JSON: {exc}", "params/text") from None
    if type(obj) is not dict:
        raise Refused(NOT_JSON, f"{path}: not a JSON object", "params/text")
    kind = file_kind(path)
    if kind is not None and (obj.get("format") not in (schema.FORMAT, dependencies.V2[kind])
                             or obj.get("kind") != kind):
        raise Refused(WRONG_KIND, f"{path}: expected {schema.FORMAT!r} or {dependencies.V2[kind]!r} and "
                      f"kind {kind!r}, not {obj.get('format')!r} / {obj.get('kind')!r}",
                      "params/text")
    return obj


def _nodes(path, data):
    ""

    if data is None or not member_file(path):
        return {}
    try:
        obj = loads(data)
    except ValueError:
        return {}
    if not isinstance(obj, dict):
        return {}
    if path.endswith(RULE_SUFFIX):
        return {path: ("rule", digest(obj))}
    if path.endswith(PROCESS_SUFFIX):
        out = {path: ("process", library.process_own(obj))}
        for sid, d in library.step_digests(obj):
            out[step_address(path, sid)] = ("step", d)
        return out
    return {}


def _branch(db, task):
    """(branch row, whether its ref exists yet)."""
    row = db.execute("SELECT * FROM branch WHERE task=?", (task["id"],)).fetchone()
    if row is not None:
        return row, True
    db.execute("INSERT INTO branch VALUES (?,?,?,?,?,NULL)",
               (task["id"], gitlib.branch_ref(task["id"]), task["publication"],
                task["publication"], task["tree"]))
    return db.execute("SELECT * FROM branch WHERE task=?", (task["id"],)).fetchone(), False


def _step_write(db, e, path, sid, old_oid, old):
    ""


    definition = e["body"]["definition"]
    if not isinstance(definition, dict) or definition.get("id") != sid:
        raise ValueError("A step write carries the step's definition with its id")
    if not path.endswith(PROCESS_SUFFIX) or old_oid is None:
        raise Refused(NO_FILE, f"No process file {path} to write step {sid} into", "path")
    raw = library.read_file(db, old_oid)
    try:
        obj = loads(raw)
    except ValueError:
        obj = None
    steps_list = obj.get("steps") if isinstance(obj, dict) else None
    index = [i for i, s in enumerate(steps_list)
             if isinstance(s, dict) and s.get("id") == sid] if isinstance(steps_list, list) else []
    if len(index) != 1 or old is None or not isinstance(old[2], list):
        raise Refused(NO_STEP, f"No single step {sid} in {path}", "path")
    steps = [list(x) for x in old[2]]
    pos = [i for i, (k, _) in enumerate(steps) if k == sid][0]
    before = steps[pos][1]
    obj["steps"][index[0]] = definition
    after = digest(definition)
    steps[pos] = [sid, after]
    return dump(obj).encode(), library.process_info(old[1], steps), before, after


def _node_written(db, e, ctx, fill):
    ""


    task = _task(db, e["task_id"])
    b = e["body"]

    if "head" not in b:
        raise ValueError("A write carries the branch head it read")
    branch, exists = _branch(db, task)
    if b["head"] != branch["oid"]:
        raise StaleWrite(f"Branch of {task['id']} moved from {b['head']} to {branch['oid']}")
    if task["state"] == "ended":
        raise Refused(TASK_ENDED, f"Task {task['id']} has ended", "task_id")
    step_form = "step" in b
    allowed = {"path", "head", "before", "after", "root_subtree", "git", "for",
               "write_path"} | (
        {"step", "definition"} if step_form else {"text"})
    if (set(b) - allowed or not isinstance(b.get("path"), str)
            or (step_form and "before" not in b)
            or (not step_form and ("text" not in b
                                   or not (b["text"] is None or isinstance(b["text"], str))))):
        raise ValueError("Invalid write")
    path = b["path"]
    check_path(path)
    old_oid = library.tree_at(db, branch["tree"], path)
    if step_form:
        sid = b["step"]
        old = library.cached_info(db, old_oid, "process") if old_oid else None
        current = dict(old[2]).get(sid) if old and isinstance(old[2], list) else None
        if b["before"] != current:
            raise StaleWrite(f"Step {sid} changed since it was read")
        new, leaf, before_d, after_d = _step_write(db, e, path, sid, old_oid, old)

        changes = ({step_address(path, sid): (("step", before_d), ("step", after_d))}
                   if member_file(path) else {})
        own = (before_d, after_d)
    else:
        leaf = None
        old = library.read_file(db, old_oid) if old_oid else None
        new = None if b["text"] is None else b["text"].encode()
        if fill and new is not None:
            check_file_text(path, b["text"])
        before, after = _nodes(path, old), _nodes(path, new)
        changes = {a: (before.get(a), after.get(a)) for a in set(before) | set(after)
                   if before.get(a) != after.get(a)}

        def own_digest(data):
            if data is None:
                return None
            if path.endswith(PROCESS_SUFFIX):
                return _nodes(path, data).get(path, (None, None))[1]
            try:
                return digest(loads(data))
            except ValueError:
                return gitlib.object_id("blob", data)[0]
        own = (own_digest(old), own_digest(new))
    cid = _check_for(db, e, ctx, fill, task, path, new)
    try:
        tree, objects, dirs = library.write(db, branch["tree"], path, new, leaf)
    except library.NotAFile as exc:
        raise Refused(NOT_A_FILE, str(exc), "params/path") from None
    here = path[:-len(DECLARATION) - 1]
    if not step_form and is_declaration(path) and new is None and old is not None and here:





        for gone in (here,):
            gone_oid = library.tree_at(db, tree, gone)
            if gone_oid is None or library.tree_at(db, branch["tree"], gone) is None:
                continue
            for rel, data in library.files(db, gone_oid, gone + "/").items():
                for a, was in _nodes(rel, data).items():
                    changes[a] = (was, None)
            tree, more, dirs = library.write(db, tree, gone, None, remove_dir=True)
            objects.update(more)
    top = path.split("/")[0]
    commit_raw = gitlib.commit_data(tree, branch["oid"], gitlib.seconds(e["at"]),
                                    f"write {e['seq']} {e['actor']} {path}")
    commit = gitlib.put(objects, "commit", commit_raw)
    library.store_objects(db, {commit: objects[commit]})
    ctx.objects.update(objects)
    _claim(e, fill, "before", own[0])
    _claim(e, fill, "after", own[1])
    _claim(e, fill, "root_subtree", dirs.get(top))
    _claim(e, fill, "git", {"ref": branch["ref"], "parent": branch["oid"],
                            "tree": tree, "commit": commit})
    ctx.move(branch["ref"], branch["oid"] if exists else None, commit)
    db.execute("UPDATE branch SET oid=?, tree=?, last_write=? WHERE task=?",
               (commit, tree, e["seq"], task["id"]))
    if cid is not None:
        db.execute("INSERT INTO write_for VALUES (?,?,?,?)",
                   (cid, e["seq"], path, None if new is None else digest(loads(new))))
    for address, (was, now) in changes.items():
        kind = (now or was)[0]
        db.execute("""INSERT INTO candidate_state VALUES (?,?,?,?,?,?) ON CONFLICT(task, address)
                      DO UPDATE SET state=excluded.state, digest=excluded.digest, seq=excluded.seq""",
                   (task["id"], address, kind, SEMANTIC if now else REMOVED,
                    now[1] if now else None, e["seq"]))


def tree_members(tree):
    ""
    out = {a: "rule" for a in tree.rules}
    out.update({a: "process" for a in tree.processes})
    out.update({a: "step" for a in tree.steps})
    return out


def roots(tree):
    ""

    return {t: tree.subtree[t] for t in tree.tops}


def _snapshot_assembled(db, e, ctx, fill):
    ""

    task = _task(db, e["task_id"])
    branch = db.execute("SELECT * FROM branch WHERE task=?", (task["id"],)).fetchone()
    b = e["body"]

    if "head" not in b:
        raise ValueError("A publication carries the branch head it read")
    head = branch["oid"] if branch else task["publication"]
    if b["head"] != head:
        raise StaleWrite(f"Branch of {task['id']} moved from {b['head']} to {head}")
    pub = library.current(db)
    if branch is not None and (pub["commit_oid"] if pub else None) != branch["base"]:
        raise StaleWrite(f"Publication base of {task['id']} is stale: main moved")
    if fill and "base" not in b:
        raise ValueError("A publication carries the base it read")
    if fill and branch is not None and b["base"] != branch["base"]:
        raise StaleWrite(f"Publication base of {task['id']} moved from {b['base']} "
                         f"to {branch['base']}")
    if branch is None or branch["oid"] == branch["base"]:
        raise Refused(NOTHING_TO_PUBLISH, "Nothing to publish", "task_id")
    if set(b) - {"head", "base", "commit", "tree", "roots", "gate_format", "release"}:
        raise ValueError("Unexpected publication field")
    if fill or "release" in b:




        release = publication_review(db, task["id"])
        if release["required"]:
            if not release["eligible"]:
                raise Refused(REVIEW_REQUIRED, f"Publication of {task['id']} is not released by "
                              f"the review of run {release['run']}: "
                              + ", ".join(release["why"]), "task_id")
            _claim(e, fill, "release", {"run": release["run"],
                                        "checkpoint": release["release"]["checkpoint"]})
        elif "release" in b:
            raise ValueError("A publication records a review only for a declared entry's carrier")
    # Publication asserts the complete candidate. Load its primary files
    # in this transaction before using a previously cached interpretation.
    tree = ctx.tree(db, branch["tree"], verify=fill)
    members = tree_members(tree)
    if "gate_format" in b or (fill and any("before" in st.data or "after" in st.data
                                          for st in tree.steps.values())):
        _claim(e, fill, "gate_format", 1)
    # During replay the historical heads have been rebuilt only up to this event.
    citations = dependencies.cited_errors(db, dependencies.sources(tree))
    if fill:
        errors = list(tree.errors) if ctx.load_check else [
            item for item in tree.errors if item.code.startswith("requires_")
            or item.code == "invalid_word_reference"
            or (item.code == "unknown_field" and item.detail in ("requires", "word_refs"))]
        errors.extend(citations)
        if ctx.load_check:

            errors += [w for w in tree.warnings if w.code in UNPUBLISHABLE]


            for r in db.execute("SELECT address, kind, state FROM candidate_state WHERE task=? "
                                "ORDER BY address", (task["id"],)):
                if r["state"] == REMOVED:
                    continue
                if r["address"] not in members:
                    errors.append(Finding(NOT_A_MEMBER, r["address"],
                                          "a state for a node the loaded tree lacks"))
                elif members[r["address"]] != r["kind"]:
                    errors.append(Finding(KIND_MISMATCH, r["address"],
                                          f"state of a {r['kind']}, the node is a "
                                          f"{members[r['address']]}"))
        if errors:
            raise PublicationRefused(errors)
    elif citations:
        raise PublicationRefused(citations)
    _claim(e, fill, "base", branch["base"])
    _claim(e, fill, "commit", branch["oid"])
    _claim(e, fill, "tree", branch["tree"])
    _claim(e, fill, "roots", roots(tree))
    if ctx.on_publication is not None:
        ctx.on_publication(db, e)
    ctx.move(gitlib.MAIN, branch["base"], branch["oid"])
    ctx.move(branch["ref"], branch["oid"], branch["oid"])
    db.execute("INSERT INTO publication VALUES (?,?,?,?,?,?)",
               (e["seq"], task["id"], branch["base"], branch["oid"], branch["tree"],
                canonical_bytes(e["body"]["roots"]).decode()))
    db.execute("UPDATE branch SET base=? WHERE task=?", (branch["oid"], task["id"]))
    for row in db.execute("SELECT * FROM candidate_state WHERE task=?", (task["id"],)).fetchall():
        db.execute("UPDATE published_state SET to_seq=? WHERE address=? AND to_seq IS NULL",
                   (e["seq"], row["address"]))
        if row["state"] != REMOVED:
            db.execute("INSERT INTO published_state VALUES (?,?,?,?,?,NULL)",
                       (row["address"], row["kind"], INTERFACE, row["digest"], e["seq"]))
            db.execute("INSERT OR IGNORE INTO published_node VALUES (?)", (row["address"],))
    db.execute("DELETE FROM candidate_state WHERE task=?", (task["id"],))

    for row in db.execute("SELECT * FROM candidate_attach WHERE task=?", (task["id"],)).fetchall():
        db.execute("UPDATE published_attach SET to_seq=? WHERE address=? AND to_seq IS NULL",
                   (e["seq"], row["address"]))
        db.execute("INSERT INTO published_attach VALUES (?,?,?,?,?,?,NULL)",
                   (row["address"], row["kind"], row["method"], row["cases"], row["verified"],
                    e["seq"]))
    db.execute("DELETE FROM candidate_attach WHERE task=?", (task["id"],))



    for row in db.execute("SELECT address, kind FROM published_state "
                          "WHERE to_seq IS NULL").fetchall():
        if members.get(row["address"]) != row["kind"]:
            db.execute("UPDATE published_state SET to_seq=? WHERE address=? AND to_seq IS NULL",
                       (e["seq"], row["address"]))
            db.execute("UPDATE published_attach SET to_seq=? WHERE address=? AND to_seq IS NULL",
                       (e["seq"], row["address"]))



def _published_row(db, table, address, at_seq):
    """The published row of `address` in `table` (published_state or
    published_attach) at publication `at_seq` (None: latest), or None."""
    if at_seq is None:
        return db.execute(f"SELECT * FROM {table} WHERE address=? AND to_seq IS NULL",
                          (address,)).fetchone()
    return db.execute(f"SELECT * FROM {table} WHERE address=? AND from_seq<=? "
                      "AND (to_seq IS NULL OR to_seq>?) ORDER BY from_seq DESC LIMIT 1",
                      (address, at_seq, at_seq)).fetchone()


class View:
    """The states, digests and attachments one read sees: the latest
    publication (`task` None), the publication a task pinned, or a task's
    candidate (its branch base overlaid by its own rows)."""

    def __init__(self, db, task=None, candidate=False, *, replay=False):
        self.db, self.task, self.candidate = db, task, candidate
        self.replay = replay
        if task is None:
            self.seq = None
        else:
            self.seq = candidate_base(db, task) if candidate else _task(db, task)["publication_seq"]
        self.empty = task is not None and self.seq is None

    def _get(self, own, table, address):
        if self.candidate:
            r = self.db.execute(f"SELECT * FROM {own} WHERE task=? AND address=?",
                                (self.task, address)).fetchone()
            if r is not None:
                return r
        return None if self.empty else _published_row(self.db, table, address, self.seq)

    def row(self, address):
        r = self._get("candidate_state", "published_state", address)
        return None if r is None or r["state"] == REMOVED else r

    def attach(self, address):
        return self._get("candidate_attach", "published_attach", address)

    def record(self, seq):
        r = self.db.execute("SELECT record FROM verification WHERE seq=?", (seq,)).fetchone()
        return None if r is None else loads(r[0])

    def used(self, rule):
        """What a run of a system step binding `rule` would use now: the
        rule's digest and the method and cases digests attached to it."""
        bound, att = self.row(rule), self.attach(rule)
        return {"rule": rule, "rule_member": bound["digest"] if bound else None,
                "method": loads(att["method"])["digest"] if att and att["method"] else None,
                "cases": att["cases"] if att else None}

    def tool_binding(self, rule):
        att = self.attach(rule)
        return loads(att["method"]) if att and att["method"] else None

    def file(self, path):
        """The library file at `path`, as a value, in the tree judged here; None if absent."""
        if self.task is None:
            tree = library.current(self.db)
        else:       # a candidate's own tree, once it has one; else the tree the task pinned
            tree = self.db.execute(
                "SELECT COALESCE((SELECT tree FROM branch WHERE task=?1 AND ?2), "
                "(SELECT tree FROM task WHERE id=?1)) AS tree", (self.task, self.candidate)).fetchone()
        oid = None if tree is None else library.tree_at(self.db, tree["tree"], path)
        return None if oid is None else loads(library.read_file(self.db, oid))

    def compilers(self, paths):
        """The versions pinned here of compiler contracts: `<rule path>@<its digest>`."""
        rows = {p: self.row(p) for p in paths}
        return [f"{p}@{rows[p]['digest'] if rows[p] else None}" for p in sorted(rows)]

    def module(self, method):
        """Of a method that is a module (T0275 S10): what it is and where it comes from."""
        if method is None or method["language"] != MODULE:
            return None
        return module_origin(self.db, method, self.file(method["interpreter"]), self.compilers)

    def modules(self, address):
        """The modules a node stands on, {rule: origin}: as its counted verification recorded
        them, else as they are now. None for a node without any."""
        rec = self.counted(address)[1]
        if rec is not None:
            return rec.get("modules")
        row, rules = self.row(address), [address]
        if row is None:
            return None
        if row["kind"] != "rule":
            path, _, sid = address.partition("#")
            rules = [s.get("rule") for i, s in _steps(self.file(path) or {"steps": []}).items()
                     if s.get("role") == "system" and not invocation(s) and sid in ("", i)]
        return {r: o for r in rules if r and (o := self.module(self.tool_binding(r)))} or None

    def module_kinds(self, address):
        """For a listing: {"modules": {rule: kind}} of a node that stands on modules, else {}."""
        found = self.modules(address)
        return {"modules": {r: o["kind"] for r, o in found.items()}} if found else {}

    def _pinned_modules(self, rec):
        """Whether the methods attached here are the modules a verification ran."""
        return all(self.used(rule)["method"] == m["method"]
                   for rule, m in (rec.get("modules") or {}).items())

    def counted(self, address):
        """(seq, record) of the verification that is judged here: the latest one. When that
        one names compiler contracts, the latest one under the versions pinned here; without
        one, record is None. Published ones, and those of the task the latest one is from.
        One that ran modules is judged under the modules attached here as well."""
        att = self.attach(address)
        latest = att["verified"] if att is not None else None
        rec = None if latest is None else self.record(latest)
        named = rec.get("compiler") if rec else None
        if not named:
            return latest, rec
        pinned, first = self.compilers({n.partition("@")[0] for n in named}), rec
        if pinned == named and self._pinned_modules(rec):
            return latest, rec
        for (seq,) in self.db.execute(
                "SELECT v.seq FROM verification v WHERE v.address=?1 AND v.seq<?2 AND (v.task="
                "(SELECT task FROM verification WHERE seq=?2) OR EXISTS (SELECT 1 FROM publication "
                "p WHERE p.task=v.task AND p.seq>v.seq AND (?3 IS NULL OR p.seq<=?3))) "
                "ORDER BY v.seq DESC", (address, latest, self.seq)).fetchall():
            rec = self.record(seq)
            if first.get("modules") and rec.get("modules"):
                held = rec["compiler"] == self.compilers({n.partition("@")[0]
                                                          for n in rec["compiler"]})
            else:
                held = rec.get("compiler") == pinned
            if held and self._pinned_modules(rec):
                return seq, rec
        return latest, first if pinned == named else None

    def verified(self, address, seen=()):
        ""





        row, att = self.row(address), self.attach(address)
        if row is None:
            return False, "not a member"
        if att is None or att["verified"] is None:
            return False, "no verification"
        at, rec = self.counted(address)
        if rec is None:
            named = self.record(at)["compiler"]
            pinned = self.compilers({n.partition("@")[0] for n in named})
            return False, (f"not verified under the compiler contract pinned here, "
                           f"{', '.join(pinned)} (the latest verification, at {at}, was under "
                           f"{', '.join(named)})")
        if not rec["passed"]:
            failing = [r["case"] for r in rec["results"] if not r["passed"]]
            return False, (f"the latest verification at {at} failed"
                           + (f": cases {', '.join(failing)}" if failing else ": no cases"))
        if row["digest"] != rec["member"]:
            return False, (f"the {row['kind']} changed since its verification at "
                           f"{at} (digest {rec['member'][:12]} -> "
                           f"{(row['digest'] or '')[:12]})")
        if row["state"] != INTERFACE:
            return False, f"state {row['state']}"
        source = att
        if row["kind"] == "step":       # its bound rule: one level, not recursive
            bound, source = self.row(rec["rule"]), self.attach(rec["rule"])
            if bound is None or bound["digest"] != rec.get("rule_member"):
                return False, (f"the bound rule {rec['rule']} changed since the verification "
                               f"at {at}")
        method = loads(source["method"]) if source and source["method"] else None
        if rec.get("method") != (method["digest"] if method else None):
            return False, f"the method changed since the verification at {at}"
        if (not self.replay and method and method["language"] == native.LANGUAGE
                and not native.current(source["address"], method)):
            return False, (f"the host native source changed or binding was replaced since the "
                           f"verification at {at} ({native.RESTART})")
        own = _compiler(method)
        stands = {own} if own is not None else set()
        if own is not None and rec.get("modules"):      # a built one: its compiler's too
            stands |= {n.partition("@")[0] for n in rec["compiler"]}
        if own is not None and rec.get("compiler") != self.compilers(stands):
            return False, f"the method's compiler contract changed since the verification at {at}"
        for contract in sorted(stands - {rec.get("rule", address)}):
            ok, why = self.verified(contract)
            if not ok:
                return False, f"its compiler contract {contract} is not Verified ({why})"
        generator = rec.get("generator")
        if generator is not None:       # the contract itself: its declared generator counts too
            if self.used(generator["rule"])["method"] != generator["method"]:
                return False, f"another generator than the declared one is attached to {generator['rule']}"
            ok, why = self.verified(generator["rule"])
            if not ok:
                return False, f"its generator {generator['rule']} is not Verified ({why})"
        if rec["cases"] != (source["cases"] if source else None):
            return False, f"the cases changed since the verification at {at}"
        for step, d in (rec.get("steps") or {}).items():
            r = self.row(step)
            if r is None or r["digest"] != d:
                return False, f"step {step} changed since the verification at {at}"
        names = {"rule_member": "bound rule", "method": "method", "cases": "cases"}
        for step, ran in sorted((rec.get("system_steps") or {}).items()):
            now = self.used(ran["rule"])
            for item, name in names.items():
                if now[item] != ran.get(item):
                    return False, (f"step {step}: the {name} changed since the process "
                                   f"verification at {at} ({str(ran.get(item))[:12]}"
                                   f" -> {str(now[item])[:12]})")
            if not self.verified(step)[0]:
                return False, f"step {step} is no longer Verified"
            if "case_binding" in ran and self.tool_binding(ran["rule"]) != ran["case_binding"]:
                return False, f"step {step}: method binding changed"
            # Both pair profiles pin the two full control bindings. Keep
            # these facts inside system_steps for projected start reads.
            if "binding" in ran:
                if seen:
                    return False, f"paired process {address} must be the root"
                for used in (ran, *ran.get("tools", ())):
                    rule = used["rule"]
                    now = self.used(rule)
                    for item, name in names.items():
                        if now[item] != used[item]:
                            return False, (f"step {step}: {rule} {name} changed since the "
                                           f"process verification at {at}")
                    if self.tool_binding(rule) != used["binding"]:
                        return False, f"step {step}: {rule} method binding changed"
                    if not self.verified(rule)[0]:
                        return False, f"step {step}: {rule} is no longer Verified"

        for called in rec.get("calls") or ():
            if called in seen or called == address:
                return False, f"call cycle through {called}"
            ok, why = self.verified(called, seen + (address,))
            if not ok:
                return False, f"the called process {called} is not Verified ({why})"
        v = at
        if v < row["from_seq"]:
            gap = self.db.execute(
                "SELECT p.to_seq FROM published_state p WHERE p.address=?1 "
                "AND p.from_seq>=COALESCE((SELECT MAX(from_seq) FROM published_state "
                "WHERE address=?1 AND from_seq<=?2), ?2) AND p.from_seq<?3 "
                "AND p.to_seq>?2 AND p.to_seq<=?3 AND NOT EXISTS (SELECT 1 FROM "
                "published_state s WHERE s.address=?1 AND s.from_seq=p.to_seq) LIMIT 1",
                (address, v, row["from_seq"])).fetchone()
            if gap is not None:
                return False, (f"the {row['kind']} was removed at {gap[0]} after its "
                               f"verification at {v} and republished at {row['from_seq']}")
        return True, None




_JUDGED_FIELDS = ("passed", "member", "rule", "rule_member", "method", "cases", "steps",
                  "system_steps", "calls", "compiler", "generator", "modules")
_JSON_ATOMS = {"true": True, "false": False, "null": None}


class _CreationView(View):
    ""







    def __init__(self, db):
        super().__init__(db, replay=True)
        self._rows, self._records, self._judged = {}, {}, {}

    def _get(self, own, table, address):
        key = (own, address)
        if key not in self._rows:
            self._rows[key] = super()._get(own, table, address)
        return self._rows[key]

    def record(self, seq):
        if seq not in self._records:
            self._records[seq] = self._projected(seq)
        return self._records[seq]

    def _projected(self, seq):
        try:
            rows = self.db.execute(
                "SELECT j.key, j.value, j.type FROM verification v, json_each(v.record) j "
                "WHERE v.seq=? AND j.key IN (SELECT value FROM json_each(?))",
                (seq, json.dumps(_JUDGED_FIELDS))).fetchall()
        except sqlite3.OperationalError:
            rows = None
        out = {}
        for key, value, kind in rows or ():
            if kind in ("object", "array"):
                out[key] = loads(value)
            elif kind in _JSON_ATOMS:
                out[key] = _JSON_ATOMS[kind]
            elif kind == "text":
                out[key] = value
            else:       # a number where a digest or flag is expected: read it whole
                return super().record(seq)
        if out.get("passed") is not True:
            return super().record(seq)      # no row, failed, or not an object: as before
        return out

    def verified(self, address, seen=()):
        key = (address, tuple(seen))
        if key not in self._judged:
            self._judged[key] = super().verified(address, seen)
        return self._judged[key]


def _compiler(method):
    """The path of the compiler contract a method of an outside language is bound to
    (T0275 S8), or None for the kernel's own languages."""
    if method is None or method["language"] in ("python", native.LANGUAGE):
        return None
    return method["interpreter"]


MODULE = "module"       # the language of a method that names an executable by its digest


def has_modules(db):
    """Whether any method in this store is a module: without one, a listing asks no further."""
    return any(db.execute(f"SELECT 1 FROM {table} WHERE method LIKE '%\"language\":\"{MODULE}\"%' "
                          "LIMIT 1").fetchone() for table in ("published_attach", "candidate_attach"))


def module_origin(db, method, contract, pinned=None):
    """What a module is, from recorded facts only, never from what a definition or a method
    says: {"module": digest, "kind": "built" | "brought in"}.

    Built: a task of the build process that the module contract declares ended at its exit with
    this digest, and both the build process and the process built were Verified in the publication that
    task ran on. The task was bound to appointments when it began, as in a kernel opened with permission
    contracts, and the package and its rebuild were handed back by two actors. Then also the
    process, the task, those two and the compiler contracts, by version, under which the process counted. Of several such tasks, one whose
    versions are those `pinned` here, else the latest. Anything else is brought in."""
    text = db.execute("SELECT content FROM artifact WHERE digest=?", (method["digest"],)).fetchone()
    try:
        module = loads(text[0])["module"]
    except (TypeError, ValueError, KeyError):
        module = None
    build, found = (declared(contract) or {}).get("build"), None
    if type(build) is dict and type(module) is str:
        for task in db.execute("SELECT * FROM task WHERE process=? AND state='ended' AND exit=? "
                               "ORDER BY created_seq DESC", (build["process"], build["exit"])):
            made = _built(db, task, build, module)
            if made is not None and (pinned is None or made["contracts"] == pinned(
                    {c.partition("@")[0] for c in made["contracts"]})):
                found = made
                break
            found = found or made
    return {"module": module, "kind": "brought in"} if found is None else {
        "module": module, "kind": "built", **found}


def _built(db, task, build, module):
    """The record of one build task that ended well, if `module` is what it made."""
    steps = {step: step_values.resolve(db, loads(text)) for step, text in db.execute(
        "SELECT step, outputs FROM step_value WHERE task_id=? AND frame=''", (task["id"],))}
    made = steps.get(build["confirmed"], {}).get("artifact")
    if type(made) is not dict or made.get("sha256") != module:
        return None
    entry = step_values.resolve(db, loads(task["inputs"])).get("entry")
    view = View(db, task["id"], replay=True)
    if not view.verified(build["process"])[0] or not view.verified(entry)[0]:
        return None
    from . import command_access
    if command_access._binding(db, task) is None:
        return None
    by = [db.execute("SELECT actor FROM event WHERE task_id=? AND kind='step_output' AND step=? "
                     "ORDER BY seq DESC LIMIT 1", (task["id"], step)).fetchone()
          for step in build["handed_back"]]
    if None in by or len({r[0] for r in by}) != len(by) or len(by) < 2:
        return None
    return {"process": entry, "task": task["id"], "publication": task["publication"],
            "handed_back_by": by[0][0], "rebuilt_by": by[1][0],
            "contracts": view.counted(entry)[1].get("compiler") or []}


def declared(rule):
    """What a compiler contract declares: the JSON object in the text of its rule file, or None."""
    try:
        found = loads(rule["definition"]["text"])
    except (ValueError, KeyError, TypeError):
        return None
    return found if type(found) is dict else None


def declared_bounds(identity):
    """The one set of bounds a compiler contract declares for its executors and the kernel's
    walk (T0275 S9), or None when it gives no number of steps: each then keeps its own."""
    try:
        bounds, limits = identity["bounds"], identity["limits"]
        found = {"steps": bounds["steps"], "calls": bounds["calls"],
                 "step_seconds": limits["run_seconds"], "seconds": limits["case_seconds"]}
    except (KeyError, TypeError):
        return None
    return found if type(found["steps"]) is int else None


def task_bounds(db, task_id):
    """The declared bounds of a task, read from what it pinned, or None: the kernel's own hold.
    They are for a task whose every step is a call or a method of one outside language."""
    pinned = [_compiler(m) for m in db.execute(     # a module is one step, whatever it does
        "SELECT language, interpreter FROM task_method WHERE task=? AND language<>?",
        (task_id, MODULE))]
    if None in pinned or len(set(pinned)) != 1:
        return None
    snap = db.execute("SELECT digest FROM task_snapshot WHERE task=?", (task_id,)).fetchone()
    if snap is None:
        return None
    from . import assembly
    members = assembly.read(db, snap[0])["members"]
    if any(s.get("role") != "system" or "parallel" in s
           for m in members.values() for s in m["file"].get("steps", ())):
        return None
    return declared_bounds(declared(members[pinned[0]]["file"]))


def call_bound(db, task_id):
    """How deep calls may go in a task."""
    return (task_bounds(db, task_id) or {"calls": CALL_DEPTH})["calls"]


def candidate_row(db, task, address):
    return View(db, task, candidate=True).row(address)


def _set_attach(db, task, address, kind, seq, **change):
    cur = View(db, task, candidate=True).attach(address)
    vals = {k: (cur[k] if cur is not None else None) for k in ("method", "cases", "verified")}
    vals.update(change)
    db.execute("""INSERT INTO candidate_attach VALUES (?,?,?,?,?,?,?) ON CONFLICT(task, address)
                  DO UPDATE SET method=excluded.method, cases=excluded.cases,
                  verified=excluded.verified, seq=excluded.seq""",
               (task, address, kind, vals["method"], vals["cases"], vals["verified"], seq))


def _library_command(db, e, ctx, fill):
    """The checks every library command shares: the head read (stale
    first), a running task. Returns (task, branch, exists)."""
    task = _task(db, e["task_id"])
    if "head" not in e["body"]:
        raise ValueError("A library command carries the branch head it read")
    branch, exists = _branch(db, task)
    if e["body"]["head"] != branch["oid"]:
        raise StaleWrite(f"Branch of {task['id']} moved from {e['body']['head']} to {branch['oid']}")
    if task["state"] == "ended":
        raise Refused(TASK_ENDED, f"Task {task['id']} has ended", "task_id")
    return task, branch, exists


def _branch_commit(db, e, ctx, fill, task, branch, exists, message):
    """A commit on the task's branch with its tree unchanged: an attachment
    or a verification is a change of the candidate, published with it."""
    objects = {}
    commit = gitlib.put(objects, "commit", gitlib.commit_data(
        branch["tree"], branch["oid"], gitlib.seconds(e["at"]), message))
    library.store_objects(db, objects)
    ctx.objects.update(objects)
    _claim(e, fill, "git", {"ref": branch["ref"], "parent": branch["oid"],
                            "tree": branch["tree"], "commit": commit})
    ctx.move(branch["ref"], branch["oid"] if exists else None, commit)
    db.execute("UPDATE branch SET oid=?, last_write=? WHERE task=?", (commit, e["seq"], task["id"]))


def _store_artifacts(db, carried, needed):
    """Contents stored once by digest: the event carries exactly the needed
    ones not stored before (as a task start does)."""
    new = sorted(d for d in set(needed) if not db.execute(
        "SELECT 1 FROM artifact WHERE digest=?", (d,)).fetchone())
    if not isinstance(carried, dict) or sorted(carried) != new:
        raise ValueError("An attachment carries exactly the contents not stored before")
    for d, content in carried.items():
        if not isinstance(content, str) or hashlib.sha256(content.encode()).hexdigest() != d:
            raise ValueError(f"Content {d} is not its own digest")
        db.execute("INSERT INTO artifact VALUES (?,?)", (d, content))


def _node_attached(db, e, ctx, fill):
    ""

    task, branch, exists = _library_command(db, e, ctx, fill)
    b = e["body"]
    if set(b) - {"path", "head", "member", "method", "cases", "artifacts", "locations", "git"} \
            or type(b.get("path")) is not str or type(b.get("cases")) is not str \
            or type(b.get("locations", {})) is not dict \
            or any(type(v) is not str for v in b.get("locations", {}).values()):
        raise ValueError("Invalid attachment")
    path = b["path"]
    row = candidate_row(db, task["id"], path)
    if row is None or row["kind"] not in ("rule", "process"):
        raise Refused(NOT_A_NODE, f"{path} is no rule or process of the candidate", "params/path")
    method = b.get("method")
    if (row["kind"] == "rule") != (method is not None) or (
            method is not None and (type(method) is not dict or set(method) != METHOD_FIELDS)):
        raise ValueError("A rule is attached a method and cases, a process cases only")
    _claim(e, fill, "member", row["digest"])
    needed = [b["cases"]]
    if method and method["language"] != native.LANGUAGE:
        needed.append(method["digest"])
    _store_artifacts(db, b.get("artifacts", {}), needed)
    _set_attach(db, task["id"], path, row["kind"], e["seq"],
                method=None if method is None else canonical_bytes(method).decode(),
                cases=b["cases"])
    _branch_commit(db, e, ctx, fill, task, branch, exists, f"attach {e['seq']} {path}")


def _pair_observations(plan, obj, result):
    """Check the shape and internal consistency of actual activations.

    A failed fork can stop before issuing work, or have outputs from
    either leaf. Once the join is reached both must have valid outputs.
    A rejected join can itself be the last observation of a failed walk.
    """
    trail, pairs = result["steps"], result["pairs"]
    failed = "failure" in result
    steps = _steps(obj)
    forks = [i for i, sid in enumerate(trail) if sid == plan.fork]
    if (any(sid not in steps for sid in trail)
            or any(sid == plan.join and (i == 0 or trail[i - 1] != plan.fork)
                   for i, sid in enumerate(trail))
            or any(i + 1 < len(trail) and trail[i + 1] != plan.join for i in forks)):
        raise ValueError("Invalid fork/join walk")
    # Ordinary system outputs are not in a case record. Check only that
    # the observed path is possible, without guessing their route choices.
    if trail or not failed:
        entry = _position(obj, ROUTE_START)
        edges = {(r["from"], entry if r["to"] == ROUTE_START else r["to"])
                 for r in obj["definition"]["routes"]}
        if trail[:1] != [entry] or any(edge not in edges for edge in zip(trail, trail[1:])):
            raise ValueError("Recorded steps do not follow the process routes")
        if not failed:
            exit_name = result["exit"]
            if ((trail[-1], EXIT_PREFIX + exit_name) not in edges
                    and not (exit_name == ROUTE_END and (trail[-1], ROUTE_END) in edges)):
                raise ValueError("Recorded exit is not reachable from the final step")
    stopped = failed and trail[-1:] == [plan.fork]
    if len(pairs) != len(forks) and not (stopped and len(pairs) == len(forks) - 1):
        raise ValueError("The recorded activations differ from the process walk")
    rules = {b["name"]: b["rule"] for b in plan.branches}
    for i, pair in zip(forks, pairs):
        issued = i + 1 < len(trail)
        if not issued and not stopped:
            raise ValueError("A completed fork must reach its join")
        if (type(pair) is not dict or set(pair) - {"branches", "join"}
                or type(pair.get("branches")) is not list):
            raise ValueError("Invalid activation record")
        items = pair["branches"]
        if any(type(item) is not dict or set(item) != {"name", "outputs"}
               or type(item["outputs"]) is not dict for item in items):
            raise ValueError("Invalid branch observation")
        names = [item["name"] for item in items]
        if names != [name for name in rules if issued or name in names]:
            raise ValueError("Branch observations differ from declaration order")
        if not issued:
            if "join" in pair:
                raise ValueError("A failed fork has no join output")
            continue
        receipts = []
        for item in items:
            name, outputs = item["name"], item["outputs"]
            check_output(plan.definitions[rules[name]]["outputs"], outputs)
            # A case has no retry. The v2 fork contract starts at attempt 1.
            receipts.append(dict(branch=name, outputs=outputs, attempt=1, end="end", exit=None))
        last_failure = failed and i + 2 == len(trail)
        if last_failure and "join" not in pair:
            continue
        join = steps[plan.join]
        if type(pair.get("join")) is not dict:
            raise ValueError("Missing or malformed join output")
        try:
            check_output(join["outputs"], pair["join"])
        except ValueError as exc:
            problem = str(exc)
        else:
            problem = fork_join.result_problem("join", pair["join"], join, {"receipts": receipts})
        if problem:
            if last_failure and result["failure"] == problem:
                continue
            raise ValueError(problem)
        # The join's actual outputs are available. Its chosen route, unlike
        # an ordinary method's route, can be checked exactly on replay.
        try:
            route = choose_route(obj["definition"]["routes"], plan.join, pair["join"])
            target = _position(obj, route["to"])
        except ValueError as exc:
            if last_failure and result["failure"] == str(exc):
                continue
            raise
        if target == ROUTE_END or target.startswith(EXIT_PREFIX):
            reached = ROUTE_END if target == ROUTE_END else target[len(EXIT_PREFIX):]
            if i + 2 != len(trail) or result.get("exit") != reached:
                raise ValueError("The recorded exit differs from the join route")
        elif not last_failure and trail[i + 2:i + 3] != [target]:
            raise ValueError("The recorded continuation differs from the join route")


def _pair_evidence(view, tree, path, obj, cases_digest, results, system_steps):
    """Pin controls and ordered branches, then compare the recorded observations.

    A new record comes from the executor's append plan. Replay checks the
    same immutable evidence without dispatching a method.
    """
    from . import executor, tool_cases
    plan = tool_cases.prepare(view, tree, path)
    if plan is None:
        raise Refused(NOT_VERIFIABLE, f"No eligible tool pair at {path}", "params/path")
    for sid in (plan.fork, plan.join):
        control = system_steps[step_address(path, sid)]
        control["binding"] = view.tool_binding(control["rule"])
    fork = system_steps[step_address(path, plan.fork)]
    if plan.agents:
        fork["agents"] = [dict(name=b["name"], actor=b["actor"]) for b in plan.branches]
        for ran in system_steps.values():
            if "binding" not in ran:
                ran["case_binding"] = view.tool_binding(ran["rule"])
    else:
        fork["tools"] = [
            dict(view.used(b["rule"]), name=b["name"], binding=view.tool_binding(b["rule"]))
            for b in plan.branches]

    cases = executor.read_cases(tool_cases.artifact(view, cases_digest, path), path)
    executor.check_case_shapes(cases, tree, path)
    if len(results) != len(cases):
        raise ValueError("Expected one observation per process case")
    for case, result in zip(cases, results):
        if plan.agents:
            # Reconstruct the entire walk from the attached case, pinned
            # controls and raw method returns. Never execute code on replay.
            simulation = result.get("simulation")
            if type(simulation) is not dict or type(simulation.get("steps")) is not list:
                raise ValueError("Missing agent case observations")
            checked = executor.run_process_case(obj, path, case, None, None, tools=plan,
                                                recorded_steps=simulation["steps"])
            if canonical_bytes(checked) != canonical_bytes(result):
                raise ValueError("Recorded agent case differs from its reconstructed walk")
            continue
        trail, pairs = result.get("steps"), result.get("pairs")
        outcome = "failure" if "failure" in result else "exit"
        # What came back, where it was not what the case gives: only then is it recorded.
        unlike = "outputs" in result and outcome == "exit"
        if unlike and ("outputs" not in case
                       or canonical_bytes(result["outputs"]) == canonical_bytes(case["outputs"])):
            raise ValueError("Recorded outputs do not differ from the case's")
        if (set(result) - ({"outputs"} if unlike else set()) != {"case", "passed", "steps", "pairs", outcome}
                or type(result[outcome]) is not str or result["case"] != case["id"]
                or type(trail) is not list or len(trail) > executor.SYSTEM_RUNS
                or any(type(s) is not str for s in trail) or type(pairs) is not list):
            raise ValueError("Invalid paired process observation")
        _pair_observations(plan, obj, result)
        if "failure" in result:
            if result["passed"]:
                raise ValueError("A failed walk cannot verify a process")
            continue
        passed = (bool(pairs) and not unlike and result["exit"] == case["exit"]
                  and canonical_bytes(pairs) == canonical_bytes(case["pairs"]))
        if result["passed"] != passed:
            raise ValueError("The recorded verdict differs from the observed pairs or exit")


def _verification_recorded(db, e, ctx, fill):
    ""




    task, branch, exists = _library_command(db, e, ctx, fill)
    b = e["body"]
    if set(b) - {"path", "head", "member", "rule", "rule_member", "method", "cases", "steps",
                 "system_steps", "calls",
                 "results", "passed", "tip", "git"} or type(b.get("path")) is not str:
        raise ValueError("Invalid verification")
    path = b["path"]
    # A change to today's host invalidates live Verified, never an event
    # that recorded what held at a prior verification.
    view = View(db, task["id"], candidate=True, replay=not fill)
    row = view.row(path)
    if row is None:
        raise Refused(NOT_A_NODE, f"{path} is no member of the candidate", "params/path")
    if row["state"] != INTERFACE:
        raise Refused(NOT_INTERFACE, f"{path} is {row['state']}: only an Interface member is "
                      "verified (publish it first)", "params/path")
    source = view.attach(path)
    if row["kind"] == "step":
        proc, _, sid = path.partition("#")
        step = _steps(ctx.process(db, branch["tree"], proc)).get(sid, {})
        if step.get("role") != "system" or not isinstance(step.get("rule"), str):
            raise Refused(NOT_VERIFIABLE, f"{path} is not a system step binding a rule: it "
                          "has no Verified of its own", "params/path")
        _claim(e, fill, "rule", step["rule"])
        bound = view.row(step["rule"])
        _claim(e, fill, "rule_member", bound["digest"] if bound else None)
        source = view.attach(step["rule"])
    if source is None or source["cases"] is None or (row["kind"] != "process"
                                                     and source["method"] is None):
        raise Refused(NOT_ATTACHED, f"Nothing attached to verify {path} against", "params/path")
    results = b.get("results")
    if type(results) is not list or any(type(r) is not dict or type(r.get("case")) is not str
                                        or type(r.get("passed")) is not bool for r in results):
        raise ValueError("Invalid verification results")
    if row["kind"] == "process":
        obj = ctx.process(db, branch["tree"], path)
        paired = any("parallel" in st for st in _steps(obj).values())
        if fill and paired:
            claim, ctx.pending_tool = ctx.pending_tool, None
            if claim != (e["seq"], e["kind"], e["task_id"], e["from_digest"], digest(b)):
                tools = any(fork_join.tool_rules(st) for st in _steps(obj).values())
                kind = "tool" if tools else "paired"
                raise Refused(SYSTEM_OUTPUT_BY_HAND, f"A {kind} process requires actual verification")
        if paired and (e["subject"] != task["id"] or not e["by_hand"]):
            raise ValueError("Expected a verification request for the task's own candidate")
    _claim(e, fill, "member", row["digest"])
    if row["kind"] != "process":
        pins = {_compiler(loads(source["method"]))}
        for r in results:       # a generator's differential cases: the methods they ran
            pins.update(_compiler(view.tool_binding(a)) for a in r.get("rules") or ())
        _claim(e, fill, "method", loads(source["method"])["digest"])
    else:
        steps = {step_address(path, sid): d for sid, d in library.step_digests(view.file(path))}
        system = sorted(step_address(path, st["id"]) for st in _steps(obj).values()
                        if st.get("role") == "system" and not invocation(st))
        missing = [a for a in system if not view.verified(a)[0]]
        if missing:
            raise Refused(STEPS_NOT_VERIFIED, f"Steps not Verified: {', '.join(missing)}",
                          "params/path")

        calls = sorted({invocation(st) for st in _steps(obj).values()
                        if invocation(st) and invocation(st) != path})
        missing = [c for c in calls if not view.verified(c, (path,))[0]]
        if missing:
            raise Refused(CALLS_NOT_VERIFIED, f"Called processes not Verified: "
                          f"{', '.join(missing)}", "params/path")
        if calls:
            _claim(e, fill, "calls", calls)
        elif "calls" in b:
            raise ValueError("A process that calls none records no calls")
        _claim(e, fill, "steps", steps)

        used = {a: view.used(_steps(obj)[a.partition("#")[2]]["rule"]) for a in system}
        pins = {_compiler(view.tool_binding(ran["rule"])) for ran in used.values()}
        for c in calls:
            pins.update(n.partition("@")[0]
                        for n in view.record(view.attach(c)["verified"]).get("compiler") or ())
        if paired:
            _pair_evidence(view, ctx.tree(db, branch["tree"]), path, obj,
                           source["cases"], results, used)
            if not fill and type(b.get("passed")) is not bool:
                raise ValueError("Expected a boolean pair verification verdict")
        _claim(e, fill, "system_steps", used)
    _claim(e, fill, "cases", source["cases"])
    _claim(e, fill, "tip", [e["seq"] - 1, e["prev_hash"]])
    _claim(e, fill, "passed", bool(results) and all(r["passed"] for r in results))
    record = {k: v for k, v in b.items() if k not in ("head", "git")}
    ran = [r["rule"] for r in used.values()] if row["kind"] == "process" else [b.get("rule", path)]
    modules = {r: dict(o, method=view.used(r)["method"]) for r in ran
               if (o := view.module(view.tool_binding(r)))}
    for c in calls if row["kind"] == "process" else ():
        modules.update(view.record(view.attach(c)["verified"]).get("modules") or {})
    if modules:         # derived like the contracts below
        record["modules"] = modules
        pins.update(n.partition("@")[0] for o in modules.values() for n in o.get("contracts", ()))
    if pins - {None}:       # derived from the attachments, on replay too: not part of the event
        record["compiler"] = view.compilers(pins - {None})
        if path in pins:
            generator = (declared(view.file(path)) or {}).get("generator")
            if type(generator) is dict and generator.keys() == {"rule", "method"}:
                record["generator"] = generator
    db.execute("INSERT INTO verification VALUES (?,?,?,?,?)",
               (e["seq"], task["id"], path, int(b["passed"]), canonical_bytes(record).decode()))

    _set_attach(db, task["id"], path, row["kind"], e["seq"], verified=e["seq"])
    _branch_commit(db, e, ctx, fill, task, branch, exists, f"verify {e['seq']} {path}")



_REDUCERS = {"words_recorded": word_records.apply, "assembly_recorded": _assembly_recorded, "series_changed": _series_changed,
             "bootstrap": _bootstrap, "task_created": _task_created,
             "checkpoint_issued": _checkpoint_issued, "step_output": _step_output,
             "task_ended": _task_ended, "node_written": _node_written,
             "snapshot_assembled": _snapshot_assembled, "node_attached": _node_attached,
             "verification_recorded": _verification_recorded,
             "run_failed": _run_failed, "run_retried": _run_retried,
             "branch_returned": fork_join.returned,
             **{kind: tool_receipts.reduce for kind in tool_receipts.KINDS}}


def _record(db, event, ctx, fill, held=()):
    """Use exactly the event representation for every table copy. `held`: the ports that
    carry members; an event shows them by reference only."""
    if fill:
        field = step_values.FIELDS[event["kind"]]
        event["stored"] = step_values.record(db, event, event["body"].get(field, {}),
                                              ctx, event["origins"], held)
        event["held"] = held
    elif held:
        stored = event["stored"]
        if any(n in held for n in (stored[0] if isinstance(stored, list) else stored)):
            raise ValueError(f"A member's value stands in the event {event['seq']}")
    return event["stored"]


def apply(db, e, ctx, *, fill):
    """Reduce logical values. Keep the physical encoding for chain hashes
    and projections, and return the logical body for the Python API."""
    from . import install_access
    return install_access.checked_apply(_apply, db, e, ctx, fill=fill)


def _apply(db, e, ctx, *, fill):
    reducer = _REDUCERS[e["kind"]]
    field = step_values.FIELDS.get(e["kind"])
    if field is None:
        reducer(db, e, ctx, fill)
        return e["body"]
    event = dict(e, origins={}, stored=e["body"].get(field, {}))
    if not fill and field in e["body"]:
        event["body"] = dict(e["body"])
        event["body"][field] = step_values.resolve(db, event["stored"])
    reducer(db, event, ctx, fill)
    if field in event["body"]:
        step_values.index_roots(db, event["stored"], ctx)
        if fill:
            e["body"] = dict(event["body"])
            e["body"][field] = event["stored"]
            if event.get("held"):       # what the caller is told of a member is its reference (S14)
                refs = {n: r for n, r in event["stored"][1].items() if n in event["held"]} \
                    if isinstance(event["stored"], list) else {}
                return dict(event["body"], **{field: {**event["body"][field], **refs}})
    return event["body"]


def published_states(db, at_seq=None, members=None):
    ""



    if at_seq is None:
        rows = db.execute("SELECT address, state FROM published_state WHERE to_seq IS NULL")
    elif members is not None:

        out = {}
        for a in members:
            r = _published_row(db, "published_state", a, at_seq)
            if r is not None:
                out[a] = r["state"]
        return out
    else:
        rows = db.execute("""SELECT s.address, s.state FROM published_node n
            CROSS JOIN published_state s ON s.address = n.address AND s.from_seq = (
              SELECT max(from_seq) FROM published_state
              WHERE address = n.address AND from_seq <= ?)
            WHERE s.to_seq IS NULL OR s.to_seq > ?""", (at_seq, at_seq))
    return dict(rows.fetchall())


def candidate_base(db, task):
    ""


    row = _task(db, task)
    branch = db.execute("SELECT base FROM branch WHERE task=?", (task,)).fetchone()
    if branch is None or branch[0] is None or branch[0] == row["publication"]:
        return row["publication_seq"]
    pub = db.execute("SELECT seq FROM publication WHERE commit_oid=?", (branch[0],)).fetchone()
    return pub[0]


def states(db, task=None, *, candidate=False, members=None):
    ""


    if task is None:
        out = published_states(db)
    else:
        row = _task(db, task)
        seq = candidate_base(db, task) if candidate else row["publication_seq"]
        out = published_states(db, seq, members if not candidate else None) \
            if seq is not None else {}
        if candidate:
            for address, state in db.execute(
                    "SELECT address, state FROM candidate_state WHERE task=?", (task,)):
                if state == REMOVED:
                    out.pop(address, None)
                else:
                    out[address] = state


    view = View(db, task, candidate)
    for address, state in out.items():
        if state == INTERFACE and view.verified(address)[0]:
            out[address] = VERIFIED
    return out



def certification(db, digest):
    ""







    out = {"form": EVIDENCE_FORM, "digest": digest, "status": None, "certified_by": None,
           "cancelled_by": None}
    runs, open_, ended, ineligible = db.execute(
        "SELECT count(*), coalesce(sum(end_kind IS NULL), 0), "
        "coalesce(sum(end_kind IN (?, ?)), 0), coalesce(sum(unverified_seq IS NOT NULL), 0) "
        "FROM run_evidence WHERE digest=?", (END_DECLARED, END_ROUTE, digest)).fetchone()
    exceptional = db.execute("SELECT count(DISTINCT task) FROM run_exception WHERE digest=?",
                             (digest,)).fetchone()[0]
    before = db.execute("SELECT count(*) FROM task_snapshot s WHERE s.digest=? AND NOT EXISTS "
                        "(SELECT 1 FROM run_evidence r WHERE r.task=s.task)",
                        (digest,)).fetchone()[0]
    out["counts"] = {"runs": runs, "open": open_, "declared": ended, "exceptional": exceptional,
                     "ineligible": ineligible, "before_requirements": before}
    x = db.execute("SELECT * FROM run_exception WHERE digest=? ORDER BY seq LIMIT 1",
                   (digest,)).fetchone()
    if x is not None:
        out["status"] = "cancelled"
        out["cancelled_by"] = {"task": x["task"], "seq": x["seq"], "kind": x["kind"],
                               "frame": x["frame"], "step": x["step"], "reason": x["reason"],
                               "reminder": REMINDER}
        return out
    first = db.execute("SELECT task, end_seq, end_exit, end_kind FROM run_evidence WHERE digest=? "
                       "AND end_kind IN (?, ?) AND unverified_seq IS NULL ORDER BY end_seq LIMIT 1",
                       (digest, END_DECLARED, END_ROUTE)).fetchone()
    if first is not None:
        out["status"] = "certified"
        out["certified_by"] = {"task": first["task"], "seq": first["end_seq"],
                               "exit": first["end_exit"], "kind": first["end_kind"]}
    else:
        out["status"] = "not_run" if runs == 0 else "not_certified"
    return out


def _source_match(db, task, at, pid, ref, *, before=None):
    """(seq, port of the invocation's inputs or None) of the latest value of
    `ref` in invocation `at`, by the resolution the walk uses (resolve_ref),
    or None. Only port names are decoded, never a value."""
    def names(text, tag):
        record = loads(text)
        inline, refs = record if isinstance(record, list) else (record, {})
        return {k: tag(k) for k in inline.keys() | refs.keys()}

    def outputs(head):
        row = db.execute("SELECT seq, outputs FROM step_value WHERE task_id=? AND frame=? "
                         "AND step=?", (task["id"], at["frame"], head)).fetchone()
        if before is not None and row is not None and row[0] >= before:
            # Reconstruct step_value as of issue, including an earlier execution
            # of this very step. A gate closure is never a step output.
            row = db.execute(
                "SELECT e.seq, json_extract(e.body, '$.outputs') FROM checkpoint AS c "
                "JOIN event AS e ON e.seq=c.closed_seq AND e.kind='step_output' "
                "JOIN work AS w ON w.checkpoint=c.id "
                "WHERE c.task_id=? AND c.frame=? AND c.step=? AND c.closed_seq<? "
                "ORDER BY c.closed_seq DESC LIMIT 1",
                (task["id"], at["frame"], head, before)).fetchone()
            # An interval return retires the current value. Never fall back
            # to a still earlier attempt after its replacement was retired.
            if row is not None and db.execute(
                    "SELECT 1 FROM review r JOIN event e ON e.seq=r.decided_seq "
                    "JOIN json_each(e.body, '$.redirect.affected') AS a "
                    "WHERE r.task=? AND r.frame=? AND r.decision='return' "
                    "AND r.decided_seq>? AND r.decided_seq<? "
                    "AND json_extract(a.value, '$.seq')=? LIMIT 1",
                    (task["id"], at["frame"], row[0], before, row[0])).fetchone():
                return None
        return None if row is None else (row[0], names(row[1], lambda k: None))
    seed = names(at["inputs"], lambda k: k) if ".inputs." in ref else {}
    return resolve_ref(ref, pid, seed, at["inputs_seq"], outputs)


def _latest_matches(db, task, at, pid, source, *, before=None):
    """The refs of `source` giving the value the walk takes (the latest seq;
    equal-seq ties all kept, as step_inputs does): [(ref, seq, port)]."""
    hits = []
    for ref in _refs(source):
        m = _source_match(db, task, at, pid, ref, before=before)
        if m is not None:
            hits.append((ref, m[0], m[1]))
    latest = max((s for _, s, _ in hits), default=None)
    return [h for h in hits if h[1] == latest]


def _origin_event(db, seq):
    """The facts of the event at `seq` (one keyed read; the checkpoint and
    frame ids are extracted in SQL, the body is not loaded; a task_created
    body, which can carry pinned contents, is not parsed)."""
    ev = db.execute("SELECT kind, step, actor, by_hand, CASE WHEN kind='task_created' THEN NULL "
                    "ELSE json_extract(body, '$.checkpoint') END AS checkpoint, "
                    "CASE WHEN kind='task_created' THEN NULL "
                    "ELSE json_extract(body, '$.frame') END AS frame FROM event "
                    "WHERE seq=?", (seq,)).fetchone()
    return {"seq": seq, "kind": ev["kind"], "step": ev["step"], "actor": ev["actor"],
            "by_hand": bool(ev["by_hand"]),
            "checkpoint": ev["checkpoint"] if isinstance(ev["checkpoint"], str) else None,
            "frame": ev["frame"] if isinstance(ev["frame"], str) else ""}


ORIGIN_LIMIT = 64       # origins listed per input port (the chain is bounded by CALL_DEPTH)


def _trace_origin(db, ctx, task, at, port, seen):
    ""







    via, origins = [], []
    frontier = [(at, port)]
    while frontier:
        at, port = frontier.pop(0)
        if (at["frame"], port) in seen:
            continue
        seen.add((at["frame"], port))
        f = db.execute("SELECT parent FROM frame WHERE task=? AND id=?",
                       (task["id"], at["frame"])).fetchone()
        call = _origin_event(db, at["inputs_seq"])
        hop = {"frame": at["frame"], "port": port, "call_seq": at["inputs_seq"],
               "call_step": call["step"], "checkpoint": call["checkpoint"],
               "caller_frame": call["frame"]}
        via.append(hop)
        if f is None or call["kind"] != "checkpoint_issued" or call["frame"] != f["parent"]:
            return via, origins, "call_not_found"
        parent = here_of(db, task, f["parent"])
        obj = ctx.definition(db, task, parent["process"])
        step = _steps(obj).get(call["step"], {})
        sources = step.get("sources") if isinstance(step.get("sources"), dict) else {}
        source = sources.get(port)
        hop["source"] = source
        c = carrier_source(source)
        if c is not None:
            hop["carrier"] = c[0]
            return via, origins, "carrier"
        matches = _latest_matches(db, task, parent, obj["definition"].get("id"), source)
        if not matches:
            return via, origins, "unresolved"
        for ref, s, p in matches:
            if s >= at["inputs_seq"]:
                # the caller's value was replaced after the call took it: not
                # followed further (no history scan)
                return via, origins, "replaced_after_call"
            if p is not None and parent["frame"]:
                frontier.append((parent, p))
                continue
            if len(origins) >= ORIGIN_LIMIT:
                return via, origins, "limit"
            origins.append(dict(_origin_event(db, s), ref=ref,
                                origin="creation" if p is not None else "output"))
    return via, origins, None


def input_provenance(db, ctx, task, frame, step_id):
    ""









    at = here_of(db, task, frame)
    obj = ctx.definition(db, task, at["process"])
    step = _steps(obj).get(step_id, {})
    pid = obj["definition"].get("id")
    sources = step.get("sources") if isinstance(step.get("sources"), dict) else {}
    out = {}
    for port in step.get("inputs") if isinstance(step.get("inputs"), list) else []:
        if not isinstance(port, dict) or not isinstance(port.get("name"), str):
            continue
        name, src = port["name"], sources.get(port["name"])
        item = out[name] = {"source": src, "from": []}
        c = carrier_source(src)
        if c is not None:
            item["carrier"] = c[0]
            continue
        for ref, s, p in _latest_matches(db, task, at, pid, src):
            hit = dict(_origin_event(db, s), ref=ref)
            if p is None or not at["frame"]:
                direct = dict(hit, origin="creation" if p is not None else "output")
                hit.update(origin=direct["origin"], via=[], origins=[direct], complete=True,
                           stopped=None)
            else:
                via, origins, stop = _trace_origin(db, ctx, task, at, p, set())
                hit.update(origin="call", via=via, origins=origins, complete=stop is None,
                           stopped=stop)
            item["from"].append(hit)
    return out


def _exception_row(x):
    return {"seq": x["seq"], "kind": x["kind"], "frame": x["frame"], "step": x["step"],
            "checkpoint": x["checkpoint"], "work": x["work"], "reason": x["reason"],
            "retried_seq": x["retried_seq"]}


RETRY_NOTE = ("A retry (read.failure = this seq) runs the same step again with the same inputs, "
              "pinned method and execution version. A failure that follows from these inputs or "
              "this method can happen again; not every failure does (a timeout or a spent "
              "budget may not).")
ABANDON_NOTE = ("The inputs already accepted stay consumed. To give different input, only a "
                "person may decide to abandon this run and start a new one.")


def run_evidence(db, ctx, task_id):
    ""










    task = _task(db, task_id)
    ev = _evidence(db, task_id)
    out = {"form": EVIDENCE_FORM, "task": task_id, "marked": ev is not None,
           "state": task["state"], "digest": None, "paused": None, "failures": [],
           "exceptions": [], "end": None, "verified": None, "unverified": [],
           "unverified_executed": []}
    if ev is None:
        return out
    out.update(digest=ev["digest"], verified=loads(ev["verified"]),
               unverified=loads(ev["unverified"]))
    rows = db.execute("SELECT * FROM run_exception WHERE task=? ORDER BY seq",
                      (task_id,)).fetchall()
    out["exceptions"] = [_exception_row(x) for x in rows]
    out["failures"] = [_exception_row(x) for x in rows if x["kind"] in FAILURE_CODES]
    if ev["end_kind"] is not None:
        out["end"] = {"kind": ev["end_kind"], "exit": ev["end_exit"], "seq": ev["end_seq"],
                      "outcome": ev["end_exit"] if ev["end_kind"] in (END_DECLARED, END_ROUTE)
                      else None}
    if ev["unverified_seq"] is not None:
        seen = {}
        for r in db.execute(
                "SELECT w.frame, w.step, c.closed_seq FROM work w JOIN checkpoint c "
                "ON c.id=w.checkpoint WHERE w.task=? AND c.holder='system' "
                "AND c.closed_seq IS NOT NULL ORDER BY w.seq", (task_id,)):
            if ev["end_kind"] == ABANDONED and r["closed_seq"] == ev["end_seq"]:
                continue        # a held checkpoint the abandonment closed: no output
            process = here_of(db, task, r["frame"])["process"]
            rule = _steps(ctx.definition(db, task, process)).get(r["step"], {}).get("rule")
            if rule in out["unverified"]:
                seen.setdefault((rule, step_address(process, r["step"]), r["frame"]),
                                r["closed_seq"])
        out["unverified_executed"] = [
            {"rule": k[0], "step": k[1], "frame": k[2], "seq": s}
            for k, s in sorted(seen.items(), key=lambda kv: kv[1])] or [
            {"rule": ev["unverified_rule"], "step": None, "frame": None,
             "seq": ev["unverified_seq"]}]
    if ev["paused"] is not None:
        x = next(r for r in rows if r["seq"] == ev["paused"])
        p = {"seq": x["seq"], "code": x["kind"], "step": x["step"], "frame": x["frame"],
             "checkpoint": x["checkpoint"], "reason": x["reason"], "work": x["work"],
             "gate": _gate(db, task_id), "issued_seq": None}
        if x["checkpoint"] is not None:
            p["issued_seq"] = db.execute("SELECT issued_seq FROM checkpoint WHERE id=?",
                                         (x["checkpoint"],)).fetchone()[0]
        p["inputs"] = input_provenance(db, ctx, task, x["frame"], x["step"])
        carrier = _carrier_of(db, task_id)
        p["carrier"] = None if carrier is None else {
            "task": carrier, "held": True, "open_runs": open_runs(db, carrier),
            "why": f"run {task_id} has not ended: it is paused after this failure, so the "
                   "carrier stays occupied (carrier_busy) until a retry lets the run reach an "
                   "exit or a person abandons it"}
        p["retry"], p["abandon"] = RETRY_NOTE, ABANDON_NOTE
        out["paused"] = p
    return out
