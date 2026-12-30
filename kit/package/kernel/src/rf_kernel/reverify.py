""


















import heapq

from . import library, parallel_definition, projections
from .canonical import loads
from .loader import PROCESS_SUFFIX, RULE_SUFFIX, path_error, valid_id

FORM = 1

# statuses (facts of both sides, never advice)
REMOVED, NEW, INVALIDATED, RETAINED, REVERIFIED, UNKNOWN = (
    "removed", "new", "invalidated", "retained", "reverified", "unknown")
STATUSES = (REMOVED, NEW, INVALIDATED, RETAINED, REVERIFIED, UNKNOWN)

# refusals of a version reference (named, before any calculation)
UNKNOWN_PUBLICATION = "unknown_publication"     # no event at that seq
NOT_A_PUBLICATION = "not_a_publication"         # an event, but not a publication
UNDONE_PUBLICATION = "undone_publication"       # a publication a rollback undid
BASE_AFTER_TARGET = "base_after_target"         # chronology: the base must come first
REVERIFY_UNAVAILABLE = "reverify_unavailable"   # a store without the step 3 tables
NOT_A_LIBRARY_TASK = "not_a_library_task"       # task_id names a process run, not a library task



INVALID = "invalid"
REUSABLE = "reusable_not_skippable"
INSUFFICIENT = "insufficient_evidence"
NO_OWN = "no_own_verification"
GONE = "removed"

LIMITS = (
    "Advice only, not a gate: this read writes nothing, verifies nothing and permits no skip; "
    "every row keeps skip false, and a reusable record is no permission to leave out a "
    "required or acceptance check.",
    "before/after are the kernel's own Verified judgment at each version (the read "
    "`verification` at that version); status and advice are derived from them and change "
    "no judgment.",
    "Execution meaning is compared only through what the kernel's judgment compares (the "
    "member, bound rule, method and cases digests, a process's steps, system steps and "
    "calls). A change outside them (the interpreter, host behaviour, data a method reads, "
    "wrappers, the index file) is not seen here: unknown, never unaffected.",
    "The host-native method check uses the host loaded now, for both versions, as every "
    "present read of Verified does.",
    "cases.expected counts the cases in the suite attached at the target (for a step: its "
    "bound rule's at the target). It is not a count of executions observed, and a suite "
    "attached after the target is never read.",
    "Membership is the kernel's state rows of each version (a candidate: its base overlaid "
    "by its own rows). A draft's load findings are not evaluated here; a member file still "
    "present but unread at the target is reported unknown, not removed.",
    "The dependency graph (cycles, self-calls, dangling calls and rules, completeness) is "
    "the target's definitions against the target's members only. Removed processes are "
    "ordered after it by the base's definitions among themselves; their edges never join "
    "the target graph. graph.complete false means the order and the advice rest on a "
    "partial graph: a process file not read, a malformed step entry, a call to a "
    "non-member or a step bound to a rule that is not a member makes it false.",
    "A caller's Verified does not re-check its old cases against a called process's present "
    "exits. After a callee changes, the caller's earlier record "
    "may count again. counts stays the kernel's; the advice adds callee_changed and verify.",
)


class _ReadOnly:
    """The connection as this read sees it: SELECT only, counted."""

    def __init__(self, db):
        self._db = db
        self.queries = 0

    def execute(self, sql, params=()):
        words = sql.lstrip().split(None, 1)
        if not words or words[0].upper() != "SELECT":
            raise AssertionError(f"reverify issues reads only, not {words[:1]}")
        self.queries += 1
        return self._db.execute(sql, params)


class _At(projections.View):
    """The kernel's View at one version, memoised for the length of one
    read (a pure function of one snapshot): an explicit publication `seq`,
    or a task's candidate (its base plus overlay)."""

    def __init__(self, db, *, seq=None, task=None):
        if task is not None:
            super().__init__(db, task, candidate=True)
        else:
            super().__init__(db)
            self.seq = seq          # explicit: a real effective publication, checked
        self._rows, self._records, self._judged = {}, {}, {}

    def _get(self, own, table, address):
        key = (own, address)
        if key not in self._rows:
            self._rows[key] = super()._get(own, table, address)
        return self._rows[key]

    def record(self, seq):
        if seq not in self._records:
            self._records[seq] = super().record(seq)
        return self._records[seq]

    def verified(self, address, seen=()):
        key = (address, tuple(seen))
        if key not in self._judged:
            self._judged[key] = super().verified(address, seen)
        return self._judged[key]


