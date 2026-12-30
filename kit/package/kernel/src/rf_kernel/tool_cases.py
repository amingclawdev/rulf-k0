"""One root pair. v2 calculates both leaves. Agent cases use explicit samples."""

from dataclasses import dataclass
from hashlib import sha256
from uuid import uuid4

from . import assembly, fork_join, native, parallel_definition, projections, runner
from .canonical import canonical_bytes, digest, loads
from .interfaces import check_output
from .loader import carrier_source, port_mismatch, step_address, thaw


def agent_fork(step):
    """A case profile only. The runtime admits other v1 arities as before."""
    field = step.get("parallel")
    return (field is not None and parallel_definition.field_findings(field, "parallel")[1] == "fork"
            and "version" not in field and len(field["branches"]) == 2)


def _agent_output(value):
    if type(value) is not dict or set(value) != {"result"} or type(value["result"]) is not dict:
        raise ValueError("an agent branch reply is {result: <record>}")


def _check_samples(case, branches):
    """Arrival order is independent of declaration order and of expected results."""
    samples = case.get("agent_replies")
    if type(samples) is not list or not samples:
        raise ValueError("agent_replies: expected a non-empty list of activations")
    for index, group in enumerate(samples):
        holders = {decl["name"]: decl["actor"] for decl in branches}
        if type(group) is not list or len(group) != len(holders):
            raise ValueError(f"agent_replies/{index}: expected both replies")
        for row in group:
            if (type(row) is not dict or set(row) != {"name", "actor", "inputs", "outputs"}
                    or type(row["name"]) is not str or type(row["inputs"]) is not dict):
                raise ValueError(f"agent_replies/{index}: expected name, actor, inputs and outputs")
            if row["name"] not in holders or row["actor"] != holders.pop(row["name"]):
                raise ValueError(f"agent_replies/{index}: unknown, repeated or wrongly held branch")
            _agent_output(row["outputs"])


def check_pairs(case, tree, path, fork):
    """Check expectations independently using the declared ports of each result."""
    branches = fork["parallel"]["branches"]
    join = tree.steps.get(f"{path}#{fork['parallel']['join']}")
    agents = agent_fork(fork)
    kind = "agent" if agents else "tool"
    if join is None:
        raise ValueError(f"missing {kind} join")
    if "carrier" in case:
        raise ValueError("an agent pair takes no carrier" if agents else "a tool pair takes no carrier")
    if agents:
        _check_samples(case, branches)
    pairs = case.get("pairs")
    if type(pairs) is not list or not pairs:
        raise ValueError(f"pairs: expected a non-empty list of {kind} activations")
    for i, pair in enumerate(pairs):
        if type(pair) is not dict or set(pair) != {"branches", "join"}:
            raise ValueError(f"pairs/{i}: expected branches and join")
        items = pair["branches"]
        if type(items) is not list or len(items) != len(branches):
            raise ValueError(f"pairs/{i}: expected both branches")
        for decl, item in zip(branches, items):
            if (type(item) is not dict or set(item) != {"name", "outputs"}
                    or item["name"] != decl["name"]):
                raise ValueError(f"pairs/{i}: expected branch {decl['name']} in declaration order")
            if agents:
                _agent_output(item["outputs"])
                continue
            rule = tree.rules.get(decl["rule"])
            if rule is None or not rule.data["definition"].get("outputs"):
                raise ValueError(f"missing output declaration for tool rule {decl['rule']}")
            check_output(thaw(rule.data["definition"]["outputs"]), item["outputs"])
        check_output(thaw(join.data.get("outputs")), pair["join"])


def _refuse(path, reason):
    raise projections.Refused(projections.NOT_VERIFIABLE, f"{path}: {reason}", path)


def artifact(view, key, path):
    row = view.db.execute("SELECT content FROM artifact WHERE digest=?", (key,)).fetchone()
    if not row or sha256(row[0].encode()).hexdigest() != key:
        _refuse(path, "missing or changed attached artifact")
    return row[0]


