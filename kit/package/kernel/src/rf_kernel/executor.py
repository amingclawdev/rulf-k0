""









import hashlib
import re
import time
from uuid import uuid4

from . import fork_join, member_ports, native, projections, runner, tool_cases
from .canonical import MAX_DEPTH, canonical_bytes, digest, loads
from .loader import record_source, step_address, thaw
from .schema import EXIT_PREFIX, ROUTE_END
from .store import Event


class MethodRefused(ValueError):
    pass


class StartRefused(MethodRefused):
    ""



    def __init__(self, refusals):
        self.refusals = dict(refusals)
        super().__init__("Task start refused: " + "; ".join(
            f"{k}: {v}" for k, v in sorted(self.refusals.items())))


class MethodFailed(MethodRefused):
    ""








class CommandTimeout(MethodFailed):
    """An outside method was still being built, or had just been, at the command's deadline."""


class SystemBudget(projections.Refused):
    ""



    def __init__(self, message, path=""):
        super().__init__(projections.SYSTEM_BUDGET, message, path)


def _open(db, task_id):
    return db.execute("SELECT * FROM checkpoint WHERE task_id=? AND state='open'",
                      (task_id,)).fetchone()






SYSTEM_RUNS = 64
COMMAND_SECONDS = 10.0






CASE_SECONDS = 2.0
VERIFY_SECONDS = 30.0
VERIFY_RUNS = 512


CALL_DEPTH = projections.CALL_DEPTH


OUTSIDE_LIMITS = {"run_seconds": 60, "case_seconds": 300, "verify_seconds": 1800,
                  "verify_runs": 100000}     # the most an adapter may declare
# What a compiler contract may declare for a whole run (S9) unless the owner sets another
# ceiling, and the most an owner can set.
OUTSIDE_CEILINGS = {"steps": SYSTEM_RUNS, "calls": CALL_DEPTH, "seconds": COMMAND_SECONDS,
                    "member_bytes": runner.LIMIT}
OUTSIDE_MOST = {"steps": 1000000, "calls": 128, "seconds": 300, "member_bytes": 2 ** 24}
OUTSIDE_BUILD = 600                          # seconds, likewise
OUTSIDE_SOURCE = 2 ** 20                     # and the most bytes of one source
NUMBER_FAILURES = ("number not held", "number too long")
OUTSIDE_TEXT = 4000                          # characters kept of a failure text


def _outside_text(text, fault=False):
    """An adapter's or method's failure text: bounded, storable, and marked, so that it
    is never one of the kernel's own words (`timeout`, `input limit`)."""
    if type(text) is not str:
        return "invalid adapter answer"
    if fault and text in NUMBER_FAILURES:       # the harness says it, in the words the kernel has for its own subset
        return text
    return ("adapter failed: " if fault else "outside: ") + text[:OUTSIDE_TEXT].encode("utf-8", "replace").decode("utf-8")


def _build_text(why):
    """An adapter's text of a build that failed, as the method's own word when the adapter says so."""
    own = isinstance(why, runner.MethodFault)
    return _outside_text(str(why) if own else why, not own)


def _outside_call(run, timeout):
    """An adapter's answer, or a failure. The adapter is held to its time here."""
    started = time.monotonic()
    try:
        result = run(timeout)
    except TimeoutError:
        return {"failure": "timeout"}
    except Exception as exc:
        return {"failure": f"adapter failed: {type(exc).__name__}"}
    if timeout is not None and time.monotonic() - started > timeout:
        return {"failure": "timeout"}
    if type(result) is not dict:
        return {"failure": "invalid adapter answer"}
    if "failure" in result:     # `fault`: the adapter's own, not the method's word
        result = dict(result)
        result["failure"] = _outside_text(result["failure"], result.pop("fault", None) is True)
    return result


def _prepared(adapter, seconds):
    """What an adapter needs for its next run and does not count as time of a run, like a container,
    is started here, before the clock of the run: None, or why it cannot run. An adapter without
    such a need has no `prepare`."""
    prepare = getattr(adapter, "prepare", None)
    if prepare is None:
        return None
    answer = _outside_call(lambda left: {"why": prepare(**({} if left is None else {"timeout": left}))}, seconds)
    if answer.get("failure") == "timeout":
        return "timeout" if seconds is not None else "adapter failed: TimeoutError"
    why = answer.get("failure", answer.get("why"))
    return None if why is None else _outside_text(why, True)


class Outside:
    """One attached or pinned source, bound to its owner-configured adapter.

    The adapter builds and runs it. Its answers are checked here against the
    runner's bounds; whatever goes wrong is a failure, never an exception."""

    def __init__(self, adapter, method, source, members=()):
        self.adapter, self.method, self.source = adapter, method, source
        # Each member is held to the bound its compiler contract declares, not to that of the ports.
        self.member_bytes = _member_bytes(adapter)
        self.members = members if self.member_bytes else ()
        self.limits = adapter.limits
        self.built = False
        self.failure = None

    def _over(self, ports, limit):
        """Whether the ports, or one of the members among them, are over their bound."""
        mine = [v for n, v in ports.items() if n in self.members]
        rest = {n: v for n, v in ports.items() if n not in self.members}
        return len(canonical_bytes(rest, MAX_DEPTH)) > limit or any(
            len(canonical_bytes(v, MAX_DEPTH - 1)) > self.member_bytes for v in mine)

    def build(self, seconds=None):
        """None, or why there is nothing to run. With `seconds`, what a command of a task has
        left: "timeout" when the build does not end within them; it can be asked again."""
        started = time.monotonic()
        if not self.built:
            answer = _outside_call(lambda left: {"why": self.adapter.build(
                self.source, **({} if left is None else {"timeout": left}))}, seconds)
            if seconds is not None and answer.get("failure") == "timeout":
                return "timeout"
            why = answer.get("why")
            if answer.get("failure") == "timeout":      # never the kernel's own word
                answer = {"failure": "adapter failed: TimeoutError"}
            self.failure = answer.get("failure", None if why is None else _build_text(why))
            self.built = True
        if self.failure is None:
            return _prepared(self.adapter, None if seconds is None else max(
                seconds - (time.monotonic() - started), 0))
        return self.failure

    def __call__(self, inputs, timeout):
        if self._over(inputs, 16 * runner.LIMIT):
            return {"failure": "input limit"}
        if (why := self.build()) is not None:
            return {"failure": why}
        result = _outside_call(
            lambda left: self.adapter.run(self.source, inputs, {}, timeout=left), timeout)
        if "failure" in result:
            return {"failure": result["failure"]}
        if set(result) != {"outputs"} or type(result["outputs"]) is not dict:
            return {"failure": "invalid adapter answer"}
        try:
            if self._over(result["outputs"], runner.LIMIT):
                return {"failure": "output limit"}
        except ValueError as exc:
            return {"failure": f"invalid outputs: {type(exc).__name__}"}
        return result


    def again(self, rows, results, timeout):
        """The purity check of a rule's passed cases: the adapter runs them again, several in
        one process and in other orders. A row whose outputs then differ has failed."""
        passed = [i for i, r in enumerate(results) if r["passed"]]
        if not passed:
            return
        answer = _outside_call(lambda left: self.adapter.again(
            self.source, [(rows[i]["inputs"], results[i]["outputs"]) for i in passed],
            timeout=left), max(timeout, 0.001))
        differ = answer.get("differ")
        if type(differ) is not list or not all(type(k) is int and 0 <= k < len(passed)
                                               for k in differ):
            differ, why = range(len(passed)), "the purity check failed: " + str(
                answer.get("failure", "invalid adapter answer"))
        else:
            why = "not a function of its inputs: run again, the outputs differ"
        for k in differ:
            results[passed[k]].update(passed=False, failure=why)


