# Rulf K0 Workbench

[Explore the building contracts](#7-explore-building-contracts) or follow two synthetic tasks from a rule to a result. The diagrams show how Rulf builds a layer and how a contract calls itself. The tasks show why a passing report can still require a decision.

The browser is read-only. It combines two clearly labelled sources. A recorded Studio installation supplies the building contracts and their evidence. The local host installs the examples, runs them in memory and checks the event replay before serving the page. All viewers share one simulated reader. No model account or API key is needed.

## Start locally

If you have the earlier Builders preview running, [stop its demo first](../DOCKER.md#prepare-docker-once).

Use a POSIX shell, `sha256sum` or `shasum`, and a local Docker engine running Linux containers on ARM64 or AMD64. Use the engine's built-in builder and Docker Compose v2 with `up --wait --wait-timeout`. The [Dockerfile](Dockerfile) uses the same pinned Python base as [Studio](../kit/README.md#start-a-session). Have that image available on the engine for its platform before starting. The sources include no image layers.

From the repository root, run

```sh
cd workbench && sh start.sh
```

Open **[127.0.0.1:7863](http://127.0.0.1:7863/)** once the health check passes. The script verifies the Workbench and Studio kit checksums and checks the local base image before building. It disables pulls and networking for the build commands. [Compose](compose.yaml) starts the local image with pulling disabled and publishes only the loopback port. Keep this shared demo on a trusted computer.

The following commands run from `workbench/`. Use the first two for troubleshooting and the last one when you finish.

```sh
docker compose -p rulf-dp1-workbench-c1 -f compose.yaml ps -a
docker compose -p rulf-dp1-workbench-c1 -f compose.yaml logs desk
docker compose -p rulf-dp1-workbench-c1 -f compose.yaml stop desk
```

Stopping discards the station. Run `sh start.sh` again to create fresh tasks. The screenshots show a local run of this preview. Use port **7863** for this release. IDs, times and card bindings will differ.

## Browse the contract tree

Start in [Contracts](http://127.0.0.1:7863/#contracts). Select a chevron to expand a folder. Select its name to read the protocol and its member list. Use **Find a contract or step** to search by name or path. On a phone, tap the contract selector above the diagram to open the tree.

| Group | Open a declaration | What it contains |
| --- | --- | --- |
| Kernel contracts | [kernel](http://127.0.0.1:7863/#contracts/kernel/protocol.json) | Studio installs `grow` and `create` under `kernel/update` and the reviews under `kernel/role` |
| External contracts | [workshop](http://127.0.0.1:7863/#contracts/workshop/protocol.json) · [dispatch](http://127.0.0.1:7863/#contracts/dispatch/protocol.json) | Installed packages including `expand`, `merge`, `update` and `launch` |
| Workspace | [user](http://127.0.0.1:7863/#contracts/user/protocol.json) | The recorded installation’s `entry` and `revise` |
| Demo examples | [hello](http://127.0.0.1:7863/#contracts/hello/protocol.json) · [clock_review](http://127.0.0.1:7863/#contracts/clock_review/protocol.json) | The two examples running in this demo station |

**Kernel** and **External** describe where a declaration lives. **Public** and **Private** describe visibility in the protocol. An appointment determines who may act. Selecting an address in the tree opens the declaration directly. To keep the path you followed through a call, use the diagram and its Step menu.

![Workshop protocol selected in the tree with subprotocols and their visibility](screens/11-tree.png)

## 1. Follow a rule

Open [Contracts → Demo examples → hello → welcome](http://127.0.0.1:7863/#contracts/hello/welcome.process.json). Under **Declared steps**, select **Greet** beside `say`. Read **Method · Python** and expand **Cases → simple_name**. That case expects `Hello, Ada!` for the name `Ada`. **Evidence** shows which source, method and cases the station checked.

![The Greet rule with text ports, four attached cases and its Python method](screens/01-rules.png)

## 2. Compare two tasks

Open [Tasks](http://127.0.0.1:7863/#tasks). **Running** includes tasks waiting for a handoff. **History** shows the completed task. The sidebar lists the two runs separately from **Assembled snapshots**.

![Task overview with a waiting task, a completed task and two sources of snapshots](screens/12-tasks.png)

In [Tasks → Welcome](http://127.0.0.1:7863/#tasks/welcome), expand **say**. The task supplied `Rulf`, returned `Hello, Rulf!` and ended at `done`.

Switch to [Clock review](http://127.0.0.1:7863/#tasks/clock). Expand each **check** row, then **sumup**. All three segments met the five-second limit. The report says `"passed": true`, yet **confirm** remains open.

![Clock review with three closed checks, a closed summary and an open confirmation step](screens/02-tasks.png)

### Inspect a snapshot

In [All snapshots](http://127.0.0.1:7863/#tasks/snapshots), compare the two sources.

- **Recorded Studio installation** has eight initial snapshot IDs. Open [grow](http://127.0.0.1:7863/#tasks/snapshots/grow) for the publication, process address and preset parameters. There is no task or member inventory for these snapshots in the recording.
- **Demo station** has two snapshots, each pinned by an actual task. Open [Clock review](http://127.0.0.1:7863/#tasks/snapshots/clock) and follow **Inspect refusal** for one of the six rejected reads. **Library source** opens the declaration separately. It cannot replace the refused read.

![Recorded grow installation snapshot and its preset parameters](screens/13-snapshot.png)

![Clock task snapshot with links to the task and individual member read results](screens/14-pinned.png)

## 3. Find the original request

Open [Words](http://127.0.0.1:7863/#words) and select **Clock review**, or use [View original words](http://127.0.0.1:7863/#words/clock). The final sentence asks the custodian to decide before anyone adopts the report. Open **Start record and word reference** and compare `word_refs` with **Original event record**. The ID and SHA-256 of the exact UTF-8 text match. The status `verified_at_start` records that check. Approval still requires a separate decision.

![The original request, speaker, recorder, text digest and confirmed requirement](screens/03-words.png)

## 4. Read the Supervisor card

Open [Supervisor → Preparation](http://127.0.0.1:7863/#supervisor/prepare). **Instruction from K0** shows the text on the registration card. Pick `words.record` or `assembly.create` under **Key**. These five keys describe owner operations and formats. Querying them changes nothing.

The workbench adds a note below the response. In this preview, the assembly guide omits the optional `parameters.members` field, and the format guide lists v2 declarations. The examples also use `rf-kernel/1`.

![Preparation with the words.record guide and the workbench note below it](screens/04-prepare.png)

## 5. Identify the open checkpoint

In [Supervisor → Clock review](http://127.0.0.1:7863/#supervisor/clock/task.checkpoint), read `task.checkpoint`. The step is `confirm` and its holder is the role `agent`. The response omits the full step inputs. Expand **Registration card** and compare its `binding` with the response. The card identifies the view. A separate appointment names the actor.

![The task registration and the checkpoint response showing confirm](screens/05-supervisor.png)

## 6. Inspect a refused read

Select `task.members`, then [task.member → clock_review/begin.rule.json](http://127.0.0.1:7863/#supervisor/clock/task.member/clock_review/begin.rule.json). K0 returns `snapshot_mismatch`. Expand **Owner comparison**. The source digest matches, but assembly expanded the definition. **Stop this read and keep the refusal.** The current library copy cannot establish what the task pinned.

Six of the seven Clock review members produce that refusal. For a separate successful read, select [clock_review/holders.rule.json](http://127.0.0.1:7863/#supervisor/clock/task.member/clock_review/holders.rule.json). Under `appointments → hand_back`, the entry ending in `#confirm` names `agent:custodian`. Return to **Task history** to see that adoption is still pending.

![Supervisor returning snapshot_mismatch with the owner's comparison available separately](screens/06-mismatch.png)

## 7. Explore building contracts

Open [Contracts](http://127.0.0.1:7863/#contracts). The diagram shows the installed process. Arrows show possible routes. Select a step to read the exact condition under **Routes**. Use the step menu to jump to an off-screen node. Scroll inside the canvas or use **−** and **+**. Click the percentage to reset the zoom.

**Where does a new layer come from?** The default Contracts link opens [grow → draw](http://127.0.0.1:7863/#builders/grow/draw). Selecting **grow** in the tree starts at its first step, **check_request**. Choose **draw** in the Step menu if needed. The blue label names a process call. Click **Open expand** or double-click the node. On a keyboard, focus the node, press Enter to select it and press Enter again to open the target.

![The grow process, its draw step and the button that opens expand](screens/07-grow.png)

**What would the builder write?** In [expand → plan](http://127.0.0.1:7863/#builders/grow/draw/expand/plan), the green label names a bound rule. Open **Full step meaning** to read the constraints. Click **Open plan** to inspect the rule and its Python method. Return to **Step**. A shield marks a review. Click **independent review** to open its process, then use the trail to go back.

![The plan step in expand with the rule address, review and return path to grow](screens/08-expand.png)

**What passed?** Open **Evidence → Process**. The process checks 17 cases. The bound step and rule each have their own verification event. Filter for `expanded_with_pending` and expand the case to read it. Switch to **Step** and **Rule** to compare their separate checks. **Verification record** gives the event's target, digests and recorded outcomes. **Installation & source** identifies the publication, interpreter and source manifests.

![The expand process evidence showing the 17 recorded outcomes and filter](screens/09-evidence.png)

**Why is grow listed twice?** Follow **grow / draw** back to the parent, select [descend](http://127.0.0.1:7863/#builders/grow/descend), then choose **Enter recursive call**. The inner process starts at `check_request`. Select `descend` again to see the same call inside that layer. Follow the caller link above the diagram or use browser Back. Each level opens only on request. This view traces the declaration without executing a task.

![An inner grow layer at descend and its parent grow call in the trail](screens/10-recursion.png)

**Try a different route.** In [merge → make](http://127.0.0.1:7863/#builders/merge/make) follow the call to `expand`. In [merge → apply](http://127.0.0.1:7863/#builders/merge/apply) open `update`. In [update → build](http://127.0.0.1:7863/#builders/update/build?view=rule-proof), search for `json_one_to_float` to see why `1` and `1.0` matter. The [builder guide](../BUILDERS.md) also covers `create`, `launch` and the two workspace entries.

### What the recording covers

The **Recorded Studio installation** label refers to a [read-only export](desk/builders.json) from a fresh install of the included Studio kit. Workbench checks its [digest](desk/builders.sha256) before serving it at [GET /api/builders](http://127.0.0.1:7863/api/builders). This is separate from the two temporary demo tasks, their event numbers and any Studio you start yourself.

- The 10 diagrams include six builders and two review processes from the catalog, plus two workspace entries created at installation. **Process** shows each installed declaration. The six builders and two workspace entries also have recorded initial snapshots.
- The 80 verified targets comprise 34 rules, 38 rule-bound steps and 8 processes. The 2,515 check executions include cases run again for bound steps. The 42 sets of cases contain 1,298 entries.
- A process result does not assign a separate pass to each call, human or agent step. The generated `entry` and `revise` processes have snapshots and no separate verification record. Viewing a member grants no authority to run or change it.

<details>
<summary>Recompute the installation record in a separate Docker container</summary>

From the repository root, after [preparing Docker](../DOCKER.md#prepare-docker-once), choose a new output path and run the following. The [collector](collect.py) checks the source manifests, installs the selected declarations in a fresh temporary station, checks the published members and recorded results against the attachments, and checks the snapshot entries. The process can take several minutes.

```sh
docker build --network none --pull=false -t rulf/k0:dp1-builder-audit kit
docker run --no-healthcheck --network none --read-only --pull never \
  --cap-drop ALL --security-opt no-new-privileges --cpus 1 --memory 1g --pids-limit 8 \
  --tmpfs /tmp:rw,nosuid,nodev,noexec,size=512m,mode=1777 \
  --entrypoint /usr/local/bin/python3 -i rulf/k0:dp1-builder-audit -IBS - \
  < workbench/collect.py > ../fresh-builders.json
```

Wait for a successful exit. Compare `installation.verified`, the selected member digests and individual results with the bundled record. Each run owns its publication and event history. Leave the packaged export unchanged.

</details>

## Read the demo tasks from code

With the workbench running, try the [standard-library reader](desk/probe.py) from `workbench/`.

```sh
docker compose -p rulf-dp1-workbench-c1 -f compose.yaml exec -T desk python3 -IBS /opt/desk/probe.py
```

The [demo HTTP adapter](desk/serve.py) exposes two Supervisor operations. Use JSON with `Content-Type: application/json`. The adapter listens on port 8080 inside the container. Host clients use [127.0.0.1:7863](http://127.0.0.1:7863/).

1. Get the assigned task IDs from `GET /api/tasks`. Send `{}` for preparation or an object with the single field `task` containing an assigned ID to `POST /api/supervisor/register`.
2. Send the unchanged `card` and a listed `key` to `POST /api/supervisor/describe`. Only `task.member` needs a `path`. Copy it exactly from `task.members`.
3. Check the returned key and binding before using the value. Register again after task progress. Stop on denied or mismatched reads.

[The demo owner](desk/desk.py) binds a simulated peer to both examples. Keep real credentials, owner calls and task writes outside the reader. This service provides no per-viewer authentication.

## Create a rule in Studio

[Authoring Studio](../kit/README.md) runs a separate command-line station. Follow [Your first handoff](../kit/FIRST-HANDOFF.md) to create a rule and have the proposal reviewed. Use [Supervisor commands](../kit/SUPERVISOR.md) with the new station's receipts. Workbench task IDs and cards have no authority there.

### Find your own contract

The [Workspace](http://127.0.0.1:7863/#contracts/user/protocol.json) in this shared demonstration stays fixed. Your private Studio keeps your own contracts. From the running Studio kit directory, the operator relays these commands for an assigned agent role. The example uses `author`. Replace `PATH` with the exact member address and set `C` to the task ID on the carrier receipt for the draft command.

```sh
sh rulf author supervisor catalog
sh rulf author supervisor read PATH
sh rulf author supervisor read PATH "$C"
```

The first read shows the current publication and can return `null` before a new member is published. The second shows the candidate. A particular run may have pinned an earlier version. Before stopping Studio, have its owner [export the records](../kit/README.md#save-records-before-stopping). Open the matching `view-…/index.html` locally for playback. Keep that export private.

[Repository guide](../README.md) · [K0 source](../kit/package/README.md) · [Apache License 2.0](../LICENSE)
