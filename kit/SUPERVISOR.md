# Read a K0 task with Supervisor

Run these commands from the Studio kit directory containing `rulf`. The local operator relays commands for the assigned role and keeps Docker access. These examples use `author`. Use your own assigned port throughout.

## Get a preparation card

```sh
sh rulf author supervisor
sh rulf author supervisor guide
sh rulf author supervisor appointments
sh rulf author supervisor words
sh rulf author supervisor catalog
sh rulf author supervisor format
```

The first reply contains `instruction`, `local_keys` and a `native` card. Read `native.instruction` and use `native.keys` for its current `mode`. In `prepare`, `task` and `snapshot` are null. All Supervisor queries are read-only. For example, `sh rulf author supervisor words.record` describes recording. The local `words` command reads confirmed orders.

| Preparation key | What it describes |
| --- | --- |
| `words.record` | Record fields, authority and the digest of the exact text |
| `assembly.create` | Assembly and start arguments, holders and review placement |
| `schema.requirement` | Requirement, acceptance criteria, cited words and confirmation |
| `schema.contract` | Declaration fields, port types and dependency bindings |
| `library.lookup` | Owner calls for publication, library and snapshot lookup |

Only agent roles have Supervisor ports. The owner and publisher use their own commands. The independent case author can read preparation material and declarations, but cannot register for runs or use `tasks`, `issued` or `result`. The displayed local key list is shared across agents. A listed command grants no permission.

## Read an assigned run

Set `T` to the run receipt’s `id`. Keep the carrier’s `task` ID (`C`) separate. See [First handoff](FIRST-HANDOFF.md).

```sh
sh rulf author supervisor register "$T"
sh rulf author supervisor task.requirement "$T"
sh rulf author supervisor task.checkpoint "$T"
sh rulf author supervisor task.members "$T"
```

Check `native.mode=execute`, `actor`, `task`, `publication` and `snapshot` against the assignment and run receipt. The card also identifies `model`, `version`, `instance`, `session`, `primary`, `assignment` and `binding`. Neither primary status nor a digest grants authority to decide, write or hand back.

- `task.requirement` returns `recorded`, `record` and `word_ref_status`. Only explicit `word_refs` support `verified_at_start`. Free text in `cited_words` alone gives no such assurance.
- `task.checkpoint` reports `id`, `holder`, `step`, `issued_seq`, `frame`, `execution` and any `task_requirements`. A null result calls for `sh rulf author inspect "$T"`. A wait with `holder=branches` and `id=null` cannot be handed back. Ask the operator for the actual branch assignment.
- `task.members` lists files pinned for this run. Copy one exact returned path into `P`, without adding a step suffix. Run `sh rulf author supervisor task.member "$T" "$P"`. Check `path` and retain the subtree `digest`. The returned `definition` contains the entire file. Read `definition.definition.meaning` for a rule and `definition.steps` for a process.

For an assigned checkpoint, use `sh rulf author supervisor issued "$T"`. Match its ID and issue sequence, check the appointment, then inspect `inputs` and any `seen` or `redo`. Use `sh rulf author supervisor result "$T"` for step outcomes. Hand-back is a separate authorized command.

Studio registers afresh for each native query and prints only its value. A direct Python reader takes the complete, unchanged card in `describe(card, key)`, adding `path=P` only for `task.member`. Check the returned `key` and `binding` before using `value`. After progress or `stale_registration`, register again and recheck the current issue. For `unknown_key`, `bad_arguments` or `not_a_member`, check the mode, arguments and exact path against that run.

## Respect version boundaries

- `supervisor read PATH` reads the current publication. Adding `"$C"` reads the candidate. `supervisor snapshots` lists installation presets. None proves which file the run pinned.
- `schema.contract` lists `rf-protocol/2`, `rf-process/2` and `rf-rule/2`. Studio also uses `rf-kernel/1` rules and processes. Preserve each file’s format and the V2 protocol’s `requires` bindings. Only V2 declarations accept top-level `word_refs`.
- `assembly.create` omits `parameters.members`. The owner supplies entry members of `kind=parameter` there at assembly time. Never repeat them in start inputs. Studio uses its configured presets.

**Stop on `snapshot_mismatch`.** K0 checks the publication tree, the source subtree digest and the decoded file against the assembled definition. Expanding member variables into ports or omitting `parallel: null` can change that comparison even for a listed path. Never substitute `read`, another publication or an edited file. Preserve the card, command, exact path, error, tip and exit status for the operator. Studio excludes Supervisor requests from command receipts. Also stop on `access_denied`, `missing_member`, missing evidence or an unknown result.
