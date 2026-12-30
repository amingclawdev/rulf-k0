# Your first handoff in Rulf Studio

Start with the [Studio setup](README.md#start-a-session) and [set WORK](README.md#keep-your-files-outside-the-checkout). Stay in the directory containing `rulf` and `request-template.json` in one shell. The owner keeps Docker access and relays each participant's instructions. Practicing all roles alone cannot establish independent review. See [Supervisor](SUPERVISOR.md) for the read-only keys.

**All receipt fragments below are fictional and abbreviated.** Replace every `DEMO-…` value with the full string from your own receipt. Run one command at a time. If a command fails or gives no receipt, stop and check `sh rulf owner receipt` before doing anything else. A write may already have committed.

## 1. Open an editable copy

Prepare `"$WORK/request.json"` from the [template](request-template.json) using [Your first request](README.md#your-first-request). Wait to submit it until you have C. For a numeric limit, specify the units and what happens exactly at the boundary. The owner records the complete requirement once under `first`. Skip the first command if already recorded.

```sh
sh rulf owner record first 'REPLACE WITH YOUR COMPLETE REQUIREMENT'
sh rulf author supervisor words
sh rulf author supervisor catalog
sh rulf author carrier 'First rule'
```

The carrier receipt identifies the editable copy and its current version.

```json
{"task":"DEMO-CARRIER","head":"DEMO-HEAD"}
```

Copy `task` into C and `head` into H. Keep the quotes. Use `head` even when `base` looks identical.

```sh
C='DEMO-CARRIER'
H='DEMO-HEAD'
sh rulf author run user/entry.process.json first "$C" - < "$WORK/request.json"
```

## 2. Identify the open checkpoint

The run has its own ID. This example pauses for review of a plan.

```json
{
  "id": "DEMO-RUN",
  "carrier": "DEMO-CARRIER",
  "checkpoint": {"id": "DEMO-CHECKPOINT", "step": "plan", "holder": "agent"}
}
```

Copy the outer `id` into T and `checkpoint.id` into CP. If `checkpoint` is null, inspect the run and its outcome. There is nothing to hand back.

```sh
T='DEMO-RUN'
CP='DEMO-CHECKPOINT'
sh rulf author supervisor appointments
sh rulf author supervisor issued "$T"
```

The issued receipt describes **one checkpoint**. Its outer `id` must now match CP.

```json
{
  "task_id": "DEMO-RUN", "id": "DEMO-CHECKPOINT", "state": "open",
  "inputs": {"step": "plan", "at": "after", "wrapper": "independent_review"},
  "seen": {"carrier": "DEMO-CARRIER", "head": "DEMO-HEAD"}
}
```

Match `task_id` to T, `seen.carrier` to C and `seen.head` to H. The [appointments](builders/manual/APPOINTMENTS.md#who-may-act) assign this wrapper to the reviewer. The word `agent` alone grants no permission. If the actual assignment differs, follow the [operator guide](builders/manual/START.md#commands) for that checkpoint.

## 3. Return the reviewer's own decision

The reviewer checks the open checkpoint against the recorded requirement, permitted paths and existing declaration.

```sh
sh rulf reviewer supervisor issued "$T"
sh rulf reviewer supervisor words
sh rulf reviewer supervisor read user/protocol.json
```

For this plan, inspect `inputs.outputs.findings` and every path and file in `inputs.outputs.plan.writes`. Check the boundary, wiring and preservation of existing members. These are proposed edits.

Have the reviewer supply a nonempty reason in `"$WORK/reason.txt"` and a JSON object in `"$WORK/decision.json"` with the single key `decision` and their chosen string, `accept` or `return`. Confirm the same checkpoint is still open. Relay the two files once.

```sh
reason=$(cat "$WORK/reason.txt") && test -n "$reason" && \
  sh rulf reviewer hand "$T" "$CP" "$reason" - < "$WORK/decision.json"
```

## 4. Follow the next receipt and save

Run `sh rulf author inspect "$T"` for the next checkpoint and `sh rulf author inspect "$C"` for the current head. Replace CP for each new checkpoint and H after every candidate change. Read `issued` again before acting.

If the scribe receives `write`, check `inputs.plan.writes` and match `inputs.read_at` to H. Keep that CP while writing items from index 0, using each returned head for the next item. The scribe hands back only after checking all writes. The final reviewer checks the actual candidate files with `sh rulf reviewer supervisor read PATH "$C"` for each issued path.

Follow [Work in two publications](builders/manual/START.md#work-in-two-publications) to check the outcome, publish declarations, verify on a fresh carrier and publish the executable version. Keep the business run ID for comparison after a change.

Before stopping, [export and copy the records](README.md#save-records-before-stopping). Check `audit.ok` is true, `audit.differences` is empty and the copied playback opens. Stopping discards the station. The export preserves evidence only.
