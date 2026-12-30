# Authoring permissions

The owner fixes `host/appointments.json` before installation. The default workspace is `user`. The initial library contains two public entry processes and a private appointment rule in this package. The new rule and the process that uses it are absent until someone submits a layer and its approved writes succeed.

## Choose an entry

| Entry | Supplied inputs | Result to inspect |
| --- | --- | --- |
| `user/entry.process.json` | `request` with `parent` set to `user` and arrays `rules`, `processes`, `protocols` | `outcome` from expansion and `pending` if returned |
| `user/revise.process.json` | `change` containing the exact member path and its complete new file as `content`. Optional `scope` is `any` or `settle`. | `outcome` from revision |

Both entry processes end at `returned` on an ordinary child return. Check the actual outcome, the carrier changes and the release review. A returned refusal or failure still needs attention. Resolve all pending steps before publication. Revision takes its read head from the carrier. A settlement changes only pending steps in an existing process.

The other six presets cover launch, expansion, revision, growth, merging and creation. They preserve the catalog's visibility. Their call paths omit the user package, so starting them directly cannot authorize a write to that package. A confirmed requirement and the current carrier are necessary for the two authoring calls.

## Who may act

| Action | Default holder | Exact scope |
| --- | --- | --- |
| Write | `agent:scribe` | `user/limit.rule.json`, `user/check.process.json`, `user/protocol.json` |
| Attach | `agent:cases` | Rule method and cases, process cases |
| Verify | `agent:analyst` | The rule, `user/check.process.json#evaluate` and the process |
| Publish | `person:publisher` | The `user` package |
| Review | `agent:reviewer` | Declared independent reviews, including the proposal source and the final entry call |
| Assess | `agent:analyst` | The revision assessment |
| Author | `agent:author` | Growth submissions and judgments, merge tags and proposals |
| Review as owner | `person:owner` | The two optional person reviews enabled in the creation preset |

Each actor must be authenticated by the host. Reading a name in an appointment table gives no credentials. A manual return must name the current run and its open checkpoint. Independent reviews return only the decision. Preserve the reviewer’s original reasons separately.

Each write uses the carrier task and names the issuing run and checkpoint in `for`. The first write uses the issued read head. Each subsequent write uses the head committed by its predecessor. The scribe submits the issued files in order, then hands back `{}` on the run. Expansion appends membership to the existing protocol declaration last. Since write permission covers the entire declaration, check that earlier members, visibility and dependency pins remain intact and that every addition was authorized.

Both public entries require a fresh final review of the carrier head before publication. Publish the reviewed definitions first. Use a new library task on that publication to attach the approved artifacts, verify the rule, then the bound step, then the process, and publish the verification results. Read back all three verification records and check `counts`. A committed verification can record a failed case.

## Prepare another workspace

For a separately approved installation, choose a fresh top-level `namespace` and change the `targets` list in the owner profile. Each entry specifies a rule ID, process ID and one system step ID. Use distinct member names and reserve `entry`, `revise` and `holders`. Review the resulting declarations, rebuild the installation manifest and use a fresh installation. Existing runs retain their original permissions.

A separate maintainer check (outside this kit) reads the catalog, checks the declared methods against their hashes, and composes all presets without opening a station or running any methods. It covers structural permissions only. Actual review, writes, verification and publication require their own receipts.