def _judge_outputs(row, case, outputs):
    """A case that gives outputs passes only with them.
    The row then holds the outputs that came back, or their digest when they are large."""
    if "outputs" in case and canonical_bytes(outputs) != (want := canonical_bytes(case["outputs"])):
        got = canonical_bytes(outputs)
        row.update(passed=False, outputs=outputs if len(got) <= runner.LIMIT else {
            "bytes": len(got), "sha256": hashlib.sha256(got).hexdigest(), "expected_bytes": len(want)})


def _judge_members(row, d, case, last):
    """The variables a case names in `after` must have those values last."""
    after = case.get("after", {}) if member_ports.variables(d) else {}
    wrong = {n: _shown(last.get(n)) for n, want in sorted(after.items())
             if n not in last or canonical_bytes(last[n]) != canonical_bytes(want)}
    if wrong:
        row.update(passed=False, members=wrong)


def _shown(value):
    got = canonical_bytes(value)
    return value if len(got) <= runner.LIMIT else {"bytes": len(got), "sha256": hashlib.sha256(got).hexdigest()}


class Program:
    """A process of outside methods as its generated executor (T0275 S7): the adapter builds
    the text with the attached methods and runs a whole case; the kernel records the result."""

    definition = {}         # of the entry process: its members

    def __init__(self, adapter, made, methods, definition=None):
        self.definition = definition or {}
        self.adapter, self.limits = adapter, adapter.limits
        self.bounds = projections.declared_bounds(adapter.identity)
        self.text, self.modules, self.failure, self.mark = None, {}, None, {}
        if "failure" in made:
            self.failure = made["failure"]
            return
        self.text = made["source"]
        self.modules = {name: methods[rule].source for rule, name in made["modules"].items()}
        # The bound of members is said by the version of the contract; a row stays what it was.
        self.mark = {"executor": digest_text(self.text),
                     "bounds": {k: v for k, v in adapter.bounds.items() if k != "member_bytes"}}
        why = _outside_call(lambda _: {"why": adapter.build_program(self.text, self.modules)}, None)
        why = why.get("failure", why.get("why"))
        self.failure = None if why is None else _build_text(why)

    def run(self, inputs, left):
        """{"exit", "outputs", "steps"} or {"failure", "steps"} of one case."""
        why = self.failure if self.failure is not None else _prepared(self.adapter, None)
        r = {"failure": why} if why is not None else _outside_call(
            lambda t: self.adapter.run_program(self.text, self.modules, inputs, timeout=t), left)
        trail = r.get("steps", [])
        try:
            known = type(trail) is list and all(type(x) is str for x in trail) and (
                "failure" in r or type(r.get("exit")) is str and type(r.get("outputs")) is dict)
            known = known and len(canonical_bytes([trail, r.get("exit")])) <= runner.LIMIT
            if member_ports.variables(self.definition):
                known = known and ("failure" in r or type(r.get("members")) is dict)
                canonical_bytes(r.get("members"))
            canonical_bytes(r.get("outputs"))
        except ValueError:
            known = False
        if not known:
            return {"failure": "invalid adapter answer", "steps": []}
        return dict(r, steps=trail[:SYSTEM_RUNS])

    def verify(self, cases):
        """One row per case, as run_process_case gives it, with the digest of the executor and
        the bounds it ran under."""
        rows = []
        end = time.monotonic() + self.limits["verify_seconds"]
        for c in cases:
            c = member_case("the entry process", self.definition, c)
            left = min(self.limits["case_seconds"], end - time.monotonic())
            fed = sorted({"steps", "carrier"} & set(c))
            if fed:
                r = {"failure": f"an executor runs every step: no case data for {fed[0]}"}
            elif left <= 0:
                r = {"failure": f"the verification's deadline ({self.limits['verify_seconds']} s) "
                                "ran out"}
            else:
                r = self.run(c["inputs"], left)
            row = {"case": c["id"], "passed": False, "steps": r.get("steps", []), **self.mark}
            if "failure" in r:
                row["failure"] = r["failure"]
            else:
                row.update(exit=r["exit"], passed=r["exit"] == c.get("exit"))
                _judge_outputs(row, c, r["outputs"])
                _judge_members(row, self.definition, c, r.get("members", {}))
            rows.append(row)
        return rows


def _generated(result, declared):
    """The generator's outputs, or {"failure"} when they are no executor."""
    from .interfaces import check_output
    if "failure" in result:
        return {"failure": f"generator failed: {result['failure']}"}
    made = result["outputs"]
    try:
        check_output(declared, made)
        if made["status"] != "generated":
            return {"failure": f"no executor: {made.get('code')} at {made.get('where')}"}
        return {"source": made["source"], "modules": made["modules"]}
    except (ValueError, KeyError) as exc:
        return {"failure": f"invalid generator outputs: {exc}"}


def _refuse_compiler(adapter, address, why):
    raise projections.Refused(
        projections.NOT_VERIFIABLE, f"{address} cannot be verified under the compiler contract "
        f"{adapter.contract}: {why}", "params/path")


def ready(view, adapter, address):
    """Before anything of an outside language is verified: the contract's own members are.
    The generator is the declared one, Verified, by differential runs too; and so is the
    contract itself, unless it is what is verified now."""
    generator = adapter.identity.get("generator")
    if generator is not None:
        rule, used = generator["rule"], view.used(generator["rule"])
        if used["method"] != generator["method"]:
            _refuse_compiler(adapter, address, f"the generator attached to {rule} is "
                             f"{used['method']}, declared is {generator['method']}")
        ok, why = view.verified(rule)
        if ok and not any("executor" in r for r in view.counted(rule)[1]["results"]):
            ok, why = False, "none of its cases compares an executor with the kernel's walk"
        if not ok:
            _refuse_compiler(adapter, address, f"the generator {rule} is not Verified ({why})")
    if address != adapter.interpreter:
        ok, why = view.verified(adapter.interpreter)
        if not ok:
            _refuse_compiler(adapter, address, f"the contract is not Verified ({why})")


def walk_whole(objects, path, inputs, sources, budget, trace=None, depth=0, bounds=None,
               room=None):
    """The kernel's walk of one run with every called process walked too, as a task does:
    {"exit", "outputs", "steps"} or {"failure", "steps"}. `objects`: {path: process file}.
    `bounds`: the declared ones; without them the kernel's own of a case hold."""
    most = CALL_DEPTH if bounds is None else bounds["calls"]
    if bounds is not None and room is None:
        room = [bounds["steps"]]
    def call(step, given):
        called = step["call"]
        if depth >= most:
            raise ValueError(f"more than {most} calls inside one another")
        r = walk_whole(objects, called, given, sources, budget, None, depth + 1, bounds, room)
        if "failure" in r:
            raise ValueError(f"in {step['id']} ({called}): {r['failure']}")
        return {**r["outputs"], "exit": r["exit"]}
    row = run_process_case(objects[path], path, {"id": path, "inputs": inputs}, sources, budget,
                           trace, call=call, room=room)
    return {k: v for k, v in row.items() if k in ("exit", "outputs", "steps", "failure", "members")}


