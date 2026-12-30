"""Build the owner-approved declarations for an isolated, unmodified K0.

This module operates on definition bytes. It has no store, actor credentials,
runtime callbacks or command channel. The owner fixes appointments.json before
the installation is measured. Incoming requests never select their own grants.
"""

import json
from pathlib import Path


def _unique(items):
    result = {}
    for name, value in items:
        if name in result:
            raise ValueError(f"Duplicate profile field {name!r}")
        result[name] = value
    return result


_cfg = json.loads(Path(__file__).with_name("appointments.json").read_bytes(),
                  object_pairs_hook=_unique)
NAMESPACE = _cfg["namespace"]
ENTRY = f"{NAMESPACE}/entry.process.json"
REVISE = f"{NAMESPACE}/revise.process.json"
WRITERS = {path: {step: _cfg["writer"] for step in steps}
           for path, steps in _cfg["writer_sources"].items()}
PRESETS = {path: {"holders": {"independent_review": _cfg["holders"]["independent_review"]}}
           for path in (ENTRY, REVISE, *(_cfg[k] for k in
                        ("launch", "expand", "update", "grow", "merge", "create")))}
PRESETS[_cfg["create"]] = {"holders": dict(_cfg["holders"]), "person_review": True}


def _targets():
    from rf_kernel import loader, schema
    if not loader.valid_id(NAMESPACE) or NAMESPACE == "i18n" or not _cfg["targets"]:
        raise ValueError("Expected a fresh namespace and at least one target")
    reserved = {"entry", "revise", "holders"}
    result = {"write": {f"{NAMESPACE}/protocol.json": _cfg["writer"]},
              "attach": {}, "verify": {}, "publish": {NAMESPACE: _cfg["publish"]}}
    for target in _cfg["targets"]:
        if (set(target) != {"rule", "process", "step"}
                or not all(loader.valid_id(v) for v in target.values())
                or target["step"] in schema.RESERVED_STEP_IDS):
            raise ValueError("Expected rule, process and step identifiers")
        for kind in ("rule", "process"):
            name = target[kind]
            if name in reserved:
                raise ValueError(f"Duplicate or reserved member {name}")
            reserved.add(name)
            path = f"{NAMESPACE}/{name}.{kind}.json"
            result["write"][path] = _cfg["writer"]
            result["attach"][path] = _cfg["attach"]
            result["verify"][path] = _cfg["verify"]
        result["verify"][f"{NAMESPACE}/{target['process']}.process.json#{target['step']}"] = _cfg["verify"]
    return result


def _entry(name, called, definition, gate):
    """A single native call. Only update obtains its read_at from the carrier."""
    from rf_kernel import loader
    ports = loader.call_ports(definition)
    inputs = [p for p in ports["inputs"] if p["name"] != "read_at"]
    sources = {p["name"]: {"ref": f"{name}.inputs.{p['name']}"} for p in inputs}
    if name == "revise":
        sources["read_at"] = {"carrier": "head"}
        outputs = [{"name": "outcome", "type": "text",
                    "meaning": "The exit returned by the revision process."}]
        forward = {"outcome": {"ref": "invoke.outputs.exit"}}
    else:
        outputs = definition["outputs"]
        forward = {p["name"]: {"ref": f"invoke.outputs.{p['name']}"} for p in outputs}
    return {"format": "rf-kernel/1", "kind": "process",
            "definition": {"id": name, "name": name.capitalize(),
                           "meaning": f"Forward the request to {called} and review the returned result.",
                           "inputs": inputs, "outputs": outputs, "entry": "invoke",
                           "routes": [{"from": "invoke", "to": "exit:returned"}],
                           "exits": ["returned"], "output_sources": forward,
                           "gate_policy": {"publication_review": True}},
            "steps": [{"id": "invoke", "role": "system", "expansion": "call",
                       "call": called, **ports, "sources": sources, "after": [gate]}]}


