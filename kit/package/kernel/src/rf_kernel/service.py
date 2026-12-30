""
















































import argparse
import datetime
import hashlib
import ipaddress
import json
import os
import queue
import re
import signal
import sqlite3
import sys
import threading
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import library, member_ports, projections, review_reads, subscribe, values
from . import canonical
from .canonical import MAX_DEPTH, TooDeep, canonical_bytes, loads
from .executor import MethodRefused, StartRefused
from .loader import PROCESS_SUFFIX, path_error, valid_id
from .kernel import Kernel
from .incidents import exception_report, external_report, _report
from .wrappers import ACTOR as _ACTOR
from .projections import PublicationRefused, StaleWrite, UnknownTask

PROTOCOL = "rf-kernel-service/1"














ENVELOPE = {"protocol": "protocol", "kind": "kind", "command_id": "id", "task_id": "id",
            "actor": "actor", "read": "object", "params": "object"}
READS = {"start": {"publication": "str?", "carrier": "object?"},
         "write": {"head": "str?"},
         "write_step": {"head": "str?", "before": "str"},
         "publish": {"head": "str?", "base": "str?"},
         "hand_back": {"checkpoint": "id"},
         "rollback": {"tip": "id"},
         "abandon": {},
         "attach": {"head": "str?"},
         "verify": {"head": "str?"},
         "retry": {"failure": "failure"}}
OPTIONAL_READS = {("start", "carrier")}



ASSEMBLE = {"process": ("process_path", True), "parameters": ("object", False),
            "series_id": ("id", False), "name": ("id", False), "description": ("str", False)}
UPDATE_SERIES = {"series_id": ("id", True), "name": ("id", False), "description": ("str", False)}
ASSEMBLY_COMMANDS = {"assemble": ASSEMBLE, "update_series": UPDATE_SERIES}
PARAMS = {"start": {"snapshot": ("id", False), "parameters": ("object", False),
                    "label": ("str?", False), "process": ("process_path?", False),
                    "inputs": ("object?", False), "wrappers": ("list?", False),
                    "requirement": ("requirement", False)},
          "write": {"path": ("path", True), "text": ("text?", True), "for": ("object?", False)},
          "write_step": {"path": ("process_path", True), "definition": ("step", True),
                         "for": ("object?", False)},
          "publish": {},
          "hand_back": {"outputs": ("object", True)},
          "rollback": {"target": ("seq", True)},
          "abandon": {},
          "attach": {"path": ("path", True)},
          "verify": {"path": ("address", True)},
          "retry": {}}
TASKLESS = ("start", "rollback")
# GET /read: kind -> {argument: (type, required)}; all arguments are query
# strings, so "id" and "path" are the only types
READ_ARGS = {"tip": {}, "publication": {},
             "snapshot": {"digest": ("id", True), "task_id": ("id", False)},
             "value": {"name": ("id", True)},
             "snapshot_series": {"digest": ("id", False)},
             "snapshot_versions": {"series_id": ("id", True)},
             "task_snapshot": {"task_id": ("id", True)},
             "task": {"task_id": ("id", True)},
             "candidate": {"task_id": ("id", True), "path": ("path", True)},
             "file": {"task_id": ("id", True), "path": ("path", True)},
             "checkpoint": {"task_id": ("id", True)},
             "refusals": {"task_id": ("id", True), "checkpoint_id": ("id", False)},
             "branches": {"task_id": ("id", True)},
             "states": {"task_id": ("id", False)},
             "candidate_states": {"task_id": ("id", True)},
             "verification": {"task_id": ("id", False), "path": ("address", True)},
             "relations": {"task_id": ("id", True), "parent": ("text", True)},
             "changes": {"task_id": ("id", True), "parent": ("text", False)},

             "scope": {"task_id": ("id", True), "path": ("path", True), "head": ("text", False)},
             "outputs": {"task_id": ("id", True)},
             "earlier": {"task_id": ("id", True), "process": ("process_path", True),
                          "port": ("text", True), "done": ("text", False)},
             "review": {"task_id": ("id", True)},
             "publication_review": {"task_id": ("id", True)},

             "tasks": {"process_only": ("flag", False)},
             "task_overview": {"task_id": ("id", False)},
             "task_events": {"task_id": ("id", True)},
             "directory": {"path": ("dir", True), "task_id": ("id", False),
                           "candidate": ("flag", False)},
             "candidate_diff": {"task_id": ("id", True)},
             "referrers": {"path": ("address", True), "task_id": ("id", False),
                           "candidate": ("flag", False)},
             "assembly": {"task_id": ("id", True)},
             "timeline": {"task_id": ("id", True)},
             "walk": {"task_id": ("id", True)},
             "member_detail": {"path": ("address", True), "task_id": ("id", False)},
             "case_trace": {"path": ("process_path", True), "case": ("id", True),
                            "task_id": ("id", False), "n": ("index", False)},
             "verifications": {"path": ("address", True)},

             "assemblies": {"page": ("index", False), "snap": ("id", False), "task_id": ("id", False),
                            "versions_only": ("flag", False)},
             "library_tasks": {"before": ("created_seq", False), "history": ("flag", False)},
             "assembly_currency": {"snap": ("id", True)},
             "task_requirement": {"task_id": ("id", True)},

             "certification": {"digest": ("id", True)},
             "run_evidence": {"task_id": ("id", True)},


             "reverify": {"base": ("decimal", True), "target": ("decimal", False),
                          "task_id": ("id", False), "required": ("text", False)},
             "words": {},

             "review_item": {"task_id": ("id", True), "checkpoint": ("id", True), "path": ("path", False)}}