# The ways a run of a process fails at a step, as the program and as the kernel's walk say it.
# What a method itself says comes behind "outside: "; a time or size limit, or a number that is not held, is a kind of its own;
# a build, a worker or an adapter that failed is no such way.
RUN_FAILURES = tuple((kind, re.compile(mine, re.S), re.compile(walk, re.S)) for kind, mine, walk in (
    ("method", r"Method failed: outside: .*", r"method of (?P<step>.+?) failed: outside: .*"),
    *((f"method {word}", f"Method failed: {word}",
       f"method of (?P<step>.+?) failed: (?:adapter failed: )?{word}")
      for word in ("timeout", "input limit", "output limit", *NUMBER_FAILURES)),
    ("no route", r"No unique route from '.+': none holds",
     r"No unique route from '(?P<step>.+)' \(0 matches\)"),
    ("several routes", r"No unique route from '.+': several hold",
     r"No unique route from '(?P<step>.+)' \([1-9][0-9]* matches\)"),
    ("input", r"Missing required input (?P<port>.+)",
     r"Missing required input (?P<port>.+?) of step (?P<step>.+)")))


def run_failure(text, kernel=False):
    """(kind, port or None, call steps, step) of a run that failed at a step the definition says
    it can fail at, or None: a bound of the walk, a build or an adapter's own fault is none."""
    m = re.fullmatch(r"((?:in \S+ \(\S+\): )*)(.*)" if kernel else
                     r"(?:outside: )?((?:in \S+: )*)(.*) \(step (.+)\)", text, re.S)
    for kind, *forms in RUN_FAILURES if m else ():
        if f := forms[kernel].fullmatch(m[2]):
            named = f.groupdict()
            return (kind, named.get("port"), tuple(re.findall(r"in (\S+?)(?: \(\S+\))?: ", m[1])),
                    named["step"] if kernel else m[3])
    return None


def differential(db, view, rule, source, case, declared, outside, budget):
    """A case of a generator with `runs` (T0275 S7): the executor it writes and the kernel's
    own walk must give each run's exit and outputs, or both fail in the same way at the same step,
    after the same steps."""
    budget.case()
    made = _generated(budget.run(source, case["inputs"], rule), declared)
    row = {"case": case["id"], "passed": False}
    methods = {}
    for r in sorted(made.get("modules", ())):
        binding = view.tool_binding(r)
        if binding is None or binding["language"] not in (outside or {}):
            return dict(row, failure=f"no outside method attached to {r}")
        methods[r] = implementation(db, r, binding, outside, view)
    if not methods:
        return dict(row, failure=made.get("failure", "an executor without a rule"))
    budget.admit([source, *methods.values()], keep=True)
    def refused(code, path, detail):
        raise ValueError(f"{code} {path}: {detail}")
    files = {p: member_ports.process(f, p, refused) for p, f in case["inputs"]["files"].items()}
    entry = files[case["inputs"]["entry"]]["definition"]
    program = Program(outside[binding["language"]], made, methods, entry)
    row.update(program.mark, rules=sorted(methods))
    for n, run in enumerate(case["runs"]):
        budget.case()
        run = member_ports.case(entry, run)
        mine = program.run(run["inputs"], program.limits["case_seconds"])
        walk = walk_whole(files, case["inputs"]["entry"], run["inputs"],
                          methods, budget, bounds=program.bounds)
        walk["steps"] = walk["steps"][:SYSTEM_RUNS]
        if run.get("failure") is True:
            at = run_failure(mine.get("failure", ""))
            same = at is not None and at == run_failure(walk.get("failure", ""), True) \
                and mine["steps"] == walk["steps"]
        else:
            want = canonical_bytes([run.get("exit"), run.get("outputs"), walk["steps"]])
            same = all(canonical_bytes([a.get("exit"), a.get("outputs"), a["steps"]]) == want
                       for a in (mine, walk))
            for a in (mine, walk) if member_ports.variables(entry) else ():
                said = {"passed": True}
                _judge_members(said, entry, run, a.get("members", {}))
                same = same and said["passed"] and canonical_bytes(a.get("members")) == \
                    canonical_bytes(walk.get("members"))
        if not same:
            text = canonical_bytes({"executor": mine, "kernel": walk}).decode()
            return dict(row, failure=f"run {n}: {text[:OUTSIDE_TEXT]}")
    return dict(row, passed=bool(case["runs"]))


def digest_text(text):
    return hashlib.sha256(text.encode()).hexdigest()


def program(db, view, tree, processes, path, outside):
    """The Program for `path`, or None: the kernel then walks the cases itself.

    Every step reached must be a call or bind a rule with a method of one outside
    language, whose adapter names a generator. A step that reads the station's record has
    none to read in a program: no generator takes it, so such a process is walked too."""
    methods, languages = {}, set()
    for process in processes if outside else ():
        for address in tree.processes[process].steps:
            step = tree.steps[address].data
            if step.get("role") != "system" or "parallel" in step or any(
                    record_source(s) for s in (step.get("sources") or {}).values()):
                return None
            if projections.invocation(step):
                continue
            att = view.attach(step.get("rule"))
            if att is None or att["method"] is None:
                return None
            method = loads(att["method"])
            languages.add(method["language"])
            if method["language"] not in outside:
                return None
            methods[step["rule"]] = implementation(db, step["rule"], method, outside, view)
    languages.discard(projections.MODULE)       # called from an executor of the other language
    if len(languages) != 1:
        return None
    adapter = outside[languages.pop()]
    if getattr(adapter, "executor", None) is None:
        return None
    ready(view, adapter, path)
    generator = adapter.executor
    declared = thaw(tree.rules[generator].data)["definition"].get("outputs", [])
    made = _generated(_run(
        implementation(db, generator, view.tool_binding(generator), outside, view),
        {"entry": path, "files": {p: view.file(p) for p in processes}},
        runner.TIMEOUT), declared)
    return Program(adapter, made, methods, thaw(tree.processes[path].data)["definition"])


def _member_bytes(adapter):
    """The bound of one member that the compiler contract of this adapter declares, if it takes members."""
    if not getattr(adapter, "members", False):
        return None
    identity = getattr(adapter, "identity", None)
    bounds = identity.get("bounds") if type(identity) is dict else None
    return bounds.get("member_bytes", runner.LIMIT) if type(bounds) is dict else runner.LIMIT


def outside_adapters(adapters, ceilings=None):
    """Check the owner's mapping of language -> adapter once, at construction, and that the
    bounds each contract declares are under the owner's ceilings."""
    if ceilings is not None and (type(ceilings) is not dict or set(ceilings) - set(OUTSIDE_MOST)
                                 or any(type(v) is not int or not 0 < v <= OUTSIDE_MOST[k]
                                        for k, v in ceilings.items())):
        raise ValueError(f"Invalid ceilings of outside bounds; the most is {OUTSIDE_MOST}")
    ceilings = dict(OUTSIDE_CEILINGS, **(ceilings or {}))
    if adapters is None:
        return None
    if type(adapters) is not dict or not adapters:
        raise ValueError("outside must be a non-empty dict of language to adapter")
    for language, a in adapters.items():
        limits = getattr(a, "limits", None)
        size = getattr(a, "method_limit", None)
        if type(language) is not str or not language.strip() \
                or language in ("python", native.LANGUAGE):
            raise ValueError(f"Not an outside language: {language!r}")
        try:
            # `interpreter` is the path of the language's compiler contract, a rule of the
            # library; `contract` the version this adapter is, `<path>@<digest>`.
            valid = (type(a.interpreter) is str and type(a.contract) is str
                     and re.fullmatch(r"[^@\s]+\.rule\.json", a.interpreter)
                     and re.fullmatch(re.escape(a.interpreter) + "@[0-9a-f]{64}", a.contract)
                     and callable(a.differs) and type(a.identity) is dict
                     and all(callable(f) for f in (a.check, a.build, a.run, a.again))
                     and (getattr(a, "executor", None) is None
                          or type(a.bounds) is dict and callable(a.build_program)
                          and callable(a.run_program)
                          and a.identity["generator"].keys() == {"rule", "method"}
                          and a.identity["generator"]["rule"] == a.executor)
                     and 0 < getattr(a, "build_seconds", 1) <= OUTSIDE_BUILD)
        except (AttributeError, KeyError, TypeError):
            valid = False
        if not valid:
            raise ValueError(f"Invalid adapter for {language}")
        if type(size) is not int or not 0 < size <= OUTSIDE_SOURCE:
            raise ValueError(f"Invalid method limit of the adapter for {language}")
        if type(limits) is not dict or set(limits) != set(OUTSIDE_LIMITS) or any(
                type(v) not in (int, float) or not 0 < v <= OUTSIDE_LIMITS[k]
                for k, v in limits.items()):
            raise ValueError(f"Invalid limits of the adapter for {language}")
        bounds = dict(projections.declared_bounds(a.identity) or {})
        if (most := _member_bytes(a)) is not None:
            bounds["member_bytes"] = most
        for k, most in ceilings.items():
            if k in bounds and not 0 < bounds[k] <= most:
                raise ValueError(f"The compiler contract {a.contract} declares {k} "
                                 f"{bounds[k]}; the owner's ceiling is {most}")
    return dict(adapters)


