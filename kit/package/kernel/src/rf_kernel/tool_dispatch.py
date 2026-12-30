"""Owner-side dispatch for one already committed v2 fork activation."""

import os
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import assembly, executor, fork_join, projections as p, runner, tool_history, tool_receipts
from .interfaces import check_output
from .parallel_definition import tool_rules
from .store import Event, internal_receipt


def _owner(kernel):
    """Use the exclusive owner handle acquired at open, never an inherited one."""
    store = kernel.store
    if (store._owner is None or store._owner.closed
            or kernel._tool_owner != (os.getpid(), store._owner)):
        raise p.Refused(p.NOT_HOLDER, "Tool dispatch and retry require Kernel(owner=True)")
    if store.db.in_transaction or store.receipt is not None or getattr(store, "_dispatching", False):
        raise p.Refused(fork_join.UNSUPPORTED, "Tool dispatch and retry require an idle owner")
    return store


def _prepare(store, task):
    """Freeze both packets together. Refuse the batch before launching either child."""
    db = store.db
    row = p.task_row(db, task)
    group = fork_join.open_group(db, task)
    if row["state"] != "waiting" or group is None or group["join_checkpoint"] is not None:
        raise p.Refused(p.NO_OPEN_CHECKPOINT, f"No pending tool group for {task}")
    if group["version"] != store.ctx.snapshot_id(db, task):
        raise p.StaleWrite(f"Unexpected execution snapshot for {task}")
    snap = assembly.read(db, group["version"])
    process = snap["members"][snap["entry"]]["file"]
    rules = tool_rules(p._steps(process)[group["fork_step"]])
    if len(rules) != 2:
        raise p.Refused(fork_join.UNSUPPORTED, "Only a v2 fork dispatches tools")
    issues = db.execute("SELECT * FROM branch_issue WHERE grp=? ORDER BY n",
                        (group["grp"],)).fetchall()
    if len(issues) != 2:
        raise p.StaleWrite("Incomplete issue set for tool group")

    jobs = []
    for rule, issue in zip(rules, issues):
        if issue["state"] != "open":
            continue
        # This checks both controls, both tool pins and the issued values.
        ticket = tool_receipts.ticket(db, task, issue["checkpoint"])
        method = p.pinned_method(db, task, rule)
        if (ticket["rule"] != rule or method is None or method["digest"] != ticket["method"]
                or method["language"] != "python" or method["entry"] != "run"
                or method["interpreter"] != runner.INTERPRETER):
            raise p.Refused(p.INDEX_ENTRY, f"Invalid tool binding for {rule}", rule)
        source = executor.implementation(db, rule, method)
        outputs = snap["members"][rule]["file"]["definition"]["outputs"]
        jobs.append((ticket, outputs, source, fork_join.inputs_of(db, issue)))
    if not jobs:
        raise p.Refused(p.NO_OPEN_CHECKPOINT, f"No open tool slot for {task}")
    return jobs


def _record(kernel, task, kind, body):
    def plan(store):
        # The physical tip is stable here, inside Store.append. Its receipt
        # includes every walker event through the next wait, failure or exit.
        store.receipt = internal_receipt(task, kind, body, store._tip(store.db)[1], tool=True)
        event = Event(kind, task, task, body, from_digest=store.head("runs", task))
        with tool_receipts.owner_event(store.ctx, event):
            yield event
        # Reduction has now rechecked the original ticket against the live
        # activation. Only the last receipt and its continuation share a batch.
        if kind == "tool_returned" and not fork_join.open_group(store.db, task)["outstanding"]:
            yield from executor.walk(kernel, task)(store)
    store = kernel.store
    if store.receipt is not None:
        raise p.Refused(fork_join.UNSUPPORTED, "Cannot nest a tool batch inside another command")
    try:
        return store.append(plan=plan)
    finally:
        store.receipt = None


def _complete(kernel, task, ticket, declared, result, *, history=None):
    if "failure" in result:
        reason = result["failure"]
    else:
        try:
            check_output(declared, result["outputs"])
        except ValueError as exc:
            reason = str(exc)
        else:
            body = dict(ticket, outputs=result["outputs"])
            if history is not None:
                body["history"] = history
            return _record(kernel, task, "tool_returned", body)
    return _record(kernel, task, "tool_failed", dict(ticket, code=p.METHOD_FAILED, reason=reason))


def run_branches(kernel, task, *, lanes=2, history=None):
    """Run open tools and return committed events in order.

    The owner opts in only for authorized pure calculations. Each eligible
    branch name maps to a scope string and a dependencies map of names to
    versions. This records a fresh calculation. Add source (its original
    tool_returned sequence in this journal) to request reuse. An invalid
    reference refuses the batch. Leave approvals and mandatory fresh checks
    out of history. Eligibility is an owner assertion independent of replay.
    """
    if type(lanes) is not int or lanes not in (1, 2):
        raise p.Malformed("params/lanes", "Expected one or two execution lanes")
    store = _owner(kernel)
    store._dispatching = True
    try:
        jobs = []
        resolutions = {}

        def prepare(owner):
            jobs.extend(_prepare(owner, task))
            resolutions.update(tool_history.prepare(owner.db, jobs, history))
            return ()

        # Use the store's normal installation, writable profile and replay
        # checks. The empty plan releases the writer before any computation.
        store.append(plan=prepare, allow_empty=True)
        events = []
        if lanes == 1 or len(jobs) == 1 or any(out is not None for _, out in resolutions.values()):
            # With at most two branches, a reuse leaves at most one worker.
            for ticket, declared, source, inputs in jobs:
                proof, prior = resolutions.get(ticket["branch"], (None, None))
                result = executor.run_tool(source, inputs) if prior is None else {"outputs": prior}
                events.extend(_complete(kernel, task, ticket, declared, result, history=proof))
        else:
            # Only immutable strings cross to the launcher threads. Keep
            # branch identity and all database access on the owner thread.
            with ThreadPoolExecutor(max_workers=lanes) as pool:
                work = {pool.submit(executor.run_tool, source, inputs): (ticket, declared)
                        for ticket, declared, source, inputs in jobs}
                for future in as_completed(work):
                    ticket, declared = work[future]
                    proof, _ = resolutions.get(ticket["branch"], (None, None))
                    events.extend(_complete(kernel, task, ticket, declared, future.result(),
                                            history=proof))
        return events
    finally:
        store._dispatching = False


def retry_branch(kernel, task, failure, *, actor):
    """Authorize a fresh attempt. Only a subsequent dispatch runs it."""
    if type(failure) is not int or failure <= 0:
        raise p.Malformed("read/failure", "Expected a positive tool failure sequence")
    if (type(actor) is not str or actor.partition(":")[0] not in ("person", "agent")
            or not actor.partition(":")[2].strip()):
        raise p.Malformed("actor", "A retry requires an agent or person initiator")
    _owner(kernel)
    return _record(kernel, task, "tool_retried", {"failure": failure, "initiator": actor})
