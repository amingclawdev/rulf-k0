# Build a contract on your own K0 station

Run commands in the extracted kit directory. **Keep Docker with the local operator.** The operator starts the isolated studio and relays one command at a time to the named role. Never give a model the Docker socket. The studio does not download models, send prompts or call paid services. Give a new agent its business assignment and the connection command `sh rulf ROLE supervisor`. The owner and publisher have separate commands and no Supervisor port.

## Read your Supervisor card before acting

The operator can read this guide to you. In Studio the role name follows `sh rulf`. A role-specific port may already supply that prefix. Use only the role assigned to you. The `native` card comes from K0. The local keys, this guide and the transport belong to Studio. A key provides information, never authority.

- On the preparation card, read `schema.contract` together with `supervisor format`. The summary lists V2. The installed library also contains `rf-kernel/1` processes, rules and protocols. Respect the file format at the actual address. Preserve declared dependencies.
- The assembly summary omits `parameters.members`. A station owner can supply an entry process’s declared parameter members at assembly. A business input belongs to the start command. Studio uses its installed presets. Never duplicate fixed member parameters in inputs.
- On a run, use `supervisor register T`, `supervisor task.members T`, then `supervisor task.member T PATH`. Match the task and snapshot. After progress, read the current checkpoint again. `supervisor issued T` shows the full issued work, including inputs. Read the appointments to identify the holder for that specific step. The generic label `agent` cannot identify who should answer.
- Stop on `snapshot_mismatch`. A listed member may have been transformed during assembly. Preserve the refusal and the card. Reading today’s library or the candidate cannot prove a pinned definition. A failed read gives no permission to retry a write.
- Check command receipts as the owner after an error. A scribe or case author cannot read them. An unknown result stays unresolved until checked. Keep the exact Supervisor response separately because Supervisor queries do not enter the command history.

## Open your first order