def _same_compiler(adapter, rule, path, digest, text):
    """Refuse, before anything runs, an adapter that is not the compiler pinned here: another
    version by name, another declaration than that version's, or not what it declares."""
    pinned = f"{path}@{digest}"
    if adapter.contract != pinned:
        why = f"the configured adapter is {adapter.contract}"
    elif projections.declared(text) != adapter.identity:
        why = "the configured adapter carries another declaration under this name"
    else:
        why = adapter.differs()
    if why is not None:
        raise projections.Refused(
            projections.INDEX_ENTRY,
            f"Another compiler for {rule}: pinned is the compiler contract {pinned}; {why}", rule)


def _text(db, method):
    row = db.execute("SELECT content FROM artifact WHERE digest=?", (method["digest"],)).fetchone()
    return None if row is None else row[0]


def held(adapter, rule, text):
    """Refuse, before anything runs, a module that the owner's store does not hold under the
    digest the method names."""
    if getattr(adapter, "holds", None) is None:
        return
    why = "its method is not stored" if text is None else adapter.holds(text)
    if why is not None:
        raise projections.Refused(projections.INDEX_ENTRY, f"No module for {rule}: {why}", rule)


def same_build(origin, rule, version):
    """Refuse a built module whose compiler contracts are not the versions pinned here.
    `version(path)`: the digest pinned for that contract."""
    for name in (origin or {}).get("contracts", ()):
        path = name.partition("@")[0]
        if name != f"{path}@{version(path)}":
            raise projections.Refused(
                projections.INDEX_ENTRY, f"Another compiler for {rule}: its module was built under "
                f"{name}; pinned is {path}@{version(path)}", rule)


def module_cases(db, origin, cases):
    """The cases of an import rule: for a built module the own cases of the process it was built
    from, as attached in the publication of its build, then the attached ones that say anything
    else. The outputs of such a rule are the process's and its exit."""
    if origin is None or origin["kind"] != "built":
        return cases
    att = projections.View(db, origin["task"], replay=True).attach(origin["process"])
    text = db.execute("SELECT content FROM artifact WHERE digest=?", (att["cases"],)).fetchone()[0]
    out = []
    for c in read_cases(text, origin["process"]):
        case = {"id": f"{origin['process']}/{c['id']}", "inputs": c["inputs"], "exit": c.get("exit")}
        if "outputs" in c:
            case["outputs"] = dict(c["outputs"], exit=c.get("exit"))
        out.append(case)
    said = {canonical_bytes([c["inputs"], c.get("outputs")]) for c in out}
    return out + [c for c in cases if canonical_bytes([c["inputs"], c.get("outputs")]) not in said]


def check_compilers(methods, tree, outside, db=None):
    """For a start or an assembly: the outside methods it pins and its publication's contract,
    and the modules among them."""
    for rule, m in methods.items() if outside else ():
        if m["language"] in outside:
            path = m["interpreter"]
            _same_compiler(outside[m["language"]], rule, path, tree.subtree.get(path),
                           thaw(tree.rules[path].data) if path in tree.rules else None)
            held(outside[m["language"]], rule, _text(db, m))
            if m["language"] == projections.MODULE:
                def version(paths):
                    return [f"{p}@{tree.subtree.get(p)}" for p in sorted(paths)]
                same_build(projections.module_origin(db, m, thaw(tree.rules[path].data), version),
                           rule, tree.subtree.get)


def implementation(db, rule, method, outside=None, view=None, text=None):
    """Return the exact attached or pinned implementation for a run or case. `text`: that of the method, when already read."""
    if method["language"] == native.LANGUAGE:
        if not native.current(rule, method):
            raise projections.Refused(projections.INDEX_ENTRY,
                                      f"Host native source changed or binding replaced for {rule} "
                                      f"({native.RESTART})", rule)
        return native.BINDINGS[rule]
    if method["language"] != "python":
        adapter = (outside or {}).get(method["language"])
        if adapter is None or method["interpreter"] != adapter.interpreter:
            raise projections.Refused(
                projections.INDEX_ENTRY,
                f"No adapter for {rule}: language {method['language']}, interpreter "
                f"{method['interpreter']}", rule)
        contract = view.row(method["interpreter"])
        _same_compiler(adapter, rule, method["interpreter"], contract and contract["digest"],
                       contract and view.file(method["interpreter"]))
        text = _text(db, method) if text is None else text
        held(adapter, rule, text)
        d = (view.file(rule) or {}).get("definition", {})
        may = member_ports.header(d)
        if may and not getattr(adapter, "members", False):
            raise projections.Refused(projections.INDEX_ENTRY, f"{rule} has members; a method of the "
                                      f"language {method['language']} takes none", rule)
        if may and adapter.members == member_ports.PARAMETER and any(
                m["access"] != "read" for m in d["members"]):
            raise projections.Refused(member_ports.UNSUPPORTED_VARIABLE, f"{rule} writes a member; a method "
                                      f"of the language {method['language']} only reads parameters", rule)
        return Outside(adapter, method, may + text,
            {m["name"] for m in d.get("members") or ()})
    return _text(db, method) if text is None else text


def no_variable(outside, tree, processes, method, steps=None):
    """Refused before anything runs: a method that takes parameters only at a step that reads a
    variable. `method(rule)`: the one bound to it here, or None."""
    if any(getattr(a, "members", None) == member_ports.PARAMETER for a in (outside or {}).values()):
        member_ports.no_variable(tree, processes, lambda rule: getattr(
            outside.get((method(rule) or {}).get("language")), "members", None), steps)


def _run(source, inputs, timeout):
    if isinstance(source, str):
        return runner.run(source, inputs, {}, timeout=timeout)
    if isinstance(source, Outside):
        return source(inputs, timeout)
    # Only the fixed host bindings run here. Check the same output bounds
    # and charge the case or command its elapsed time.
    started = time.monotonic()
    try:
        if len(canonical_bytes(inputs)) > 16 * runner.LIMIT:
            return {"failure": "input limit"}
        outputs = source(inputs)
        if len(canonical_bytes(outputs, MAX_DEPTH)) > runner.LIMIT:
            return {"failure": "output limit"}
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        return {"failure": type(exc).__name__}
    if time.monotonic() - started > (runner.TIMEOUT if timeout is None else timeout):
        return {"failure": "timeout"}
    return {"outputs": outputs}


def run_tool(source, inputs_json):
    """Launch a pinned file method with a private input copy and no materials."""
    try:
        return runner.run(source, loads(inputs_json), {}, timeout=runner.TIMEOUT)
    except OSError as exc:
        # Runner setup or subprocess I/O failed. Preserve an explicit failure
        # for this attempt, without disclosing host paths to the process.
        return {"failure": type(exc).__name__}