def type_error(kind, value):
    """None, or why `value` is not of table type `kind`."""
    if kind.endswith("?"):
        if value is None:
            return None
        kind = kind[:-1]
    if kind in ("str", "text"):
        return None if type(value) is str else "a string"
    if kind == "id":
        return None if type(value) is str and 0 < len(value) <= 200 else "1..200 characters"
    if kind == "protocol":
        return None if value == PROTOCOL else f"exactly {PROTOCOL}"
    if kind == "kind":
        return None if type(value) is str and value in READS else f"one of {sorted(READS)}"
    if kind == "address":       # step 3: a rule or process path, or a step address
        if type(value) is not str:
            return "a library path or step address (a string)"
        path, sep, sid = value.partition("#")
        why = path_error(path)
        if why is None and sep and not (path.endswith(PROCESS_SUFFIX) and valid_id(sid)):
            why = "a step address is <process path>#<step id>"
        return why
    if kind in ("path", "process_path"):
        if type(value) is not str:
            return "a library path (a string)"
        why = path_error(value)
        if why is None and kind == "process_path" and not value.endswith(PROCESS_SUFFIX):
            why = "a process file"
        return why
    if kind in ("index", "created_seq"):
        # A task cursor addresses an event sequence, so it has SQLite's integer range.
        digits = 6 if kind == "index" else 19
        if type(value) is not str or len(value) > digits or not value.isascii() or not value.isdigit():
            return "digits"
        if kind == "created_seq" and int(value) > 9223372036854775807:
            return "a nonnegative SQLite integer"
        return None
    if kind == "decimal":
        return None if (type(value) is str and value.isascii() and value.isdigit()
                        and len(value) <= 18 and (value == "0" or value[0] != "0")) \
            else "a decimal integer >= 0 (no sign, no leading zero)"
    if kind == "flag":
        return None if value in ("0", "1") else '"0" or "1"'
    if kind == "dir":
        return review_reads.dir_error(value)
    if kind == "list":
        return None if type(value) is list else "a list"
    if kind == "object":
        return None if type(value) is dict else "an object"
    if kind == "step":
        return None if type(value) is dict and type(value.get("id")) is str else \
            "an object with a string id"
    if kind == "seq":
        return None if type(value) is int and value >= 0 else "an integer >= 0"
    if kind == "failure":
        return None if type(value) is int and value > 0 else "a positive integer (an event seq)"
    if kind == "requirement":
        return None if type(value) is dict else "an object"
    if kind == "actor":
        if value == "system":
            return "system is reserved for the executor"
        return None if type(value) is str and _ACTOR.match(value) else \
            "agent:<name> or person:<name>"
    raise AssertionError(kind)



COMMITTED, STALE, UNKNOWN, START_REFUSED, PUB_REFUSED, MALFORMED = (
    "Committed", "StaleWrite", "UnknownTask", "StartRefused", "PublicationRefused", "Malformed")
CONFLICT = "CommandConflict"
REFUSED = "Refused"
BODY_LIMIT = 16 * 1024 * 1024    # bytes of one command request
FAULT = "ServiceFault"           # HTTP 500: a fault of the service, never of a request


def finding(code, path, detail=""):
    return {"code": code, "path": path, "detail": detail}


MALFORMED_MESSAGE = "Malformed request"


def malformed(findings, message=MALFORMED_MESSAGE):
    return {"result": MALFORMED, "message": message, "findings": findings}


def refused(code, message, path=""):
    ""
    first = message.splitlines()[0] if message else code
    return {"result": REFUSED, "code": code, "message": first,
            "findings": [finding(code, path, message)]}






REQUIREMENT_KEYS = projections.REQUIREMENT_FIELDS
CONFIRMATION_KEYS = ("words", "at")
_HEX = frozenset("0123456789abcdef")


def _nonblank(value):
    return type(value) is str and value.strip() != ""


