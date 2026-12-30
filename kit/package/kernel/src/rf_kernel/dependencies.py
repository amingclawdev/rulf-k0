"""Prospective library checks and effective snapshot bindings share one resolver."""

from collections.abc import Mapping
import re

from . import parallel_definition
from .canonical import digest

V2 = {"protocol": "rf-protocol/2", "process": "rf-process/2", "rule": "rf-rule/2"}


def public_error(src, target, member, public):
    """Same rule as the original loader, including visibility from descendants."""
    if target == src or src.startswith(target + "/"):
        return None
    a, b = src.split("/"), target.split("/")
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    for depth in range(max(n, 1), len(b)):
        parent, child = "/".join(b[:depth]), b[depth]
        if child not in public(parent):
            return f"protocol {parent}/{child} is not in public of {parent}"
    if member not in public(target):
        return f"{member} is not in public of {target}"
    return None


def _uses(tree, proc, gates):
    for address in proc.steps:
        step = tree.steps[address]
        data = step.data
        for field in ("rule", "call"):
            if isinstance(data.get(field), str) and data[field]:
                yield data[field], False
        for rule in parallel_definition.tool_rules(data):
            yield rule, False
        # All declared placements matter to publication. At assembly use
        # actual placements (including parameters, excluding disabled gates).
        site = data if gates is None else gates[proc.path][step.id]
        for side in ("before", "after"):
            placements = site.get(side, ())
            if isinstance(placements, (tuple, list)):
                for gate in placements:
                    if isinstance(gate, Mapping) and isinstance(gate.get("process"), str):
                        yield gate["process"], True


def _bindings(tree, gates=None, members=None):
    # None means the whole prospective library. A versioned provider may
    # itself be a consumer, but task wrappers execute only their entry.
    paths = tree.processes if gates is None else gates
    included = tree.protocols if members is None else {
        tree.node(path).protocol for path in members}
    targets = {p: {} for p in sorted(included)
               if tree.protocols[p].data.get("format") == V2["protocol"]}
    for path in paths:
        process = tree.processes[path]
        src = process.protocol
        if src in targets:
            for address, gate in _uses(tree, process, gates):
                if gate or address.rpartition("/")[0] != src:
                    targets[src][address] = gate or targets[src].get(address, False)
    return targets


def _public(tree, path):
    public = tree.protocols[path].data.get("public")
    return public if isinstance(public, tuple) else ()


def wrapper_binding(tree, path):
    """Use the same entry resolution as assembly. No workflow policy is inferred."""
    from .assembly import _paired_steps
    from .loader import step_address, thaw
    from .projections import ROUTE_START, _position
    proc = tree.processes[path]
    if _paired_steps(tree.steps[a].data for a in proc.steps):
        raise ValueError("parallel_wrapper")
    try:
        entry = _position(thaw(proc.data), ROUTE_START)
        step = tree.steps[step_address(path, entry)]
        role = step.data["role"]
        if type(role) is not str:
            raise ValueError("invalid role")
    except (KeyError, ValueError, TypeError, AttributeError, IndexError):
        raise ValueError("invalid_entry") from None
    return {"interface": proc.interface_digest,
            "entry": digest({"role": role, "interface": step.interface_digest})}


def _hash(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value) is not None


def resolve(tree, *, gates=None, members=None):
    """Check all declared consumers at publication, only effective uses at assembly."""
    from .loader import Finding
    selected, errors = {}, []
    for src, used in _bindings(tree, gates, members).items():
        selected[src] = {}
        location = src + "/protocol.json"
        pins = tree.protocols[src].data.get("requires")
        if not isinstance(pins, Mapping):
            errors.append(Finding("requires_invalid", location, "requires must map member paths to bindings"))
            continue
        for path in sorted(set(used) | set(pins) if gates is None else used):
            expected = pins.get(path)
            node = tree.rules.get(path) or tree.processes.get(path)
            gate = used.get(path, False)
            # A local gate has no inter-package edge but must still be usable.
            local = gate and node is not None and node.protocol == src and path not in pins
            pair = isinstance(expected, Mapping)
            actual = None
            issue = None
            if not local and path not in pins:
                issue = "undeclared"
            elif node is None:
                issue = "missing"
            elif public_error(src, node.protocol, node.id, lambda p: _public(tree, p)):
                issue = "not_public"
            elif members is not None and path not in members:
                issue = "outside_snapshot"
            elif not local and not (_hash(expected) or (
                    pair and expected.keys() == {"interface", "entry"}
                    and all(_hash(s) for s in expected.values()) and path in tree.processes)):
                issue = "invalid_digest"
            elif gate and not local and not pair:
                issue = "entry_required"
            elif gate or (gates is None and pair):
                try:
                    actual = wrapper_binding(tree, path)
                except (KeyError, ValueError) as exc:
                    issue = "invalid_entry" if isinstance(exc, KeyError) else str(exc)
                if local and not issue:
                    continue
            else:
                # An ordinary call consumes only the process interface, even
                # when the same declaration can be selected as a task gate.
                actual = node.interface_digest
                if pair:
                    expected = expected["interface"]
            if issue is None and actual == expected:
                selected[src][path] = actual
                continue
            detail = f"{src} requires {path}"
            if issue is None:
                issue = "interface_changed"
                detail += f" expected {dict(expected) if isinstance(expected, Mapping) else expected}, found {actual}"
            errors.append(Finding("requires_" + issue, location, detail))
    return selected, errors


def sources(tree, members=None):
    """Explicit citations only. Never search prose or legacy basis fields."""
    from .loader import thaw
    if members is None:
        paths = set(tree.processes) | set(tree.rules) | set(tree.protocols)
    else:
        paths = set(members) | {tree.node(p).protocol for p in members}
    found = {}
    for path in sorted(paths):
        node = tree.node(path)
        data = node.data
        if data.get("format") in V2.values() and "word_refs" in data:
            address = path + "/protocol.json" if path in tree.protocols else path
            found[address] = thaw(data["word_refs"])
    return found


def pin(tree, snapshot):
    """Commit the effective application bindings to the snapshot digest."""
    from .projections import Refused
    members = snapshot["members"]
    selected, errors = resolve(tree, gates=snapshot["gates"], members=members)
    if errors:
        first = errors[0]
        raise Refused(first.code, first.detail, first.path)
    if selected:
        snapshot["requires"] = selected
    refs = sources(tree, members)
    if refs:
        snapshot["word_refs"] = refs
    return snapshot


def cited_errors(db, sources):
    from .loader import Finding
    from .word_records import check_refs
    errors = []
    for path, refs in sources.items():
        try:
            check_refs(db, refs, path + "/word_refs")
        except ValueError as exc:
            errors.append(Finding("unresolved_words", path, str(exc)))
    return errors