def _held(kernel, task, cp):
    """(step, issued inputs) of the system checkpoint `cp` (one event read)."""
    db = kernel.store.db
    process = projections.here_of(db, task, cp["frame"])["process"]
    obj = kernel.store.ctx.definition(db, task, process)
    step = [s for s in obj["steps"] if isinstance(s, dict) and s.get("id") == cp["step"]][0]
    inputs = projections.event_body(db, db.execute(
        "SELECT body FROM event WHERE seq=?", (cp["issued_seq"],)).fetchone()[0])["inputs"]
    kernel.store.events_read += 1
    return step, inputs


def run_method(kernel, task, cp, timeout=None, held=None, command=None):
    ""



    db = kernel.store.db
    step, inputs = held or _held(kernel, task, cp)
    rule = step.get("rule")
    if not isinstance(rule, str):
        raise MethodRefused(f"System step {cp['step']} binds no rule")
    m = projections.pinned_method(db, task["id"], rule)
    if m is None:
        raise MethodRefused(f"The task pinned no method for {rule}")
    outside = getattr(kernel, "outside", None)
    adapter = (outside or {}).get(m["language"])
    interpreter = runner.INTERPRETER if adapter is None else adapter.interpreter
    if m["interpreter"] != interpreter:
        raise MethodRefused(f"Method interpreter {m['interpreter']} is not {interpreter}")
    view = projections.View(db, task["id"]) if adapter is not None else None
    text = None if m["language"] == native.LANGUAGE else kernel.store.ctx.method(db, m["digest"], rule)
    source = implementation(db, rule, m, outside, view, text)
    if isinstance(source, Outside) and command is not None and (
            not source.built or hasattr(adapter, "prepare")):
        # A method missing from the adapter's cache, or what the adapter runs it in: the command's
        # own seconds bound both.
        started = time.monotonic()
        late = source.build(command) == "timeout"
        left = command - (time.monotonic() - started)
        if late or left <= 0:
            raise CommandTimeout("Method failed: timeout")
        if left < timeout:
            result = _run(source, inputs, left)
            if result.get("failure") == "timeout":
                raise CommandTimeout("Method failed: timeout")
        else:
            result = _run(source, inputs, timeout)
    else:
        result = _run(source, inputs, timeout)
    if "failure" in result:
        if result["failure"] == "input limit":     # rejected before it ran: no invocation
            raise MethodRefused(f"Method failed: {result['failure']}")
        raise MethodFailed(f"Method failed: {result['failure']}")
    return result["outputs"]


def _failed(db, task_id, head, exc):
    ""


    if projections._evidence(db, task_id) is None:
        raise exc
    code = projections.SYSTEM_BUDGET if isinstance(exc, SystemBudget) else projections.METHOD_FAILED
    return Event("run_failed", task_id, task_id, {"code": code, "reason": str(exc)},
                 from_digest=head)


def walk(kernel, task_id, first=(), taken=None):
    ""





    def plan(store):
        db = store.db
        nonlocal task_id
        runs, started = 0, time.monotonic()
        most, seconds, each, deep = SYSTEM_RUNS, COMMAND_SECONDS, runner.TIMEOUT, CALL_DEPTH

        def budget(what, where):
            left = started + seconds - time.monotonic()
            if runs >= most or left <= 0:
                raise SystemBudget(
                    f"One command ran {runs} system steps and invocations in "
                    f"{seconds - max(left, 0):.1f} s without reaching a hand-back or "
                    f"an exit (limits: {most} runs, {seconds} s); next "
                    f"{what}", where)
            return left
        for f in first:
            e = f(store)
            task_id = task_id or e.subject
            yield e
            if taken is not None:
                taken.append(e.kind)
        own = projections.task_bounds(db, task_id) if kernel.outside else None
        if own is not None:
            most, seconds, each, deep = (own[k] for k in (
                "steps", "seconds", "step_seconds", "calls"))
        while True:
            task = db.execute("SELECT * FROM task WHERE id=?", (task_id,)).fetchone()
            if task["state"] not in ("running", "waiting") or task["process"] is None:
                return
            head = store.head("runs", task_id)
            cp = _open(db, task_id)
            if cp is not None:
                if cp["holder"] != "system":
                    return
                where = step_address(projections.here_of(db, task, cp["frame"])["process"],
                                     cp["step"])
                try:
                    left = budget(cp["step"], where)
                    runs += 1
                    held = _held(kernel, task, cp)
                    try:
                        outputs = run_method(kernel, task, cp, min(each, left), held, left)
                    except MethodFailed as exc:
                        if str(exc) == "Method failed: timeout" and (
                                left < each or isinstance(exc, CommandTimeout)):
                            raise SystemBudget(
                                f"The command's deadline ({seconds} s) ran out in the "
                                f"method of {cp['step']}", where) from None
                        raise





                    kind = None if cp["frame"] else fork_join.role(db, task_id, cp["step"])
                    problem = kind and fork_join.result_problem(kind, outputs, *held)
                    if problem:
                        raise MethodFailed(f"Pinned {kind} result: {problem}")
                except (MethodFailed, SystemBudget) as exc:
                    yield _failed(db, task_id, head, exc)
                    return
                yield Event("step_output", task_id, task_id,
                            {"checkpoint": cp["id"], "outputs": outputs},
                            step=cp["step"], execution=cp["execution"], from_digest=head)
                continue
            at = projections.here(db, task)
            gate = projections._gate(db, task_id)
            if gate:
                yield Event("checkpoint_issued", task_id, task_id,
                            {"checkpoint": uuid4().hex, "wrapper": gate["pending"][0]},
                            step=gate["step"], execution=uuid4().hex, from_digest=head)
                continue
            position = at["position"]
            if position == ROUTE_END or position.startswith(EXIT_PREFIX):
                if at["frame"]:
                    call = db.execute("SELECT * FROM checkpoint WHERE task_id=? AND "
                                      "execution=? AND state='calling'",
                                      (task_id, at["frame"])).fetchone()
                    yield Event("step_output", task_id, task_id, {"checkpoint": call["id"]},
                                step=call["step"], execution=call["execution"], from_digest=head)
                    continue
                name = ROUTE_END if position == ROUTE_END else position[len(EXIT_PREFIX):]
                yield Event("task_ended", task_id, task_id, {"exit": name}, from_digest=head)
                return
            step = projections._steps(store.ctx.definition(db, task, at["process"])).get(
                position, {})
            if not at["frame"] and fork_join.role(db, task_id, position) == "join":
                g = fork_join.open_group(db, task_id)
                if g is not None and g["outstanding"]:
                    return
                # no open activation: the join's issue below is refused loudly
            if projections.invocation(step):
                if at["depth"] + 1 > deep:
                    yield Event("task_ended", task_id, task_id,
                                {"exit": projections.CALL_DEPTH_EXIT}, from_digest=head)
                    return
                try:
                    budget(position, step_address(at["process"], position))
                except SystemBudget as exc:     # a budget stop before the call
                    yield _failed(db, task_id, head, exc)
                    return
                runs += 1
            yield Event("checkpoint_issued", task_id, task_id, {"checkpoint": uuid4().hex},
                        step=position, execution=uuid4().hex, from_digest=head)
    return plan


