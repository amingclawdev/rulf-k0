# What changes when a deadline moves?

Run this from the package root with a new directory.

```sh
OUT=$(mktemp -d) || exit 1
printf 'Output folder: %s\n' "$OUT"
python3.14 -IBS rulf demo incremental-verification --out "$OUT/clock-run"
```

Open `$OUT/clock-run/rounds.csv`. Can an observation stay trustworthy even when the batch it belongs to fails?

## Follow one segment

The [input](packets.json) supplies three segments per round, each with request and reply records and an execution environment label. The limit is a separate input to a fixed verifier. Every round reads the entire packet.

| Round | Change | Checks in the incremental task | Result |
|---|---|---|---|
| 1 | Start empty | east, west, north | The batch passes. Adopt it. |
| 2 | Same records, 5 s limit | None | West peaks at 5 s. Equality passes. Adopt round 2. |
| 3 | Only the limit drops to 3 s | None | The same 5 s peak fails. The baseline stays at round 2. |
| 4 | West drops to 3 s, limit returns to 5 s | west | The batch passes. A hold keeps round 2 as the baseline. |
| 5 | Same inputs as round 4 | west | The held result cannot be reused. Adopt round 5. |
| 6 | Limit drops to 3 s again | None | A peak of exactly 3 s passes. |

Round 7 changes a segment's environment. A ticket for an earlier report cannot approve this one. Later cases include missing replies, invalid record order and a duration over the limit by one nanosecond. See the [full specification](SPEC.md).

## Read the process

[The protocol](definitions/clock_review/protocol.json) exposes the [track process](definitions/clock_review/track.process.json). Two variables live inside one invocation. `bank` holds the round counter and adopted evidence. `work` holds temporary results and pending work.

1. `begin` creates empty state. An external test meter supplies a packet at `observe`.
2. [`plan`](methods/plan.py) compares each segment with its adopted entry by content digest. The digest covers the segment including its identifier, environment and rows, plus the required line count. The plan and verifier are fixed for the task.
3. [`check`](methods/check.py) inspects each changed segment. [`sumup`](methods/sumup.py) combines the new and reused observations and applies the current limit. The process still reports a result when it skips every segment check.
4. An external custodian replies at `confirm`. [`settle`](methods/settle.py) changes the adopted baseline only if the result passes and the vote and ticket match the current report.

The control always holds adoption, so it checks every segment. The incremental run receives each fixture's decision. This deliberate difference affects the baseline, so compare the verdict fields described in [the independent verification guide](../../docs/verification.md). The two runs produce 161 and 118 task steps respectively. Both stations also replay their own event histories. The incremental station runs extra refusal and fresh-task controls, so comparing station event totals would mix different work.

## What this proves

This example makes the reuse decision explicit in a contract. Each segment contributes a checked observation to the report. The verifier can recompute that report while keeping valid observations. It does **not** infer dependencies in arbitrary code, skip reading the input or transfer trust between tasks. All three segments are data inside one process. A nested process tree is a possible composition of this pattern, beyond this fixture.

The [rule-change demo](../rule-change/README.md) covers a different operation. There, the rule itself changes and K0 checks whether previous verification records still count.
