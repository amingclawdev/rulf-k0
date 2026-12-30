"""Inspect or apply an independently reviewed scratch store upgrade."""

import argparse
import os
import sys
from pathlib import Path

from . import canonical, transition
from .store import STORE_FORMAT, inspect_file
from .transition import Refusal


def _report(out, evidence):
    if evidence is not None:
        out(canonical.canonical_bytes(evidence).decode("utf-8"))


def upgrade(var, *, words, apply=False, out=print, scope=None, confirmation=None):
    """Return 'planned', 'current' or 'upgraded', or raise Refusal."""
    try:
        inspect_file(Path(os.path.abspath(var)) / "events.sqlite3")
    except ValueError as exc:
        raise Refusal(str(exc)) from exc
    if scope is None:
        if apply:
            raise Refusal("Applying an upgrade requires an independently pinned --scope "
                          "and current --confirmation")
        fmt = transition.preview(var, words=words)
        out(f"The store {var} has format {fmt}. This host's format is {STORE_FORMAT}.")
        out("Diagnostic only. A reviewed scope is required for an assessment.")
        return "planned"

    try:
        planned = transition.preflight(var, words=words, scope=scope)
    except Refusal as exc:
        _report(out, exc.evidence)
        raise
    _report(out, planned.evidence)
    verdict = planned.assessment_run.assessment
    out(transition._assessment_summary(verdict))
    if verdict["status"] != "supported":
        raise Refusal(transition._assessment_summary(verdict), evidence=planned.evidence)

    if not apply and verdict["effect"] == "upgrade":
        out("One transaction will verify and replay the source, bind the receiving profile "
            "and set the store format. Event and receipt rows will be preserved.")
        out("Nothing done. Apply with --yes and a matching --confirmation.")
        return "planned"

    try:
        result = transition.apply(planned, confirmation=confirmation)
    except Refusal as exc:
        for evidence in planned.locked_evidence:
            _report(out, evidence)
        if exc.evidence is not None and all(exc.evidence is not e for e in planned.locked_evidence):
            _report(out, exc.evidence)
        raise
    for evidence in planned.locked_evidence:
        _report(out, evidence)

    if result == "current":
        out(f"The store {var} has format {STORE_FORMAT} already; nothing to do.")
    else:
        unchanged = canonical.loads(planned.transition_bytes)["source"]["tip"]["seq"]
        out(f"Upgraded to format {STORE_FORMAT}; tip {unchanged} unchanged.")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog="rf_kernel.upgrade", description=__doc__)
    parser.add_argument("var")
    parser.add_argument("--words", help="the original initial words snapshot file")
    parser.add_argument("--scope", help="the independently pinned rehearsal scope ID")
    parser.add_argument("--confirmation", help="the independent operator confirmation ID")
    parser.add_argument("--yes", action="store_true", help="request the reviewed transition")
    args = parser.parse_args(argv)
    try:
        upgrade(args.var, words=args.words, apply=args.yes,
                scope=args.scope, confirmation=args.confirmation)
    except Refusal as exc:
        parser.exit(2, f"rf_kernel.upgrade: refused, nothing changed: {exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