def requirement_findings(req, prefix="params/requirement"):
    """[] or the findings of a requirement object (already known a dict)."""
    out = [finding("unknown_field", f"{prefix}/{k}") for k in req if k not in REQUIREMENT_KEYS]
    for name in REQUIREMENT_KEYS[:4]:
        if name not in req:
            out.append(finding("missing_field", f"{prefix}/{name}"))
    if "requirement" in req and not _nonblank(req["requirement"]):
        out.append(finding("bad_value", f"{prefix}/requirement", "nonblank text"))
    for name in ("acceptance", "cited_words"):
        if name not in req:
            continue
        v = req[name]
        if type(v) is not list or not v:
            out.append(finding("bad_value", f"{prefix}/{name}", "a nonempty list of nonblank texts"))
            continue
        out += [finding("bad_value", f"{prefix}/{name}/{i}", "nonblank text")
                for i, x in enumerate(v) if not _nonblank(x)]
    if "confirmation" in req:
        c = req["confirmation"]
        if type(c) is not dict:
            out.append(finding("bad_value", f"{prefix}/confirmation", "an object {words, at}"))
        else:
            out += [finding("unknown_field", f"{prefix}/confirmation/{k}")
                    for k in c if k not in CONFIRMATION_KEYS]
            for name in CONFIRMATION_KEYS:
                if name not in c:
                    out.append(finding("missing_field", f"{prefix}/confirmation/{name}"))
                elif not _nonblank(c[name]):
                    out.append(finding("bad_value", f"{prefix}/confirmation/{name}", "nonblank text"))
    if "word_refs" in req:
        from .word_records import validate_refs
        try:
            validate_refs(req["word_refs"], f"{prefix}/word_refs")
        except projections.Refused as exc:
            out.append(finding(exc.code, exc.path, str(exc)))
    if "snapshot" in req:
        s = req["snapshot"]
        if not (type(s) is str and len(s) == 64 and set(s) <= _HEX):
            out.append(finding("bad_value", f"{prefix}/snapshot",
                               "the 64 lowercase hex execution digest"))
    return out


def check_envelope(env):
    ""

    if type(env) is not dict:
        return [finding("not_an_object", "")]
    out = [finding("unknown_field", k) for k in env if k not in ENVELOPE]
    kind = env.get("kind")
    for name, spec in ENVELOPE.items():
        if name == "task_id" and type(kind) is str and kind in TASKLESS:
            if name in env:
                out.append(finding("unknown_field", name, f"{kind} names no task"))
            continue
        if name not in env:
            if name != "params":
                out.append(finding("missing_field", name))
            continue
        why = type_error(spec, env[name])
        if why:
            out.append(finding("bad_value", name, why))
    if type(kind) is not str or kind not in READS:
        return out
    read, params = env.get("read"), env.get("params", {})
    if type(read) is dict:
        for name, spec in READS[kind].items():
            if name not in read:
                if (kind, name) not in OPTIONAL_READS:
                    out.append(finding("missing_field", f"read/{name}", "what the caller read"))
            else:
                why = type_error(spec, read[name])
                if why:
                    out.append(finding("bad_value", f"read/{name}", why))
        out += [finding("unknown_field", f"read/{k}") for k in read if k not in READS[kind]]
    if type(params) is dict:
        fields, prefix = PARAMS[kind], "params"
        if kind == "start" and params.keys() & ASSEMBLY_COMMANDS.keys():
            form = next(k for k in ASSEMBLY_COMMANDS if k in params)
            if len(params) != 1 or type(params[form]) is not dict:
                return out + [finding("bad_value", f"params/{form}", f"Expected only a {form} object")]
            if type(read) is dict and "carrier" in read:
                out.append(finding("unknown_field", "read/carrier"))
            fields, prefix, params = ASSEMBLY_COMMANDS[form], f"params/{form}", params[form]
        for name, (spec, required) in fields.items():
            if name not in params:
                if required:
                    out.append(finding("missing_field", f"{prefix}/{name}"))
            else:
                why = type_error(spec, params[name])
                if why:
                    out.append(finding("bad_path" if "path" in spec else "bad_value",
                                       f"{prefix}/{name}", why))
        out += [finding("unknown_field", f"{prefix}/{k}") for k in params if k not in fields]
        if fields is PARAMS["start"] and type(params.get("requirement")) is dict:
            out += requirement_findings(params["requirement"])

            if params.get("process") is None and params.get("snapshot") is None:
                out.append(finding("bad_value", "params/requirement",
                                   "a requirement is given only to a process start"))
    return out


def _unsupported_read_kind(kinds):
    return [finding("bad_value", "kind", f"one of {sorted(kinds)}")]


def check_read(kind, args):
    ""
    if kind not in READ_ARGS:
        return _unsupported_read_kind(READ_ARGS)
    out = [finding("unknown_field", k) for k in args if k not in READ_ARGS[kind]]
    for name, (spec, required) in READ_ARGS[kind].items():
        if name not in args:
            if required:
                out.append(finding("missing_field", name))
            continue
        why = type_error(spec, args[name])
        if why:
            out.append(finding("bad_path" if spec in ("path", "dir") else "bad_value", name, why))
    return out


def request_digest(env):
    return hashlib.sha256(canonical_bytes(env)).hexdigest()


