"""In-memory model selection for the read-only Supervisor interface.

The trusted owner keeps one hub per isolated kernel, on its owning thread.
Only register/describe requests and their JSON replies cross the boundary.
Peer labels are public identifiers. Authentication and live appointments
belong to the owner. A primary designation grants no hand-back authority.
"""

from collections.abc import Callable
from dataclasses import asdict, dataclass

from . import assembly, library
from .canonical import digest
from .projections import Refused
from .supervisor import Reader
from .wrappers import ACTOR


@dataclass(frozen=True, slots=True)
class Peer:
    actor: str
    model: str
    version: str
    instance: str
    session: str

    def __post_init__(self):
        if (type(self.actor) is not str or not self.actor.startswith("agent:")
                or not ACTOR.fullmatch(self.actor) or not self.actor.isprintable()):
            raise Refused("invalid_peer", "Expected a named agent")
        for label in (self.model, self.version, self.instance, self.session):
            if type(label) is not str or not label or not label.isprintable() or label != label.strip():
                raise Refused("invalid_peer", "Expected nonblank printable model identifiers")


@dataclass(frozen=True, slots=True)
class _Plan:
    snapshot: str
    assembly_seq: int
    publication: str
    publication_seq: int
    tip: tuple[int, str]
    primary: Peer
    readers: tuple[Peer, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class _ModelReader(Reader):
    _store: object
    _identity: Peer
    _grant: Callable
    _selection: Callable

    @property
    def _peer(self):
        return self._identity.actor

    def _authorize(self, task):
        Reader._authorize(self, task)
        if task is not None and self._selection(task) is None:
            raise Refused("access_denied", "The owner must select this session for the task")

    def _view(self, task):
        card, row, checkpoint = Reader._view(self, task)
        primary, assignment = (False, None) if task is None else self._selection(task)
        card.update(asdict(self._identity), primary=primary, assignment=assignment)
        # Include the original binding to the publication sequence, head and checkpoint.
        card["binding"] = digest(card)
        return card, row, checkpoint


class ModelHub:
    """Hub-local appointments and plans. Each task binds once per store open."""

    def __init__(self, kernel, peers, *, grant):
        self._store = getattr(kernel, "store", None)
        repo = getattr(self._store, "repo", False)
        if repo is False or (repo is not None and not self._store.disk_owner()):
            raise Refused("bad_registration",
                          "Expected an isolated memory store or an active disk owner")
        if not callable(grant) or type(peers) not in (list, tuple) or not peers:
            raise Refused("invalid_roster", "Expected a roster and a live appointment lookup")
        self._grant = grant
        self._sessions = {}
        instances = {}
        for peer in peers:
            if type(peer) is not Peer or peer.session in self._sessions:
                raise Refused("invalid_roster", "Expected distinct registered sessions")
            model = (peer.model, peer.version)
            if instances.setdefault(peer.instance, model) != model:
                raise Refused("invalid_roster", "An instance must identify one model version")
            self._sessions[peer.session] = peer
        self._plans = {}
        self._bound = {}
        # Only duplicate prevention spans hubs. No roster, grant or view is shared.
        self._claimed = vars(self._store).setdefault("_model_access_bound_tasks", set())

    def _active_owner(self):
        if self._store.repo is not None and not self._store.disk_owner():
            raise Refused("bad_registration",
                          "Expected an isolated memory store or an active disk owner")

    def _check(self, peer):
        if type(peer) is not Peer or self._sessions.get(peer.session) is not peer:
            raise Refused("unknown_peer", "Expected an owner-registered peer")
        self._active_owner()

    def reader(self, peer):
        """Return the read-only port for the owner's authenticated roster entry."""
        self._check(peer)

        def selection(task):
            return self._bound.get(task, {}).get(peer)

        return _ModelReader(self._store, peer, lambda: self._grant(peer), selection)

    def plan(self, snapshot, *, primary, readers=()):
        """Select sessions after Kernel.assemble and before Kernel.start."""
        self._check(primary)
        if type(readers) is not tuple:
            raise Refused("invalid_selection", "Expected a tuple of readers")
        for peer in readers:
            self._check(peer)
        if primary in readers or len(set(readers)) != len(readers):
            raise Refused("invalid_selection", "Select each session only once")
        if type(snapshot) is not str or not snapshot.isascii():
            raise Refused("unknown_snapshot", "Expected an assembly digest")
        with self._store.snapshot():
            db = self._store.db
            pub = library.current(db)
            # Starting with process= also registers an implicit assembly.
            # Require a real, explicit assembly under this publication.
            recorded = pub and db.execute(
                    "SELECT e.seq FROM assembly a JOIN event e ON e.seq=a.seq "
                    "WHERE a.digest=? AND e.kind='assembly_recorded' AND e.seq>?",
                    (snapshot, pub["seq"])).fetchone()
            if recorded is None:
                raise Refused("unknown_snapshot", "Assemble under the current publication first")
            try:
                assembly.read(db, snapshot)
            except ValueError:
                raise Refused("invalid_snapshot", "Cannot verify the assembly") from None
            plan = _Plan(snapshot, recorded["seq"], pub["commit_oid"], pub["seq"],
                         self._store._tip(db), primary, readers)
        token = object()
        self._plans[token] = plan
        return token

    def bind(self, plan, *, task):
        """Consume the issued plan on a matching start and return its assignment digest."""
        if type(plan) is not object or plan not in self._plans:
            raise Refused("unknown_plan", "Expected an unused plan from this hub")
        if type(task) is not str or not task.isascii() or task in self._claimed:
            raise Refused("invalid_binding", "Expected a new task without an assignment")
        p = self._plans[plan]
        self._active_owner()
        with self._store.snapshot():
            db = self._store.db
            # A later assembly can have the very same digest as a rolled-back one.
            ranges = self._store.active_ranges(db, after=p.assembly_seq - 1)
            if not any(start <= p.assembly_seq <= end for start, end in ranges):
                raise Refused("invalid_binding", "The planned assembly was rolled back")
            row = db.execute(
                "SELECT e.hash FROM task t JOIN task_snapshot s ON s.task=t.id "
                "JOIN event e ON e.seq=t.created_seq AND e.subject=t.id "
                "WHERE t.id=? AND t.created_seq>? AND s.digest=? AND t.publication=? "
                "AND t.publication_seq=? AND e.kind='task_created' "
                "AND json_type(e.body, '$.parameters') IS NULL",
                (task, p.tip[0], p.snapshot, p.publication, p.publication_seq)).fetchone()
            if row is None:
                raise Refused("invalid_binding", "Expected a later start with the planned snapshot")
            assignment = digest(dict(snapshot=p.snapshot, assembly_seq=p.assembly_seq,
                                     publication=p.publication,
                                     publication_seq=p.publication_seq, tip=list(p.tip),
                                     primary=asdict(p.primary), readers=[asdict(r) for r in p.readers],
                                     task=task, creation=row["hash"]))
        self._bound[task] = {peer: (peer is p.primary, assignment)
                             for peer in (p.primary, *p.readers)}
        self._claimed.add(task)
        del self._plans[plan]
        return assignment