# -- the version references ----------------------------------------------------
def check_seq(value, field):
    if type(value) is not int or value < 0:
        raise projections.Malformed(field, "A publication seq (an integer >= 0)")


def check_required(required):
    """The task's explicit requirement addresses: a list of texts, each a
    rule or process path or a step address. Returns them, deduplicated in order."""
    if isinstance(required, (str, bytes)) or not isinstance(required, (list, tuple)):
        raise projections.Malformed("required", "A list of addresses")
    out = []
    for i, a in enumerate(required):
        path, sep, sid = a.partition("#") if type(a) is str else ("", "", "")
        why = "a string" if type(a) is not str else path_error(path)
        if why is None and sep and not (path.endswith(PROCESS_SUFFIX) and valid_id(sid)):
            why = "a step address is <process path>#<step id>"
        if why is not None:
            raise projections.Malformed(f"required/{i}", f"Not an address: {why}")
        if a not in out:
            out.append(a)
    return out


def publication(db, seq, field):
    """The effective publication at `seq`, or a named refusal."""
    row = db.execute("SELECT seq, task, commit_oid, tree FROM publication WHERE seq=?",
                     (seq,)).fetchone()
    if row is not None:
        return row
    ev = db.execute("SELECT kind FROM event WHERE seq=?", (seq,)).fetchone()
    if ev is None:
        raise projections.Refused(UNKNOWN_PUBLICATION, f"No event {seq}", field)
    if ev["kind"] == "snapshot_assembled":
        raise projections.Refused(UNDONE_PUBLICATION,
                                  f"Publication {seq} is not on the effective history", field)
    raise projections.Refused(NOT_A_PUBLICATION, f"Event {seq} is a {ev['kind']}, "
                              "not a publication", field)


# -- members and graph of one version -------------------------------------------
def _published_members(db, seq):
    """{address: kind} of the state rows in force at publication `seq`
    (the kernel's pinned read, with the kind)."""
    rows = db.execute("""SELECT s.address, s.kind FROM published_node n
        CROSS JOIN published_state s ON s.address = n.address AND s.from_seq = (
          SELECT max(from_seq) FROM published_state
          WHERE address = n.address AND from_seq <= ?)
        WHERE s.to_seq IS NULL OR s.to_seq > ?""", (seq, seq))
    return {a: k for a, k in rows.fetchall()}


def _candidate_members(db, task, base_seq):
    out = {} if base_seq is None else _published_members(db, base_seq)
    for a, k, state in db.execute("SELECT address, kind, state FROM candidate_state "
                                  "WHERE task=? ORDER BY address", (task,)):
        if state == projections.REMOVED:
            out.pop(a, None)
        else:
            out[a] = k
    return out


class _Graph:
    """The process files of one version, read by path from its tree."""

    def __init__(self, db, ctx, tree):
        self.db, self.ctx, self.tree = db, ctx, tree
        self.steps = {}         # process -> [(step id, data)] in declaration order
        self.unreadable = {}    # process -> why
        self.malformed = {}     # process -> [why] of step entries not read (valid ones kept)
        self._present = {}

    def read(self, process):
        if process in self.steps or process in self.unreadable:
            return
        try:
            obj = self.ctx.process(self.db, self.tree, process)
            if not isinstance(obj, dict):
                raise ValueError("not an object")
        except ValueError as exc:
            self.unreadable[process] = str(exc).splitlines()[0][:200]
            return
        out, seen, bad = [], set(), []
        steps = obj.get("steps")
        if not isinstance(steps, list):
            bad.append("steps: not a list")
        for i, s in enumerate(steps if isinstance(steps, list) else ()):
            if not (isinstance(s, dict) and isinstance(s.get("id"), str) and s["id"]):
                bad.append(f"steps/{i}: not a step with an id")
            elif s["id"] in seen:
                bad.append(f"steps/{i}: duplicate id {s['id']}")
            else:
                seen.add(s["id"])
                out.append((s["id"], s))        # a valid step is kept beside a bad one
                bad += [f"steps/{i}/{f}: not a string" for f in ("rule", "call")
                        if f in s and not isinstance(s[f], str)]
                parallel = s.get("parallel")
                if isinstance(parallel, dict) and "version" in parallel:
                    findings, _ = parallel_definition.field_findings(parallel, f"steps/{i}/parallel")
                    bad.extend(f"{where}: {detail}" for _, where, detail in findings)
        self.steps[process] = out
        if bad:
            self.malformed[process] = bad

    def step(self, address):
        process, _, sid = address.partition("#")
        return dict(self.steps.get(process, ())).get(sid)

    def present(self, path):
        """Whether a file is at `path` in this version's tree (by path)."""
        if path not in self._present:
            self._present[path] = library.tree_at(self.db, self.tree, path) is not None
        return self._present[path]


