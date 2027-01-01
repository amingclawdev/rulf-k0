# Convergence form

*How to decide what to reopen, what to keep and when to stop*

A batch of requests met a five-second deadline. The owner tightens it to three seconds. The slowest reply took five seconds. Should an agent measure everything again? Can it keep the old result?

It can keep the measurement if the evidence for it still holds. It must change the verdict. If the new report fails, it also needs to know which earlier report remains the accepted baseline.

These are three decisions about the same piece of work. A single flag marked `done` cannot answer all three.

## The design question

A person supervising a short task can remember why a decision was made and when to stop revisiting it. On a long task, another person or agent may take over. What would they need to continue without reconstructing the whole project?

We call the arrangement that answers this question a **convergence form**. It identifies the units of work, the evidence each retains, what can reopen a decision and how a round ends.

The original proposal asked whether the task can be divided, whether its state can be saved and whether iteration has a bound. The following five questions refine that proposal into a design review. They are working criteria for a system intended to support repeated changes at affordable cost. Their necessity across all development tasks remains an open question.

## Five questions for a change

### 1. Can a change stay local?

Choose units whose results can remain useful when a neighboring decision changes. In the deadline example, separate checking the timing records from comparing their peaks with the current limit. A new limit affects the comparison. A new convention for measuring time may affect every record.

**Try to break the boundary.** If a checker discards slow replies based on the limit, then changing the limit can change the measured peak. The original split no longer justifies reuse.

### 2. Can we reconstruct the relevant state?

Save the inputs and assumptions needed to support the particular claim. In the [example planner](../kit/package/examples/incremental-verification/methods/plan.py), a segment key covers its identifier, environment label, rows and required line count. The verifier stays fixed within this task. The limit is absent from the key because the segment check does not read it.

A digest can tell us that two recorded inputs match. It cannot tell us whether we recorded everything that mattered. If the environment label hides a change in clock behavior, the team needs more evidence.

### 3. Can we check a unit on its own?

The [segment checker](../kit/package/examples/incremental-verification/methods/check.py) checks record structure and computes a peak. It can detect a missing reply without knowing the deadline or inspecting another segment. The [report method](../kit/package/examples/incremental-verification/methods/sumup.py) still has to establish that every required segment is present, valid and within the current limit.

A local result is useful when the next decision can state exactly what it relies on. Where correctness depends on the interaction of several parts, keep a check at that larger scope.

### 4. What keeps an earlier result valid?

Keep the record of what happened. Decide separately whether its evidence applies now and whether it was adopted for reuse. A team can hold a passing report for review. A changed requirement can invalidate a verdict while leaving its measurements useful.

The example uses two variables inside one process invocation. `work` holds provisional results. `bank` records the most recently adopted observations and the round counter. The [settlement method](../kit/package/examples/incremental-verification/methods/settle.py) requires a passing report, an adoption vote, a matching ticket and matching round and baseline information before replacing the adopted observations.

### 5. What ends this round?

Fix the goal and the acceptance procedure for the round. Bound the work that may be added, the number of times a decision may reopen and the time or resources available for each attempt. Name the outcomes when the budget runs out. An unresolved item should remain visible as unresolved.

A finite list of checks alone cannot guarantee termination. Two checks can keep sending work back to each other. If a fixed set of *n* units can each reopen at most *r* times, there are at most *nr* counted reopens. To bound the whole round, every retry must count, each attempt and handoff must finish or time out, and no other loop can run forever. These are assumptions about a proposed process. K0 does not impose this particular budget on every task.

## Watch a deadline change

The [incremental verification example](../kit/package/examples/incremental-verification/README.md) sends three segments through the same process in each round. Follow `west` and the adopted baseline.

| Round | What happens | Segment checks repeated | Baseline after the round |
| --- | --- | --- | --- |
| 2 | West peaks at 5 s. The limit is 5 s. Equality passes. | None | Round 2 |
| 3 | Only the limit falls to 3 s. The same measurements now fail. | None | Round 2 |
| 4 | West improves to 3 s. The limit returns to 5 s. The report passes, but the custodian holds it. | West | Round 2 |
| 5 | The inputs from round 4 return. The custodian now adopts the passing report. | West | Round 5 |

Why repeat the west check in round 5? Round 4 already measured it correctly. The contract allows reuse only from the adopted baseline, and that baseline still contains the old west records. A different reuse policy would need to explain what authorizes it to use unadopted evidence.

In this fixture the **limit is an input**. Compare the [rule-change example](../kit/package/examples/rule-change/README.md), where the deadline is part of the rule itself. A duration of 4,000 ms passes under the first definition and fails under the second. The ports stay the same. The recorded checks of the rule, its bound step and the process cease to count after the edit. The revised implementation can pass its cases by correctly returning `false`.

## What to measure

Keep three questions separate.

| Question | Useful evidence | What remains open |
| --- | --- | --- |
| Did work stop? | Attempts, reopens, pending decisions and terminal outcomes | Whether the result satisfies the goal |
| Did the change cost less? | Matched runs including evidence collection, selection, review and rechecking | Whether a smaller check count saved time overall |
| Did the result improve? | Previously successful cases retained, failures repaired and performance on fresh cases | Whether a gain will persist beyond the tested conditions |

The [packaged comparison](../kit/package/docs/verification.md) reports 60 segment checks on the full path and 17 on the incremental path across 20 rounds. Both paths read every packet. The full path holds all adoptions. The incremental path uses the supplied decisions. Both agree with an independent scan on every verdict, including failures. The counts describe work inside this fixture. They do not establish a general speedup or a complete dependency analysis.

## Where to widen the check

The [recursive architecture](ARCHITECTURE.md) gives you a place to start. Follow the rule to the steps that bind it and the processes that call them. Compare that possible reach with the decisions a task actually took. A change can make a previously unused route reachable. Shared code and external data can also affect a result without appearing in an old execution trace.

If a missing dependency could change the answer, reopen the affected result. If you cannot bound the effect, check the whole task or leave the claim open. For a judgment call, a saved reply records what someone decided. A new decision may require a new review.

This is the connection to **trusted incremental development**. A developer should be able to point to the reason each result survives a change and to the check that replaces it when that reason expires.

---

*Ying · Public adaptation of a design essay begun December 8, 2026, with subsequent notes. The three initial questions are the author’s. The five-part elaboration was developed in discussion with Claude. The examples here use K0 Developer Preview 1. The [protocol preview](../kit/package/docs/PROTOCOL.md) describes the implementation boundary.*
