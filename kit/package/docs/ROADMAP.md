# Roadmap

This is a working sequence for discussion. Each stage has a concrete question to answer. Dates, supported platforms and final protocol requirements remain open.

## Available in this preview

- Follow one process step to its rule, method and cases.
- Edit the meaning of a rule at the same address and watch which checks lose their status.
- Recompute acceptance from locally reusable evidence in one fixed task. Compare every verdict with a full scan in [the experiment](../examples/incremental-verification/README.md).

## Before a wider release

1. Have developers reproduce the results on independent machines. Record interpreter, SQLite, platform and fixture identities. State the tested installation matrix.
2. Keep provenance, notices and reproducible archives current. Confirm release digests independently.
3. Keep the [protocol](PROTOCOL.md) provisional. Tie each candidate requirement to a runnable example or name the evidence it still needs.

## Genesis and conformance

Genesis investigates how much of Rulf can be built and verified through its own contracts. First establish the performance baseline and the scope of each verification result. Then run a minimal bootstrap and compare observable behavior, including refusals, against the reference. Retain any incompatible cases with their applicability conditions.

After that milestone, exercise safe interruption at authorized boundaries. Repeat affected checks and the whole bootstrap comparison after integration. Treat cross-language equivalence and portable verification as separate claims. A different runtime, tool or package source needs evidence of its own.

## Research questions

| Question | Evidence that would help answer it |
|---|---|
| Does recursive composition reduce how much an agent needs to inspect? | Give agents the same change at several project sizes. Record dependencies visited, context read, missed effects, corrective rounds and final correctness. |
| Can a changed leaf safely narrow acceptance across several processes? | Introduce a nested process, a shared dependency and an unrecorded dependency. Compare local recomputation with an independent full run. Require a broader check when evidence is insufficient. |
| Can debugging retain just enough state to replay a failing step? | Capture the input, relevant versions, permissions and effects in a debug assembly. Compare a local retest with a clean execution. Keep recording overhead visible. |
| Can the review policy itself improve? | [Re-evaluate a revised review rule](review-revision.md) against independent cases while preserving earlier judgments. |
| Does concurrency help overall? | Compare elapsed time, waiting, cost and correctness under the same workload and resource ceiling. Reserve capacity for review and correction. |

A future evaluation should fix tasks, controls, scoring, budget and software versions before running. These studies and their outcomes are outside this preview.