def _calls(graph, process):
    return sorted({c for _, s in graph.steps.get(process, ())
                   for c in [projections.invocation(s)] if isinstance(c, str)})


def _graph_of(graph, members):
    """The processes of one version and their call edges, self-calls and
    calls to non-members, against that version's own membership only."""
    procs = sorted(a for a, k in members.items() if k == "process")
    pset = set(procs)
    edges, selfs, dangling = {}, set(), {}
    for p in procs:
        out = set()
        for c in _calls(graph, p):
            if c == p:
                selfs.add(p)
            elif c in pset:
                out.add(c)
            else:
                dangling.setdefault(p, []).append(c)
        edges[p] = out
    return procs, edges, selfs, dangling


# -- dependency order ------------------------------------------------------------
def _components(nodes, edges):
    """Strongly connected components (iterative Tarjan), deterministic."""
    index, low, on, stack, comps, n = {}, {}, set(), [], [], 0
    for root in sorted(nodes):
        if root in index:
            continue
        work = [(root, iter(sorted(edges.get(root, ()))))]
        index[root] = low[root] = n
        n += 1
        stack.append(root)
        on.add(root)
        while work:
            v, it = work[-1]
            for w in it:
                if w not in index:
                    index[w] = low[w] = n
                    n += 1
                    stack.append(w)
                    on.add(w)
                    work.append((w, iter(sorted(edges.get(w, ())))))
                    break
                if w in on:
                    low[v] = min(low[v], index[w])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == index[v]:
                    comp = []
                    while True:
                        w = stack.pop()
                        on.discard(w)
                        comp.append(w)
                        if w == v:
                            break
                    comps.append(tuple(sorted(comp)))
    return comps


def _process_order(processes, edges):
    """Callees before callers; a cycle is one group; ties by address."""
    comps = _components(processes, edges)
    of = {p: i for i, c in enumerate(comps) for p in c}
    waiting = {i: set() for i in range(len(comps))}     # callee groups not yet emitted
    callers = {i: set() for i in range(len(comps))}
    for p, callees in edges.items():
        for c in callees:
            if of[p] != of[c]:
                waiting[of[p]].add(of[c])
                callers[of[c]].add(of[p])
    ready = [(comps[i][0], i) for i in waiting if not waiting[i]]
    heapq.heapify(ready)
    out = []
    while ready:
        _, i = heapq.heappop(ready)
        out.append(comps[i])
        for j in callers[i]:
            waiting[j].discard(i)
            if not waiting[j]:
                heapq.heappush(ready, (comps[j][0], j))
    return out


# -- the read ---------------------------------------------------------------------
class _Suites:
    """The case suites attached at each side, read once per digest."""

    def __init__(self, db):
        self.db, self._n = db, {}

    def count(self, digest):
        if digest not in self._n:
            row = self.db.execute("SELECT content FROM artifact WHERE digest=?",
                                  (digest,)).fetchone()
            n = None
            if row is not None:
                try:
                    cases = loads(row[0]).get("cases")
                    if isinstance(cases, list) and all(isinstance(c, dict) for c in cases):
                        n = len(cases)
                except (ValueError, AttributeError):
                    n = None
            self._n[digest] = (n, None if n is not None else
                               ("its content is not stored" if row is None
                                else "its content is not a list of cases"))
        return self._n[digest]


def _kind(address, members_b, members_t):
    return members_t.get(address) or members_b.get(address)


def _own(step):
    """A step verified on its own: a system step binding a rule (the
    kernel's `verify` condition)."""
    return step.get("role") == "system" and isinstance(step.get("rule"), str)