class Owner:
    ""


    def __init__(self, var_dir, host_dir=None, words=None, later_words=None):
        self.kernel = None
        self.words = words
        self.later_words = later_words
        self.jobs = queue.Queue()
        self.ready = threading.Event()
        self.failure = None
        self.var_dir, self.host_dir = Path(var_dir), host_dir
        self.thread = threading.Thread(target=self._run, name="rf-kernel-owner", daemon=True)
        self.thread.start()
        self.ready.wait()
        if self.failure is not None:
            raise self.failure

    def _run(self):
        try:
            self.kernel = Kernel(self.var_dir, host_dir=self.host_dir, owner=True,
                                 **({} if self.words is None else {"words": self.words}))
            self.kernel.later_words = self.later_words
            if not self.kernel.store.read_only:
                self.kernel.store.submit_startup_export()
        except BaseException as exc:
            self.failure = exc
            try:
                if self.kernel is not None:
                    self.kernel.close()
            finally:
                self.ready.set()
            return
        self.ready.set()
        while True:
            job = self.jobs.get()
            if job is None:
                break
            fn, fut = job
            try:
                fut.set_result(fn(self.kernel))
            except BaseException as exc:     # carried back, mapped by the caller
                fut.set_exception(exc)
        self.kernel.close()

    def call(self, fn):
        fut = Future()
        self.jobs.put((fn, fut))
        return fut.result()

    def close(self):
        self.jobs.put(None)
        self.thread.join(60)



def _malformed_answer(kernel, env, found):
    """An answer malformed in its params alone is refused like another, and leaves the same record."""
    if type(env) is dict and env.get("kind") == "hand_back" and all(
            f["path"].partition("/")[0] == "params" for f in found):
        params = env.get("params")
        kernel.refused_hand_back(
            env["task_id"], env["read"]["checkpoint"], params.get("outputs") if type(params) is dict else None,
            env["actor"], found[0]["code"], found[0]["path"], MALFORMED_MESSAGE, False,
            env["command_id"], request_digest(env), found[0]["detail"])


def execute(kernel, env):
    """Run one command envelope on the owner thread; a named result."""
    found = check_envelope(env)
    if found:
        _malformed_answer(kernel, env, found)
        return malformed(found)
    cid, digest_ = env["command_id"], request_digest(env)
    row = kernel.db.execute("SELECT request_digest, result FROM receipt WHERE command_id=?",
                            (cid,)).fetchone()
    if row is not None:
        if row[0] == digest_:
            return loads(row[1])
        return {"result": CONFLICT, "message": f"command_id {cid} was used for another request",
                "findings": [finding("command_id_reused", "command_id")]}
    kind, read, params = env["kind"], env["read"], env.get("params", {})
    if kind == "start" and params.keys() & ASSEMBLY_COMMANDS.keys():
        kind, params = next(iter(params.items()))
    task = env.get("task_id")
    actor = env["actor"]

    def receipt(accepted):
        last = accepted[-1]
        out = {"result": COMMITTED, "command_id": cid,
               "task_id": accepted[0]["subject"] if kind == "start" else task,
               "events": [accepted[0]["seq"], last["seq"]], "tip": [last["seq"], last["hash"]]}
        if kind in ("assemble", "start") and "snapshot" in accepted[0]["body"]:
            out["snapshot"] = accepted[0]["body"]["snapshot"]
        if kind in ASSEMBLY_COMMANDS and "series_id" in accepted[0]["body"]:
            out["series_id"] = accepted[0]["body"]["series_id"]


        failed = next((e for e in reversed(accepted) if e["kind"] == "run_failed"), None)
        if failed is not None:
            b = failed["body"]
            out["failure"] = {"seq": failed["seq"], "code": b["code"], "step": b["step"],
                              "frame": b["frame"], "checkpoint": b["checkpoint"]}
        git = last["body"].get("git") if isinstance(last.get("body"), dict) else None
        if kind in ("write", "write_step", "attach", "verify") and isinstance(git, dict) \
                and "commit" in git:
            out["head"] = git["commit"]
        return out

    store = kernel.store
    store.receipt = (cid, digest_, receipt)
    try:
        if kind == "assemble":
            out = kernel.assemble(**params, publication=read["publication"], actor=actor)
        elif kind == "update_series":
            out = kernel.update_series(**params, publication=read["publication"], actor=actor)
        elif kind == "start":
            out = kernel.start(params.get("label"), params.get("process"), params.get("inputs"),
                               actor=actor, publication=read["publication"],
                               wrappers=params.get("wrappers"), carrier=read.get("carrier"),
                               snapshot=params.get("snapshot"), parameters=params.get("parameters"),

                               **({"requirement": params["requirement"]} if "requirement" in params else {}))
        elif kind == "write":
            out = kernel.write(task, params["path"], params["text"], actor=actor,
                               head=read["head"], for_=params.get("for"))
        elif kind == "write_step":
            out = kernel.write_step(task, params["path"], params["definition"], actor=actor,
                                    head=read["head"], before=read["before"],
                                    for_=params.get("for"))
        elif kind == "abandon":
            out = kernel.abandon(task, actor=actor)
        elif kind == "publish":
            out = kernel.publish(task, actor=actor, head=read["head"], base=read["base"])
        elif kind == "hand_back":
            out = kernel.hand_back(task, read["checkpoint"], params["outputs"], actor=actor)
        elif kind == "attach":
            out = kernel.attach(task, params["path"], actor=actor, head=read["head"])
        elif kind == "verify":
            out = kernel.verify(task, params["path"], actor=actor, head=read["head"])
        elif kind == "retry":
            out = kernel.retry(task, read["failure"], actor=actor)
        else:
            out = kernel.rollback(params["target"], actor=actor, tip=read["tip"])
        del out         # the receipt row is the result
        row = kernel.db.execute("SELECT result FROM receipt WHERE command_id=?",
                                (cid,)).fetchone()
        return loads(row[0])
    except StaleWrite as exc:
        return {"result": STALE, "message": str(exc),
                "findings": [finding("stale_read", "read", str(exc))]}
    except UnknownTask as exc:
        return {"result": UNKNOWN, "message": str(exc),
                "findings": [finding("unknown_task", "task_id", task or "")]}
    except StartRefused as exc:
        return {"result": START_REFUSED, "message": str(exc).splitlines()[0],
                "findings": [finding("refused", k, v) for k, v in exc.refusals.items()]}
    except PublicationRefused as exc:
        return {"result": PUB_REFUSED, "message": str(exc).splitlines()[0],
                "findings": [finding(e.code, e.path, e.detail) for e in exc.errors]}
    except projections.Malformed as exc:        # the kernel's own shape checks
        return malformed([finding(exc.code, exc.field, str(exc))], str(exc))
    except (projections.Refused, values.Finding) as exc:
        return refused(exc.code, str(exc), exc.path)
    except MethodRefused as exc:                # a system step's method did not give outputs
        # (a run without a recorded requirement keeps the atomic refusal; a marked
        # run's failure is committed and reported on the receipt as `failure`)
        return refused(projections.METHOD_FAILED, str(exc), "")
    except ValueError as exc:


        return refused("refused", f"{type(exc).__name__}: {exc}", kind)
    finally:
        store.receipt = None