1. Run `sh rulf start` and wait for “Studio ready”. The kernel checks the installed authoring library and assembles local snapshots with this station's appointments. Follow progress with `sh rulf logs` from a second terminal. Restarting a stopped container creates a **blank session**. Starting an already running one keeps its session.
2. The operator enters the exact requirement with `sh rulf owner record first 'YOUR COMPLETE REQUIREMENT'`. Use a new simple ID for a later change and include the complete amended requirement. These local exercise records are the owner's confirmation. Use no confidential information.
3. From `sh rulf author supervisor`, read `sh rulf author supervisor words`, then `sh rulf author supervisor appointments` for names and `sh rulf author supervisor format` for file and payload syntax. Use `supervisor read PATH` for a published declaration. The local guide is available as `supervisor guide`. Native keys are listed in the returned card. For a run use `supervisor register TASK`, then `supervisor task.member TASK PATH` or another listed key. A fresh registration is obtained for each request.
4. See [Reading a receipt](#reading-a-receipt) for the IDs and actual command forms. The studio's first workspace is sized for one rule and one process with one system step. Use the exact commissioned IDs in `supervisor catalog`, choose the semantics and port names yourself. Keep the process independent of a specific version of the rule. New installations can change names in the local appointment profile before packing.

## Commands

Prefix each action below with `sh rulf ROLE`. Uppercase words are placeholders. Use a single shell-quoted JSON object for JSON. A final argument of `-` reads the entire last argument from standard input, including newlines. A document can be supplied as `... - < /path/to/file`. Use the private working directory set in the Studio README. If WORK is unset, create a directory outside the checkout and set WORK to its absolute path before using file redirection. Keep role requests separate. Do not run the next role on someone else's behalf.

| Role | Action | What it does |
| --- | --- | --- |
| author | `carrier 'short label'` | Opens an editable branch. Keep its returned task ID as C and its current head H. |
| author | `run PATH WORD C JSON` | Starts a separate run T using the active original WORD (its ID), the assembled entry and the carrier C. Build via `user/entry.process.json` with inputs `{"request":...}`. Change via `user/revise.process.json` with `{"change":{"path":"...","content":...}}`. The change supplies the complete new member. |
| operator or agent | `inspect T` or `inspect C` | Reads the live state. The case role can inspect only carriers. Every change to C can advance its head. Never reuse its old H. |
| assigned agent | `supervisor issued T` | Reads the open checkpoint including delivered inputs and review evidence. Use the full checkpoint ID as CP. See `supervisor result T` for step results, `supervisor read PATH C` for the candidate file. |
| reviewer | `hand T CP 'reason' '{"decision":"accept"}'` | Judge only the actual covered work. To return it use `{"decision":"return"}`. The reason is separately retained in the local receipt. |
| analyst | `hand T CP 'reason' JSON` | Answer an issued assessment in the declared output form. Inspect the issued inputs and the step definition. |
| scribe | `write T CP N H` | Writes one exact proposed item, in order, starting at N=0. Use the returned head for the next item. After checking all receipts, use `hand T CP 'reason' '{}'`. |
| publisher | `publish C H` | Advances this local library at the exact head. Never sends anything outside Docker. |
| author | `method PATH -` | Supplies the rule's Python source on stdin, with one final LF. |
| cases | `cases PATH JSON` | Supplies a suite independently for each file. Use the rule requirements and the published wiring. Do not consult the method or its outputs. |
| cases | `attach C PATH H` | Attaches the staged method and suite for the rule, or just the suite for the process. |
| analyst | `verify C PATH H` | Executes one node's cases and returns the results, current verification status and head. |
| author | `run PATH WORD none JSON` | Runs the new published, verified process on the supplied inputs. |
| author | `audit` | Asks K0 to replay the station and check the log. |
| owner | `export` | Runs the audit and saves a fresh `view-…/index.html` and `evidence.json` under /tmp/records. |

## Work in two publications

**Declaration first.** Choose an entry and open a new carrier for each order. Hand the actual run and checkpoint IDs to the appointed holders. For the draft review, compare each proposed file with the requirement, the exact granted addresses and the previous definitions. Only append the requested new members to the protocol. Preserve existing names, entries, pins and appointments. Refuse stray edits. For the final review inspect actual writes, not only the outer exit. Publish the reviewed carrier only after the requested work succeeded and no steps remain unresolved. The declaration is now available for inspection. It still needs verification.

**Executable second.** Get the author and independent case author to submit their artifacts under this publication. Use a fresh carrier. Attach the rule, verify the rule, verify its bound step (`process-path#step-id`), then attach and verify the process. After each call use the latest H. Verify that all three count with `supervisor check C` and check every result before the publisher acts. Inspect published status via `supervisor check`, then run the new process. Repeat both phases for a rule change, retaining the first task ID. Read its result again and compare the verification records before and after.

**On a stop** inspect the open checkpoint, the carrier and `receipt`. A command that reported a problem may have committed work. Never assume it is safe to repeat. Do not bypass a refusal, edit the database or self-approve. A host or operator decision is needed if the contract cannot continue.

## Read the run

Use `sh rulf owner export`, then copy the records from the still-running container using the command in the top-level Studio README. Open the exported view's `index.html` locally. Playback steps through recorded evidence. Only the kernel audit command performs replay. The view includes the installation summary and omits installation event bodies. Keep the private export before stopping the studio. This preview uses a temporary in-memory station, with no reload of credentials, grants or user tasks from another session.

## Reading a receipt

On the default profile, `supervisor catalog` gives workspace `user` and a slot with the IDs `limit`, `check` and `evaluate`. In a new request set parent to the workspace. Use the first ID in the rule definition, the second in the process definition and the third for its single step. The step's rule path is `user/limit.rule.json`. A process input reference begins with `check.inputs.`. Choose your own input and output fields, write their meaning, and set public visibility deliberately. This entry invokes expansion for you. Do not supply the library, read head, grow answers or an update when creating a new member.

- The carrier reply has `task` (C) and `head` (H). The author submits `sh rulf author run user/entry.process.json first "$C" - < "$WORK/request.json"`. The file starts at the outer object with one key, `request`.
- The run receipt gives `id` (T), and when paused, `checkpoint.id` (CP), `step` and `holder`. Match the issued step to the exact assignment in the appointment rule. A generic agent holder alone never grants permission. Consult `sh rulf author supervisor issued "$T"` and hand the ID to the corresponding independent operator. A write contains the actual ordered list under inputs. For each item, check the path, use the current head and keep the response. A hand-back may issue another checkpoint. Refresh via `sh rulf author inspect "$T"`. On an error ask the owner to inspect `sh rulf owner receipt` before doing anything else.
- For creation, require an ended run, successful expanded outcome, no unresolved steps, positive final review and correct candidate contents. For an edit require the written outcome instead. Publish only that reviewed head. Start a different carrier for the verification phase.
- Check these three targets in order with `sh rulf analyst verify "$C" "$PATH_TO_NODE" "$H"` after attaching each file. Use `user/limit.rule.json`, `user/check.process.json#evaluate` and `user/check.process.json`. The step shares the rule's method and cases and needs no separate attachment. Look for true verification.counts and passing results. After publication, read the three counts again.
- Save the business run ID separately. For a change record a new WORD, open a new carrier and revise the published member. Read the post-edit counts and old business run before the fresh attachments. After re-verification and publication, run the same input and read the old business run again.
- Require audit.ok true and an empty differences array. See [Save records before stopping](../../README.md#save-records-before-stopping). A solo practice switching roles does not demonstrate reviewer independence.