@dataclass(frozen=True)
class Plan:
    """Read-only candidate bindings used in place of a live task snapshot."""
    fork: str
    join: str
    branches: list
    sources: dict
    definitions: dict
    member: str
    version: str

    @property
    def agents(self):
        return "actor" in self.branches[0]

    def definition(self, db, task, path):
        return {"definition": self.definitions[path]}

    def snapshot_id(self, db, task):
        return self.version

    def fork_inputs(self, step, given, activation=0):
        # Reuse the runtime's ordered names, closed items, ports and basis.
        # These values are local to this case, never a task or an owner ticket.
        # A case-local group can be reconstructed without running the methods.
        # Neither the expected answers nor the samples select the activation.
        execution = (digest(["agent-case", self.version, activation, given])[:32]
                     if self.agents else uuid4().hex)
        return fork_join.runtime_inputs(
            None, self, {"id": self.member, "publication": self.member},
            {"step": self.fork, "execution": execution, "body": {}}, step, "fork", given)


def _agent_dependencies(view, tree, path, steps, pins):
    """Bind ordinary system steps too, without requiring a separate rule verdict."""
    for sid, step in steps.items():
        if step.get("role") != "system" or projections.invocation(step) or "parallel" in step:
            continue
        address = step_address(path, sid)
        if not view.verified(address)[0]:
            raise projections.Refused(projections.STEPS_NOT_VERIFIED,
                                      f"Step not Verified: {address}", address)
        rule = step["rule"]
        used = view.used(rule)
        method = view.tool_binding(rule)
        if (not method or not used["cases"] or tree.subtree.get(rule) != used["rule_member"]
                or method["interpreter"] != runner.INTERPRETER):
            _refuse(address, "missing or changed system method binding")
        if method["language"] != native.LANGUAGE:
            if method["language"] != "python" or method["entry"] != "run":
                _refuse(address, "expected an attached Python file method")
            artifact(view, method["digest"], rule)
        artifact(view, used["cases"], rule)
        pins[rule] = dict(used, binding=method)


def prepare(view, tree, path):
    """Check the root and pinned dependencies without executing any method."""
    if not fork_join.has_pair(tree, path):
        return None
    processes = assembly.reach(tree, path)
    files = {p: {"file": thaw(tree.processes[p].data)} for p in processes}
    steps = projections._steps(files[path]["file"])
    forks = [s for s in steps.values() if parallel_definition.tool_rules(s) or agent_fork(s)]
    if len(forks) != 1:
        raise projections.Refused(
            projections.NOT_VERIFIABLE, f"{path} or a process it calls holds a "
            "fork/join pair; process-case verification does not support it", "params/path")
    fork = forks[0]
    agents = agent_fork(fork)
    if agents:
        from .executor import read_cases
        att = view.attach(path)
        if (not att or not att["cases"]
                or not all("agent_replies" in c
                           for c in read_cases(artifact(view, att["cases"], path), path))):
            _refuse(path, "a root agent pair requires explicit case samples")
    paths = set(parallel_definition.tool_rules(fork)).union(fork_join.RULES.values())
    members = paths.union(processes)
    for error in tree.errors:
        if (error.path.partition("#")[0] in members
                or any(error.path.startswith(p + "/") for p in members)):
            _refuse(error.path, error.detail)
    for entry in processes:
        for address in tree.processes[entry].steps:
            step = tree.steps[address].data
            if any(carrier_source(s) is not None for s in step.get("sources", {}).values()):
                _refuse(address, "an agent pair takes no carrier" if agents
                        else "a tool pair takes no carrier")

    sources, definitions, pins = {}, {}, {}
    for rule in sorted(paths):
        ok, reason = view.verified(rule)
        if not ok or rule not in tree.rules or view.row(rule)["digest"] != tree.subtree[rule]:
            _refuse(rule, f"expected a Verified rule in this tree ({reason})")
        att = view.attach(rule)
        method = loads(att["method"]) if att["method"] else {}
        if (set(method) != projections.METHOD_FIELDS or method["language"] != "python"
                or method["entry"] != "run" or method["interpreter"] != runner.INTERPRETER):
            _refuse(rule, "expected an attached Python file method")
        sources[rule] = artifact(view, method["digest"], rule)
        artifact(view, att["cases"], rule)
        definitions[rule] = thaw(tree.rules[rule].data["definition"])
        files[rule] = {"method": method["digest"]}
        pins[rule] = view.used(rule)
        if agents:
            pins[rule]["binding"] = method

    # Verify only the shape of a standalone entry. No run, requirement,
    # gate placements or dispatch authority are created by a case.
    pair = fork_join.pair({"entry": path, "members": files, "gates": dict.fromkeys(processes, {})},
                          carried=False, marked=True)
    for kind, sid in pair.items():
        if port_mismatch(steps[sid], definitions[fork_join.RULES[kind]]):
            _refuse(path, f"{kind} ports differ from the attached control")
    if agents:
        _agent_dependencies(view, tree, path, steps, pins)
    member = tree.subtree[path]
    version = digest({"process": member, "dependencies": pins})
    return Plan(pair["fork"], pair["join"], fork["parallel"]["branches"],
                sources, definitions, member, version)


