# What survives a rule change?

From the package root, run

```sh
python3.14 -I -B -S rulf demo rule-change
```

A recorded duration of 4,000 milliseconds satisfies [the first rule](v1/definitions/deadline/meets.rule.json). Tighten the upper bound from 5,000 to 3,000 milliseconds in [the second version](v2/definitions/deadline/meets.rule.json) and the same duration falls outside the limit. Both endpoints count. The duration is a fixed input, independent of your computer's speed.

The process, port types, rule address and [appointments](v1/definitions/deadline/holders.rule.json) stay the same. During this demo, *publish* means advancing the library inside one in-memory station. Nothing goes online. The names in the appointments are local test identities.

## Read the result

Open `rule-change.json` in the run directory. Look for three moments.

| Field | What to inspect |
| --- | --- |
| `v1` | The initial rule, bound step and process each have `counts: true`. The process returned `passed: true`. |
| `after_rule_edit` | K0 has published the changed rule. The old checks no longer count for any of those three nodes. Read each `reason` before moving on. |
| `v2` | The installer attached the second method and case files. The checker verified the rule, bound step and process in order. Their new `record_seq` values identify the checks. The process returned `passed: false`. |

The final `false` is the **correct answer** for this input. A rule can be Verified while it rejects a measurement. The demo also reads the first task's output again and checks that it is intact.

This example exercises a known, direct dependency. It does not establish that an arbitrary change has no other effects or that old cases alone can detect a new requirement.