def hand_back(kernel, task_id, checkpoint, outputs, actor, taken=None):
    """An agent's or person's outputs for the open checkpoint, then the walk.
    `taken`: a list that gets one item once the answer itself was accepted."""
    def output(store):
        projections.task_row(store.db, task_id)
        if fork_join.issued(store.db, task_id, checkpoint) is not None:


            return Event(fork_join.RECEIPT_EVENT, task_id, task_id,
                         {"checkpoint": checkpoint, "outputs": outputs}, actor=actor,
                         by_hand=True, from_digest=store.head("runs", task_id))
        cp = _open(store.db, task_id)
        if (cp is None or cp["id"] != checkpoint) and projections.checkpoint_existed(
                store.db, task_id, checkpoint):
            raise projections.StaleWrite(f"Checkpoint {checkpoint} of {task_id} is no longer open")
        if cp is None or cp["id"] != checkpoint:
            raise projections.Refused(projections.NO_OPEN_CHECKPOINT,
                                      f"No open checkpoint {checkpoint} of {task_id}",
                                      "read/checkpoint")
        ev = projections._evidence(store.db, task_id)
        if ev is not None and ev["paused"] is not None and cp["holder"] != "system":
            raise projections.Refused(
                projections.REFUSAL_LIMIT, f"Step {cp['step']} of {task_id} has failed: too many answers to "
                f"checkpoint {checkpoint} were refused (failure {ev['paused']}); only a retry continues it",
                "read/checkpoint")
        body = {"checkpoint": checkpoint, "outputs": outputs}
        reads = kernel.step_reads_of(cp)
        if reads is not None:
            body["reads"] = reads
        return Event("step_output", task_id, task_id, body,
                     actor=actor, by_hand=True, step=cp["step"], execution=cp["execution"],
                     from_digest=store.head("runs", task_id))
    return walk(kernel, task_id, first=(output,), taken=taken)


def retry(kernel, task_id, failure, actor):
    ""



    def retried(store):
        projections.task_row(store.db, task_id)
        return Event("run_retried", task_id, task_id, {"failure": failure}, actor=actor,
                     by_hand=True, from_digest=store.head("runs", task_id))
    return walk(kernel, task_id, first=(retried,))



class CaseTimeout(ValueError):
    ""


class Budget:
    ""





    def __init__(self):
        self.runs, self.deadline = 0, time.monotonic() + VERIFY_SECONDS
        self.case_deadline = None
        self.outside = {}

    def admit(self, sources, keep=False):
        """With outside methods among `sources`: build them, then start the clock
        with their adapters' declared limits (the largest; the runner's own count
        too when a runner method is among them). Without one, nothing changes.
        `keep`: a clock already started with such limits goes on."""
        sources = list(sources)
        rows = [s.limits for s in sources if isinstance(s, Outside)]
        if not rows:
            return
        if len(rows) < len(sources):
            rows.append(dict(case_seconds=CASE_SECONDS, verify_seconds=VERIFY_SECONDS,
                             verify_runs=VERIFY_RUNS))
        for s in sources:
            if isinstance(s, Outside):
                s.build()
        if keep and self.outside:
            return
        self.outside = {k: max(r[k] for r in rows)
                        for k in ("case_seconds", "verify_seconds", "verify_runs")}
        self.deadline = time.monotonic() + self.outside["verify_seconds"]

    def case(self):
        self.case_deadline = time.monotonic() + self.outside.get("case_seconds", CASE_SECONDS)

    def run(self, source, inputs, where):
        case_seconds = self.outside.get("case_seconds", CASE_SECONDS)
        verify_seconds = self.outside.get("verify_seconds", VERIFY_SECONDS)
        verify_runs = self.outside.get("verify_runs", VERIFY_RUNS)
        run_seconds = (source.limits["run_seconds"] if isinstance(source, Outside)
                       else runner.TIMEOUT)
        now = time.monotonic()
        left = self.deadline - now
        if self.runs >= verify_runs or left <= 0:
            text = (f"The verification needs more than {verify_runs} method runs or "
                    f"{verify_seconds} s (at {where}, after {self.runs} runs)")
            if self.outside:        # a recorded failed case: the attempt is not lost
                raise CaseTimeout(text)
            raise projections.Refused(projections.SYSTEM_BUDGET, text, where)
        case_left = run_seconds if self.case_deadline is None else self.case_deadline - now
        if case_left <= 0:
            raise CaseTimeout(f"the case's deadline ({case_seconds} s) ran out at {where}")
        self.runs += 1
        result = _run(source, inputs, min(run_seconds, left, case_left))
        if result.get("failure") == "timeout":
            if left <= min(run_seconds, case_left):
                text = f"The verification's deadline ({verify_seconds} s) ran out at {where}"
                if self.outside:
                    raise CaseTimeout(text)
                raise projections.Refused(projections.SYSTEM_BUDGET, text, where)
            if case_left < run_seconds:
                raise CaseTimeout(f"the case's deadline ({case_seconds} s) ran out at {where}")
        return result


def read_cases(text, where):
    """The cases file of the implementing project: {"cases": [{"id",
    "inputs", ...}]}; anything else is Refused `bad_cases`."""
    try:
        data = loads(text)
        cases = data["cases"]
        if (type(cases) is not list or not cases
                or any(type(c) is not dict or type(c.get("id")) is not str
                       or type(c.get("inputs")) is not dict for c in cases)):
            raise ValueError("a non-empty list of objects with an id and inputs")
        return cases
    except (ValueError, KeyError, TypeError) as exc:
        raise projections.Refused(projections.BAD_CASES, f"Cases of {where}: {exc}",
                                  where) from None


def member_case(where, definition, case):
    """The case with its members at their ports, or Refused `bad_cases`."""
    try:
        return member_ports.case(definition, case)
    except ValueError as exc:
        raise projections.Refused(projections.BAD_CASES, f"Cases of {where}: case {case['id']}: {exc}",
                                  "params/path") from None