def execute_reported(kernel, env, *, site, branch):
    """Owner-side, one attempt. The receipt is authoritative only about this command.

    Use exception_report for the task's current position. No policy runs here.
    A cached receipt can describe a pause that has since been retried.
    """
    observation = _report(site, branch, "unknown", origin="command")
    cid = env.get("command_id") if type(env) is dict else None
    if type(cid) is str and cid:
        observation["command_id"] = cid
    try:
        receipt = execute(kernel, env)
    except Exception:
        # Includes lost acknowledgement after commit. Never turn it into a
        # rejection, call execute again, or copy exception text into evidence.
        return {"report": observation, "receipt": None}

    if type(receipt) is dict:
        outcome = receipt.get("result")
        if _named_refusal(receipt):
            # execute() also translates ValueError during receipt decoding.
            # A committed row or an inconclusive read is never proof of refusal.
            if outcome == REFUSED and receipt["code"] == "refused":
                try:
                    row = kernel.db.execute(
                        "SELECT 1 FROM receipt WHERE command_id=?", (cid,)).fetchone()
                except Exception:
                    row = True
                if row is not None:
                    return {"report": observation, "receipt": None}
            observation.update(state="rejected", result=outcome)
            findings = receipt.get("findings")
            if type(findings) is list:
                observation["codes"] = [f["code"] for f in findings
                                        if type(f) is dict and type(f.get("code")) is str]
        elif outcome == COMMITTED and _bound_receipt(env, receipt):
            observation.update(state="committed", result=outcome,
                               task=receipt["task_id"], events=list(receipt["events"]),
                               tip=list(receipt["tip"]))
            if "failure" in receipt:
                observation["failure"] = dict(receipt["failure"])
    return {"report": observation, "receipt": receipt}


def _named_refusal(receipt):
    code = receipt["result"] if "result" in receipt else None
    if code not in (STALE, UNKNOWN, START_REFUSED, PUB_REFUSED, MALFORMED, CONFLICT, REFUSED):
        return False
    keys = {"result", "message", "findings"}
    if code == REFUSED:
        keys.add("code")
        if not _nonblank(receipt.get("code")):
            return False
    return (keys == receipt.keys() and type(receipt["message"]) is str
            and type(receipt["findings"]) is list
            and all(type(f) is dict and _nonblank(f.get("code")) for f in receipt["findings"]))


def _bound_receipt(env, receipt):
    """A completeness check on the owner's response, never an authorization."""
    cid = receipt.get("command_id")
    first_last, tip = receipt.get("events"), receipt.get("tip")
    if (type(env) is not dict or type(cid) is not str or not cid or env.get("command_id") != cid
            or "task_id" not in receipt
            or (env.get("task_id") is not None and receipt["task_id"] != env["task_id"])
            or type(first_last) is not list or len(first_last) != 2
            or any(type(s) is not int for s in first_last) or not 0 < first_last[0] <= first_last[1]
            or type(tip) is not list or len(tip) != 2 or type(tip[0]) is not int
            or tip[0] != first_last[1] or type(tip[1]) is not str
            or not re.fullmatch("[0-9a-f]{64}", tip[1])):
        return False
    kind = env.get("kind")
    params = env.get("params", {})
    taskless = kind == "rollback" or (kind == "start" and type(params) is dict
                                      and params.keys() & ASSEMBLY_COMMANDS.keys())
    if (receipt["task_id"] is not None if taskless else not _nonblank(receipt["task_id"])):
        return False
    if "failure" not in receipt:
        return True
    f = receipt["failure"]
    return (type(f) is dict and set(f) == {"seq", "code", "frame", "step", "checkpoint"}
            and type(f["seq"]) is int and first_last[0] <= f["seq"] <= first_last[1]
            and f["code"] in projections.FAILURE_CODES and type(f["frame"]) is str
            and _nonblank(f["step"]) and (_nonblank(f["checkpoint"]) or
                (f["checkpoint"] is None and f["code"] == projections.SYSTEM_BUDGET)))