def _suite(view, graph, address, kind, members):
    """(attachment address, suite digest, why none) of `address` at one
    side: its own for a rule or process, its bound rule's for a step. A
    bound rule that is not a rule member of that side gives none: no
    suite is assumed for it."""
    of = address
    if kind == "step":
        step = graph.step(address)
        if step is None:
            proc = address.partition("#")[0]
            return None, None, ("the step's definition is not readable"
                                if proc in graph.unreadable else "no such step")
        if not _own(step):
            return None, None, ("a call step: verified through the called process"
                                if projections.invocation(step)
                                else f"a{'n' if step.get('role') == 'agent' else ''} "
                                     f"{step.get('role')} step has no Verified of its own")
        of = step["rule"]
        if members.get(of) != "rule":
            return of, None, (f"its bound rule {of} is not a member at this version "
                              "(missing_path): no cases are assumed")
    att = view.attach(of)
    if att is None or att["cases"] is None:
        return of, None, f"no cases attached to {of}"
    return of, att["cases"], None


def _side(view, address, member, suite):
    if not member:
        return {"member": False, "record": None, "counts": False,
                "reason": "not a member", "suite": None}
    att = view.attach(address)
    counts, reason = view.verified(address)
    return {"member": True, "record": view.counted(address)[0] if att else None,
            "counts": bool(counts), "reason": reason, "suite": suite, **view.module_kinds(address)}


def _status(b, t, unreadable):
    if b["member"] and not t["member"]:
        return UNKNOWN if unreadable else REMOVED
    if t["member"] and not b["member"]:
        return NEW
    if b["counts"] and not t["counts"]:
        return INVALIDATED
    if b["counts"] and t["counts"] and b["record"] == t["record"]:
        return RETAINED
    if t["counts"] and b["record"] != t["record"]:
        return REVERIFIED
    return UNKNOWN


def _note(status, b, t, unreadable):
    if unreadable:
        return unreadable
    if status == UNKNOWN:
        if t["counts"]:
            return "counts again at the target on the same record"
        return "counts at neither version"
    if status == NEW and not t["counts"]:
        return "new at the target and not counting there"
    if status == REVERIFIED and not b["counts"]:
        return "did not count at the base; counts at the target on another record"
    return None


