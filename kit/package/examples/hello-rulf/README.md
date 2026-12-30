# A greeting from one rule

From the package root, run

```sh
python3.14 -I -B -S rulf demo hello-rulf
```

The demonstration prints `Hello, Rulf!` and saves `hello.json` in its run directory.

Follow [the welcome process](definitions/hello/welcome.process.json) from its entry, `say`. That single system step takes the name from `welcome.inputs.name`. It binds [the greeting rule](definitions/hello/greet.rule.json), which describes how to preserve the input text. The [method](methods/greet.py) implements the rule. The process reads `say.outputs.greeting` and finishes at `done`.

In `hello.json`, compare `result.steps[0].outputs.greeting` with `result.outputs.greeting`. The first is what the step returned. The second is what the process delivered. The `verification` map has separate entries for the rule, bound step and process. A passing entry covers the recorded cases for that version. The `audit` field reports what happened when K0 replayed the events.

[Try a change to a rule next.](../rule-change/README.md)
