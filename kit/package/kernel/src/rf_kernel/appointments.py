"""External appointment policies: pure selection and immutable versioning.

Authority comes only from one rf-appointments/1 rule that the governed
protocol itself declares in its rf-protocol/2 requires map. Nothing here
loads files, executes supplied code or infers holders from names or roles."""

from collections.abc import Mapping

from . import canonical, dependencies, loader, wrappers

FORMAT = "rf-appointments/1"
ACTS = ("write", "attach", "verify", "hand_back", "publish")
GOVERNS = frozenset(("format", "package", "appointments"))
DENIED = "appointment_denied"
INVALID = "appointments_invalid"


def _refused(code, message, location=""):
    from .projections import Refused
    return Refused(code, message, location)


def _str(value):
    return type(value) is str


def package_of(path):
    """The protocol directory owning a file, step, wrapper or branch address."""
    if not _str(path):
        raise ValueError("path is not a string")
    file, sep, _ = path.partition("#")
    error = loader.path_error(file)
    if error:
        raise ValueError(f"{path}: {error}")
    if sep and not file.endswith(loader.PROCESS_SUFFIX):
        raise ValueError(f"{path}: only processes have step addresses")
    dirs = file.split("/")[:-1]
    if dirs[-1] == loader.I18N_DIR:
        dirs.pop()
    return "/".join(dirs)


def _file(target, suffixes):
    if "#" in target or not target.endswith(suffixes):
        raise ValueError(f"{target}: expected a full {' or '.join(suffixes)} path")
    return package_of(target)


def _step(target, qualified=False):
    file, _, rest = target.partition("#")
    step, at, qualifier = rest.partition("@")
    if not loader.valid_id(step):
        raise ValueError(f"{target}: expected <process path>#<step id>")
    if at:
        kind, colon, name = qualifier.partition(":")
        if not (qualified and colon and (
                kind in ("before", "after") and name in wrappers.WRAPPERS
                or kind == "branch" and loader.valid_id(name))):
            raise ValueError(f"{target}: invalid wrapper or branch qualifier")
    return _file(file, (loader.PROCESS_SUFFIX,))


def target_package(act, target):
    """Validate an exact target for one act and return its governed package."""
    if not _str(act) or act not in ACTS:
        raise ValueError(f"unknown act {act!r}")
    if not _str(target):
        raise ValueError("target is not a string")
    if act == "publish":
        if "#" in target or target.rpartition("/")[2] == loader.I18N_DIR:
            raise ValueError(f"{target}: expected a protocol directory")
        error = loader.path_error(target + "/" + loader.DECLARATION_FILE)
        if error:
            raise ValueError(f"{target}: {error}")
        return target
    if act == "hand_back":
        return _step(target, True)
    if "#" in target and act != "attach":
        return _step(target)
    if act == "write":
        return package_of(target)
    return _file(target, (loader.RULE_SUFFIX, loader.PROCESS_SUFFIX))


def _governs(rule):
    definition = rule.data.get("definition") if rule is not None else None
    governs = definition.get("governs") if isinstance(definition, Mapping) else None
    if isinstance(governs, Mapping) and governs.get("format") == FORMAT:
        return governs
    return None


def _policy(tree, src, path, rule, expected, governs):
    location = src + "/" + loader.DECLARATION_FILE

    def invalid(detail):
        return _refused(INVALID, f"{src} requires {path}: {detail}", location)

    if rule.data.get("format") not in ("rf-kernel/1", "rf-rule/2") or rule.data.get("kind") != "rule":
        raise invalid("an appointment rule must be a loaded rule of kind rule in format rf-kernel/1 or rf-rule/2")
    if not loader.visible(path) or any(
            err.path.split("#")[0] == path for err in tree.errors):
        raise invalid("rule is invisible or failed to load")
    error = dependencies.public_error(
        src, rule.protocol, rule.id, lambda p: dependencies._public(tree, p))
    if error:
        raise invalid(error)
    if not dependencies._hash(expected) or expected != rule.interface_digest:
        raise invalid("binding must be the rule's exact interface digest")
    if governs.keys() != GOVERNS or governs["package"] != src:
        raise invalid("governs must be exactly {format, package, appointments} for " + src)
    table = governs["appointments"]
    if not isinstance(table, Mapping) or not all(_str(a) and a in ACTS for a in table):
        raise invalid("appointments must map known acts to grants")
    plain = {}
    for act in sorted(table):
        grants = table[act]
        if not isinstance(grants, Mapping) or not all(_str(t) for t in grants):
            raise invalid(f"{act} must map targets to actors")
        plain[act] = {}
        for target in sorted(grants):
            actor = grants[target]
            if not (_str(actor) and wrappers.ACTOR.fullmatch(actor)):
                raise invalid(f"{act} {target} needs a full actor name")
            try:
                owner = target_package(act, target)
            except ValueError as exc:
                raise invalid(str(exc)) from None
            if owner != src or not loader.visible(target):
                raise invalid(f"{act} {target} is not in {src}")
            plain[act][target] = actor
    return {"rule": path, "interface": rule.interface_digest,
            "digest": canonical.digest(loader.thaw(rule.data)),
            "appointments": plain}


def policies(tree, packages=None):
    """Detached appointment tables of governed packages, from declared requires only."""
    table = {}
    for src in sorted(tree.protocols):
        if packages is not None and src not in packages:
            continue
        data = tree.protocols[src].data
        pins = data.get("requires")
        if data.get("format") != dependencies.V2["protocol"] or not isinstance(pins, Mapping):
            continue
        for path in sorted(pins):
            rule = tree.rules.get(path)
            governs = _governs(rule)
            if governs is None:
                continue
            if src in table:
                raise _refused(INVALID, f"{src} declares more than one appointment provider",
                               src + "/" + loader.DECLARATION_FILE)
            table[src] = _policy(tree, src, path, rule, pins[path], governs)
    return table


def pin(tree, snapshot):
    """Version the policies of reachable packages into an ordinary snapshot."""
    packages = {tree.processes[path].protocol for path in snapshot["gates"]}
    table = policies(tree, packages)
    snapshot["permissions"] = table
    if not table:
        return snapshot
    members = dict(snapshot["members"])
    requires = {src: dict(pins) for src, pins in snapshot.get("requires", {}).items()}
    for src, policy in table.items():
        path = policy["rule"]
        if path not in members:
            members[path] = dict(file=loader.thaw(tree.rules[path].data),
                                 digest=tree.subtree[path], method=None)
        requires.setdefault(src, {})[path] = policy["interface"]
    snapshot["members"] = dict(sorted(members.items()))
    snapshot["requires"] = {src: dict(sorted(pins.items()))
                            for src, pins in sorted(requires.items())}
    refs = dependencies.sources(tree, snapshot["members"])
    if refs:
        snapshot["word_refs"] = refs
    return snapshot


def require(mapping, act, target, actor):
    """Refuse unless the actor holds this exact appointment; return the package."""
    try:
        package = target_package(act, target)
    except ValueError:
        package = None
    policy = mapping.get(package) if package and isinstance(mapping, Mapping) else None
    grants = policy.get("appointments") if isinstance(policy, Mapping) else None
    grants = grants.get(act) if isinstance(grants, Mapping) else None
    holder = grants.get(target) if isinstance(grants, Mapping) else None
    if not (_str(actor) and wrappers.ACTOR.fullmatch(actor)
            and _str(holder) and holder == actor):
        raise _refused(DENIED, f"actor holds no appointment to {act} {target} in package "
                       f"{package or '(invalid target)'}", "actor")
    return package