def run_leaves(plan, forked, budget, observed):
    """Only actual calculations can supply receipts to this case's join."""
    binding, attempts = forked["binding"], forked["attempts"]
    group = {"grp": binding["group"], "version": binding["version"], "basis": binding["basis"]}
    receipts, failures = [], []
    for decl, bound in zip(plan.branches, binding["branches"]):
        rule, name = decl["rule"], decl["name"]
        result = budget.run(plan.sources[rule], bound["inputs"], rule)
        if "failure" in result:
            failures.append(f"tool {name} failed: {result['failure']}")
            continue
        outputs = result["outputs"]
        observed["branches"].append({"name": name, "outputs": outputs})
        try:
            check_output(plan.definitions[rule]["outputs"], outputs)
        except ValueError as exc:
            failures.append(f"tool {name} failed: {exc}")
            continue
        row = {"name": name, "attempt": attempts[name], "inputs_digest": bound["inputs_digest"]}
        receipts.append(fork_join.normalized(group, row, outputs))
    # A failure cannot fabricate a receipt or authorize the join. Preserve
    # the sibling's actual output even when the first calculation failed.
    if failures:
        raise ValueError("; ".join(failures))
    return {"binding": binding, "attempts": attempts, "receipts": receipts}


def check_agent_control(kind, inputs, outputs):
    """A matching but faulty expected answer must not bless a broken control."""
    if kind == "fork":
        branches = [dict(row, inputs_digest=digest(row["inputs"])) for row in inputs["branches"]]
        binding = dict(inputs, form=fork_join.BASIS_FORM, branches=branches)
        expected = {"status": "forked", "binding": binding, "findings": [],
                    "attempts": {row["name"]: 1 for row in branches}}
    else:
        receipts = inputs["receipts"]
        expected = {
            "status": "joined", "findings": [], "ignored": [],
            "branches": [dict(name=r["branch"], attempt=r["attempt"], state="completed",
                              end=r["end"]) for r in receipts],
            "outcomes": [dict(name=r["branch"], attempt=r["attempt"], end=r["end"],
                              exit=r["exit"], outputs=r["outputs"]) for r in receipts],
        }
    if canonical_bytes(outputs) != canonical_bytes(expected):
        raise ValueError(f"agent case {kind} differs from the issued work")


def simulate(plan, forked, samples, index, observed, arrivals):
    """Accept case data against this actual fork. Never issue a live checkpoint."""
    if index >= len(samples):
        raise ValueError(f"missing agent replies for activation {index}")
    binding, attempts = forked["binding"], forked["attempts"]
    group = {"grp": binding["group"], "version": binding["version"], "basis": binding["basis"]}
    waiting = {decl["name"]: (decl["actor"], bound)
               for decl, bound in zip(plan.branches, binding["branches"])}
    received = {}
    arrivals.append([])
    for sample in samples[index]:
        name = sample["name"]
        if name not in waiting:
            raise ValueError("unknown or repeated agent branch")
        actor, bound = waiting.pop(name)
        if (sample["actor"] != actor
                or canonical_bytes(sample["inputs"]) != canonical_bytes(bound["inputs"])):
            raise ValueError(f"agent reply {index}/{name} differs from issued holder or inputs")
        outputs = sample["outputs"]
        _agent_output(outputs)
        row = dict(name=name, attempt=attempts[name], inputs_digest=bound["inputs_digest"])
        received[name] = fork_join.normalized(group, row, outputs)
        arrivals[-1].append(dict(name=name, actor=actor, inputs_digest=bound["inputs_digest"],
                                 outputs_digest=digest(outputs)))
    if waiting:
        raise ValueError(f"missing agent branches: {sorted(waiting)}")
    receipts = [received[decl["name"]] for decl in plan.branches]
    observed["branches"] = [dict(name=r["branch"], outputs=r["outputs"]) for r in receipts]
    return {"binding": binding, "attempts": attempts, "receipts": receipts}