def provision(files: dict[str, bytes]) -> dict[str, bytes]:
    """Project the trusted clean catalog into a fresh installable definition set."""
    from rf_kernel import appointments, canonical, dependencies, loader

    out = dict(files)
    seed = loader.load_files(out, strict=True)
    if seed.errors or appointments.policies(seed) or NAMESPACE in seed.protocols:
        raise ValueError(f"Expected a clean catalog without existing policies: {seed.errors[:3]}")
    if set(seed.processes) != (set(PRESETS) - {ENTRY, REVISE}) | {
            _cfg["independent_review"], "kernel/role/person_review.process.json"}:
        raise ValueError("Unexpected catalog processes")
    gate = {"wrapper": "independent_review", "process": _cfg["independent_review"]}
    gate_binding = dependencies.wrapper_binding(seed, gate["process"])
    user_pins = {gate["process"]: gate_binding}
    for dest, name, called in ((ENTRY, "entry", _cfg["launch"]), (REVISE, "revise", _cfg["update"])):
        target = seed.processes[called]
        user_pins[called] = target.interface_digest
        body = _entry(name, called, loader.thaw(target.data["definition"]), gate)
        out[dest] = canonical.canonical_bytes(body)
    out[f"{NAMESPACE}/protocol.json"] = canonical.canonical_bytes({
        "format": "rf-protocol/2", "id": NAMESPACE, "kind": "protocol", "version": 1,
        "name": "User workspace", "meaning": "Create and revise approved local members.",
        "protocols": [], "processes": ["entry", "revise"], "public": ["entry", "revise"],
        "rules": [], "requires": user_pins})

    # Upgrade review applies to the direct source in the nested frame. A gate
    # on the top-level entry alone cannot authorize a write at that source.
    for process, steps in _cfg["writer_sources"].items():
        obj = canonical.loads(out[process])
        by_id = {s["id"]: s for s in obj["steps"]}
        for step, ref in steps.items():
            writer = by_id[step]
            if (writer["role"] != "agent" or writer["expansion"] != "act"
                    or {"ref": ref} not in writer["sources"].values()):
                raise ValueError(f"Changed proposal source at {process}#{step}")
            source = by_id[ref.split(".")[0]]
            if source.setdefault("after", [gate]) != [gate]:
                raise ValueError(f"Unexpected proposal gate at {process}#{step}")
        if obj != canonical.loads(out[process]):
            out[process] = canonical.canonical_bytes(obj)

    tables = {NAMESPACE: _targets()}
    manual = dict(_cfg["hand_back"])
    for process, steps in WRITERS.items():
        for step, actor in steps.items():
            manual[f"{process}#{step}"] = actor
    for process in PRESETS:
        table = tables.setdefault(appointments.package_of(process), {})
        for step in canonical.loads(out[process])["steps"]:
            site = f"{process}#{step['id']}"
            if step["role"] in ("agent", "person"):
                table.setdefault("hand_back", {})[site] = manual.pop(site)
            for at in ("before", "after"):
                for placement in step.get(at, []):
                    kind = placement["wrapper"]
                    target = f"{site}@{at}:{kind}"
                    table.setdefault("hand_back", {})[target] = _cfg["holders"][kind]
    if manual:
        raise ValueError(f"Stale hand-back appointments: {sorted(manual)}")

    for package, acts in tables.items():
        if not acts:
            continue
        path = f"{package}/protocol.json"
        decl = canonical.loads(out[path])
        policy = f"{package}/holders.rule.json"
        if policy in out or decl["format"] != "rf-protocol/2":
            raise ValueError(f"Expected a fresh policy slot at {package}")
        if any(appointments.package_of(p) == package for p in WRITERS):
            decl["requires"][gate["process"]] = gate_binding
        rule = {"id": "holders", "name": "Appointments",
                "meaning": "Exact targets and actors appointed by the owner of this package.",
                "inputs": [], "outputs": [],
                "governs": {"format": "rf-appointments/1", "package": package, "appointments": acts}}
        out[policy] = canonical.canonical_bytes({"format": "rf-rule/2", "kind": "rule", "definition": rule})
        decl["rules"].append("holders")
        decl["requires"][policy] = canonical.digest(loader.derive_interface("rule", rule))
        out[path] = canonical.canonical_bytes(decl)

    tree = loader.load_files(out, strict=True)
    findings = list(tree.errors) + [w for w in tree.warnings if w.code in loader.UNPUBLISHABLE]
    if findings:
        raise ValueError(f"Invalid authoring library: {findings[:3]}")
    policies = appointments.policies(tree)
    if {pkg: p["appointments"] for pkg, p in policies.items()} != {p: t for p, t in tables.items() if t}:
        raise ValueError("Published appointment tables differ from the owner profile")
    return out
