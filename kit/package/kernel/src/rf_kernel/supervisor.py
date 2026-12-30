"""Owner-side, read-only discovery at a committed wait in an isolated memory store.

The owner supplies the authenticated peer and a live appointment lookup. Only
the JSON arguments and results of register/describe cross that boundary. A
binding identifies a view and carries no authority to read, decide or write.
"""

from dataclasses import dataclass

from . import assembly, dependencies, fork_join, gitlib, interfaces, library, projections, schema
from .canonical import canonical_bytes, digest, loads
from .projections import Refused
from .wrappers import ACTOR, WRAPPERS


@dataclass(frozen=True, slots=True)
class Access:
    actor: str
    prepare: bool = False
    tasks: frozenset[str] = frozenset()


_PREPARE = ("words.record", "assembly.create", "schema.requirement", "schema.contract",
            "library.lookup")
_EXECUTE = ("task.checkpoint", "task.members", "task.member", "task.requirement")


def _guide(key):
    """Return fresh JSON. These signatures describe separately authorized owner calls."""
    if key == "words.record":
        return {
            "signature": "Kernel.record_words(record, *, actor, owner, authorized=())",
            "required": ["id", "text", "source", "speaker", "said_at", "question"],
            "optional": ["note", "corrects"],
            "authority": "Trusted memory owner only. The person who owns the record or an "
                         "appointed recorder may transcribe. The owner supplies all identities "
                         "and appointments outside the record. Recording grants no authority.",
            "record": "Use a fresh [a-z][a-z0-9_]* id and nonblank texts. Preserve literal text "
                      "and speaker. Use null for no question. Append corrections under a new id "
                      "with corrects pointing to the active original by id and digest.",
            "digest": "Lowercase SHA-256 of the exact UTF-8 text",
        }
    if key == "assembly.create":
        return {
            "signature": "Kernel.assemble(process, parameters=None, *, publication, "
                         "series_id=None, name=None, description=None, actor='system')",
            "start": "Kernel.start(label=None, process=None, inputs=None, *, actor='system', "
                     "publication, wrappers=None, carrier=None, snapshot=None, parameters=None, "
                     "requirement=None)",
            "publication": "Both calls require publication=card['publication']. Register again "
                           "if the publication moves.",
            "process": "Use an entry process path from the registered publication. A name "
                       "creates a series. Use series_id alone to extend an existing series.",
            "parameters": {"holders": "map declared wrapper kinds to appointed agent:<name> "
                                      "or person:<name> identities matching holder_roles",
                           "person_review": "boolean enabling declared person reviews",
                           "wrappers": "list of placements on the entry process",
                           "task_requirements": "optional nonempty list of {id, text, word_refs, "
                                                 "targets} with unique ids, word_refs to existing "
                                                 "records and distinct targets {process, step} for "
                                                 "an Agent step or {process, step, branch} for an "
                                                 "agent branch at a root fork step; matching "
                                                 "checkpoints receive {id, text, word_refs, seq, "
                                                 "digest}"},
            "holder_roles": {kind: role for kind, (role, _) in WRAPPERS.items()},
            "holder": "Use the full appointed identity for each placement. Different wrapper "
                      "kinds must have different holders. Independent reviewers cannot be authors "
                      "of the work under review.",
            "placement": ["wrapper", "process", "step", "at", "holder"],
            "at": list(assembly.SIDES),
            "single_step": "Use all five placement fields as strings. The process is the wrapper "
                           "path and step is the target step id. A gate declared directly in a "
                           "step's before or after list takes only wrapper and process.",
            "interval": "Only a task placement with wrapper=independent_review and at=after may "
                        "add interval with exactly version (integer 2) and start (step id). The "
                        "inclusive path from start to step must be reachable, acyclic and serial "
                        "with one route in and out per step, no calls, parallel steps or other gates. "
                        "The wrapper entry declares required text decision and optional text reason "
                        "and step. A return needs a nonblank reason and defaults to start unless "
                        "it names a step inside the interval. Assembly rejects any other task-level "
                        "independent review that can redirect freely through its step output, even "
                        "outside the interval. The third actual return of the same work at the "
                        "same placement ends the run as nonconvergent. If the kernel reports "
                        "unsafe_writes, the run stops without automatic redo. The third-return "
                        "exit takes precedence.",
            "result": "Read back the returned digest with Kernel.snapshot(digest). To run it use "
                      "Kernel.start(publication=card['publication'], snapshot=digest, "
                      "inputs=inputs, requirement=requirement). The snapshot fixes process, "
                      "parameters and wrappers. See schema.requirement for confirmation.",
        }
    if key == "schema.requirement":
        return {
            "required": list(projections.REQUIREMENT_FIELDS[:4]),
            "requirement": "nonblank text",
            "acceptance": "nonempty list of nonblank texts",
            "cited_words": "nonempty list of nonblank texts, treated as prose",
            "confirmation": {"words": "nonblank text", "at": "nonblank text"},
            "snapshot": "Optional lowercase SHA-256 digest matching the execution version",
            "word_refs": "Optional nonempty list of {id, digest} with unique ids. Explicit "
                         "references must match active records at admission.",
        }
    if key == "schema.contract":
        return {
            "formats": dict(dependencies.V2),
            "allowed": {"protocol": [*schema.PROTOCOL_FIELDS, "requires", "word_refs"],
                        "process": [*schema.PROCESS_FILE_FIELDS, "word_refs"],
                        "rule": [*schema.RULE_FILE_FIELDS, "word_refs"],
                        "definition": {k: list(v) for k, v in schema.DEFINITION_FIELDS.items()},
                        "port": list(schema.PORT_FIELDS)},
            "required": {"protocol": [*schema.PROTOCOL_FIELDS, "requires"],
                         "process": list(schema.PROCESS_FILE_FIELDS),
                         "rule": list(schema.RULE_FILE_FIELDS),
                         "definition": ["id"], "port": ["name", "type"]},
            "builtin_types": list(interfaces._TYPES),
            "output_check": "Outputs need unique declared names. Each output is required unless "
                            "required=false. Builtin types use exact JSON types, so boolean and "
                            "integer are distinct. For record and list only the outer object or "
                            "array is checked. Other types are names only. The model must still "
                            "check contents and business requirements.",
            "requires": "Map external member paths to interface digests. External wrapper "
                        "processes require {interface, entry} binding the entry role and ports. "
                        "Wrapper targets cannot declare fork/join pairs.",
            "word_refs": "Optional explicit references as in schema.requirement",
        }
    if key == "library.lookup":
        return {
            "scope": "Ask the authorized owner to check the registered publication before lookup.",
            "publication": "Kernel.published()",
            "members": "Kernel.states()",
            "assembly": "Kernel.snapshot(digest)",
            "pinned": "For an appointed run, register(task=task) and use task.members followed "
                      "by task.member with an exact returned path.",
        }
    raise Refused("unknown_key", "Unknown preparation key")