def _task_or_result(kernel, task):
    try:
        return projections.task_row(kernel.db, task), None
    except StaleWrite as exc:
        return None, {"result": STALE, "message": str(exc), "findings": []}
    except UnknownTask as exc:
        return None, {"result": UNKNOWN, "message": str(exc),
                      "findings": [finding("unknown_task", "task_id", task)]}


def read(kernel, kind, args):
    """`checkpoint`, beside a task_id: the reader's open checkpoint; the read is then listed
    with its hand-back. Any other read leaves nothing."""
    try:
        if "checkpoint" not in args or "checkpoint" in READ_ARGS.get(kind, ()):
            return _read(kernel, kind, args)
        checkpoint, args = args["checkpoint"], {k: v for k, v in args.items() if k != "checkpoint"}
        why = type_error("id", checkpoint)
        if why or "task_id" not in args:
            return malformed([finding("bad_value", "checkpoint", why) if why else
                              finding("missing_field", "task_id")])
        with kernel.store.snapshot():
            out = _read(kernel, kind, args)
            if out.get("result") == "Read":
                kernel.read_for_step(args["task_id"], checkpoint, kind, args, out["data"])
            return out
    except (values.Finding, projections.Refused) as exc:
        return refused(exc.code, str(exc), exc.path)


def _read(kernel, kind, args):
    """One read, in one snapshot, with the version (tip) of that snapshot."""
    found = check_read(kind, args)
    if not found and kind == "assemblies":
        if "page" not in args and any(field in args for field in ("snap", "task_id", "versions_only")):
            found = [finding("missing_field", "page")]
        elif "snap" in args and "task_id" in args:
            found = [finding("bad_value", "task_id", "snap or task_id, not both")]
    required = ()
    if not found and kind == "reverify":
        if ("target" in args) == ("task_id" in args):
            found = [finding("bad_value", "target", "exactly one of target or task_id")]
        if "required" in args:
            try:
                required = loads(args["required"], MAX_DEPTH)
            except (ValueError, TooDeep) as exc:
                required = None
                found.append(finding("bad_value", "required", f"a JSON list: {exc}"))
            if required is not None:
                if type(required) is not list:
                    found.append(finding("bad_value", "required", "a JSON list of addresses"))
                else:
                    found += [finding("bad_value", f"required/{i}", why)
                              for i, a in enumerate(required)
                              for why in [type_error("address", a)] if why]
    if found:
        return malformed(found)
    db = kernel.db
    with kernel.store.snapshot():
        if kind == "task_overview" and kernel.store.read_only:
            # Historical stores have no derived count. Keep the legacy tasks read available.
            return malformed(_unsupported_read_kind(READ_ARGS.keys() - {kind}))
        version = list(kernel.store._tip(db))
        task = args.get("task_id")
        # A task_id on a list is a selection; a missing one gives selected null.
        if task is not None and kind not in ("assemblies", "task_overview"):
            row, bad = _task_or_result(kernel, task)
            if bad:
                return bad
        if kind == "tip":
            data = {"tip": version, "store": str(kernel.store.path.parent.resolve())}
        elif kind == "publication":
            pub = library.current(db)
            data = None if pub is None else {
                "seq": pub["seq"], "commit": pub["commit_oid"], "tree": pub["tree"],
                "task_id": pub["task"], "roots": loads(pub["roots"])}
        elif kind == "snapshot":
            data = kernel.snapshot(args["digest"], task_id=task)
        elif kind == "value":
            data = kernel.value(args["name"])
        elif kind == "snapshot_series":
            data = kernel.snapshot_series(args.get("digest"))
        elif kind == "snapshot_versions":
            data = kernel.snapshot_versions(args["series_id"])
        elif kind == "task_snapshot":
            data = kernel.task_snapshot(task)
        elif kind == "task":
            data = {k: row[k] for k in row.keys()}
            data = member_ports.shown(db, task, "task_created", None, dict(data, inputs=loads(data["inputs"])))
        elif kind == "candidate":
            text, head = kernel.read_candidate(task, args["path"])
            b = db.execute("SELECT base FROM branch WHERE task=?", (task,)).fetchone()
            data = {"text": None if text is None else text.decode("utf-8"), "head": head,
                    "base": b[0] if b else row["publication"]}
        elif kind == "file":
            text = kernel.read(task, args["path"])
            data = {"text": None if text is None else text.decode("utf-8")}
        elif kind == "checkpoint":
            data = kernel._checkpoint(task, with_inputs=True)
        elif kind == "refusals":
            data = kernel.refusals(task, args.get("checkpoint_id"))
        elif kind == "branches":
            data = kernel.branches(task)
        elif kind == "states":
            data = kernel.states(task or None)
        elif kind == "candidate_states":
            data = kernel.candidate_states(task)
        elif kind == "verification":
            data = kernel.verification(task, args["path"])
        elif kind == "relations":
            data = kernel.relations(task, args["parent"])
        elif kind == "changes":
            data = kernel.changes(task, args.get("parent", ""))
        elif kind == "scope":
            try:
                data = kernel.scope(task, args["path"], head=args.get("head"))
            except StaleWrite as exc:
                return {"result": STALE, "message": str(exc),
                        "findings": [finding("stale_read", "head", str(exc))]}
        elif kind == "outputs":
            data = kernel.outputs(task)
        elif kind == "earlier":
            done = args.get("done", "")
            data = kernel.earlier(task, args["process"], args["port"],
                                   [x for x in done.split(",") if x])
        elif kind == "review":
            data = kernel.review(task)
        elif kind == "publication_review":
            data = kernel.publication_review(task)

        elif kind == "tasks":
            data = review_reads.tasks(db, process_only=args.get("process_only") == "1")
        elif kind == "task_overview":
            data = review_reads.task_overview(db, task)
        elif kind == "task_events":
            data = review_reads.task_events(db, task)
        elif kind == "directory":
            data = review_reads.directory(db, args["path"], task, args.get("candidate") == "1")
        elif kind == "candidate_diff":
            data = review_reads.candidate_diff(db, task)
        elif kind == "referrers":
            data = review_reads.referrers(kernel, args["path"], task, args.get("candidate") == "1")
        elif kind == "assembly":
            data = review_reads.assembly(kernel, task)
        elif kind == "timeline":
            data = review_reads.timeline(kernel, task)
        elif kind == "walk":
            data = review_reads.walk(kernel, task)
        elif kind == "member_detail":
            data = review_reads.member_detail(kernel, args["path"], task)
        elif kind == "case_trace":
            data = review_reads.case_trace(kernel, args["path"], args["case"], task, int(args.get("n") or 0))
        elif kind == "assemblies":
            data = review_reads.assemblies(kernel) if "page" not in args else \
                review_reads.assemblies_page(kernel, int(args["page"]), args.get("snap"), task,
                                             versions_only=args.get("versions_only") == "1")
        elif kind == "library_tasks":
            data = review_reads.library_tasks(db, int(args["before"]) if "before" in args else None,
                                              history=args.get("history") == "1")
        elif kind == "task_requirement":
            data = review_reads.task_requirement(kernel, args["task_id"])
        elif kind == "assembly_currency":
            data = review_reads.assembly_currency(kernel, args["snap"])
        elif kind == "certification":
            data = kernel.certification(args["digest"])
        elif kind == "run_evidence":
            data = kernel.run_evidence(task)
        elif kind == "reverify":
            try:
                data = kernel.reverify(int(args["base"]), required=required,
                                       target=int(args["target"]) if "target" in args else None,
                                       task=task)
            except projections.Malformed as exc:
                return malformed([finding(exc.code, exc.field, str(exc))], str(exc))
        elif kind == "verifications":
            data = review_reads.verifications(kernel, args["path"])
        elif kind == "words":
            data = review_reads.words(kernel, getattr(kernel, "later_words", None))
        elif kind == "review_item":
            try:
                data = review_reads.review_item(kernel, task, args["checkpoint"], args.get("path"))
            except StaleWrite as exc:
                return {"result": STALE, "message": str(exc), "findings": []}
        else:       # the table names every kind
            raise AssertionError(kind)
    return {"result": "Read", "version": version, "data": data}


