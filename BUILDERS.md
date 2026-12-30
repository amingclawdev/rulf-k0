# How Studio builds contracts

[Start Workbench](DOCKER.md#start-workbench) · [Illustrated tour](workbench/README.md) · [Start Studio](DOCKER.md#inspect-building-contracts) · [First handoff](kit/FIRST-HANDOFF.md)

**How can a process call itself?** When a step needs a smaller process, `grow` can call itself to build that part first. [Start Workbench](DOCKER.md#start-workbench) and open [Contracts](http://127.0.0.1:7863/#contracts) to follow the calls. Browsing a diagram runs no steps.

## Find a contract

In the [contract tree](workbench/screens/11-tree.png), use the arrows to expand a protocol or reveal a process’s numbered steps. Select a name to open it, or search for a step such as `descend`.

| Section | What to open |
| --- | --- |
| Kernel contracts | [kernel → update](http://127.0.0.1:7863/#contracts/kernel/update/protocol.json) contains `grow` and `create`. The review processes are under `kernel → role`. |
| External contracts | [workshop](http://127.0.0.1:7863/#contracts/workshop/protocol.json) contains `layers → api → expand`, `revisions → update` and `merging → merge`. [dispatch](http://127.0.0.1:7863/#contracts/dispatch/protocol.json) contains `launch`. |
| Workspace | [user](http://127.0.0.1:7863/#contracts/user/protocol.json) contains the preinstalled `entry` and `revise` processes. Your own work stays in your Studio session. |
| Demo examples | [hello](http://127.0.0.1:7863/#contracts/hello/protocol.json) and [clock_review](http://127.0.0.1:7863/#contracts/clock_review/protocol.json) belong to the local demo station. |

The first three sections show a **Recorded Studio installation**. [Tasks → All snapshots](http://127.0.0.1:7863/#tasks/snapshots) lists its eight initial snapshot IDs alongside two snapshots pinned by local demo tasks. Open [Grow](http://127.0.0.1:7863/#tasks/snapshots/grow) for the publication and preset parameters. Only the demo snapshots, such as [Clock review](http://127.0.0.1:7863/#tasks/snapshots/clock), include task links and member lists.

## Follow a recursive call in Workbench

[![The grow process in Workbench with the draw step selected and its call to expand](workbench/screens/07-grow.png)](workbench/README.md)

1. **Follow the first call.** [Contracts](http://127.0.0.1:7863/#contracts) opens at `grow → draw`. If you opened `grow` from the tree, choose [`draw`](http://127.0.0.1:7863/#contracts/kernel/update/grow.process.json/draw) in the **Step** menu. Choose **Open expand** to see [`expand` → `plan`](http://127.0.0.1:7863/#builders/grow/draw/expand/plan). Select **grow / draw** above the diagram to return.
2. **Follow the recursive call.** In the **Step** menu choose [`descend`](http://127.0.0.1:7863/#builders/grow/descend), then **Enter recursive call**. The [inner `grow`](http://127.0.0.1:7863/#builders/grow/descend/grow/check_request) starts at `check_request`. The trail keeps **grow / descend** as the caller. Select it to return to the outer layer.
3. **Find the stopping point.** Open [Process](http://127.0.0.1:7863/#builders/grow/descend?view=contract) to see the entry, exits and installed declaration. Select [`pick`](http://127.0.0.1:7863/#builders/grow/pick) and read **Routes**. When no step is pending, `status.none` leads to `exit:grown`.
4. **Check one result.** Open [Evidence → Process](http://127.0.0.1:7863/#builders/grow/pick?view=evidence) and filter the 46 cases for `descend_refused_own_layer`. The check passes because the process refused to reopen its own active layer. Expand **Verification record** to see which version was checked.

**Verified** applies to the named process, rule or step and the cases checked at installation. The **Evidence** tab opens the process record. A call such as `draw` has no separate step record. For a step bound to a rule, compare [`check_request` step evidence](http://127.0.0.1:7863/#builders/grow/check_request?view=step-proof) with the [rule and its Python method](http://127.0.0.1:7863/#builders/grow/check_request?view=rule) and [rule evidence](http://127.0.0.1:7863/#builders/grow/check_request?view=rule-proof). A passing check grants no permission to edit or publish.

## Choose a Studio entry

To try your own request, [start Studio](DOCKER.md#inspect-building-contracts). In the sample workspace, ask for a rule and a process that uses it.

| Your goal | Entry for the sample workspace | What it calls |
| --- | --- | --- |
| Add one layer | `user/entry.process.json` | [launch](#launch) calls [expand](#expand) |
| Revise an existing member | `user/revise.process.json` | [update](#update) |

The [workspace setup](kit/builders/host/profile.py) prepares these two entries and the six contracts below. With an editable copy, the [authoring command](kit/builders/host/server.py) accepts only the two entries above. The sample workspace has one slot for the rule `limit`, the process `check` and its step `evaluate`. Read the [appointments](kit/builders/manual/APPOINTMENTS.md) before issuing work.

### Visibility and permission

The [kernel update package](kit/builders/catalog/definitions/kernel/update/protocol.json) keeps `grow` and `create` private. The [workshop](kit/builders/catalog/definitions/workshop/protocol.json) exposes `expand`, `update` and `merge` through its subpackages. The [dispatch package](kit/builders/catalog/definitions/dispatch/protocol.json) exposes `launch`. These declarations determine which contracts can call one another. The [local appointments](kit/builders/host/appointments.json) separately control who can perform the work.

## Find the contracts on your station

With Studio running, use these [Supervisor commands](kit/SUPERVISOR.md) and the owner's installation receipt to check your local station. Run them from the project root. Only the local operator needs Docker access.

```sh
(cd kit && sh rulf author supervisor catalog)
(cd kit && sh rulf author supervisor snapshots)
(cd kit && sh rulf owner installation)
```

1. **Catalog** lists the installed processes and the two workspace entries. Find `kernel/update/grow.process.json`.
2. **Snapshots** lists eight initial assemblies. Match the six processes below and the two workspace entries to their local snapshot IDs.
3. **Installation** shows the checks that ran. Find the exact process path under `verified` for the process case count. Entries with a `#` suffix refer to individual steps. A passing case covers the supplied example. Your own task needs its own review and execution.

Use the IDs, cards and receipts from your own Studio session.

## grow

Develop a layer of a contract. The author submits the whole layer for review. The `draw` step calls **expand**. For a step that still needs a decision, the author can propose a smaller process. The `descend` step calls **grow** again. The `settle` step calls **update** to record an approved decision. A small process may need no descent.

[Open grow diagram](http://127.0.0.1:7863/#builders/grow/draw) · [`kernel/update/grow.process.json`](kit/builders/catalog/definitions/kernel/update/grow.process.json) · [46 process cases](kit/builders/catalog/project/cases/kernel/update/grow.process.json)

## expand

Add one layer of rules, processes or protocols. The `plan` step checks the request against the members already present. For an accepted plan that needs writes, a scribe writes and `check_written` compares receipts with that plan. Inspect the exit and any `pending` steps before proceeding.

[Open expand diagram](http://127.0.0.1:7863/#builders/expand/plan) · [`workshop/layers/api/expand.process.json`](kit/builders/catalog/definitions/workshop/layers/api/expand.process.json) · [17 process cases](kit/builders/catalog/project/cases/workshop/layers/api/expand.process.json)

## update

Change an existing member. The process locates the member at the specified version, builds a proposal and checks the reach of the change. An analyst handles an assessment when required. Inspect the exit to distinguish an unchanged member, a written change, a failure and a refusal.

[Open update diagram](http://127.0.0.1:7863/#builders/update/build) · [`workshop/revisions/update.process.json`](kit/builders/catalog/definitions/workshop/revisions/update.process.json) · [38 process cases](kit/builders/catalog/project/cases/workshop/revisions/update.process.json)

## merge

Review how newly created members fit the library. Compare their interfaces, connections and text. The author proposes which copies to keep. The process checks the proposal and can call **expand** to add a missing copy or **update** to redirect an existing reference. Inspect any open items. Publication requires a separate decision.

[Open merge diagram](http://127.0.0.1:7863/#builders/merge/make) · [`workshop/merging/merge.process.json`](kit/builders/catalog/definitions/workshop/merging/merge.process.json) · [20 process cases](kit/builders/catalog/project/cases/workshop/merging/merge.process.json)

## create

Combine growth and merging. Inspect the result of **grow** before following the path into **merge**. The process can report issues or return for more work before reaching that stage.

[Open create diagram](http://127.0.0.1:7863/#builders/create/grow) · [`kernel/update/create.process.json`](kit/builders/catalog/definitions/kernel/update/create.process.json) · [29 process cases](kit/builders/catalog/project/cases/kernel/update/create.process.json)

## launch

Use the current library and current head from the editable copy when calling **expand**. Check the returned `outcome` and `pending` list. This is the path used by the example creation entry.

[Open launch diagram](http://127.0.0.1:7863/#builders/launch/invoke) · [`dispatch/launch.process.json`](kit/builders/catalog/definitions/dispatch/launch.process.json) · [5 process cases](kit/builders/catalog/project/cases/dispatch/launch.process.json)

## From a proposal to a running rule

Keep the original request and the head of the editable copy. Review the proposal, check the actual writes and obtain publication approval. Then attach the method and independent cases. Verify the rule, the step and the process, and check their status after publication. Follow [Your first handoff](kit/FIRST-HANDOFF.md) for the exact commands.

[Input formats](kit/builders/manual/FORMAT.md) · [Roles and permissions](kit/builders/manual/APPOINTMENTS.md) · [Export before stopping](kit/README.md#save-records-before-stopping) · [Back to K0](README.md)
