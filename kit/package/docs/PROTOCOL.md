# Rulf protocol preview

**Draft for discussion · K0 developer preview**

When a requirement changes, which earlier results can a developer still use? Rulf gives each piece of work an address, records what ran, and keeps the evidence for each decision. The goal is **trusted incremental development**. Reuse a result while its premises hold. When they change, find the affected work and check it again.

The design philosophy is called **convergence form**. A developer should be able to break a request into smaller decisions, follow each to a checkable outcome, and tell when to stop or ask for a decision. Whether this keeps the cost of repeated changes manageable is an empirical question.

This document describes a small part of the proposed protocol. **K0** names the included reference implementation. **Candidate** marks proposed behavior for implementations, **policy** identifies decisions made by a contract or its owner, and **extension** marks optional behavior. The examples use fresh in-memory stations. They demonstrate particular checks and make no claim of full conformance. The formal standard remains open.

## 1. Read a contract

The word *protocol* has two uses. This document describes conventions for Rulf implementations. Inside a K0 library, a *protocol* is a directory with a declaration called `protocol.json`. It can contain other protocols, processes and rules.

Start with the [hello declaration](../examples/hello-rulf/definitions/hello/protocol.json). It exposes one process, `welcome`. Follow the paths inside that directory.

```text
hello/
  protocol.json            declares the members and public entry
  welcome.process.json     owns the step named say
  greet.rule.json          defines the greeting
  holders.rule.json        declares an empty set of appointments
```

| Element | What to look for |
|---|---|
| Protocol | Which members belong here? Which are public? Which interfaces does the package require? |
| Process | Where does work start? Which steps, routes, inputs, outputs and exits does it declare? |
| Step | Who acts here? Where do the inputs come from? Which rule or process does the step use? |
| Rule | What must hold? What values does the rule take and return? |

In [the process file](../examples/hello-rulf/definitions/hello/welcome.process.json), the address `hello/welcome.process.json#say` names a step. It takes `welcome.inputs.name`, binds [the greeting rule](../examples/hello-rulf/definitions/hello/greet.rule.json), and supplies `say.outputs.greeting`. A route takes the process to `exit:done`. The [method](../examples/hello-rulf/methods/greet.py) implements the rule. The [cases](../examples/hello-rulf/cases/hello/greet.rule.json) check examples of its behavior.

**Recursive composition.** A process owns its steps. A step can bind a rule, call a process, or request work from an agent or a person. To expand a step into several steps, have it call a process that owns them. A route between two steps describes control flow, never containment. A reader can start at one step and follow the declared links to the rule or called process. The task record supplies the execution context for that invocation.

## 2. From a requirement to a recorded result

The following are candidate constraints. They describe responsibilities across implementations. K0's filenames and JSON fields illustrate one representation.

| Stage | Responsibility |
|---|---|
| Record | Preserve the original request, its source and any correction separately from interpretation. Recording a statement confers no authority. A process task starts with a confirmed requirement and acceptance conditions. |
| Resolve | Resolve each referenced address under the applicable visibility rules. Check required interfaces. Refuse assembly when a required target is missing, inaccessible or incompatible. |
| Assemble | Pin the reachable definitions, methods, assembly parameters and selected wrappers in a snapshot. A running process task keeps its snapshot across later publications. A content digest identifies a version, while a path locates the member. |
| Execute | Follow the process's declared routes. Issue each step with its inputs and record its result. At a human or agent checkpoint, accept a response only from the appointed holder for that open checkpoint. A rejected response cannot advance the task. |
| Check | Run rule cases against the bound method. Run process cases through the process and compare the specified outputs and exit. A test using supplied agent responses checks how the process handles them. The agent's judgment remains a separate question. |
| Reconstruct | Rebuild state from events under the semantics in force when they were recorded. Replay checks the record. A fresh local verification requires running the cases here. |