def _checkpoint(db, task):
    row = db.execute("SELECT id, holder, step, issued_seq, frame, execution FROM checkpoint "
                     "WHERE task_id=? AND state='open'", (task,)).fetchone()
    # An aggregate has id=None. No sibling is presented as the task's token.
    return dict(row) if row else fork_join.aggregate(db, task)


def _issued_requirements(db, checkpoint):
    seq = checkpoint.get("issued_seq") if type(checkpoint) is dict else None
    if type(seq) is not int:
        return None
    row = db.execute("SELECT json_extract(body, '$.task_requirements') FROM event "
                     "WHERE seq=? AND kind='checkpoint_issued'", (seq,)).fetchone()
    value = loads(row[0]) if row is not None and type(row[0]) is str else None
    return value if type(value) is list else None


def _requirement(db, task, pin):
    row = db.execute("SELECT json_extract(body, '$.requirement') FROM event "
                     "WHERE seq=? AND kind='task_created' AND subject=?",
                     (task["created_seq"], task["id"])).fetchone()
    if row is None:
        raise Refused("missing_start", "Missing task creation record")
    record = loads(row[0]) if row[0] is not None else None
    if record is not None and (projections.requirement_finding(record) or record.get("snapshot") != pin):
        raise Refused("requirement_conflict", "Requirement does not match the pinned run")
    return {"recorded": record is not None, "record": record,
            "word_ref_status": "verified_at_start" if record and "word_refs" in record else "unverified"}


