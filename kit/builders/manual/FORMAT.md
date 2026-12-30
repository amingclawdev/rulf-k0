# K0 contract formats

This guide covers sequential processes with ordinary ports, Python rules, calls and external steps. Use the parent directory, task and version supplied by the host.

## Names and values

Write UTF-8 JSON with unique keys. Here `{a, b}` lists object keys and `?` marks optional fields. Omit the question mark in JSON. This working subset includes descriptive fields even where the loader permits shorter records.

- Use `[a-z][a-z0-9_]*` for protocol, rule, process and step IDs. Reserve `i18n` for translations and `start`, `end`, `wrapped_slot` for routing. Keep step IDs unique within a process.
- Paths start at the library root. Below, `p` is a protocol directory, `r` a rule ID, `f` a process ID and `s` a step ID. The address `p/f.process.json#s` names a step inside a process file.
- A port is `{name, type, meaning?, required?, optional_when?}`. Use unique nonempty names per side. Choose `text`, `integer`, `boolean`, `record` (object) or `list` (array). Keep `true`, `1` and `1.0` distinct. Document nested fields in `meaning`. Ports default to required. Use `"required":false` for an optional port and describe its absence in `optional_when`.
- Declarations use ordered arrays of ports. Actual inputs and outputs use objects keyed by port name. Supply all required values with their declared types, omit absent optional keys and include no undeclared keys. Use `[]` for no declarations and `{}` for no values.

## Library files

| File | Top-level keys | Contents |
| --- | --- | --- |
| `p/protocol.json` | `{format, kind, id, version, name, meaning, protocols, processes, rules, public}` | For an ordinary `rf-kernel/1` declaration, use kind `protocol`, directory ID, integer version and text name and meaning. Each list contains immediate member IDs. `public` is a subset of the declared IDs. Preserve an existing `rf-protocol/2` declaration and its `requires` bindings. |
| `p/r.rule.json` | `{format, kind, definition}` | Use `rf-kernel/1`, kind `rule`. The definition is `{id, name, meaning, inputs, outputs, version?}`. State the behavior, boundary conditions and specified refusals in `meaning`. |
| `p/f.process.json` | `{format, kind, definition, steps}` | Use `rf-kernel/1`, kind `process`. The definition is `{id, name, meaning, inputs, outputs, entry, exits, routes, output_sources, version?}`. Put the ordered step array beside `definition`. |

Match each definition ID to its filename. Set `entry` to the ID of the first step to run and `exits` to an array of exit names. Reserve `exit` for the call result. Map each process output name to its source in `output_sources`.

### Steps and wiring

Each step is `{id, name, meaning, role, expansion, inputs, outputs, sources}` plus the binding below. Map each required input name in `sources` to a reference available on every incoming route. Use `{"ref":"f.inputs.x"}` for a process input or `{"ref":"s.outputs.y"}` for an earlier step output. Use the same reference form in `output_sources`. A bare string supplies no reference.

| `expansion` | `role` | Binding and ports |
| --- | --- | --- |
| `rule` | `system` | Add `rule` with the rule file path. Copy the rule's input and output names, types, order and required flags. |
| `call` | `system` | Add `call` with the process file path. Copy its inputs. Outputs start with `{"name":"exit","type":"text"}`, followed by the called process outputs in order, each with `"required":false`. |
| `act` | `agent` or `person` | Omit both binding keys. Declare exactly what the appointed actor receives and returns. |
| `pending` | intended role | Omit both binding keys. Resolve before publication. |

Each route is `{from, to, value?}`. Use a step ID for `from` and a step ID or `exit:<name>` for `to`. A condition `"value":"field.member"` matches when that step's output `field` equals the text `member`. Exactly one outgoing route must match. Omitting `value` always matches. Give a call exactly one unconditional outgoing route.

## Expansion and revision

An additive `request` has keys `{parent, rules, processes, protocols}`. Set `parent` to an existing, nonempty protocol directory path. Use empty arrays for unused lists.

