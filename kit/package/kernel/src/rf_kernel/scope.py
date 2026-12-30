""
















from collections.abc import Mapping

from .loader import (I18N_DIR, PROCESS_SUFFIX, RULE_SUFFIX, carrier_source, path_error,
                     step_address)

FORM = 1
DECLARATION = "protocol.json"
# What the relations of the tree never cover, always listed: a member's use
# by a carrier source that reads files by a record (library, files, relations,
# changes), by a process's output_sources, a translation, a method, a case, a
# wrapper placed at a start or by assembly, or an index entry.
UNKNOWN = ("carrier_sources", "cases", "index", "methods", "output_sources", "translations",
           "wrappers")


def target_of(path):
    """(kind, parent declaration path) of a change's `path`, read as the
    rule `locate` reads it: `<dir>/<id>.rule.json` a rule,
    `<dir>/<id>.process.json` a process, `<dir>/protocol.json` (not under
    `i18n`) a protocol whose parent is the declaration one directory up
    (None for a root). Anything else, or a path that is not a library path
    (loader.path_error): (None, None)."""
    if not isinstance(path, str) or path_error(path) is not None:
        return None, None
    parts = path.split("/")
    name = parts[-1]
    if name.endswith(RULE_SUFFIX):
        return "rule", "/".join(parts[:-1]) + "/" + DECLARATION
    if name.endswith(PROCESS_SUFFIX):
        return "process", "/".join(parts[:-1]) + "/" + DECLARATION
    if name == DECLARATION and I18N_DIR not in parts:
        return "protocol", ("/".join(parts[:-2]) + "/" + DECLARATION) if len(parts) > 2 else None
    return None, None


def _owner(tree, path, kind):
    """The effective owner: the declaration that lists the target (by its
    id, in `rules`, `processes` or `protocols`), whether or not the
    target's own file loads. None when no loaded declaration lists it."""
    parts = path.split("/")
    if kind == "protocol":
        if len(parts) < 3:
            return None
        where, field, ident = "/".join(parts[:-2]), "protocols", parts[-2]
    else:
        suffix = RULE_SUFFIX if kind == "rule" else PROCESS_SUFFIX
        where, field = "/".join(parts[:-1]), "rules" if kind == "rule" else "processes"
        ident = parts[-1][:-len(suffix)]
    node = tree.protocols.get(where)
    listed = node.data.get(field) if node is not None else None
    if isinstance(listed, (list, tuple)) and ident in listed:
        return where + "/" + DECLARATION
    return None


