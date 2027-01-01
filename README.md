# Rulf K0 · Developer Preview 1

[Rulf website](https://rulf.dev/) · [Pen Lab](https://github.com/amingclawdev/rulf-pen) · [Dana case and data](https://github.com/amingclawdev/rulf-dana/tree/main) · [Roadmap](https://rulf.dev/#roadmap)

Rulf K0 is a Python reference implementation of a draft protocol for checking work as requirements change. A process names its steps. A step can call another process or use a rule. K0 records which versions ran and why earlier checks still count or need repeating.

[Take the Workbench tour](workbench/README.md#1-follow-a-rule) · [Start with Docker](DOCKER.md) · [Explore the building contracts](BUILDERS.md)

**Start with three views.** [Contracts](workbench/README.md#browse-the-contract-tree) shows the kernel, external packages, workspace and demos. [Tasks](workbench/README.md#inspect-a-snapshot) separates the snapshot a task started with from the run itself. [Words](workbench/README.md#3-find-the-original-request) takes you back to the original request. To inspect something you created, use [your own Studio](workbench/README.md#find-your-own-contract).

| [Browse the contract tree](workbench/README.md#browse-the-contract-tree) | [Follow a call in `grow`](workbench/README.md#7-explore-building-contracts) |
| --- | --- |
| [![Contracts tree showing grow under kernel and expand under the external workshop protocol](workbench/screens/11-tree.png)](workbench/screens/11-tree.png) | [![The draw step in grow calls expand. The evidence panel shows 46 passing cases for the process.](workbench/screens/07-grow.png)](workbench/screens/07-grow.png) |

**Try it in Workbench.** Open **Contracts**, select `kernel → update → grow`, choose `draw` in the **Step** menu and click **Open expand**. Under **Evidence**, inspect the cases behind the process check. Return to `grow` and select `descend` to [follow a recursive call](BUILDERS.md#follow-a-recursive-call-in-workbench). The diagrams show a recorded installation of the included Studio kit.

**What makes a greeting correct?** The [rule](kit/package/examples/hello-rulf/definitions/hello/greet.rule.json) says to preserve every character of the name. Would you trim a space before a name? Compare the [Python method](kit/package/examples/hello-rulf/methods/greet.py) with the `preserve_spaces` example in the [four cases](kit/package/examples/hello-rulf/cases/hello/greet.rule.json).

[![K0 Workbench showing the Greet rule, its text input and output, its Python method and four attached cases](workbench/screens/01-rules.png)](workbench/README.md#1-follow-a-rule)

[Follow a rule](workbench/README.md#1-follow-a-rule) · [Compare tasks](workbench/README.md#2-compare-two-tasks) · [Find the original request](workbench/README.md#3-find-the-original-request) · [Read a Supervisor card](workbench/README.md#4-read-the-supervisor-card)

The second example asks a different question. All three timing checks passed. **Why is the report still waiting?** Follow the original request to find who can accept it.

## Start here

- **Browse** · [Launch Workbench](DOCKER.md#start-workbench) from a [complete checkout](DOCKER.md#get-a-complete-copy). The browser shows 10 recorded process diagrams and two local read-only tasks.
- **Build** · Explore [grow](BUILDERS.md#grow), [expand](BUILDERS.md#expand), [update](BUILDERS.md#update) and [merge](BUILDERS.md#merge) in [Workbench](workbench/README.md#7-explore-building-contracts). Use [Studio](DOCKER.md#inspect-building-contracts) to check your local snapshots before authoring.
- **Read the theory** · [Rule First: The Architecture](docs/theory/RULE-FIRST-ARCHITECTURE.md) explains what governs a change. [Convergence Form: Necessary Conditions](docs/theory/CONVERGENCE-FORM.md) asks when revision ends and what it costs. Both essays include notes on the current preview.
- **Follow the examples** · Trace a proposed edit through [the recursive architecture](docs/ARCHITECTURE.md), then [change a deadline](docs/CONVERGENCE-FORM.md) and decide which results to check again.
- **Reproduce** · [Run the three examples](#run-the-three-examples) to compare incremental and full verification.

[Protocol draft](kit/package/docs/PROTOCOL.md) · [Project roadmap](kit/package/docs/ROADMAP.md) · [Apache-2.0](LICENSE) · [Scope and sources](NOTICE.md)

## Run the three examples

Start at the repository root in a clean checkout. Use a POSIX host with CPython 3.11 or later, SQLite JSON functions, Python's `resource` module, subprocesses and writable temporary storage. The examples use the standard library and synthetic inputs. They run offline without Docker or a model account.

```sh
python3.11 -IBS kit/package/rulf check && \
  python3.11 -IBS kit/package/rulf demo all --out ../rulf-results
```

Use a fresh output directory each time. Look for `../rulf-results/completed.json` when the run finishes. The [source preview](kit/package/README.md) was tested on one Apple Silicon Mac with CPython 3.11.15 and 3.14.6, both using SQLite 3.53.2.

| Example | Open under `../rulf-results/` | What to check |
| --- | --- | --- |
| [Greeting](kit/package/examples/hello-rulf/README.md) | `hello-rulf/hello.json` | Follow `Hello, Rulf!` from the rule through the step to the process output. |
| [Rule change](kit/package/examples/rule-change/README.md) | `rule-change/rule-change.json` | A 4,000 ms observation passes a 5,000 ms limit and fails a 3,000 ms limit. Read `after_rule_edit` to see why three checks lost their status. |
| [Incremental verification](kit/package/examples/incremental-verification/README.md) | `incremental-verification/rounds.csv` | Compare rounds 2 and 3. The verifier reuses the measurements and computes a new verdict when the deadline changes. |

Across 20 recorded rounds, all verdicts matched. The full run made 60 segment checks and the incremental run made 17. Both read every input. These counts measure segment checks alone.

Recompute the totals from the input and both traces without loading K0. The [verification guide](kit/package/docs/verification.md) includes a negative control.

```sh
RESULT=../rulf-results/incremental-verification
python3.11 -IBS kit/package/tools/check_results.py \
  kit/package/examples/incremental-verification/packets.json \
  "$RESULT/full/outputs.json" "$RESULT/incremental/outputs.json"
```

## Build and revise a rule locally

[First handoff with sample receipts](kit/FIRST-HANDOFF.md) · [Supervisor cards and commands](kit/SUPERVISOR.md)

Follow [Prepare Docker once](DOCKER.md#prepare-docker-once). From the repository root, start a separate command-line station with the [Studio kit](kit/README.md).

```sh
cd kit && sh rulf start && sh rulf author supervisor
```

Follow the [operator guide](kit/builders/manual/START.md) with a copy of the [request template](kit/request-template.json). The default [appointments](kit/builders/manual/APPOINTMENTS.md) cover one rule, one process and one bound step.

1. The owner records the requirement. The author uses `user/entry.process.json` to create the members or `user/revise.process.json` to change one.
2. A reviewer checks the proposal before the scribe writes, then reviews the actual changes. The publisher adds the approved declarations to the local library.
3. Separate authors supply the method and cases. Verify the rule, step and process in order. Publish the verified version locally before running it.

Keep Docker access with the trusted owner, who can assume every role. Role IDs alone cannot demonstrate independent review. [Export and copy the records](kit/README.md#save-records-before-stopping) before stopping. The station is temporary. The export preserves selected evidence and the kernel's replay report.

## Preview limits

The native Supervisor is read-only. Studio supplements its schema and assembly summaries through `supervisor guide`. See [Supervisor](kit/SUPERVISOR.md) for versions, `parameters.members` and task access. In the clock example, `task.member` can return `snapshot_mismatch` when assembly changes a definition. Stop and keep the refusal for review. A current library copy cannot establish what that task ran.

The [Dana case](https://github.com/amingclawdev/rulf-dana/tree/main) uses a separate set of scripts and a human-led revision of review instructions. Its model scores do not measure K0.

## Verify a download and report an issue

**K0 DP1 Contracts 1 · RC 2** includes the contract tree and the recorded Studio installation. Download the [source ZIP](https://github.com/amingclawdev/rulf-k0/releases/download/v0.1.0-dp1.contracts.1-rc.2/rulf-k0-dp1-contracts.1-rc.2.zip) and its [SHA-256 file](https://github.com/amingclawdev/rulf-k0/releases/download/v0.1.0-dp1.contracts.1-rc.2/rulf-k0-dp1-contracts.1-rc.2.zip.sha256). Follow the [verification steps](DOCKER.md#get-a-complete-copy) before starting Workbench. GitHub’s automatic source archives have different packaging.

The Studio kit and kernel match the [Pen Lab companion release](https://github.com/amingclawdev/rulf-pen/releases/tag/v0.6.1-preview.2). Keep its original K0 archive for reproducing that experiment. The source snapshot, the preview distribution and any local station each have their own identity.

If you need help, [open a minimal issue](https://github.com/amingclawdev/rulf-k0/issues) with the release version, OS, Python or Docker version and the first failed command. Use synthetic inputs. Keep role receipts, prompts, original orders and exports private. Do not attach a full session.
