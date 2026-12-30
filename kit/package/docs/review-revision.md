# Can a rule for reviewing changes improve?

**Design study · proposed experiment · no executable example in this build**

Suppose an author clarifies an open question and leaves a rule unchanged. The review policy asks for a full impact report, even when there is no edit to assess. That can send a sound proposal back for unnecessary work. Relax the check carelessly and a real change can slip through under the label “clarification.”

A useful experiment would put the **review policy itself** under version control.

1. Freeze the original submissions, the version of the review policy and the evidence available at each decision. Retain the original judgments.
2. Have an independent party identify genuine changes and harmless clarifications before seeing the new review results. Keep a second, differently structured task in reserve.
3. Let an author propose a revised policy. Ask which observable change makes an impact report necessary, and what to do when the evidence is incomplete.
4. Review the proposal independently. Replay the same submissions under both policies. Record correct returns, mistaken returns, correct accepts and mistaken accepts. Report holds, escalations, reviewer disagreement and cost separately.
5. Require the revised policy to preserve detection of genuine changes while reducing mistaken returns. Check the reserved task before adopting the policy for future work. Keep earlier decisions intact.

This would test a single revision of an evaluator. A stronger claim about recursive self-improvement would need repeated authorized revisions, independent evaluation and evidence that improvements survive new tasks. No policy may approve its own adoption.

Compare [the runnable rule change](../examples/rule-change/README.md), which changes a business requirement, and [incremental verification](../examples/incremental-verification/README.md), which keeps the evaluator fixed.
