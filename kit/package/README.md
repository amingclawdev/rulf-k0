# Rulf K0 · Developer Preview 1

**Change one requirement. What can you still trust?**

Watch a five-second observation pass a five-second limit, then fail a three-second limit. The process checks the same evidence once. It decides twice. A second run shows what happens when the evidence itself changes.

This offline source preview includes the K0 Python kernel, three working examples and a separate trace checker. Each example starts with an empty in-memory station. The fixtures, identities and decisions are synthetic. No account, model, network connection, Git checkout or package installation is required.

[Protocol preview](docs/PROTOCOL.md) · [Experiment](examples/incremental-verification/README.md) · [Trace checker](docs/verification.md) · [Roadmap](docs/ROADMAP.md) · [Scope and rights](NOTICE.md)

## Run it

Use a fresh extraction in a directory you can write to. From the directory containing this README, run

```sh
OUT=$(mktemp -d) || exit 1
printf 'Output folder: %s\n' "$OUT"
python3.14 -IBS rulf check
python3.14 -IBS rulf demo all --out "$OUT/k0-results"
```

Use `python3.11` in place of `python3.14` if needed. Each command uses the standard library. Allow the second command to finish, including the worker processes that run the methods. Choose **a new output directory outside the entire checkout** on each run. A successful run ends with `$OUT/k0-results/completed.json`. A partial directory only preserves the work completed so far.

To run just the experiment and recompute its totals independently, use

```sh
OUT=$(mktemp -d) || exit 1
printf 'Output folder: %s\n' "$OUT"
python3.14 -IBS rulf demo incremental-verification --out "$OUT/clock-run"
python3.14 -IBS tools/check_results.py examples/incremental-verification/packets.json \
    "$OUT/clock-run/full/outputs.json" "$OUT/clock-run/incremental/outputs.json"
```

The checker derives the result from both traces and the original input. It does not import K0. Open `$OUT/clock-run/rounds.csv` to follow each decision. The [verification guide](docs/verification.md) includes a negative control.

## Three examples

| Run with `rulf demo` | What to follow | Evidence in the example output |
|---|---|---|
| [`hello-rulf`](examples/hello-rulf/README.md) | A process owns a step. The step binds a rule. A method implements it. | `hello.json` |
| [`rule-change`](examples/rule-change/README.md) | A rule changes at the same address. The former checks stop counting for the rule, its bound step and the process. | `rule-change.json` |
| [`incremental-verification`](examples/incremental-verification/README.md) | A fixed contract compares new observations with the latest adopted evidence. | `rounds.csv`, `summary.json` and two output traces |

In the recorded 20-round fixture, the full path performs **60 segment checks**, the incremental path **17**. All **20** verdicts match, including failures. Both paths still read all the inputs. These numbers count one kind of work. They give no estimate of elapsed time, model context or performance on a different workload.

## How the pieces fit

A protocol directory declares its public members. A process defines its steps. A step can call another process with its own steps, or bind a rule with a method and cases. A reader can follow the same pattern at the next level. The [protocol preview](docs/PROTOCOL.md) separates this design from the particular reuse policy tested here.

The example host installs the selected declarations and attachments under local test authority, runs K0 verification and responds to checkpoints. The process declarations control the routes. The in-memory event replay is checked before each station closes. The output files retain selected evidence for inspection. They are not a persistent station backup.

## Runtime and integrity

Tested on one Apple Silicon Mac with CPython 3.11.15 and 3.14.6, both linked to SQLite 3.53.2. Use a POSIX environment with Python's `resource` module, SQLite JSON functions, subprocesses and writable temporary storage. Other platforms and Python builds need independent confirmation. Supply your own interpreter.

This source directory ships with Rulf K0 Developer Preview 1. Check its SHA-256 against a separately trusted copy of the digest before extraction. `rulf check` compares the supplied file list and kernel hashes and prints the runtime versions. It does not test the entire environment. Keep the extraction clean. Unlisted files, including files added by an editor, can stop the check.

Only run the trusted fixtures supplied here. The demonstration host operates with local owner privileges inside a new in-memory station. It is intended for inspecting these examples. See [the notice](NOTICE.md) before sharing.
