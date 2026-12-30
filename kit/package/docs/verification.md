# Check the incremental run

After running the incremental verification demo, open a shell in the package
root. Replace `/path/to/result` with the output directory containing both
`full/` and `incremental/`. The checker reads three JSON files. It uses the
Python standard library and does not import K0, execute the example methods
or open a station.

```sh
RESULT=/path/to/result
python3 -IBS tools/check_results.py \
    examples/incremental-verification/packets.json \
    "$RESULT/full/outputs.json" \
    "$RESULT/incremental/outputs.json"
```

Check the package manifest separately to establish which fixture you used.
This command derives its counts from the supplied inputs and traces. An
edited fixture is a different experiment.

## What to look for

| Quantity | Packaged experiment | Interpretation |
| --- | ---: | --- |
| Rounds | 20 | Both tasks see the same ordered observations. |
| Full checks | 60 | Three segments per round, with every adoption held. |
| Incremental checks | 17 | Actual closed `check` steps in the incremental task. |
| Reused | 43 | Segments whose records match the last adopted observations. |
| Matched | 20 | Both reports agree with an independent scan in every round. |
| Passed | 9 | Nine batches met the reporting criteria. |
| Adopted | 7 | Seven batches became the incremental task's new baseline. |

A match includes agreement on **failures**. To see why, find the `sumup`
outputs for rounds 2 and 3. The limit drops from 5 to 3 seconds. The same
5-second observation for `west` now exceeds the limit. The incremental task
reuses all three measurements and recalculates the verdict. A duration equal
to the limit passes.

Round 4 passes but the custodian holds the result. Round 7 passes but the
vote carries the previous report's ticket. Neither replaces the adopted
baseline. Rounds 5 and 8 therefore each require another segment check.

## How the checker works

1. Scan the raw request and reply pairs for every segment in every round.
   Check line numbers, field types, counts, and the closing record. Compute
   the peak reply duration of each valid segment. Read the report limit
   separately from the segment data.
2. Derive the required checks by comparing each segment directly with its
   counterpart in the latest adopted input, including the environment
   label. The plan is fixed within each task. Both tasks start empty.
3. Follow the actual closed steps in order. Reconstruct the pending work,
   measured slots and adopted state. Compare the K0 value references with
   the SHA-256 Git blob IDs of those reconstructed values. Check the report
   digest, vote, ticket, branch, adoption and final task outputs.
4. Compare the round, evidence digest, limit, input validity, invalid and late
   segment lists and pass flag. The reuse lists, base and adoption history
   can legitimately differ between the two tasks.

The checker exits with an error on disagreement. For a quick negative
control, swap the last two arguments above. The packaged experiment must
fail that check because the votes for the two modes differ.

## Scope of the evidence

The clock records and both roles' responses are synthetic. The replayable
unit here is one task under one fixed verifier snapshot. Each round still
reads all segments. The counts measure segment checks only. They do not
measure elapsed time, model calls, or savings on other workloads.

This check establishes consistency of the supplied exports with the supplied
packets. It cannot authenticate their origin, verify a human identity, or
establish that an exported member remains retrievable from storage. Runtime
execution and event replay are separate checks. Nothing here authorizes
carrying the accepted state into a new task.