def _member(db, task, members, path):
    if type(path) is not str or path not in members:
        raise Refused("not_a_member", "Expected an exact path from task.members")
    pin = members[path]
    commit = library.get(db, task["publication"], "commit")
    if gitlib.commit_tree(commit) != task["tree"]:
        raise Refused("snapshot_mismatch", "Task tree differs from its publication")
    oid = library.tree_at(db, task["tree"], path)
    if oid is None:
        raise Refused("missing_member", "Missing pinned source")
    data = library.read_file(db, oid)
    actual = library.file_subtree(path.rsplit("/", 1)[-1], data)
    definition = loads(data)
    if not actual or actual != pin["digest"] or canonical_bytes(definition) != canonical_bytes(pin["file"]):
        raise Refused("snapshot_mismatch", "Source differs from the pinned member")
    return {"path": path, "digest": actual, "definition": definition}


class Reader:
    def __init__(self, kernel, *, peer=None, grant=None):
        self._store, self._peer, self._grant = kernel.store, peer, grant

    def _authorize(self, task):
        grant = self._grant() if callable(self._grant) else None
        if (type(grant) is not Access or type(grant.actor) is not str
                or type(self._peer) is not str or not ACTOR.fullmatch(self._peer)
                or grant.actor != self._peer or type(grant.prepare) is not bool
                or type(grant.tasks) is not frozenset
                or not (grant.prepare if task is None else
                        type(task) is str and task and task in grant.tasks)):
            raise Refused("access_denied", "A current appointment for this view is required")

    def _view(self, task):
        self._authorize(task)
        db = self._store.db
        row = checkpoint = head = pin = None
        if task is None:
            pub = library.current(db)
            publication, seq = (pub["commit_oid"], pub["seq"]) if pub else (None, None)
            mode, keys = "prepare", _PREPARE
            instruction = ("Read-only preparation. Call describe(card, key) for recording, "
                           "schemas, library queries or assembly. Writes require separate authority.")
        else:
            row = db.execute("SELECT id, publication, publication_seq, tree, created_seq FROM task "
                             "WHERE id=?", (task,)).fetchone()
            pin = self._store.ctx.snapshot_id(db, task)
            head = self._store.head("runs", task)
            if row is None or not pin or not head:
                raise Refused("unknown_snapshot", "Expected an active task record with a snapshot")
            publication, seq = row["publication"], row["publication_seq"]
            checkpoint = _checkpoint(db, task)
            mode, keys = "execute", _EXECUTE
            instruction = ("Read-only task view. Call describe(card, key). For task.member add "
                           "path from task.members. Re-register on progress. Only the assembled "
                           "contract governs decisions and hand-back.")
        card = dict(mode=mode, actor=self._peer, publication=publication, task=task,
                    snapshot=pin, instruction=instruction, keys=list(keys))
        if self._store.repo is None:
            card["binding"] = digest([card, seq, head, checkpoint])
        else:
            card["binding"] = digest([card, seq, head, checkpoint, self._store._opening])
        return card, row, checkpoint

    def register(self, *, task=None, **extra):
        if extra or (self._store.repo is not None and not self._store.disk_owner()):
            raise Refused("bad_registration",
                          "Use register() or register(task=...) on memory or an active disk owner")
        with self._store.snapshot():
            return self._view(task)[0]

    def describe(self, card, key, **kwargs):
        if (self._store.repo is not None and not self._store.disk_owner()) \
                or type(card) is not dict or "task" not in card:
            raise Refused("bad_registration",
                          "Expected a registration on memory or an active disk owner")
        with self._store.snapshot():
            current, row, checkpoint = self._view(card["task"])
            try:
                if canonical_bytes(current) != canonical_bytes(card):
                    raise Refused("stale_registration", "Register the current view again")
                if type(key) is not str or key not in current["keys"]:
                    raise Refused("unknown_key", "Key unavailable in this mode")
                if kwargs.keys() != ({"path"} if key == "task.member" else set()):
                    raise Refused("bad_arguments", "Only task.member takes a path")
                db, pin = self._store.db, current["snapshot"]
                if row is None:
                    value = _guide(key)
                elif key == "task.checkpoint":
                    value = checkpoint
                    scoped = _issued_requirements(db, checkpoint)
                    if scoped is not None:
                        value = {**checkpoint, "task_requirements": scoped}
                elif key == "task.requirement":
                    value = _requirement(db, row, pin)
                else:
                    members = assembly.read(db, pin)["members"]
                    value = sorted(members) if key == "task.members" else _member(
                        db, row, members, kwargs["path"])
            except Refused:
                raise
            except ValueError:
                raise Refused("invalid_view", "Invalid registration or pinned source") from None
            return {"key": key, "binding": current["binding"], "value": value}