def compare(db, ctx, base, target, required):
    """The comparison. `base`: a publication row; `target`: {"kind":
    "publication", "row"} or {"kind": "candidate", "task", "head", "tree",
    "base_seq"}; `required`: checked addresses. One snapshot is the caller's."""
    q = _ReadOnly(db)
    files_before = library.COUNT.files_read
    vb = _At(q, seq=base["seq"])
    gb = _Graph(q, ctx, base["tree"])
    mb = _published_members(q, base["seq"])
    if target["kind"] == "publication":
        vt = _At(q, seq=target["row"]["seq"])
        gt = _Graph(q, ctx, target["row"]["tree"])
        mt = _published_members(q, target["row"]["seq"])
    else:
        vt = _At(q, task=target["task"])
        gt = _Graph(q, ctx, target["tree"])
        mt = _candidate_members(q, target["task"], target["base_seq"])

    union = sorted(mb.keys() | mt.keys())
    processes = [a for a in union if _kind(a, mb, mt) == "process"]
    for p in processes:
        if p in mb:
            gb.read(p)
        if p in mt or (p.endswith(PROCESS_SUFFIX) and gt.present(p)):
            gt.read(p)

    # what is unread at the target though its file is still there
    def unread_at_target(a):
        if a in mt or a not in mb:
            return None
        path, _, sid = a.partition("#")
        if sid:
            if path in gt.unreadable and gt.present(path):
                return f"{path} is present at the target but not readable: {gt.unreadable[path]}"
            return None
        if (path.endswith(RULE_SUFFIX) or path.endswith(PROCESS_SUFFIX)) and gt.present(path):
            return "the member file is present at the target but holds no readable member"
        return None

    # definitions: the target's for its members, the base's for a removed one
    def defs(p):
        return gt if p in mt else gb

    # The target graph: the target's definitions against the target's members
    # only (a call to a process removed there dangles). Removed processes are
    # ordered after it among themselves by the base's definitions; their
    # edges never join the target graph and its cycles.
    t_procs, edges, self_calls, dangling = _graph_of(gt, mt)
    r_procs, r_edges, r_self, _ = _graph_of(gb, {a: k for a, k in mb.items() if a not in mt})
    groups = _process_order(t_procs, edges)
    r_groups = _process_order(r_procs, r_edges)
    # a system step of the target bound to a rule that is not a target rule member
    dangling_rules, missing_tools = {}, set()
    for p in t_procs:
        for sid, st in gt.steps.get(p, ()):
            if _own(st) and mt.get(st["rule"]) != "rule":
                dangling_rules[f"{p}#{sid}"] = st["rule"]
            for i, rule in enumerate(parallel_definition.tool_rules(st)):
                if mt.get(rule) != "rule":
                    dangling_rules[f"{p}#{sid}/parallel/branches/{i}/rule"] = rule
                    missing_tools.add(p)
    malformed = {"base": {p: list(w) for p, w in sorted(gb.malformed.items()) if p in mb},
                 "target": {p: list(w) for p, w in sorted(gt.malformed.items()) if p in mt}}

    by_process = {}         # the step members of each process, either version
    for a in union:
        if "#" in a:
            by_process.setdefault(a.partition("#")[0], set()).add(a)

    def step_list(p):
        """Declaration order of the definitions read, then any other step member."""
        mine = by_process.get(p, set())
        known = [f"{p}#{s}" for s, _ in defs(p).steps.get(p, ())]
        return [a for a in known if a in mine] + sorted(mine - set(known))

    ordered = [(a, "rule", None) for a in union if _kind(a, mb, mt) == "rule"]
    placed = {a for a, _, _ in ordered}
    for comp in groups + r_groups:
        cycle = list(comp) if len(comp) > 1 else None
        for p in comp:
            for s in step_list(p):
                ordered.append((s, "step", cycle))
                placed.add(s)
            ordered.append((p, "process", cycle))
            placed.add(p)
    ordered += [(a, _kind(a, mb, mt), None) for a in union if a not in placed]

    suites = _Suites(q)
    wanted = set(required)
    rows, counts = [], {s: 0 for s in STATUSES}
    for i, (a, layer, cycle) in enumerate(ordered):
        kind = _kind(a, mb, mt)
        _, s_b, why_b = _suite(vb, gb, a, kind, mb) if a in mb else (None, None, None)
        of_t, s_t, why_t = _suite(vt, gt, a, kind, mt) if a in mt else (None, None, None)
        before = _side(vb, a, a in mb, s_b)
        after = _side(vt, a, a in mt, s_t)
        unreadable = unread_at_target(a)
        status = _status(before, after, unreadable)
        counts[status] += 1
        # cases at the target: the suite actually attached there
        if a not in mt:
            cases = {"expected": None, "why": unreadable or "not a member at the target",
                     "of": None, "suite": None}
        elif s_t is None:
            cases = {"expected": None, "why": why_t, "of": of_t, "suite": None}
        else:
            n, why = suites.count(s_t)
            cases = {"expected": n, "why": None if n is not None else f"suite {s_t}: {why}",
                     "of": of_t, "suite": s_t}
        n_b, why_nb = suites.count(s_b) if s_b else (None, None)
        cases["base_expected"] = n_b
        cases["base_why"] = (None if n_b is not None else
                             "not a member at the base" if a not in mb else
                             why_b if s_b is None else f"suite {s_b}: {why_nb}")
        cases["suite_changed"] = (s_b != s_t) if (s_b and s_t) else None
        # dependencies of the row (the definitions it is ordered by)
        depends = []
        if kind == "step":
            st = defs(a.partition("#")[0]).step(a)
            if st is not None:
                if isinstance(st.get("rule"), str):
                    depends.append(st["rule"])
                depends.extend(parallel_definition.tool_rules(st))
                if isinstance(projections.invocation(st), str):
                    depends.append(projections.invocation(st))
        elif kind == "process":
            depends = step_list(a) + sorted((edges if a in mt else r_edges).get(a, ()))
            # The process cases execute these rules. A fork's own step
            # verification exercises only its bound control rule.
            depends.extend(rule for _, st in defs(a).steps.get(a, ())
                           for rule in parallel_definition.tool_rules(st))
        # verified on its own: True, False, or None when the definition is unread
        own = True
        if kind == "step":
            st = defs(a.partition("#")[0]).step(a)
            own = None if st is None else _own(st)
        # evidence gaps of the definition this row rests on (the target's;
        # the base's for a removed member): shown, never assumed away
        gaps = []
        proc = a.partition("#")[0] if kind in ("step", "process") else None
        if proc is not None and status != REMOVED:
            g = defs(proc)
            if kind == "process" and proc in g.unreadable:
                gaps.append("definition_unreadable")
            if proc in g.malformed:
                gaps.append("steps_malformed")
            if kind == "process" and a in dangling:
                gaps.append("dangling_call")
            if a in dangling_rules or a in missing_tools:
                gaps.append("bound_rule_missing")
        # advice: kept apart from the kernel's facts above
        req = a in wanted
        if status == REMOVED:
            klass, verify = GONE, False
        elif unreadable or own is None or gaps:
            klass, verify = INSUFFICIENT, True
        elif not own:
            klass, verify = NO_OWN, False
        elif after["counts"]:
            klass, verify = REUSABLE, req
        elif status == INVALIDATED:
            klass, verify = INVALID, True
        else:
            klass, verify = INSUFFICIENT, True
        shortfalls = []
        if after["member"] and own is not False and not after["counts"]:
            shortfalls.append("not_counting_at_target")
        if verify and cases["expected"] is None:
            shortfalls.append("case_count_unknown")
        if req and not after["counts"]:
            shortfalls.append("required_not_counting")
        if req and own is False and status != REMOVED:
            shortfalls.append("required_without_own_verification")
        if req and status == REMOVED:
            shortfalls.append("required_but_removed")
        if unreadable:
            shortfalls.append("unreadable_at_target")
        if own is None and status != REMOVED and "definition_unreadable" not in gaps:
            shortfalls.append("definition_unreadable")
        shortfalls += gaps
        rows.append({
            "order": i, "address": a, "kind": kind, "layer": layer, "required": req,
            "before": before, "after": after, "status": status,
            "note": _note(status, before, after, unreadable), "cases": cases,
            "depends_on": depends, "cycle": cycle,
            "self_call": (a in (self_calls if a in mt else r_self)
                          if kind == "process" else None),
            "advice": {"class": klass, "verify": verify, "skip": False,
                       "shortfalls": shortfalls}})




    by_address = {r["address"]: r for r in rows}
    for r in rows:
        a, adv = r["address"], r["advice"]
        if r["kind"] != "process" or a not in mt or not r["after"]["counts"]:
            continue
        changed = sorted(c for c in edges.get(a, ()) if by_address[c]["status"] != RETAINED)
        if changed:
            adv["shortfalls"].append("callee_changed")
            adv["verify"] = True
            if r["cases"]["expected"] is None and "case_count_unknown" not in adv["shortfalls"]:
                adv["shortfalls"].append("case_count_unknown")

    verify_rows = [r for r in rows if r["advice"]["verify"]]
    present = set(union)
    incomplete = (gb.unreadable or gt.unreadable or dangling or dangling_rules
                  or malformed["base"] or malformed["target"])
    return {
        "form": FORM, "rows": rows,
        "required_unmatched": [a for a in required if a not in present],
        "summary": {"addresses": len(rows), "statuses": counts,
                    "required": sum(1 for r in rows if r["required"]),
                    "verify": len(verify_rows),
                    "expected_cases": sum(r["cases"]["expected"] for r in verify_rows
                                          if r["cases"]["expected"] is not None),
                    "case_count_unknown": [r["address"] for r in verify_rows
                                           if r["cases"]["expected"] is None]},
        "graph": {"cycles": [list(c) for c in groups if len(c) > 1],
                  "self_calls": sorted(self_calls),
                  "dangling_calls": {p: sorted(c) for p, c in sorted(dangling.items())},
                  "dangling_rules": dict(sorted(dangling_rules.items())),
                  "malformed": malformed,
                  "removed_cycles": [list(c) for c in r_groups if len(c) > 1],
                  "unreadable": {"base": dict(sorted(gb.unreadable.items())),
                                 "target": dict(sorted(gt.unreadable.items()))},
                  "complete": not incomplete},
        "limits": list(LIMITS),
        "cost": {"queries": q.queries, "files_read": library.COUNT.files_read - files_before},
    }
