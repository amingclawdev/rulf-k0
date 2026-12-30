"""Git object references carried by physical kernel events."""
from . import assembly, gitlib, values
from .canonical import loads

_CHANGES = {"node_written", "node_attached", "verification_recorded"}
HISTORY_KINDS = _CHANGES | {"snapshot_assembled", "assembly_recorded", "task_created",
                            "checkpoint_issued"}
_KINDS = HISTORY_KINDS | {"step_output"}


def _commits(record, *fields):
    for field in fields:
        oid = record.get(field)
        if oid is not None and oid != "":
            yield oid, "commit"


def history_refs(kind, body):
    """Library roots by event field. Encoded port and assembly roots are separate."""
    if kind in _CHANGES:
        git = body["git"]
        yield from _commits(git, "commit", "parent")
        yield from _commits(body, "head")
        yield git["tree"], "tree"
    elif kind == "snapshot_assembled":
        yield from _commits(body, "head", "base", "commit")
        yield body["tree"], "tree"
    elif kind in ("task_created", "assembly_recorded"):
        yield from _commits(body, "publication")
        if kind == "task_created":
            # The synthesized pre-publication empty tree is a consistency claim.
            if body.get("publication") is not None:
                yield body["tree"], "tree"
            yield from _commits(body.get("carrier") or {}, "head")
    elif kind == "checkpoint_issued" and "seen" in body:
        seen = body["seen"]
        yield from _commits(seen, "head", "base", "basis")
        yield from _commits(seen.get("changes") or {}, "head", "base")


def event_refs(kind, body):
    yield from assembly.event_roots(kind, body)
    yield from history_refs(kind, body)


class Inventory:
    """Follow typed links once per distinct object in a caller's read snapshot."""

    def __init__(self, db, roots, *, indexed=False):
        self.kinds, self.raw, self.parents, self.errors = {}, {}, set(), []
        pending = []
        for oid, kind in roots:
            if isinstance(oid, str) and gitlib.NAME.fullmatch(oid):
                pending.append((oid, kind))
            else:
                self.errors.append(f"invalid_name {oid!r}")
        pending = list(dict.fromkeys(pending))
        direct = set(pending)
        while pending:
            oid, kind = pending.pop()
            if oid in self.kinds:
                if self.kinds[oid] != kind:
                    self.errors.append(f"conflicting_kind {oid}: {self.kinds[oid]} and {kind}")
                continue
            self.kinds[oid] = kind
            known = indexed and db.execute(
                "SELECT kind FROM physical_object WHERE oid=?", (oid,)).fetchone()
            if known and known[0] != kind:
                self.errors.append(f"conflicting_kind {oid}: {known[0]} and {kind}")
                continue
            if known and (oid, kind) not in direct:
                continue
            row = db.execute("SELECT raw FROM object WHERE oid=?", (oid,)).fetchone()
            raw = row[0] if row else None
            try:
                if known:
                    gitlib.verify_raw(oid, raw, kind)
                    continue
                links = gitlib.links(oid, raw, kind)
            except gitlib.ObjectError as exc:
                self.errors.append(str(exc))
                continue
            self.raw[oid] = raw
            pending.extend(links)
            self.parents.update(child for child, target in links if target == "commit")

    def require(self):
        if self.errors:
            raise values.Finding(*sorted(set(self.errors)))
        return self


def history(db):
    """Read the relevant physical event fields for explicit export maintenance."""
    kinds = sorted(_KINDS)
    placeholders = ",".join("?" for _ in kinds)
    roots, errors = [], []
    for seq, kind, raw in db.execute(
            f"SELECT seq, kind, body FROM event WHERE kind IN ({placeholders}) ORDER BY seq",
            kinds):
        try:
            roots.extend(event_refs(kind, loads(raw)))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            errors.append(f"event {seq}: cannot read object references ({exc})")
    inventory = Inventory(db, roots)
    inventory.errors.extend(errors)
    return inventory


def index_event(db, kind, body):
    """Index newly required objects and return their already checked bytes."""
    inventory = Inventory(db, event_refs(kind, body), indexed=True).require()
    db.executemany("INSERT INTO physical_object VALUES (?,?)",
                   ((oid, inventory.kinds[oid]) for oid in inventory.raw))
    return inventory.raw