**Authority.** The owner establishes identities outside the kernel. Under the appointments extension, a contract names permitted acts and targets. The kernel checks a controlled act against the authority already in force for the task. A candidate cannot authorize its own publication. The [deadline appointments](../examples/rule-change/v1/definitions/deadline/holders.rule.json) separate writing, attaching, checking and publishing. Actors in the demos are synthetic.

**State.** Under the process members extension, a parameter is fixed at assembly. A variable belongs to one process invocation. Steps declare the members they read or write. A called process can read a caller's member only if the caller passes it explicitly. In K0, a change to a variable leaves a reference to the new value in the step record. A reference identifies content and provides no secrecy guarantee.

## 3. Decide whether earlier evidence still applies

Keep three questions separate.

1. **Did the check pass?** A run has a result for a specific version, case set and environment. A pass establishes only what the executed cases checked.
2. **Was the result adopted?** A workflow may require a separate decision before it uses a result as a baseline. An approval cannot erase a recorded failure.
3. **Does it still count?** Compare the object, method, cases, dependencies and relevant execution conditions with the evidence. Preserve the old result and its scope. Missing evidence leaves an open question. Widen the check when the affected range is uncertain.

K0's `verification` query reports whether a verification record currently counts and gives a reason. Under the proposed verification policy, the case author works independently of the method author. Include cases for specified refusals as well as ordinary outputs. Record any uncovered paths and the limits of the result.

The following two exercises distinguish a changed definition from a changed input.

| Exercise | What changes | What to inspect |
|---|---|---|
| [Rule change](../examples/rule-change/) | The same integer input and boolean output describe two deadlines. A duration of 4,000 ms meets the [first rule](../examples/rule-change/v1/definitions/deadline/meets.rule.json) and fails the [second](../examples/rule-change/v2/definitions/deadline/meets.rule.json). | The interface alone cannot settle whether a prior result applies. Check the new rule and the process that uses it. A correct `false` answer can pass a case. |
| [Incremental verification](../examples/incremental-verification/) | Within one task, the verifier stays fixed. A reporting limit changes from five to three seconds while the underlying observations stay the same. | The contract can reuse the checked measurements and recompute the verdict. It still reads the input and compares it with the adopted baseline. |

Read [the tracking process](../examples/incremental-verification/definitions/clock_review/track.process.json) to see the second policy in action. The variable `bank` keeps the last adopted observations and the round counter. The variable `work` holds pending checks and provisional results. The process routes through `check` only for segments that require inspection. It still runs `sumup`, requests a decision at `confirm`, and evaluates that decision at `settle`. This is a reuse policy inside one contract. It grants no verification status to another task.

[Check the two execution traces independently](verification.md) to see which work was reused, which decisions changed, and how failed rounds were handled.

**Proposed policy for changes.** When the meaning changes behind a stable interface, require a fresh check of direct dependants. Use explicit evidence to decide how much farther to go. A change can reach the entire system. The examples illustrate the decision on a small, declared set of dependencies. They do not establish automatic semantic change detection.

## 4. Boundaries for further implementations

These candidate requirements go beyond what the three examples demonstrate.

- **Concurrency.** Independent branches can prepare work concurrently. A join waits for the required branches. Serialize commits to the event record and detect stale writes. Check a merged candidate against its actual dependencies before publication.
- **Recovery.** Distinguish refusal, a recorded execution failure and an unknown outcome. Retry explicitly at the original failure point with the same input and version. Never automatically resend an action whose outcome is unknown. Rollback adds a record and preserves the earlier history.
- **Evidence from elsewhere.** An imported package starts without local verification. Keep externally accepted evidence distinct from local execution. A failed local check stays visible even when someone authorizes use. Transferring an artifact alone supplies no basis for reusing its verification.
- **Values across languages.** Preserve types, including the distinction between a boolean and an integer. A runtime unable to represent a required value exactly must report that limit. The clock example restricts integers to a signed 64-bit range. This is a constraint of that exercise.

See the [roadmap](ROADMAP.md) for work beyond this preview.
