# Rule First: The Architecture

*Ying · November 30, 2026*

> **About this edition.** This is the November 30 design essay, lightly edited for clarity and Markdown. The three figures are the originals. The proposals, progress report and references to what exists or remains to be built all belong to that date. The closing index keeps all fifteen questions and omits the unpublished rule identifiers.
>
> [Implementation notes for K0 Developer Preview 1](#k0-developer-preview-1) follow the essay. [Follow a real edit](#follow-a-real-edit) to see how the preview handles a proposed change. The companion essay on [convergence form](CONVERGENCE-FORM.md) asks what keeps a change from reopening work indefinitely.

Rule first is a way of building software with AI agents in which rules are the source and code is their implementation. **Code with no rule behind it does not run.**

This page defines the *form*. What kinds of things exist? How do they relate? What the rules say is *content*. Content lives in the rule library, and it changes without changing the form. The form is itself stated by the kernel’s own rules, so changing the form means changing those rules by the same process. That is rare, but it is not excluded.

## Why

Agents now write code faster than people can review it. The code cannot go to production because nobody can vouch for it. Agents also drift. A reviewer’s standard, a failing check or a tool’s default quietly replaces the original request.

Rule first changes what a person reviews, from code to rules, and makes the rules govern what runs.

The rules then become one context that people and agents share. A person does not audit whether a method is reasonable. Both sides discuss the rule. When they disagree, they first locate the disagreement. Is it in the words, in the meaning of a rule, in a method or in the cases? They correct it at that layer. Only a fault in the meaning changes the rule, and the changed rule then governs the next task for both. A method that breaks a correct rule is repaired as a method. The rule is not changed to fit it.

## The form

The form has two sides. The definition side has four kinds of node and four relations. The run side has tasks, snapshots, versions, events, routes and carriers.

### Four kinds of node

A **rule** is one statement, in plain language, of one step of work. It says what the step takes in, what it must produce and what must hold.

A **step** is a position in a process, and it binds one rule or one other process.

A **process** is made of steps. The process alone defines the order and the branches. A step’s typed output decides which step comes next.

A **protocol** is a container for processes and rules, and it exposes an interface. It marks some of them public, and a step in another protocol can bind only those. There is no fifth kind.

A set of rules is called a *contract*. A process is a contract joined by structure. A protocol is a contract with a boundary.

### Four relations

The library records four relations between nodes.

| Relation | What it says |
| --- | --- |
| Containment | A protocol or a process holds nodes. |
| Route | Inside a process, one step leads to another on a given output value. |
| Call | A step binds the rule or the process that does its work. |
| Governs | A rule or a requirement constrains a scope of other nodes. |

The link from a rule to its method belongs to the rule’s state. It adds no relation.

The *governs* relation that matters most here is the requirement. It places a wrapper over a scope. A requirement has three parts.

1. Which wrapper?
2. What does it cover? One step, a stretch of steps or a whole process?
3. When does it act? Before the work, after it or when the work fails?

A requirement can be written with a definition or added when a task is assembled. A wrapper is a process, marked as a wrapper, that a requirement places. It adds no fifth kind of node.

### One tree, with references across it

Containment is a tree. Every node is stored in one place, set by who uses it. A node with several users sits where all of them can reach it. Rules are always the leaves. A process can hold internal processes of its own. Binding is a reference across the tree, so a rule or a process is reused without being copied.

### Interfaces and access

Every rule and process has an interface. Each item in it has a name, a type and a meaning, and types are built from a small registered set. A process definition alone says which step comes first, which route follows which output value, and where each step’s inputs come from. A step also declares what it reads, adds, modifies or deletes, and where. A step that declares no access may use only the inputs it is given.

![Three steps bind a rule, an internal process with two steps of its own, and a public process in another protocol. Each internal step binds a rule.](figures/bindings.png)

*Figure 1. Structure. The arrows show bindings. Follow the middle arrow to see how a step expands. The process it calls owns the next two steps.*

### One state line

Every rule is one identity, and it moves through the same states. Each change of state appends a new version of the rule. The identity is the rule, and a state belongs to a version.

| State | What it gains | Decided by |
| --- | --- | --- |
| Words | Its basis, kept word for word | A person |
| Semantics | A meaning, reached by recursive expansion | An agent proposes. A person confirms at a review point. |
| Interface | Fixed inputs and outputs, with a digest (a hash of the content) | The system |
| Method | The code linked to it | An agent |
| Verified | Its cases pass in an end-to-end run, from the entry of its path to the end | The cases |

![Words, Semantics, Interface, Method and Verified in order. A failed case returns the rule to Method. An interface change or an error in meaning can return it to Interface or Semantics from any later state.](figures/rule-states.png)

*Figure 2. Rule states. Five states, three returns.*

A method, a case and an interface are what a rule carries at a given state. They have no separate identity in the form. A rule can move back. A failed case returns it to its method, a changed interface to its interface, a wrong meaning to its semantics. A method with no rule has no place to exist.

A process moves along the same line. It needs no method of its own, because one generic executor runs every process. It is implemented when everything its steps bind is implemented, and it is verified when its own cases pass and everything inside it is verified.

### Recursion

One procedure is applied at every level. Is it already in the library? Reuse it. Is it one step? Write it as a rule. Is it more than one step? Make it a process and ask again for each of its steps, each time with smaller work. It stops when every step binds a one-step rule or something that already exists.

Agents do most of this work, level by level, inside the rules already fixed. A person does not follow the recursion. They are asked at the points where a wrapper places a review.

### Two kinds of check

Every rule says how it is checked. A machine check is done by a method, and for a fixed input and the stated condition its result is certain. It says nothing beyond that condition. An output that is well formed and wrong passes a check of its form.

What a machine cannot check is judged. Is a meaning right? Is something one step? Does a situation fall outside the rules? These are questions in natural language. An agent proposes or reviews, and a person confirms at the points where a review is placed.

The form distinguishes the two kinds. It records which kind each rule has, and it puts a person where judgment decides. Each rule also carries a specification of its check and whether the method for it exists yet, so the library is an honest record of how far it has got.

### Class and instance

Everything above is a definition. Protocols, processes, steps and rules say what can run, as classes do. A task is one execution of them, an instance. When a task starts, the runtime pins one snapshot of the rule library, links each rule to its method and assembles the processes the task needs. The task reads only that snapshot, so a later change to the library does not reach a task that is already running.

This is also how the system changes itself without a cycle. A task that changes a definition, even the one it is running on, writes a new version and never touches its own snapshot. An update task that runs on version N of *create* produces version N+1, which takes effect only in tasks assembled later. So *update* and *delete* can be protocols built by *create* and still be used to change *create*. Old versions are kept, which is what makes it possible to repair a bad new one.

### Wrappers

A wrapper is a special process that expresses a constraint. What it constrains can be one step, a stretch of several steps or a whole process. Examples are a review by a person, an independent review and a supervisor who takes over when a step fails.

A wrapper is made of steps and rules like any process, and it wraps what it constrains without changing it. It can also direct the task. When its check does not pass, it can roll the task back to a node inside its scope, and the work is redone from there. A wrapper can be attached when a process is defined, or added by the runtime when it assembles a task. So the same process can run under different constraints in different tasks.

![Supervision covers four steps. A person reviews steps two through four. An independent review covers step three. A dashed arrow takes the task from step four back to step two.](figures/wrappers.png)

*Figure 3. Wrappers. Three scopes, one return. In this design the scopes nest, and each wrapper can send the task back to a node inside its own scope.*

### Certification

A completed task proves one assembly. These exact versions ran under these wrappers, with these methods, on this version of the kernel. Certification belongs to the assembly. It adds no state to a rule. It is the runtime’s record on the snapshot of what it assembled for the task, written when a real task on that snapshot completes. Change any version the snapshot pins and the result is another snapshot, which is not certified yet.

### Execution

One generic executor walks the task’s processes step by step and records each step’s input and output as events. Code holds no process order. A step declares only its normal routes. A value that no route names stops the task, and so does anything an agent reports it has no rule for. Both go to a person.

## The kernel

Every step is carried by the system, an agent or a person. The kernel has two parts. The first gives us four operations on rules — *create*, *read*, *update* and *delete*. The second is what each carrier needs in order to carry a step, and a place for what no carrier may settle alone.

| Carrier | What the kernel gives it |
| --- | --- |
| The system | The runtime |
| An agent | A set of tools, each defined by a rule |
| A person | A review page for rules and pending decisions |
| None alone | An exception queue |

Everything else is a module that users define with their own rules on the same kernel. An existing system joins through an access protocol that declares its interfaces. It says what the inputs and outputs are and how to call them.

## What changes and what does not

A new requirement adds rules, processes, wrappers or protocols. On the definition side it does not add a kind of node or a kind of relation, and it does not add a second state line or a second executor. On the run side the runtime may gain an event or a capability for the system as carrier, such as a timer. This is the claim the form makes.

Finding a requirement that the four kinds cannot hold is a weak test of it, because a method is code and almost anything fits inside one. Here is the stronger test.

**After a new requirement is added, has any order of work, any decision about who may do what, or any handling of an exception moved into method code, where the definitions and the recorded events no longer show it?**

If that happens while the kinds of node stay at four, the claim has failed.

So far the kernel has taken in constraints on steps (wrappers), the tools an agent may use (a tool protocol), cases nobody may settle alone (an exception protocol), and systems outside itself (access protocols), all without a new kind of node. *Update* and *delete* will be protocols built by *create*.

Three further needs show how this works. These proposals have yet to enter the rules.

- **Running several pieces at once.** One step starts several child tasks and waits for all of them. Routes stay single, and the rules for tasks running side by side already exist.
- **An effect outside the system that cannot be repeated.** The operation is marked as such in its access protocol. A wrapper that would redo that step sends the case to a person instead.
- **A deadline.** A wrapper on a step or a stretch states it. The runtime raises a timed-out event, which is handled like any failed step.

Five questions that look like gaps in the form are answered the same way, by things the form already has.

| Question | Answered by |
| --- | --- |
| How can a process take a rule or a process as a parameter? | Assembly. A task is assembled when it starts, and a way of assembling can be saved as a template. Users define their own. |
| How do we read data written under an old version? | Old versions are kept. A process assembled from the old version loads the data, and a migration is an ordinary process. |
| What about a long task running on a rule that has since changed? | A rule of the business. When a service must move to a new version is the user’s policy, written as rules in a module. |
| How do we know whether a declaration is really obeyed? | Three layers. The system enforces, an agent runs a process that checks the recorded events against the declaration, and a person reviews. |
| What if there are too many rules for a person to read? | A person does not read them all. They review by the state of running tasks, the exceptions and the pending decisions, as in testing online. |

It follows that many questions about how such a system behaves are questions about content. Who writes the cases? Who reviews a step? What may a method touch? Each is answered by a rule, and the answer is changed by changing that rule. Those answers belong in the library.

## The limits of the form

1. **Judgment is not proof.** Machine checks are certain within the stated condition. Confirmations and reviews are judgments. The form shows which is which. It does not turn one into the other.
2. **A person’s attention is the cost.** Meaning is confirmed by people, so the form moves as fast as the confirmations it asks for. Reuse lowers this cost over time. It does not remove it.
3. **The source is natural language.** A rule can be misread. Confirmation and independent review reduce this risk. Nothing removes it.
4. **A method is trusted indirectly.** The trust comes through its cases and through completed tasks. Nobody has to read the method to make that judgment.
5. **Cases can be too few.** Passing cases show that the method meets the cases. Whether the cases cover the rule is itself a judgment.
6. **Verified parts are not a verified whole.** That is why certification asks for a whole task to complete, and one completed task is still one sample.
7. **Review by running finds only what surfaces.** A rule that is wrong but runs without an exception stays unnoticed. This is acceptable where a fault can be stopped and rolled back. For an effect that cannot be repeated, review must come before the effect. Afterward is too late.
8. **The executor is trusted.** The runtime that walks processes and enforces declarations sits under the state line. Every system has such a base. This one is small and does one thing.

## How work proceeds

1. A person says what they want in their own words. The words are kept as the basis.
2. Agents expand the words into rules and processes by the recursion above, reusing what the library already holds.
3. A person confirms the meaning. What is confirmed is fixed by version and digest.
4. The system fixes interfaces, agents write cases and methods, and running the cases verifies them. One decision has yet to be put into effect. Different agents are to write the cases and the method from the same fixed definition, and the method’s author may not change the cases.
5. A case that no rule covers stops the task and goes to a person. The decision is recorded with its reason, and a separate *create* task writes the new rule version.

An agent’s proposal is not deterministic. What a person confirms is fixed. It has the same version and digest every time it is used. Each decision stays in the library, so later work reuses it and less is left to confirm.

## An example

This example is deliberately simple and was walked by hand. It is not a kernel run.

### Words

“Patient data must be de-identified before it is used for training.”

The agent restates it and asks which fields count as identifiers. The person lists names, health card numbers, addresses and birth dates.

### Expansion

Expanding the request gives a process of five steps. Four bind a rule and one binds another process.

| Step | Binds | Carried by | Check | How it was reached |
| --- | --- | --- | --- | --- |
| 1 | Rule — read the field list | The system | Machine | One step, written |
| 2 | Rule — mark identifier fields | An agent | Judgment | One step, written |
| 3 | Process — remove the identifiers | The carriers of its steps | — | More than one step, expanded |
| 4 | Rule — check that none remain | The system | Machine | One step, written |
| 5 | Rule — record and release | The system | Machine | Already in the library, reused |

The process at step 3 has three steps. It drops the name and address columns, replaces the health card number and reduces each birth date to the year. Replacing the number is again a process. It generates a study ID and keeps the mapping on site.

Here is the rule at step 2 in full.

| Rule | Mark identifier fields |
| --- | --- |
| Takes | The field list and the person’s list of identifiers. |
| Produces | For each field, one of three values — *identifier*, *not an identifier*, *not decided by the list*. |
| Must hold | A field gets the third value whenever the list does not settle it. |

Step 2 has routes for the first two values only.

### The later states

The system fixes the interfaces. For the whole process, a dataset goes in, and a de-identified dataset and a report come out. Each rule then gains a method and cases. The cases are run, and a failed case returns its rule to its method.

### A case no rule covers

A later dataset has a free-text notes field. The person’s list does not settle it, so step 2 returns “not decided by the list”. No route names that value, so the executor stops the task and the case goes to the data steward. Their decision is recorded with its reason. A separate *create* task writes a new version of the rule, and later tasks use it.

## The test

A system is rule first when all five hold.

1. Every function that runs traces to a rule, and every rule to someone’s words.
2. Code holds no process order. A generic executor walks the processes.
3. A case that no rule covers stops the task and reaches a person. No carrier settles it alone.
4. At the points where wrappers place a review, a person reviews rules and pending decisions. The code itself is outside that review.
5. Every change of a rule’s state has a basis, is recorded, and can be rolled back.

## Status on November 30, 2026

The kernel’s own definitions were produced in this form. **370 recorded sentences became 9 protocols, 515 rules and 75 processes**, with no kind of node beyond the four.

All 515 rules have their meaning and a specification of their check. For 9 of them the method exists and for 13 it partly exists. The other 493 have none yet, so these numbers are not a measure of completion. They wait for the implementation stage of the *create* process, which has not yet completed from end to end. So the chain from a sentence to verified code has not been demonstrated. The *update* and *delete* protocols come after *create*.

## Where content is answered

Questions of content are answered by the kernel’s own rules.

*The original index on pages 11–12 paired each question with rules in the then unpublished kernel. This edition retains the questions in order and omits the internal identifiers.*

1. What counts as one step?
2. What are the kinds of node?
3. What types may an interface use, and how are inputs wired?
4. What may a step or a method touch?
5. How is a branch decided?
6. When may a process be reached again?
7. Does state belong to a rule or to a version?
8. What does verified require?
9. When may tasks run in parallel?
10. In what order do nested wrappers run?
11. What is a wrapper and where may it be placed?
12. Where may a wrapper send a task back?
13. What happens when no rule covers a case?
14. What happens to a stopped task?
15. How do a method and its cases relate to a rule?

---

## K0 Developer Preview 1

*Editorial notes added for this public edition. The essay ends above. These notes compare the design with the source in this preview. The [protocol preview](../kit/package/docs/PROTOCOL.md) describes the scope of the implementation.*

### Following the four relations

The design’s four relations answer different questions. In K0, the [loader](../kit/package/kernel/src/rf_kernel/loader.py#L1058-L1146) indexes containment as `contains` and splits the design’s *call* into `binds` for a rule and `calls` for a process. For a *route*, look at the [declarations in `expand`](../kit/builders/catalog/definitions/workshop/layers/api/expand.process.json) and the [code that selects a match](../kit/package/kernel/src/rf_kernel/interfaces.py#L16-L39). For an example of *governs*, see how [assembly places reviews from step definitions and task parameters](../kit/package/kernel/src/rf_kernel/assembly.py#L224-L252). To follow all four relations, a reader needs the process definitions and the assembly as well as the index.

K0 also lets [a step marked `act`](../kit/package/kernel/src/rf_kernel/loader.py#L980-L1005) request work from an agent or a person without binding a rule or calling a process. It is still a step. The [worked example](#follow-a-real-edit) follows a call from `grow` to `expand`, then a binding to the planning rule.

### Crossing a protocol boundary

Figure 1 gives the original public-only rule. In K0 the [visibility check](../kit/package/kernel/src/rf_kernel/dependencies.py#L12-L26) lets a descendant protocol reach a member of an ancestor even when that member is private. In other directions it checks the public path to the target and the member’s visibility. For [version 2 protocols](../kit/package/kernel/src/rf_kernel/dependencies.py#L49-L64), the [dependency resolver](../kit/package/kernel/src/rf_kernel/dependencies.py#L96-L151) still checks the relevant declarations and interface digests.

### Reading the five states

Figure 2 describes a rule’s life in the design. K0 [records the original words separately](../kit/package/kernel/src/rf_kernel/projections.py#L29-L34). A [candidate write](../kit/package/kernel/src/rf_kernel/projections.py#L3173-L3178) records `Semantic` for a changed definition. [Publication](../kit/package/kernel/src/rf_kernel/projections.py#L3281-L3296) records `Interface` for the surviving definition and keeps method and case attachments separately. The [state query](../kit/package/kernel/src/rf_kernel/projections.py#L4196-L4200) reports `Verified` when verification counts. If that evidence ceases to count, the query leaves the published definition at `Interface`. This is why the [three state names](../kit/package/kernel/src/rf_kernel/projections.py#L49) in the query differ from the five stages in the figure.

### Where a wrapper can go

K0 distinguishes [independent review, supervision and review by a person](../kit/package/kernel/src/rf_kernel/wrappers.py#L6-L8). Assembly offers [before and after](../kit/package/kernel/src/rf_kernel/assembly.py#L19-L20) as placement times. A [request covering an interval](../kit/package/kernel/src/rf_kernel/assembly.py#L92-L108) must be an independent review after the work. [The interval checks](../kit/package/kernel/src/rf_kernel/assembly.py#L148-L164) reject overlap with another gate. Figure 3 puts a person’s review over a stretch with an independent review inside it. K0 cannot assemble that arrangement as drawn.

### What certification establishes

The [snapshot builder](../kit/package/kernel/src/rf_kernel/assembly.py#L303-L327) includes definitions, method digests, wrappers and their placements. The [snapshot digest](../kit/package/kernel/src/rf_kernel/assembly.py#L359-L361) identifies that content. These records do not establish whether the digest also pins the version of the kernel executable.

For a confirmed requirement, K0 [records verification evidence when the task starts](../kit/package/kernel/src/rf_kernel/projections.py#L2318-L2336) and [marks the use of a method lacking verification](../kit/package/kernel/src/rf_kernel/projections.py#L2601-L2605). The [certification query](../kit/package/kernel/src/rf_kernel/projections.py#L4226-L4243) first checks for a recorded exception that cancels certification for the same digest. Otherwise it looks for a run with a qualifying end and no such method use. Completion alone does not establish certification.

### A refusal and a missing rule

In the [K0 edit example](#follow-a-real-edit), the planning rule already says what to do when an edit reorders steps. The process has a route for refusal. In the [hand-worked example](#a-case-no-rule-covers), the list leaves the notes field undecided. The design gives a person the decision and a separate task the work of changing the rule.

In K0, [route selection](../kit/package/kernel/src/rf_kernel/interfaces.py#L16-L39) requires exactly one match. Zero or multiple matches cause [refusal of the output](../kit/package/kernel/src/rf_kernel/projections.py#L2585-L2594) with [`no_route`](../kit/package/kernel/src/rf_kernel/projections.py#L89). When an agent or person replies at a checkpoint, the [refusal handler](../kit/package/kernel/src/rf_kernel/kernel.py#L702-L740) can leave the task in place. It triggers failure if counted refusals reach the step’s declared limit. A refusal by itself establishes neither termination of the task nor an automatic handoff to a person.

### Follow a real edit

A user asks to add a step to a process. The proposed change also swaps two existing steps. Which rule decides whether the change can proceed?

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

There is also literal recursion. Back in `grow`, the `descend` step can call `grow` itself to develop a smaller process. After that call returns, the parent continues at `after_descend`. At each depth, follow the called process to the step that makes the next decision.

[Inspect the calls in Workbench](../BUILDERS.md#follow-a-recursive-call-in-workbench) or [follow the contract tree](../workbench/README.md#browse-the-contract-tree). The recorded installation lets you inspect contracts such as `grow` that are private to their protocol. The workspace has its own [authoring entries and appointments](../BUILDERS.md#choose-a-studio-entry).

#### Read the links in reverse

Suppose the requirement changes. A reviewer may now authorize a reorder. Starting from `plan.rule.json`, ask three questions.

1. **What depends on the old answer?** Inspect the bound `plan` step, the route through `decide_plan` and the callers of `expand`. The `draw` step is one such caller. Other callers may depend on the same refusal.
2. **What happened on a particular task?** Read its assembly snapshot to identify the definitions in use. Read the events to see the inputs, decisions and exit on that run. A link in the library describes a possible call. A recorded call establishes that a task actually took it.
3. **What still holds?** The rule might keep its input and output types while changing which edits it accepts. Check the affected cases, including refusals. If the available records cannot establish where the old decision mattered, widen the check.

This is a proposed review exercise. The shipped planning rule still preserves the order of existing steps.