# -- HTTP --------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "rf-kernel-service"
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):       # quiet
        pass

    def _json(self, code, obj):
        data = canonical.text(obj, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if urlparse(self.path).path != "/command":
            return self._json(404, {"result": MALFORMED, "message": "no such endpoint",
                                    "findings": [finding("bad_value", "path", self.path)]})
        try:
            lengths = self.headers.get_all("Content-Length") or ["0"]
            if len(lengths) != 1 or self.headers.get("Transfer-Encoding"):
                raise ValueError("one Content-Length and no Transfer-Encoding")
            length = int(lengths[0])
            if not 0 <= length <= BODY_LIMIT:
                raise ValueError(f"Content-Length must be 0..{BODY_LIMIT}")

            raw = self.rfile.read(length) if length else b""
            if len(raw) != length:
                raise ValueError(f"body ended after {len(raw)} of {length} bytes")

            env = loads(raw, MAX_DEPTH) if length else None
        except TooDeep as exc:
            self.close_connection = True
            return self._json(400, malformed([finding("too_deep", "", str(exc))]))
        except (ValueError, UnicodeDecodeError) as exc:
            self.close_connection = True
            return self._json(400, malformed([finding("unreadable_json", "", str(exc))]))
        try:
            result = self.server.owner.call(lambda k: execute(k, env))
        except Exception as exc:        # a fault of the service, not of the request
            return self._json(500, {"result": FAULT, "message": f"{type(exc).__name__}: {exc}",
                                    "findings": []})
        self.server.after_command(env, result)
        self._json(200, result)

    def do_GET(self):
        url = urlparse(self.path)
        args = {k: v[-1] for k, v in parse_qs(url.query).items()}
        if url.path == "/read":
            try:
                multi = parse_qs(url.query, keep_blank_values=True, errors="strict")
            except UnicodeDecodeError as exc:
                return self._json(400, malformed([finding("bad_value", "query", str(exc))]))
            twice = sorted(k for k, v in multi.items() if len(v) > 1)
            if twice:
                return self._json(400, malformed([finding("repeated_field", k) for k in twice]))
            args = {k: v[0] for k, v in multi.items()}
            kind = args.pop("kind", None)
            try:
                out = self.server.owner.call(lambda k: read(k, kind, args))
            except Exception as exc:
                return self._json(500, {"result": FAULT,
                                        "message": f"{type(exc).__name__}: {exc}", "findings": []})
            return self._json(200, out)
        if url.path == "/stats":
            return self._json(200, self.server.owner.call(lambda k: {
                "events_read": k.store.events_read,
                "receipts": k.db.execute("SELECT count(*) FROM receipt").fetchone()[0]}))
        if url.path == "/events":
            return self._events(args)
        self._json(404, {"result": MALFORMED, "message": "no such endpoint",
                         "findings": [finding("bad_value", "path", url.path)]})

    def _events(self, args):
        last = self.headers.get("Last-Event-ID", args.get("from"))
        try:
            last = None if last in (None, "") else int(last)
        except ValueError:
            return self._json(400, malformed([finding("bad_value", "Last-Event-ID")]))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            for chunk in subscribe.stream(self.server.database, last,
                                          stopping=self.server.stopping):
                self.wfile.write(chunk.encode("utf-8"))     # one whole batch per write
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, owner, address, database):
        host = address[0]
        if not ipaddress.ip_address(host).is_loopback:
            raise ValueError(f"The service listens on the loopback interface only, not {host}")
        self.owner, self.database = owner, database
        self.stopping = threading.Event()
        super().__init__(address, Handler)

    def after_command(self, env, result):
        """A test seam: called after the command's commit, before the reply."""

    def shutdown(self):
        self.stopping.set()
        super().shutdown()