| List | Entry |
| --- | --- |
| `rules` | `{definition, public?}` |
| `processes` | `{definition, steps, public?}` |
| `protocols` | `{id, name, meaning, version?, public?}` for an empty child protocol. Version defaults to 1. |

Use the inner definitions above. Omit file-level `format` and `kind` in these entries. Here `public` is a boolean defaulting to false. Preserve existing visibility. To extend a process, keep existing steps, routes and exits unchanged in relative order and preserve the rest of its definition. A step lacking `rule`, `call` and `expansion` becomes pending.

The launch process takes `{request}` and reports the expansion's actual exit in `outcome`. A missing `pending` result differs from an empty list. The expansion itself takes `{request, library, read_at}`. The host supplies the current files keyed by path and the candidate head they came from.

During **grow**, `submit_layer` returns `{request}` with the entire layer. At `judge`, return `{step, action, settlement, request?}`. Echo the exact pending address in `step`. In `settlement` include `expansion`, the corresponding binding if any, and only needed changes to `role`, `inputs`, `outputs` or `sources`.

- Set `action` to `settle` for an existing target or an act. Omit `request`.
- Set `action` to `descend` to grow an inner layer first. Include its `request` under the same parent and settle as a call to one of its processes. Exclude every process already in an open layer.

The **update** process takes `{change, read_at, scope?}`. Its `change` is `{path, content}`. Use one existing file path and the **entire** replacement JSON object, preserving unrelated fields and steps. Explicit `null` requests deletion. A missing key is invalid. Keep the assigned scope. Under `settle`, change only unsettled steps in one process and preserve the definition, step IDs and order. At `assess`, return `{judgment, grounds, doubts}` as three text fields.

For either process a `write` checkpoint receives an ordered `writes` array inside its plan or proposal. Each item has `{path, content}`. The checkpoint output is `{}`. The host checks the actual writes.

## Python method

Supply one UTF-8 source file of at most 65,536 bytes, LF endings and exactly one final newline. Define only `def run(inputs, materials):` with those two parameters, without annotations, defaults, decorators or an encoding directive. Read the input object by name. The ordinary runner passes `{}` for `materials`. Return the output object directly.

Use local assignments, indexing, slicing, comparisons, boolean logic, basic arithmetic (`+`, `-`, `*`, `//`, `%`), `if`, `for` and `while`. Avoid imports, helpers, comprehensions, generators, f-strings, exceptions and I/O. Local names cannot begin with `_` or shadow a supplied function.

- Available functions are `abs all any bool dict enumerate int len list max min range reversed sorted str sum zip digest`. `digest` hashes a canonical JSON value.
- Available attributes are `get items keys values append extend copy startswith endswith split join replace strip update pop`.

## Independent cases and binding

Assign separate method and case authors. Give the case author the approved requirements and declared interfaces, including process wiring for process cases. Keep implementation source, trial outputs and suggested answers out of that handoff. Derive expectations independently, covering normal, boundary and specified refusal paths. Preserve the original suite and record gaps.

Each case file contains `{"cases":[...]}` with at least one case. Give each case a distinct text ID.

- **Rule** cases contain `{id, inputs, outputs}`. The expected output object is compared in full.
- **Process** cases contain `{id, inputs, exit, outputs?, steps?}`. Give the exit name without the `exit:` prefix. Include `outputs` to check the complete process return, excluding the exit. Without it only the exit is compared. For each encountered act or call, map its step ID in `steps` to the supplied output object, or a nonempty array of objects in visit order. Include the callee's `exit` on call replies. System rules run their methods. A supplied reply checks how the caller handles it. Verify the callee independently.

The host binds artifacts outside the library in an index `{format, project?, entries}` with integer format `1` and one entry per member path. A bound system step uses its rule's artifacts.

| Record | Keys |
| --- | --- |
| Rule entry | `{rule, interface_digest, method, cases}` |
| Process entry | `{process, subtree_digest, cases}` |
| Method | `{language, entry, location, digest, interpreter?, author?}` with language `python` and entry `run` |
| Cases | `{location, digest}` |

Locations are project-relative regular files. Artifact digests are SHA-256 of the exact bytes. Obtain interface and subtree digests from the current loaded library.
