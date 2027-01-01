# Convergence Form: Necessary Conditions

*Ying · December 8, 2026 · With subsequent notes, including the December 14 comparison with other fields*

> **About this edition.** This is a public edition of the original design argument. The initial three-part proposal came from the project operator. Claude proposed the distinction between two roles, the stricter five conditions, and much of the analysis of the project records and related work. These proposals were open to challenge. The dates and historical counts below belong to that project. The edition preserves the argument and the counterexamples, clarifies the assumptions behind the mathematical claims and omits internal identifiers and private links. The [K0 implementation notes](#k0-developer-preview-1) at the end describe the later public preview. The [deadline example](#watch-a-deadline-change) follows one measurement through a change of requirements.

## Why it matters

A person can end a round of work by saying “enough.” The same person can remember why a decision was settled, which later decisions relied on it, and what would warrant opening it again. In a short task under close review, one person can carry all of this without writing it down.

Now let agents work for longer than that person can follow step by step. One agent repairs a failed check. A second changes a shared definition. A third sees an issue the team settled yesterday and starts again. Each revision can be defensible in isolation. The work as a whole can consume time and tokens without approaching an end.

**The operator’s original claim.** A convergence form is a necessary precondition for development by agents. Without one, the work falls into rework without end, paid in time and tokens.

**Claude’s narrower hypothesis.** As work outgrows a person’s ability to review each step, agents need an explicit way to carry the decisions that person used to remember. Otherwise the person’s attention limits how much work can proceed. Generating one function may require very little structure. A long, autonomous revision process puts much greater demands on it.

This hypothesis concerns what a system must accomplish. There are many ways to do it. With weak coupling, even a complete test suite and a rule for ending a round may suffice. The project experience that motivated this essay shows how costly repeated revision can become. It leaves open whether this particular design removes the cost. The original note also mentioned studies of repeated model revision without identifying them. The argument here does not rely on that reference.

### The frame added on December 14

The operator’s aim for Rule First was to give agents enough structure, state, process and rules to carry complex work through to completion. Claude distinguished the execution people can delegate from the judgments they retain.

Two questions follow. How do we bound the work caused by a change? How do we detect a result that quietly departs from what was requested? The first concerns **convergence**. The second concerns **consistency**. The original essay referred the second question to a separate note on conflicts among rules in long processes. Finishing a round answers only the first question, and only for that round.

## The inference

A **convergence form** describes how an iterative build is arranged so that repeated changes can end. What counts as a unit? Where is its state kept? What can reopen after a change? When does the work stop?

On December 8, the operator proposed three necessary conditions.

1. We can divide the task.
2. We can save its state.
3. The iteration has an upper bound.

An example from the project shows the difference.

### Two roles

In rounds 9 through 14 of the early project, the team started the whole task, reached one obstacle, repaired it and ran the whole task again. A task with no saved intermediate state can still finish. It can also be very expensive to change.

**The bound concerns whether the work ends.** A system can divide a task into small parts and remember every decision while still sending the same two parts back to each other forever. To guarantee an end it needs a stopping argument. A fixed budget is one way to supply one.

**Splitting and saving concern whether we can afford to finish.** If a change is local and the rest of the evidence still applies, its cost can follow the work that changed. If every change forces a complete rerun, the price of one correction follows the size of the entire task.

The distinction matters when judging a system. A team that allows three full attempts and then stops has bounded its attempts. A team that reruns only a single step at a time may still have an unbounded number of attempts. The two arrangements illustrate different failure modes.

## Five conditions

The three initial conditions led to five more precise ones. The first four aim to keep each iteration small. The fifth bounds the number of iterations.

### 1. The task splits and a change stays local

Cutting a task into nodes helps only if a change to one usually leaves the others alone. A shared type used by hundreds of interfaces can turn a one-line change into a large one. Judge locality by what must be reconsidered after a change.

### 2. State can be saved, is complete and can be reproduced

Save enough to account for everything the node read that could affect the claim. Starting from that state must reproduce the result under the stated execution conditions. A missing input can leave a key unchanged when its result should be discarded.

Here a *key* identifies the versions, values and conditions on which a check depends. Hashing a record can establish equality of the recorded content. It cannot establish that the record is complete.

### 3. A check can be decided at the node

A useful part of the correctness question must be decidable where the work is done. A node can check that a timed request has a corresponding reply. The report that combines the replies must still check the whole set. If every error can be detected only at the end, dividing the work does little to reduce the cost of finding it.

### 4. A verified result stays valid

For the same claim, a verified result should hold as long as its complete key remains unchanged and the reproduction assumptions continue to hold. Otherwise finished work can reopen for no recorded reason.

> **Editorial note.** A changed requirement can invalidate a conclusion even when the input and output types remain identical. The record of an earlier pass, its present applicability and the decision to adopt it answer three different questions. The distinction becomes concrete in the later [K0 example](#watch-a-deadline-change).

### 5. The goal and the reopens are bounded

Freeze the goal within a round. Specify a finite set of cases and what will count as done. Limit how many times each unit may reopen. Finitely many units can still reopen indefinitely.

The original proposal treated these five as **necessary for affordable convergence** under the conditions just described. It made no claim of sufficiency. Whether exactly these five are necessary across that class of tasks remains a research question. A proof about a particular bounded procedure cannot settle it.

## Rule First against the five

This was the project’s self-assessment in December. Much of the design then existed as decisions in writing. A statement in the middle column describes the mechanism the team intended to rely on. The last column records a reason to doubt it.

| Condition | What was meant to carry it | Where it was weak |
| --- | --- | --- |
| Local change | Four kinds of node. The proposed rule stopped propagation to callers at an unchanged interface digest and spared sibling steps. | A change to one registered type sent about 143 nodes back to the interface stage in an early account. Shared definitions concentrate dependencies. |
| Complete, reproducible state | Save state at a step and its parent. At verification, fix the case, method, input and output digests. | Several methods could run the same helper without a link in the library. Agent and human decisions could be recorded, but a fresh judgment could differ. They were to receive no independent Verified status for that judgment. |
| A check at the node | Run cases at each eligible node and give it a verification result. | At the time of this assessment no node had reached Verified. The proposal had yet to pass that test. |
| Continuing validity | Use the code a node was observed to execute when deciding whether a code change calls for another run. | One missing input or executable dependency can silently invalidate the decision. |
| Bounded goal and returns | Freeze the rules and goal for the round. Use finite cases. At a third request to reopen the same node, stop and refer the unresolved matter to the operator. | This is an imposed limit. The operator inherits the problem. |

> **Editorial note.** The historical proposal about interface digests needs particular care. An interface can stay fixed while the meaning of the accepted result changes. The [later implementation comparison](#k0-developer-preview-1) gives a concrete case.

## Where the form does not apply

The same conditions mark the limits of this argument.

- **A moving goal.** In exploration each answer may change what the team wants. It may still be possible to bound a single experiment.
- **An outcome that cannot be reproduced.** A saved human reply is evidence of an earlier judgment. It cannot ensure the same judgment tomorrow.
- **A property judged only as a whole.** A reader may need the whole article to decide whether it reads well. Local checks can settle other properties of the article.
- **Strong coupling throughout.** If every edit reaches every part, the affected work is the whole task. Recording the dependencies may show exactly why no saving is available.

Agents can still do such work. The argument for inexpensive local iteration loses a premise in each case.

## What can be proved

Claude surveyed four conditional arguments from general knowledge, without conducting a new literature search. This edition spells out the assumptions. They answer different questions. Each requires evidence that its assumptions describe the task.

| Question | Conditional argument | What must be checked |
| --- | --- | --- |
| Will this round stop? | A measure that decreases on every transition in a well-founded order rules out an infinite sequence. With *n* fixed nodes and at most two counted reopens per node, there are at most *2n* such reopens. | Every retry must count. Work between reopens, including waits for people or services, must end or time out. Other transitions must not create an unlimited supply of work. |
| Can propagation settle regardless of processing order? | In a finite lattice, fair iteration of a fixed finite family of monotone, inflationary updates from a given start reaches the least common fixed point above or equal to that start. | Every update must be revisited until no update can make further progress. A return to an earlier state can break the argument. Model and bound those returns separately. |
| Is reuse correct? | If all relevant inputs and the computation agree and replay is reproducible, the stored result agrees with recomputation. Applying that reasoning in dependency order can justify starting at a checked intermediate state. | The key must include all relevant dependencies, including control choices, execution conditions and effects. For cycles, an additional argument must justify the order or the fixed point. |
| Does the amount of rework shrink? | In a fixed linear model with nonnegative work matrix *W*, successive work vectors obey $w_{k+1} = W w_k$. A spectral radius below one makes the sum of the work vectors finite. | One must estimate the couplings and show that the model fits. A finite sum of shrinking quantities can still have infinitely many terms. |

### What the arguments leave open

Stopping may leave every check passed or many decisions waiting for a person. An upper bound on retries cannot make a model produce a correct method on time. Even an idealized sequence of independent attempts with a fixed positive chance of success gives a finite mean waiting time without giving a guaranteed deadline. Revisions by the same model on the same material can share the same mistake.

A strongly coupled task can violate the matrix condition. A single missed dependency can put a real run outside a valid reuse theorem. Neither the size of a graph nor a run of successful cases proves that a key is complete.

That leaves two levels of inquiry. Mathematics can establish what follows under stated premises. Measurements test how well those premises fit a particular task. A useful intermediate step would be to model the state transitions and reopening rules, then search small instances for deadlock or repeated returns. The original investigation did not perform that model check.

## The analogy with aircraft and car engineering

Claude suggested this analogy as a way to think about the problem. Its application to this project was a conjecture, with no direct support from the literature. Reworking a car interior or an aircraft component is expensive enough that teams have long tried to model which other work a change will cause. In software, people often absorb the same cost in conversation, review and memory. When agents take over much of the execution, the cost becomes visible as time and tokens spent reconstructing decisions.

A design structure matrix describes dependencies. A work transformation matrix models how finishing one activity can generate more work for others. Requirements tracing connects an intention to design, implementation and test. In Rule First, declarations can also direct execution. The record can then tell us which revision reopened which unit and what happened next.

The proposed connection is to bring requirements tracing, change control and a model of iteration together in one executable form. The analogy has limits. Established engineering methods have been used on real programmes for decades. At the time of this comparison the project had yet to verify its first node. Even a correct dependency record costs work to maintain. Does the ledger save more rework than it costs to build, check and consult? The evidence then available could not answer that question.

## Relations the key must cover

Conditions 1, 2 and 4 depend on knowing what each unit relies on. If we overlook a dependency, we can overlook the effect of a change and keep a result whose basis has expired.

The following inventory reflects Claude’s reading of the historical project through December 13. It drew on a 970-row ledger of reopened work, the decision log and the definitions as they stood after the fourteenth amendment. The analysis did not rerun the scripts that followed dependencies. The table and counts below preserve that account. They have not been independently reconstructed from the original ledger for this edition.

### What the library recorded

The [architecture essay](ARCHITECTURE.md#four-relations) describes four relations. A container holds a member, a route leads from a step to its successor, a step calls the definition that does its work, and a rule or requirement governs a scope. The implementation linked to a rule belongs to the rule’s state.

In the inventory, only two protocols declared governing relationships. They covered 26 storage rules and 27 query rules. The protocols for the rules of the system itself, for updates and for creating contracts declared none. A missing declaration alone could not tell us whether the constraint was absent.

### What event references add

The project had decided that an input to a case could name a prior event by node, port and digest. At verification the node would record the events it read. That would supply evidence of the data actually used in a passing run.

There are three limits.

1. **The run must exist.** There were no such verified edges available to the original assessment.
2. **A run takes one path.** A branch the task never entered leaves no record of the values it would have read.
3. **A constraint can act without supplying data.** An approval condition can determine whether work may proceed even if its contents never appear on an input port.

Consider a port that names a registered type. The spelling of the name stays fixed while the set of values admitted by the type changes. A comparison of type names can see no difference. The old events show which values passed through the port last time. Where is the evidence about the new constraint?

### How far each change reached

The ledger analysis distinguished a node whose state had to be stated again from a reopen charged against the limit. The former could follow a corrected version reference alone. The latter was the accounting unit for rework.

| Cause in the historical account | Nodes restated | Counted reopens | How the change travelled |
| --- | ---: | ---: | --- |
| Gaps found while writing methods | 78 | 35 | A step or the interface of its process |
| An operator ruling in amendment 6 | 288 | 0 | Version citations, later found to reach too far |
| Amendment 7 | 289 | 4 | The same problem. The account reports 146 remaining after correction. |
| Registered types changed across several revisions | 215 | 70 | A separate search followed type references |
| Changes to definitions in amendments 8–12 | 44 | 27 | The step and the rule it binds |
| An incorrect method found during case review | 3 | 3 | The method and the code actually executed |
| Changes to the update process in amendment 13 | 31 | 0 | The process and its interface |
| Startup interfaces missing a fixed registry reference in amendment 14 | 190 | 0 | The version and extent of the registry selected |

**Of 139 counted reopens, 70 followed registered types.** The relation that accounted for about half the counted work was absent from the recorded graph. The restatement counts describe groups of changes and should not be summed as distinct nodes. The original note also reports 250–300 method versions added per installation to follow changes in executed code. The notes describe these versions as the largest group by number. They were absent from the ledger of reopens.

The early estimate of roughly 143 nodes, the 146 remaining after a correction and the 215 in a group of type changes appear in different descriptions in the historical note. Their populations have not been reconciled.

### Nine dependencies to look for beyond event references

| Dependency | What the original inventory found | Why it matters |
| --- | --- | --- |
| Governing constraints | Some were declared. The impact calculation ignored them. Three affected nodes were found by hand by following a storage rule’s constraints. | Data can stay unchanged while the conditions on its use change. |
| Type content | Interface digests included type names. Type definitions lived elsewhere. | A legal value can become illegal without a renamed port. |
| Basis and confirmation | References to original words and approvals existed as fields. One check found 14 semantic versions where the automated search counted two. Other faults concerned source checks, lost direct links and duplicate references to one original. | A chain of citations can break or overcount its support. |
| Version and extent of a reference | Some references fixed a particular process definition and part of a registry. The inventory mentions the 190 startup interfaces above, eight restatements after a scope change and two recorded decisions about replacing the early kernel. | An unchanged reference name can resolve to different content. |
| Parent and child conditions | Containment was recorded. A child’s effect on what its parent could commit appeared only in a storage check. Two attempted commits were refused. | A parent may be unable to advance even though no port value changed. |
| Library state read by a step | Two inspected update steps described the read in prose. The inventory found no incident attributable to them. | A plausible dependency still needs to be established. |
| Cases | A case reference carried a file and digest. Cases can rely on a prior case or on the cases for a called process. | An upstream event can pin one example without describing the entire suite. |
| Shared code actually run | Runtime observations captured code outside the definition graph. One reader repair reached 231 methods. An edition marker could lead to about 12 additional storage versions. | A small shared helper can dominate the cost of an edit. |
| Terms and translations | Terminology references existed. The evidence was confined to wording notes with no recorded reopen. | Treat the connection as a question until a concrete use establishes its effect. |

### What this means for the graph

The original analysis considered four ways to close a gap.

- Follow a relationship already present. The recorded portion of governance and the parent’s dependency on children belong here.
- Derive an edge from a definition. This may work for version references and cases. Including the content of registered types in an interface digest would itself require a change of definition.
- Ask the owner whether an additional relation is justified when the existing representation cannot express a type dependency, a basis and confirmation, or a read of library state.
- Maintain a separate reverse index of code actually executed. It answers a question about execution at another level.

The nine rows are questions about evidence. They do not prescribe nine new kinds of relation. Event references can account for recorded data on a path. A key that omits an applicable constraint still fails the completeness condition.

## Precedents from other fields

The December 14 survey was Claude’s interpretation. It read the design churn paper in full, about 31 pages of the roughly 60-page build systems paper, and seven chapters of the event versioning book. It had only summaries for two further comparisons. The discussion concerns the creation, reading, updating and deletion of rules. The original survey set aside such application policies as signed approvals and tamper-evident logging.

### Design churn in product development

[Smith and Eppinger (1997)](https://doi.org/10.1287/mnsc.43.3.276) modeled how work on one activity produces rework elsewhere. [Yassine, Joglekar, Braha, Eppinger and Whitney (2003)](https://doi.org/10.1007/s00163-003-0036-2) studied what happens when teams accumulate feedback and release it in batches.

In their model, dependencies, concurrent work and delayed feedback can combine to reopen issues that looked settled. A graph of open issues can rise and fall even as the process slowly converges. The dominant eigenvalue describes how slowly the associated mode decays. The corresponding eigenvector helps locate the activities that contribute most to that mode.

The December notes describe a ten-component car interior with a dominant eigenvalue of 0.9943 and work still open at week 52. They report that adding resources to every component moved the value from 0.994 to 0.992, while removing weak couplings moved it to 0.95. They also report about 10% more total work with six weeks between updates than with one week. They found that speeding up feedback to the bottleneck components alone worked better than speeding up feedback to all components.

> **Editorial correction.** The survey’s phrase “every component” was too broad. [Yassine et al., Figures 7–9 and accompanying text](https://doi.org/10.1007/s00163-003-0036-2) describe both interventions in Figure 7 as targeting the more complex components (center console, door trim panel and instrument panel). The base case appears as 0.994 in Figure 7 and 0.9943 in the text. The comparison of total work covers the time required to complete 99% of the initial work. The advantage of targeted feedback concerns convergence in the scenarios compared in Figure 9.

According to the December notes, the authors estimated coupling by survey, questioned how well the model could be validated quantitatively and recommended recording rework to measure coupling. The project ledger records individual instances of rework. To estimate rates, we would also have to count opportunities that led to no rework and distinguish changes to the process itself.

### Build systems

[Mokhov, Mitchell and Peyton Jones (2020)](https://doi.org/10.1017/S0956796820000088) place Make, Excel, Shake and Bazel in a common framework. Three ideas are particularly useful here.

1. Separate scheduling from the decision to redo work. Static dependencies can be read from a definition. Dynamic dependencies emerge during execution.
2. Aim for a minimal build. Avoid repeating a task in one build or redoing it without a relevant input change. An early cutoff can stop propagation when recomputing a dependency gives the same output and its consumers have no other reason to run.
3. Retain a verifying trace. Record the result and the identities of the dependency values it used, for example by hashes. On a later build check that evidence under the applicable task definition. If dependencies are hidden, the conservative response is to recompute.

The historical survey used Excel recalculation as an example of this last precaution. It also noted what a key based only on ultimate inputs can lose. It may miss the chance to stop at an unchanged intermediate value, and reconstructing intermediate answers from those inputs relies on deterministic computations.

### Versions in an append-only store

These paragraphs summarize Claude’s December reading of [Greg Young’s book on event versioning](https://leanpub.com/esversioning) and the [Axon Framework 4.10 documentation on upcasting](https://docs.axoniq.io/axon-framework-reference/4.10/events/event-versioning/). The survey left adoption open.

Preserve the old event. When the representation changes and the meaning survives, a reader can compose small conversions from one version to the next. Keep a way to read each supported historical version. Give an event with different meaning a distinct identity. Record the value actually computed so that replay can reconstruct the old decision without applying today’s rule to yesterday’s inputs.

A whole-store transformation is costly. The notes treat it as a last resort. If continuity becomes impractical, archive the old store read-only and record the opening state of the new one explicitly. These are design choices drawn from the comparison. They need their own migration and equivalence checks.

### How the precedents looked in the project

| Precedent | Historical counterpart | December reading | Question or implication |
| --- | --- | --- | --- |
| Early cutoff | Stop at an unchanged interface digest. | Same | Does that digest cover every property the caller relies on? |
| Verifying trace | Record input events and digests. | Same | Does the trace include the actual dependencies of the check? |
| Dynamic dependencies | Observe event reads alongside declarations. | Same, origins mixed | The inventory did not separate the two origins consistently. |
| Recompute when dependencies are hidden | Some library reads appeared only in free text. | Gap | Treat the result as potentially affected. |
| Feedback in batches | Whole-library rehearsals, cases prepared far in advance, amendments installed together. | Agrees with project decisions | Finish and check smaller reachable portions earlier. |
| Reduce coupling | Limit propagation of changes. | Agrees | More checks and copies add resources without necessarily weakening the dependency. |
| Estimate coupling | The ledger connected particular changes to reopened units. | Measurement available here | It could support measurement where the design study relied on estimates. |
| Read earlier versions | The notes found no general rule for reading an older record form. A December 14 rehearsal was refused several times. | Gap | Claude attributed most of the refusals to reads of older records. That interpretation remained unconfirmed. |
| Start a new store from one opening state | A handover from one kernel generation to another. | Design reference | Specify what must cross the boundary. |
| Whole-store conversion | The working library had been rebuilt once and the early kernel replaced under two recorded decisions. | Cost already incurred | Include these costs when assessing the design. |

### Two leads available only as summaries

The original authoring team had no full text for either lead. They supply questions for further work.

- **Aircraft systems.** A summary associated with [SAE ARP4754B](https://saemobilus.sae.org/standards/arp4754b-guidelines-development-civil-aircraft-systems) suggested separating unaffected, affected, modified and new elements. Can the team justify each classification of “unaffected”? The four labels here paraphrase that summary. This essay makes no claim about the standard’s exact requirements.
- **Compiler bootstrapping.** A summary described a 357-byte starting program and a trusted operating system outside what was rebuilt. That figure was not checked in the original investigation. The notes drew a tentative lesson for K0. Keep the seed small and allow it to start before it meets the standard it will establish. The original authoring team had no source text supporting that inference.

### What could be taken up

Claude proposed estimating a rework matrix and ranking bottlenecks from the ledger, separating execution order from decisions about repeating work, and treating an untyped read as potentially affected. A further proposal was to specify how a reader handles previous record versions. The original discussion regarded that as a responsibility of the kernel’s read operation. The survey singled out support for reading earlier record forms as the one clear gap it found. The operator would decide which suggestions to adopt. None was a condition for the first verification.

## Evidence and open points

In about 24 hours of method writing, the earlier implementation report recorded **55 returns**. Each was located at a node and a layer. The report separately identified **35 nodes reopened once each** and none twice. It did not reconcile all returns with counted reopens. This window and the wider historical table above have different scopes.

What had the project demonstrated? It could locate a return. About half the returns still reached the interface layer, with no observed decline in that share. No node had reached Verified in that window, so the team had yet to reuse even one such fixed state. The observation window was short.

Three questions were left open.

1. Are these the right five conditions? They came from one project and an initial day of reasoning.
2. Can locality be measured? A matrix of observed rework between layers might reveal which relationships sustain it. The original investigation did not estimate that matrix.
3. Could a comparison with the full reruns in rounds 9–14 be fair? The two phases found different kinds of problems.

---

## K0 Developer Preview 1

*Editorial comparison with the later implementation. The historical essay ends above.* The [protocol preview](../kit/package/docs/PROTOCOL.md) distinguishes candidate requirements, policies and examples. Here is how far the five conditions can be traced in the public code.

| Condition | What a reader can check in K0 | Remaining limit |
| --- | --- | --- |
| Locality | In the [rule-change example](../kit/package/examples/rule-change/README.md#L9-L25) the ports stay fixed while the permitted duration changes. Earlier checks of the rule, its bound step and the process lose their standing. | The example follows known dependencies. [Rechecking direct dependants after a meaning change](../kit/package/docs/PROTOCOL.md#L74) is proposed policy. An unchanged interface cannot settle the matter alone. |
| Reproducible state | [Assembly](../kit/package/kernel/src/rf_kernel/assembly.py#L302-L327) pins definitions, method digests and selected wrappers. [Replay](../kit/package/docs/PROTOCOL.md#L47) reconstructs a record. Fresh verification runs the cases. | The [comparison code](../kit/package/kernel/src/rf_kernel/reverify.py#L49-L61) treats changes outside its evidence, such as external data read by a method, as unknown. |
| Local checks | K0 can check rules and processes. A [step with its own rule check](../kit/package/kernel/src/rf_kernel/kernel.py#L963-L996) must be a system step bound to a rule. | A [case with a supplied agent reply](../kit/package/docs/PROTOCOL.md#L46) checks how a process handles that reply. The judgment still needs its own evidence. |
| Continuing validity | K0 asks whether recorded evidence counts now. When a changed callee is verified again, its caller’s [earlier result can count again](../kit/package/kernel/src/rf_kernel/reverify.py#L74-L76) without rerunning its cases. | The [comparison flags the changed callee](../kit/package/kernel/src/rf_kernel/reverify.py#L617-L631) and recommends verification. Its advice grants no authority to skip a required check. |
| Bounds | A process run requires a [confirmed requirement](../kit/package/kernel/src/rf_kernel/projections.py#L1520-L1533). The [third actual return](../kit/package/kernel/src/rf_kernel/projections.py#L2841-L2845) of the same work at the [same review placement](../kit/package/kernel/src/rf_kernel/supervisor.py#L82-L85) ends the run as nonconvergent. | That counter is narrower than the essay’s proposed limit per node. It cannot guarantee termination of every process. |

The [packaged comparison](../kit/package/docs/verification.md) later recorded 60 segment checks on the full path and 17 on the incremental path over 20 rounds. Both paths read every packet. They use different adoption policies. The counts show that a bounded example can reuse observations and preserve the checked verdicts. They cannot measure the net cost of building K0 or establish the five conditions for other projects.

### Watch a deadline change

The [incremental verification example](../kit/package/examples/incremental-verification/README.md) sends three segments through the same process in each round. What happens when a five-second limit falls to three seconds? Follow `west` and the adopted baseline. The [settlement method](../kit/package/examples/incremental-verification/methods/settle.py) checks which observations the process may carry into the next round.

| Round | What happens | Segment checks repeated | Baseline after the round |
| --- | --- | --- | --- |
| 2 | West peaks at 5 s. The limit is 5 s. Equality passes. | None | Round 2 |
| 3 | Only the limit falls to 3 s. The same measurements now fail. | None | Round 2 |
| 4 | West improves to 3 s. The limit returns to 5 s. The report passes, but the custodian holds it. | West | Round 2 |
| 5 | The inputs from round 4 return. The custodian now adopts the passing report. | West | Round 5 |

Why repeat the west check in round 5? Round 4 already measured it correctly. The contract allows reuse only from the adopted baseline, and that baseline still contains the old west records. A different reuse policy would need to explain what authorizes it to use unadopted evidence.

In this fixture the **limit is an input**. Compare the [rule-change example](../kit/package/examples/rule-change/README.md), where the deadline is part of the rule itself. A duration of 4,000 ms passes under the first definition and fails under the second. The ports stay the same. The recorded checks of the rule, its bound step and the process cease to count after the edit. The revised implementation can pass its cases by correctly returning `false`.