def check_words(words):
    ""

    if words is not None:
        try:
            Path(words).read_bytes()
        except OSError as exc:
            raise ValueError(f"Words snapshot not readable: {words} ({exc.strerror})") from None


def serve(var_dir, *, host_dir=None, port=0, ready=None, host="127.0.0.1", server_class=Server,
          words=None, later_words=None):
    ""


    check_words(words)
    owner = Owner(var_dir, host_dir, words, later_words)
    try:
        server = server_class(owner, (host, port), Path(var_dir) / "events.sqlite3")
    except BaseException:
        owner.close()
        raise
    info = None
    try:
        info = write_service_file(var_dir, server.server_address[1])
        if ready is not None:
            tmp = Path(str(ready) + ".tmp")
            tmp.write_text(str(server.server_address[1]))
            tmp.replace(ready)
        server.serve_forever(poll_interval=0.1)
    finally:
        server.server_close()
        remove_service_file(info)       # before the owner lock is released
        owner.close()
    return server


SERVICE_FILE = "service.json"


def write_service_file(var_dir, port):
    ""


    path = Path(var_dir) / SERVICE_FILE
    tmp = path.with_name(SERVICE_FILE + ".tmp")
    tmp.write_text(json.dumps({"port": port, "pid": os.getpid(),
                               "started": datetime.datetime.now(datetime.timezone.utc)
                               .strftime("%Y-%m-%dT%H:%M:%SZ")}))
    tmp.replace(path)
    return path


def remove_service_file(path):
    if path is not None:
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def start_in_thread(var_dir, *, host_dir=None, port=0, words=None, later_words=None):
    """For tests and measurements in one process: (server, thread, url)."""
    check_words(words)
    owner = Owner(var_dir, host_dir, words, later_words)
    server = Server(owner, ("127.0.0.1", port), Path(var_dir) / "events.sqlite3")
    th = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1},
                          daemon=True)
    info = write_service_file(var_dir, server.server_address[1])
    th.start()

    def stop():
        server.shutdown()
        server.server_close()
        remove_service_file(info)
        owner.close()
    server.stop = stop
    return server, th, f"http://127.0.0.1:{server.server_address[1]}"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="rf_kernel.service")
    ap.add_argument("var")
    ap.add_argument("--host-dir")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--ready")
    ap.add_argument("--words", help="the initial words snapshot file; must be readable")
    ap.add_argument("--later-words", help="the later words file read by the `words` "
                    "read kind; may be absent")
    a = ap.parse_args(argv)
    try:
        check_words(a.words)
    except ValueError as exc:
        ap.exit(2, f"rf_kernel.service: refused to start: {exc}\n")



    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        serve(a.var, host_dir=a.host_dir, port=a.port, ready=a.ready, words=a.words,
              later_words=a.later_words)
    except (ValueError, OSError, sqlite3.Error) as exc:
        ap.exit(2, f"rf_kernel.service: refused to start: {exc}\n")


if __name__ == "__main__":
    sys.exit(main())
