# The recursive structure of Rulf

*Architecture note · K0 Developer Preview 1*

A user asks an agent to add a step to a process. The proposed edit also swaps two existing steps. Where should the agent look to find out whether that is allowed? If the answer changes tomorrow, who needs to know?

In Rulf you can start at the step in question. Follow its declaration down to the rule that makes the decision, then follow the same links back up to the processes that depend on it. The example below uses the contracts in this repository. You can follow every link without installing K0.

## One small decision

Should a greeting strip the spaces around a name? Open the [greeting rule](../kit/package/examples/hello-rulf/definitions/hello/greet.rule.json). It requires the name to survive character for character. The [method](../kit/package/examples/hello-rulf/methods/greet.py) implements that choice. The [case named `preserve_spaces`](../kit/package/examples/hello-rulf/cases/hello/greet.rule.json) makes it visible.

```text
input      " Lee "
output     "Hello,  Lee !"
```

The double space after the comma is deliberate. The [welcome process](../kit/package/examples/hello-rulf/definitions/hello/welcome.process.json) decides which input to supply and where the greeting goes. The [protocol declaration](../kit/package/examples/hello-rulf/definitions/hello/protocol.json) tells you that `welcome` is the public entry.

This gives a reader four questions to ask at any scale.

| Element | What it tells you | A place to start |
| --- | --- | --- |
| Protocol | Which members belong together, which are public and what interfaces they require | `hello/protocol.json` |
| Process | Where work starts, what steps belong to this process and how it can finish | `hello/welcome.process.json` |
| Step | Who acts, what the step reads and what it calls or applies | `hello/welcome.process.json#say` |
| Rule | What must hold for these inputs and outputs | `hello/greet.rule.json` |

## Two ways the structure repeats

**Organization.** A protocol is a directory with a `protocol.json` declaration. It can contain other protocols. In the building contracts, [`layers`](../kit/builders/catalog/definitions/workshop/layers/protocol.json) contains its own rules and the child protocol [`api`](../kit/builders/catalog/definitions/workshop/layers/api/protocol.json). The child exposes `expand`. The planning rule lives one directory above it.

**Execution.** A process owns its steps. To expand a step into more work, the step calls a process. That process owns the next set of steps. A step can also bind a rule or request work from an agent or a person. The caller gets the declared result when the called process finishes.

The directory tree tells you where definitions live. Calls and rule bindings can cross that tree. A route tells you where control goes next **within** a process. A route from one step to another never makes the second step a child of the first.

## Follow a real edit

Start at [`grow`](../kit/builders/catalog/definitions/kernel/update/grow.process.json) and find the step whose `id` is `draw`. Its `call` field points to [`expand`](../kit/builders/catalog/definitions/workshop/layers/api/expand.process.json). Open that file and follow its entry step, `plan`, to the [planning rule](../kit/builders/catalog/definitions/workshop/layers/plan.rule.json).

```text
kernel/update/grow.process.json
  #draw
    calls  workshop/layers/api/expand.process.json
             #plan
               binds  workshop/layers/plan.rule.json
```

The planning rule allows additions while preserving the order of existing steps. In the [rule cases](../kit/builders/catalog/project/cases/workshop/layers/plan.rule.json), search for `not_additive_steps_reordered`. The edit reverses the declared order from `s1, s2` to `s2, s1` while keeping the routes intact. The rule returns `not_additive lab/pair.process.json` in `findings` and leaves `plan.writes` empty.

The [planning method](../kit/builders/catalog/project/methods/workshop/layers/plan.py) computes that result. How does it keep the writer from acting? In `expand`, a route leads from `plan` to `decide_plan`. A refusal goes to `exit:refused`. Only the write route reaches the agent step `write`. The [process cases](../kit/builders/catalog/project/cases/workshop/layers/api/expand.process.json) include `refused_not_additive`. That case changes the existing process’s `meaning`. It tests how the process handles a different edit that the same rule refuses.

There is also literal recursion. Back in `grow`, the `descend` step can call `grow` itself to develop a smaller process. After that call returns, the parent continues at `after_descend`. A reader can use the same four questions at each depth.

[Inspect the calls in Workbench](../BUILDERS.md#follow-a-recursive-call-in-workbench) or [follow the contract tree](../workbench/README.md#browse-the-contract-tree). The recorded installation lets you inspect contracts such as `grow` that are private to their protocol. The workspace has its own [authoring entries and appointments](../BUILDERS.md#choose-a-studio-entry).

## Read the links in reverse

Suppose the requirement changes. A reviewer may now authorize a reorder. Starting from `plan.rule.json`, ask three questions.

1. **What depends on the old answer?** Inspect the bound `plan` step, the route through `decide_plan` and the callers of `expand`. The `draw` step is one such caller. Other callers may depend on the same refusal.
2. **What happened on a particular task?** Read its assembly snapshot to identify the definitions in use. Read the events to see the inputs, decisions and exit on that run. A link in the library describes a possible call. A recorded call establishes that a task actually took it.
3. **What still holds?** The rule might keep its input and output types while changing which edits it accepts. Check the affected cases, including refusals. If the available records cannot establish where the old decision mattered, widen the check.

This is a proposed review exercise. The shipped planning rule still preserves the order of existing steps.

## Where the state lives

| Question | Record to inspect |
| --- | --- |
| Why was the change requested? | The recorded words, their source and the confirmed requirement |
| Which version ran? | The task’s snapshot and the versioned library it refers to |
| What did this invocation know? | Step inputs, fixed parameters and declared process variables |
| What happened? | The task’s events, including any agent replies and review decisions |
| What was checked? | The bound method, cases, verification result and whether it still counts |

A parameter is fixed at assembly. A variable belongs to one process invocation. A call must pass the members the child needs. In the [clock example](../kit/package/examples/incremental-verification/README.md), `work` keeps proposed results while `bank` holds the adopted observations. The [convergence note](CONVERGENCE-FORM.md) follows one value through a change of requirements.

**The limits of the trace matter.** An unrecorded dependency, a change in a shared helper or an untested route can invalidate an inference. A passing case establishes the recorded check within its scope. It grants no authority to publish. Replaying events can reconstruct a recorded answer from a person or agent without establishing what that person or agent would answer today.

For the implementation boundaries, see the [protocol preview](../kit/package/docs/PROTOCOL.md). For a hands-on inspection, compare [Contracts, Tasks and Words](../workbench/README.md) on the same example.

---

*Public adaptation of the Rulf architecture note of December 26, 2026. The worked examples use the declarations shipped with this preview. This is a design guide to the draft protocol.*