def check_case_shapes(cases, tree, path):
    """At attach: each case's shape against the current ports of the rule
    or process at `path` in `tree` (the executor's own output check on the
    declared ports). A rule case: inputs and expected outputs. A process
    case: inputs, the fed outputs of its non-system steps, an exit name."""
    from .interfaces import check_output
    from .loader import exit_names, thaw
    try:
        if path in tree.rules:
            d = thaw(tree.rules[path].data)["definition"]
            for c in cases:
                where = f"case {c['id']} members"
                c = member_ports.case(d, c)
                where = f"case {c['id']} inputs"
                check_output(d.get("inputs", []), c["inputs"])
                where = f"case {c['id']} outputs"
                if type(c.get("outputs")) is not dict:
                    raise ValueError("expected outputs: an object")
                check_output(d.get("outputs", []), c["outputs"])
            return
        where = path
        if path not in tree.processes:
            raise ValueError("not loaded in the tree judged")
        obj = thaw(tree.processes[path].data)
        d = obj["definition"]
        steps = {s["id"]: s for s in obj.get("steps", []) if isinstance(s, dict) and "id" in s}
        fork = next((s for s in steps.values() if fork_join.tool_rules(s)), None)
        # Old v1 suites still attach as ordinary cases. Only the explicit
        # samples of a root agent pair activate the additional case checks.
        if fork is None and any("agent_replies" in c for c in cases):
            fork = next((s for s in steps.values() if tool_cases.agent_fork(s)), None)
        names = exit_names(d)
        if names is None:
            raise ValueError("its exits are not a list of texts")
        exits = names + [ROUTE_END]
        for c in cases:
            where = f"case {c['id']} members"
            c = member_ports.case(d, c)
            where = f"case {c['id']} inputs"
            check_output(d.get("inputs", []), c["inputs"])
            where = f"case {c['id']} steps"
            fed = c.get("steps", {})
            if type(fed) is not dict:
                raise ValueError("steps: an object {step id: outputs}")
            for sid, out in fed.items():
                where = f"case {c['id']} step {sid}"
                if sid not in steps or (projections.HOLDERS.get(steps[sid].get("role")) == "system"
                                        and not projections.invocation(steps[sid])):
                    raise ValueError("no agent, person or call step of that id")
                items = fed_items(out)
                if items is None:
                    raise ValueError("its data: outputs, or a non-empty list of outputs")
                for k, item in items:
                    where = f"case {c['id']} step {sid}" + ("" if k is None else f" item {k}")
                    check_output(steps[sid].get("outputs", []), item)
            if "carrier" in c:
                items = case_carrier(c)
                if items is None:
                    raise ValueError("carrier: an object, or a non-empty list of objects")
                for k, item in items:
                    where = f"case {c['id']} carrier" + ("" if k is None else f" item {k}")


                    if type(item) is not dict or not item or set(item) - set(CARRIER_PARTS) \
                            or any(type(item[k]) is not CARRIER_PARTS[k] for k in item):
                        raise ValueError("{head: text, library: record, files: record, "
                                         "written: list, relations: record, changes: record, "
                                         "earlier: record, scope: record, reach: record}, "
                                         "at least one")
            if "record" in c:
                where, rows = f"case {c['id']} record", c["record"]
                if type(rows) is not list or not rows or any(
                        type(e) is not dict or type(e.get("seq")) is not int or "task_id" not in e
                        for e in rows) or any(a["seq"] >= b["seq"] for a, b in zip(rows, rows[1:])):
                    raise ValueError("a non-empty list of events with rising seq and a task_id")
            if "reads" in c:
                where = f"case {c['id']} reads"
                if type(c["reads"]) is not list or any(
                        type(r) is not dict or type(r.get("after")) is not int for r in c["reads"]):
                    raise ValueError("a list of reads, each with its after")
            if "receipts" in c:
                where, r = f"case {c['id']} receipts", c["receipts"]
                if type(r) is not dict or set(r) != {"begun", "receipts"} or type(r["receipts"]) is not list \
                        or any(type(x) is not dict or type(x.get("first_seq")) is not int
                               or type(x.get("last_seq")) is not int for x in r["receipts"]):
                    raise ValueError("{begun, receipts}, each receipt with first_seq and last_seq")
            if "publications" in c:
                where = f"case {c['id']} publications"
                if type(c["publications"]) is not list or any(
                        type(p) is not dict or type(p.get("seq")) is not int
                        for p in c["publications"]):
                    raise ValueError("a list of publication statements, each with its seq")
            where = f"case {c['id']}"
            if c.get("exit") not in exits:
                raise ValueError(f"exit {c.get('exit')!r} is not an exit of {path}")
            if fork is not None:
                tool_cases.check_pairs(c, tree, path, fork)
    except ValueError as exc:
        raise projections.Refused(projections.BAD_CASES,
                                  f"Cases of {path}: {where}: {exc}", path) from None
    check_call_exits(cases, tree, path)


def check_call_exits(cases, tree, path):
    ""





    from .loader import exit_names, thaw

    def refuse(why):
        raise projections.Refused(projections.BAD_CASES, f"Cases of {path}: {why}", path)
    if path not in tree.processes:
        refuse(f"{path} is not loaded in the tree judged")
    steps = {s["id"]: s for s in thaw(tree.processes[path].data).get("steps", [])
             if isinstance(s, dict) and "id" in s}
    exits = {}
    for sid, st in steps.items():
        called = projections.invocation(st)
        if called is None:
            continue
        if called not in tree.processes:
            refuse(f"step {sid} calls {called}, which is not loaded in the tree judged")
        exits[sid] = exit_names(thaw(tree.processes[called].data)["definition"])
        if exits[sid] is None:
            refuse(f"step {sid} calls {called}, whose exits are not a list of texts")
    for c in cases:
        fed = c.get("steps")
        for sid, data in (fed.items() if isinstance(fed, dict) else ()):
            if sid not in exits:
                continue




            items = fed_items(data)
            if items is None:
                refuse(f"case {c['id']} step {sid}: its data: outputs, or a non-empty "
                       f"list of outputs")
            for k, out in items:
                where = f"case {c['id']} step {sid}" + ("" if k is None else f" item {k}")
                if not isinstance(out, dict) or "exit" not in out:
                    refuse(f"{where}: exit missing")
                if not isinstance(out["exit"], str):
                    refuse(f"{where}: exit {out['exit']!r} is not a text")
                if out["exit"] not in exits[sid] + [ROUTE_END]:
                    refuse(f"{where}: exit {out['exit']!r} is not an exit of "
                           f"{steps[sid]['call']}")


CARRIER_PARTS = {"head": str, "library": dict, "files": dict, "written": list,
                 "relations": dict, "changes": dict,
                 "earlier": dict,
                 "scope": dict, "reach": dict}


def case_carrier(case):
    ""

    return None if "carrier" not in case else fed_items(case["carrier"])


def fed_items(data):
    ""



    if isinstance(data, list):
        return list(enumerate(data)) if data else None
    return [(None, data)]


def verify_rule(source, cases, budget, where, declared):
    ""



    from .interfaces import check_output
    results = []
    for c in cases:
        budget.case()
        try:
            r = budget.run(source, c["inputs"], where)
        except CaseTimeout as exc:
            r = {"failure": str(exc)}
        got = r.get("outputs")
        result = {"case": c["id"]}
        if "failure" not in r:
            try:
                check_output(declared, got)
            except ValueError as exc:
                r = dict(r, failure=str(exc))
        if "failure" in r:
            result.update(passed=False, failure=r["failure"])
        elif "exit" in c and "outputs" not in c and isinstance(source, Outside):
            result.update(passed=got.get("exit") == c["exit"], outputs=got)     # module_cases
        else:
            result.update(passed=canonical_bytes(got) == canonical_bytes(c.get("outputs")),
                          outputs=got)
        results.append(result)
    return results


class _BadTranscript(ValueError):
    """A damaged record is not a failed test case."""