def compute(tree, path):
    """The tree part of the scope and reach of a change of `path` in the
    loaded `tree`: {kind, target, owner, paths, direct, indirect, recursion,
    why, unknown}. `paths` are the files the scope reads (sorted); the
    caller adds what the tree holds at them.

    A user is read from every step entry of every loaded process file as
    the file holds it (`Process.data["steps"]`, malformed entries kept by
    the loader), not only from the loaded relations, so that:
    - a reference to an absent or unloaded target (a dangling reference)
      still names its user;
    - a malformed sibling (null, a text, a step without a valid or with a
      duplicate id) never hides a valid user beside it, and a recognisable
      reference inside a malformed entry keeps its file in the scope with
      `unaddressed_user <process>#steps/<i>` in `why` (it has no address);
    - a protocol target is read as a possible removal of its whole
      subtree: the users are the steps outside its directory whose `rule`
      or `call` lies under it, wherever they are (another protocol too).
    """
    kind, parent = target_of(path)
    out = {"kind": kind, "target": path if isinstance(path, str) else None, "owner": None,
           "paths": [], "direct": [], "indirect": [], "recursion": [], "why": [],
           "unknown": list(UNKNOWN)}
    if kind is None:
        out["why"] = ["bad_target change.path" if not isinstance(path, str)
                      or path_error(path) is not None else f"not_a_member {path}"]
        return out
    under = path[:-len(DECLARATION)] if kind == "protocol" else None

    def hits(field, ref):
        if not isinstance(ref, str):
            return False
        if kind == "protocol":
            return ref.startswith(under)
        return ref == path and field == ("rule" if kind == "rule" else "call")

    def in_target(process):
        return process == path if kind == "process" else (
            kind == "protocol" and process.startswith(under))

    direct, files, why, unknown = set(), set(), set(), set()
    callers, loose = {}, {}        # call target -> step addresses / unaddressed entries
    for proc in sorted(tree.processes):
        entries = tree.processes[proc].data.get("steps", ())
        inside = kind == "protocol" and proc.startswith(under)
        for i, entry in enumerate(entries if isinstance(entries, (list, tuple)) else ()):
            if not isinstance(entry, Mapping):
                continue
            sid = entry.get("id")
            addr = step_address(proc, sid) if isinstance(sid, str) else None
            if addr is not None and (addr not in tree.steps or tree.steps[addr].data is not entry):
                addr = None             # a bad or duplicate id: the loader gave it no address
            where = addr or f"{proc}#steps/{i}"
            call = entry.get("call")
            if isinstance(call, str):
                if addr is not None:
                    callers.setdefault(call, []).append(addr)
                else:
                    loose.setdefault(call, []).append(where)
            if inside:
                continue                # a use inside a removed subtree is not external
            # Retain recognizable references even in a malformed v2 fork.
            # The runtime's tool_rules selector only returns valid declarations.
            parallel = entry.get("parallel")
            branches = (parallel.get("branches")
                        if isinstance(parallel, Mapping) and "version" in parallel else None)
            tools = [b.get("rule") for b in branches if isinstance(b, Mapping)] \
                if isinstance(branches, (list, tuple)) else []
            for field, relation in (("rule", "binds"), ("call", "calls")):
                if hits(field, entry.get(field)) or (
                        field == "rule" and any(hits(field, rule) for rule in tools)):
                    files.add(proc)
                    if addr is None:
                        why.add(f"unaddressed_user {where}")
                    else:
                        direct.add((proc, relation, addr))
            for side in ("before", "after"):        # gates: a wrapper, not a relation
                gates = entry.get(side)
                for j, g in enumerate(gates if isinstance(gates, (list, tuple)) else ()):
                    if isinstance(g, Mapping) and hits("call", g.get("process")):
                        unknown.add(f"wrapper {where}/{side}/{j} {g['process']}")
            sources = entry.get("sources")
            for port, src in (sources.items() if isinstance(sources, Mapping) else ()):
                c = carrier_source(src) if isinstance(src, Mapping) else None
                if c is not None and c[0] == "earlier" and hits("call", c[2]["process"]):
                    unknown.add(f"earlier {where}/sources/{port} {c[2]['process']}")

    recursion = {"self" for p, _, _ in direct if kind == "process" and p == path}
    seen = {a for _, _, a in direct}
    indirect, done = set(), set()
    todo = sorted(files, reverse=True)
    while todo:
        proc = todo.pop()
        if proc in done:
            continue
        done.add(proc)
        for src in loose.get(proc, ()):
            why.add(f"unaddressed_caller {src}")
        for src in callers.get(proc, ()):
            caller = tree.steps[src].process
            if in_target(caller) and not in_target(proc):
                recursion.add("cycle")
            if src not in seen:
                seen.add(src)
                indirect.add(src)
            if caller not in done:
                todo.append(caller)

    owner = _owner(tree, path, kind)
    if owner is not None:
        direct.add((owner, "contains", None))
    paths = {path} | files | ({parent} if parent else set())
    out.update(owner=owner, paths=sorted(paths),
               direct=[{"address": a, "kind": k, "step": s}
                       for a, k, s in sorted(direct, key=lambda d: (d[0], d[1], d[2] or ""))],
               indirect=sorted(indirect), recursion=sorted(recursion), why=sorted(why),
               unknown=sorted(set(UNKNOWN) | unknown))
    return out


def finish(found, errors, *, head, tree_oid, files, absent):
    """(scope, reach) from `compute`'s result, the tree's load errors and
    what the tree holds at its paths: `files` {path: parsed value} of the
    paths present, `absent` the paths with no file. A present file that is
    not a JSON object is left out of the scope and named in `why`
    (`unusable_file <path>`); an absent one is listed in `absent`. `why`
    also holds every load error of the tree as `<code> <path>`."""
    scope = {p: files[p] for p in found["paths"] if isinstance(files.get(p), dict)}
    why = set(found["why"]) | {f"{f.code} {f.path}" for f in errors}
    why |= {f"unusable_file {p}" for p in found["paths"] if p in files and p not in scope}
    why = sorted(why)
    reach = {"form": FORM, "head": head, "tree": tree_oid, "target": found["target"],
             "kind": found["kind"], "owner": found["owner"], "direct": found["direct"],
             "indirect": found["indirect"], "recursion": found["recursion"],
             "files": sorted(scope), "absent": sorted(set(absent) & set(found["paths"])),
             "complete": not why, "why": why, "unknown": found["unknown"]}
    return scope, reach