def run_process_case(obj, path, case, sources, budget, trace=None, *, tools=None,
                     recorded_steps=None, call=None, room=None):
    """Walk a case. The reducer can check an agent transcript without a runner.
    With `call(step, inputs)`, a call step runs, and the row holds the process's outputs.
    `room`: [steps left], shared with the called processes, in place of the bound of a case."""
    from .interfaces import check_output, choose_route
    steps = {s["id"]: s for s in obj.get("steps", []) if isinstance(s, dict) and "id" in s}
    routes = obj["definition"].get("routes", [])
    values, n, trail, runs = {}, 0, [], {}
    calls = [0]
    evidence = {"pairs": []} if tools else {}
    agents = tools is not None and tools.agents
    if agents:
        evidence["simulation"] = {"steps": [], "arrivals": []}
    if recorded_steps is not None and (not agents or type(recorded_steps) is not list):
        raise ValueError("invalid recorded agent case steps")
    pending = None

    def calculate(sid, step, paired, inputs):
        if recorded_steps is not None:
            # Only a method's raw return is an observation. Reconstruct all
            # inputs, routes, normalized replies and verdicts independently.
            k = len(evidence["simulation"]["steps"])
            if k >= len(recorded_steps) or type(recorded_steps[k]) is not dict:
                raise _BadTranscript("missing recorded system step")
            row = recorded_steps[k]
            if set(row) == {"step", "inputs_digest", "outputs"} and type(row["outputs"]) is dict:
                result = {"outputs": row["outputs"]}
            elif set(row) == {"step", "inputs_digest", "failure"} and type(row["failure"]) is str:
                result = {"failure": row["failure"]}
            else:
                raise _BadTranscript("invalid recorded system step")
        else:
            methods = tools.sources if paired else sources
            try:
                result = budget.run(methods[step.get("rule")], inputs, step_address(path, sid))
            except CaseTimeout as exc:
                if not agents:
                    raise
                result = {"failure": str(exc)}
        if agents:
            observation = dict(result, step=sid, inputs_digest=digest(inputs))
            evidence["simulation"]["steps"].append(observation)
        return result

    def carrier(kind, of):
        items = case_carrier(case)
        if items is None:
            raise ValueError("no case data for the carrier")
        k = 0 if items[0][0] is None else calls[0]
        if k >= len(items):
            raise ValueError(f"the carrier is read after {calls[0]} call steps; its case "
                             f"data has {len(items)} items")
        if kind not in items[k][1]:
            raise ValueError(f"the carrier's {kind} is read; its case data has none"
                             + ("" if items[k][0] is None else f" in item {k}"))
        return items[k][1][kind]

    def record(name, source, given):
        """The same reading, from the record (and own task) the case supplies."""
        if not case.get("record"):
            raise ValueError("the event record is read; its case data has none")

        def events(first, last, task, _):
            return [e for e in case["record"] if first <= e["seq"] <= last
                    and task in (None, e["task_id"])]

        def statement(seq):
            found = [p for p in case.get("publications", ()) if p["seq"] == seq]
            if len(found) != 1:
                raise ValueError(f"no case data for the publication at {seq}")
            return found[0]

        def supplied(kind):
            if kind not in case:
                raise ValueError(f"the {kind} are read; its case data has none")
            return case[kind]

        def receipts(first, last, tip, _):
            given = supplied("receipts")
            return dict(given, receipts=[r for r in given["receipts"] if r["first_seq"] <= last
                                         and r["last_seq"] >= first and r["last_seq"] <= tip])
        return projections.record_value(
            name, source, given, case.get("task"), case["record"][-1]["seq"],
            {"events": events, "publication": statement, "receipts": receipts,
             "reads": lambda task, last, _: [r for r in supplied("reads") if r["after"] <= last]})

    def resolve(pid, ref):
        return projections.resolve_ref(ref, pid, case["inputs"], 0,
                                       lambda head: values.get(head))
    fed = case.get("steps") if isinstance(case.get("steps"), dict) else {}
    if recorded_steps is None:
        budget.case()
    try:
        if call is None:            # a called process's members came as its inputs
            case = member_ports.case(obj["definition"], case)
        position = projections._position(obj, "start")
        while not (position == ROUTE_END or position.startswith(EXIT_PREFIX)):
            if len(trail) >= SYSTEM_RUNS if room is None else room[0] <= 0:
                raise ValueError(f"more than {SYSTEM_RUNS} steps" if room is None else
                                 "more steps than the compiler contract's bound")
            if room is not None:
                room[0] -= 1
            step = steps.get(position)
            if step is None:
                raise ValueError(f"no step {position}")
            paired = step.get("parallel") is not None
            if paired and tools is None:
                raise ValueError(f"step {position} is a fork or join; the process-case walk "
                                 "does not support paired work")
            if pending is not None and position != tools.join:
                raise ValueError("a tool fork must go directly to its join")
            trail.append(position)
            holder = projections.HOLDERS.get(step.get("role"))
            if projections.invocation(step):
                holder = projections.CALL
            if holder is None:
                raise ValueError(f"step {position} has no role the executor can dispatch "
                                 f"({step.get('role')!r})")
            ordinary = fork_join.ordinary(step) if paired else step
            inputs = projections.step_inputs(None, None, ordinary, obj, resolve, carrier=carrier,
                                             record=record)
            if paired:
                if position == tools.fork:
                    inputs = tools.fork_inputs(step, inputs, len(evidence["pairs"]))
                elif position == tools.join and pending is not None and not inputs:
                    inputs, pending = pending, None
                else:
                    raise ValueError("no matching tool activation")
            if paired or agents:
                check_output(step.get("inputs", []), inputs)
            if holder == "system":
                r = calculate(position, step, paired, inputs)
                if "failure" in r:
                    raise ValueError(f"method of {position} failed: {r['failure']}")
                outputs = r["outputs"]
            elif call is not None and holder == projections.CALL:
                outputs = call(step, inputs)
            elif position in fed and isinstance(fed[position], dict):
                outputs = fed[position]                   # every execution
            elif position in fed and isinstance(fed[position], list):
                k = runs.get(position, 0)
                if k >= len(fed[position]):
                    raise ValueError(f"step {position} is executed {k + 1} times; its case "
                                     f"data has {len(fed[position])} items")
                outputs = fed[position][k]
                if not isinstance(outputs, dict):
                    raise ValueError(f"case data item {k} of step {position} is not an object")
            else:
                raise ValueError(f"no case data for the {holder} step {position}")
            runs[position] = runs.get(position, 0) + 1
            if holder == projections.CALL:
                calls[0] += 1
            if trace is not None:
                trace.append({"step": position, "inputs": inputs, "outputs": outputs,
                              "fed": holder != "system", "to": None})
            if paired and position == tools.join:
                evidence["pairs"][-1]["join"] = outputs
            check_output(step.get("outputs", []), outputs)
            if paired:
                problem = fork_join.result_problem(step["parallel"]["kind"], outputs, step, inputs)
                if problem:
                    raise ValueError(problem)
                if agents:
                    tool_cases.check_agent_control(step["parallel"]["kind"], inputs, outputs)
            route = choose_route(routes, position, outputs)
            if paired and position == tools.fork:
                if route["to"] != tools.join:
                    raise ValueError("a tool fork must go directly to its join")
                observed = {"branches": []}
                evidence["pairs"].append(observed)
                if agents:
                    pending = tool_cases.simulate(tools, outputs, case["agent_replies"],
                                                  len(evidence["pairs"]) - 1, observed,
                                                  evidence["simulation"]["arrivals"])
                else:
                    pending = tool_cases.run_leaves(tools, outputs, budget, observed)
            if trace is not None:
                trace[-1]["to"] = route["to"]
            n += 1
            values[position] = (n, outputs)
            position = projections._position(obj, route["to"])
        if pending is not None:
            raise ValueError("a tool activation did not reach its join")
        judged = call is None and "outputs" in case
        if call is not None or judged:
            d = obj["definition"]
            ended = projections.step_inputs(None, None, {
                "id": "exit", "inputs": [dict(p, required=False) for p in d.get("outputs", [])],
                "sources": d.get("output_sources")}, obj, resolve)
            if call is not None:
                evidence["outputs"] = ended
        last = {}
        if member_ports.variables(obj["definition"]):
            last = member_ports.last(obj, resolve)
            if call is not None:
                evidence["members"] = last
    except _BadTranscript:
        raise
    except (ValueError, KeyError) as exc:
        if isinstance(exc, projections.Refused) and exc.code == projections.SYSTEM_BUDGET:
            raise
        return {"case": case["id"], "passed": False, "steps": trail, "failure": str(exc),
                **evidence}
    reached = ROUTE_END if position == ROUTE_END else position[len(EXIT_PREFIX):]
    passed = reached == case.get("exit")
    if tools is not None:
        # Compare only after the entire walk. No expectation drives a method,
        # the number of activations, the order of receipts or route selection.
        actual = evidence["pairs"]
        matched = bool(actual) and canonical_bytes(actual) == canonical_bytes(case.get("pairs"))
        passed = passed and matched
        if agents:
            passed = passed and len(actual) == len(case["agent_replies"])
    row = {"case": case["id"], "passed": passed, "steps": trail, "exit": reached, **evidence}
    if judged:
        _judge_outputs(row, case, ended)
    _judge_members(row, obj["definition"], case, last)
    return row
