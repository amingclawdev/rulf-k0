"""Consume a separately deployed, counted store-transition assessment."""

import hashlib
import os
import re
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryFile

from . import installation
from .canonical import MAX_DEPTH, canonical_bytes, digest, file_digest, loads

IDENTITY_FIELDS = frozenset(
    "host_manifest runtime_profile publication member interface method cases verification".split()
)
_ARTIFACTS = frozenset(
    "bridge python archive host_manifest runtime_profile review publication verification index".split()
)
_DIGEST = re.compile(r"[0-9a-f]{64}")
_TOKEN = re.compile(r"[ -~]{1,96}")
_METADATA_LIMIT = 2**20
# These are protocol ceilings. The separate deployment supplies its actual,
# potentially smaller limits, which the bridge checks against its loaded runner.
_OUTPUT_LIMIT = 2**20
_INPUT_LIMIT = 16 * _OUTPUT_LIMIT
_OUTER_OVERHEAD = 8192


def _paths(parent, names):
    return {f"{parent}.{name}" for name in names.split()}


_RECORDS = {
    "$": "schema operation intent source target evaluator prior_writer predecessor carrier transition_evidence",
    "intent": "store format tip target_manifest target_profile evaluator basis",
    "intent.basis": "inventory origin",
    "source": "store format tip verified_tip words shape histories required_profile snapshot",
    "evaluator": " ".join(IDENTITY_FIELDS),
    "prior_writer": "store format tip manifest profile coverage other_profiles origin inventory",
    "carrier": "store tip open_runs",
    "transition_evidence": (
        "mode store tip source_format target_format prior_manifest prior_profile prior_inventory "
        "source_shape source_histories words target_manifest target_profile target_shape "
        "source_snapshot inventory origin"
    ),
}
for _installation in ("target", "predecessor"):
    _RECORDS[_installation] = "manifest capture profile words write_shape"
    _RECORDS[f"{_installation}.profile"] = (
        "store_format retention_format definition_format events append bindings dependencies "
        "histories python budgets"
    )
    _RECORDS[f"{_installation}.profile.python"] = "implementation version executable worker sqlite platform"
    _RECORDS[f"{_installation}.profile.budgets"] = (
        "system_runs command_ms call_depth method_ms case_ms verify_ms verify_runs method_bytes "
        "output_bytes json_depth"
    )
for _record, _members in tuple(_RECORDS.items()):
    for _child in set(_members.split()) & {"tip", "verified_tip", "words"}:
        _RECORDS[f"{_record}.{_child}"] = "kind digest" if _child == "words" else "seq hash"

_FIELDS = set(_RECORDS["$"].split())
for _record, _members in _RECORDS.items():
    if _record != "$":
        _FIELDS.update(_paths(_record, _members))

_MISSING = {
    "field_absent": _FIELDS,
    "field_malformed": _FIELDS,
    "field_unexpected": _RECORDS.keys(),
    "source_changed": _paths("source", "store format tip"),
    "target_changed": {"target.manifest"},
    "evaluator_changed": {"evaluator"},
    "lineage_mismatch": _paths("prior_writer", "store format tip manifest profile"),
    "lineage_incomplete": {"prior_writer.coverage"},
    "carrier_scope": _paths("carrier", "store tip"),
    "transition_evidence_mismatch": _paths(
        "transition_evidence",
        "store tip source_format source_shape source_histories words source_snapshot "
        "target_manifest target_profile target_format target_shape inventory origin "
        "prior_manifest prior_profile prior_inventory",
    ),
}
_UNSUPPORTED = {
    "unsupported_value": {
        "schema", "operation", "target.profile.retention_format", "target.profile.definition_format",
        "target.profile.python.implementation", "predecessor.profile.definition_format",
        "predecessor.profile.python.implementation",
    },
    "format_pair": {"source.format"},
    "profile_mismatch": {"target.profile"},
    "projection_tip": {"source.verified_tip"},
    "history_not_covered": {"target.profile.histories", "predecessor.profile.histories"},
    "initial_words": {"target.words", "predecessor.words"},
    "mixed_lineage": {"prior_writer.other_profiles"},
    "source_shape": {"source.shape"},
    "origin_out_of_scope": {"prior_writer.origin"},
    "carrier_open": {"carrier.open_runs"},
    "mode_out_of_scope": {"transition_evidence.mode"},
}
_EFFECTS = {
    ("write", 8, 8): "append",
    ("write", 9, 9): "append",
    ("upgrade", 6, 9): "upgrade",
    ("upgrade", 8, 9): "upgrade",
    ("upgrade", 9, 9): "no_change",
    ("write", 10, 10): "append",
    ("upgrade", 10, 10): "no_change",
}


class AssessmentRefusal(ValueError):
    """The selected evaluator or its response could not be consumed."""

    def __init__(self, message, *, input_bytes=None, output_bytes=None, evidence=None):
        super().__init__(message)
        self.input_bytes = input_bytes
        self.output_bytes = output_bytes
        self.evidence = evidence


@dataclass(frozen=True)
class AssessmentRun:
    input_bytes: bytes
    output_bytes: bytes
    _evidence_bytes: bytes

    @property
    def assessment(self):
        return loads(self.output_bytes)

    @property
    def evidence(self):
        return loads(self._evidence_bytes)


def _require(condition, message):
    if not condition:
        raise AssessmentRefusal(message)


def _closed(value, fields, name):
    _require(type(value) is dict and set(value) == set(fields), f"Invalid {name} record")


def _is_digest(value):
    return type(value) is str and _DIGEST.fullmatch(value) is not None


def _is_token(value):
    return type(value) is str and _TOKEN.fullmatch(value) is not None


def _effect(transition):
    try:
        operation = transition["operation"]
        source = transition["source"]["format"]
        target = transition["target"]["profile"]["store_format"]
    except (KeyError, TypeError):
        return None
    if type(operation) is str and type(source) is int and type(target) is int:
        return _EFFECTS.get((operation, source, target))


def validate_assessment(transition, assessment):
    """Validate binding, closed wire structure and output invariants."""
    _closed(assessment, ("schema", "status", "effect", "findings", "input_digest"), "assessment")
    _require(all(type(assessment[field]) is str for field in ("schema", "status", "effect"))
             and assessment["schema"] == "store-transition-assessment/1", "Invalid assessment schema or tags")
    _require(type(transition) is dict, "Transition must be a record")
    try:
        input_digest = digest(transition)
    except (ValueError, RecursionError) as exc:
        raise AssessmentRefusal("Transition cannot be canonically bound") from exc
    _require(_is_digest(assessment["input_digest"]) and assessment["input_digest"] == input_digest,
             "Assessment input digest differs from the supplied transition")
    findings = assessment["findings"]
    _require(type(findings) is list, "Assessment findings must be a list")
    triples, suppressed = [], set()
    for finding in findings:
        _closed(finding, ("path", "kind", "code"), "assessment finding")
        path, kind, code = finding["path"], finding["kind"], finding["code"]
        _require(all(_is_token(item) for item in (path, kind, code)), "Invalid assessment finding token")
        vocabulary = {"missing": _MISSING, "unsupported": _UNSUPPORTED}.get(kind, {})
        _require(path in vocabulary.get(code, ()), f"Invalid assessment finding {kind}/{code} at {path}")
        triples.append((path, kind, code))
        if path in _RECORDS and code in ("field_absent", "field_malformed"):
            suppressed.add(path)
    _require(triples == sorted(set(triples)), "Assessment findings must be sorted and unique")
    for path, _, _ in triples:
        parents = path.split(".")[:-1]
        _require(not any(".".join(parents[:n]) in suppressed for n in range(1, len(parents) + 1)),
                 "Assessment finding descends from an absent or malformed record")
    kinds = {kind for _, kind, _ in triples}
    status, effect = assessment["status"], assessment["effect"]
    if status == "supported":
        _require(not findings and transition.get("schema") == "store-transition/1"
                 and type(effect) is str and effect == _effect(transition),
                 "Invalid supported assessment effect or findings")
    elif status == "missing":
        _require(effect == "none" and kinds == {"missing"}, "Invalid missing assessment")
    else:
        _require(status == "unsupported" and effect == "none" and "unsupported" in kinds,
                 "Invalid assessment status or effect")


def _location(value, *, directory=False):
    _require(type(value) is str and Path(value).is_absolute(), "Evaluator requires an absolute locator")
    path = Path(value)
    _require(str(path.resolve(strict=True)) == value and (path.is_dir() if directory else path.is_file()),
             f"Evaluator locator must be a resolved {'directory' if directory else 'file'}: {value}")
    return path


def _artifact(ref, name, *, metadata=False):
    _closed(ref, ("path", "sha256"), f"{name} locator")
    _require(_is_digest(ref["sha256"]), f"Invalid evaluator {name} artifact digest")
    path = _location(ref["path"])
    if metadata:
        with path.open("rb") as stream:
            content = stream.read(_METADATA_LIMIT + 1)
        _require(len(content) <= _METADATA_LIMIT, f"Evaluator {name} artifact exceeds byte bound")
        actual = hashlib.sha256(content).hexdigest()
    else:
        content = path
        actual = file_digest(path)
    _require(actual == ref["sha256"], f"Evaluator {name} artifact bytes changed")
    return content


def _resolve(evaluator_pin, transition, review_scope):
    _closed(evaluator_pin, ("identity", "import_root", "artifacts"), "evaluator pin")
    identity, refs = evaluator_pin["identity"], evaluator_pin["artifacts"]
    _closed(identity, IDENTITY_FIELDS, "evaluator identity")
    _require(all(_is_digest(value) for value in identity.values()), "Invalid evaluator identity digest")
    intent = transition.get("intent")
    _require(type(intent) is dict and intent.get("evaluator") == digest(identity)
             and transition.get("evaluator") == identity, "Supplied transition names a different evaluator")
    _closed(refs, _ARTIFACTS, "evaluator deployment artifacts")
    _location(evaluator_pin["import_root"], directory=True)
    for label, ref in refs.items():
        _closed(ref, ("path", "sha256"), f"{label} locator")
        _require(_is_digest(ref["sha256"]), f"Invalid evaluator {label} artifact digest")
    review = loads(_artifact(refs["review"], "review", metadata=True))
    _closed(review, ("schema", "scope", "decision", "reviewer", "deployment", "originals"),
            "evaluator deployment review")
    bound = {**evaluator_pin, "artifacts": {k: v for k, v in refs.items() if k != "review"}}
    _require(review["schema"] == "store-transition-evaluator-review/1" and review["scope"] == review_scope
             and review["decision"] == "approve-offline-assessment" and _is_token(review["reviewer"])
             and review["deployment"] == digest(bound), "Evaluator has no matching scoped deployment review")
    _originals(review["originals"], "review")
    runtime = loads(_artifact(refs["runtime_profile"], "runtime profile", metadata=True))
    _closed(runtime, ("schema", "host_manifest", "publication", "verification", "execution", "originals"),
            "verification runtime profile")
    _require(runtime["schema"] == "store-transition-evaluator-verification-runtime/1"
             and digest(runtime) == identity["runtime_profile"]
             and all(runtime[key] == identity[key] for key in ("host_manifest", "publication", "verification")),
             "Evaluator verification environment is unavailable for the pinned proof")
    _originals(runtime["originals"], "verification launch")
    budget = runtime["execution"]["bounds"]
    case, method, verify, limit = (
        budget[k] for k in ("case_ms", "method_ms", "verify_ms", "output_bytes")
    )
    _require(all(type(n) is int and n > 0 for n in (case, method, verify, limit))
             and max(case, method, verify) <= 30000 and limit <= _OUTPUT_LIMIT,
             "Evaluator transport bounds exceed the established ceiling")
    interpreter = _artifact(refs["python"], "interpreter")
    bridge = _artifact(refs["bridge"], "bridge")
    return interpreter, bridge, 16 * limit, limit, (verify + min(case, method)) / 1000


def _originals(refs, label):
    _require(type(refs) is list and 1 <= len(refs) <= 16, f"Missing evaluator {label} originals")
    for ref in refs:
        _artifact(ref, f"{label} original", metadata=True)


def assess(evaluator_pin, transition):
    """Run one transition through the separate, installation-controlled evaluator."""
    input_bytes = output_bytes = evidence = None
    try:
        _require(type(transition) is dict, "Transition must be a record")
        input_bytes = canonical_bytes(transition, MAX_DEPTH)
        _require(len(input_bytes) <= _INPUT_LIMIT, "Transition exceeds evaluator input limit")
        # Snapshot caller-owned mappings before validating the reviewed deployment.
        evaluator_pin = loads(canonical_bytes(evaluator_pin, MAX_DEPTH))
        transition = loads(input_bytes, MAX_DEPTH)
        evidence = {"pin": evaluator_pin}
        installed = installation.installed_profile()
        policy = installed._transition_policy()
        target = transition.get("target")
        _require(type(target) is dict
                 and all(target.get(key) == value for key, value in installed.facts().items()),
                 "Assessment target differs from the measured installation")
        interpreter, bridge, input_limit, output_limit, timeout = _resolve(
            evaluator_pin, transition, policy["review_scope"])
        request = canonical_bytes({"pin": evaluator_pin, "transition": transition})
        _require(len(request) <= input_limit, "Evaluator request exceeds transport input limit")
        installed.recheck()
        with TemporaryFile() as stdout, TemporaryFile() as stderr:
            with subprocess.Popen(
                [str(interpreter), "-I", "-S", "-B", str(bridge), str(output_limit + _OUTER_OVERHEAD)],
                stdin=subprocess.PIPE, stdout=stdout, stderr=stderr, env={}, cwd="/",
                start_new_session=True,
            ) as process:
                timed_out = False
                try:
                    process.communicate(request, timeout=timeout)
                except BaseException as exc:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
                    if not isinstance(exc, subprocess.TimeoutExpired):
                        raise
                    timed_out = True
            stdout.seek(0)
            output_bytes = stdout.read(output_limit + _OUTER_OVERHEAD + 1)
            stderr.seek(0)
            diagnostic = stderr.read(_OUTER_OVERHEAD + 1)
        _require(len(output_bytes) <= output_limit + _OUTER_OVERHEAD,
                 "Evaluator response exceeds transport output limit")
        if diagnostic:
            evidence["diagnostic"] = diagnostic[:_OUTER_OVERHEAD].decode("utf-8", errors="replace")
        _require(not timed_out, "Evaluator bridge exceeded its transport deadline")
        _require(process.returncode == 0 and not diagnostic,
                 f"Evaluator bridge refused{': ' + evidence['diagnostic'].strip() if diagnostic else ''}")
        response = loads(output_bytes)
        _require(canonical_bytes(response) == output_bytes, "Evaluator transport output is not canonical")
        _closed(response, ("assessment", "evidence"), "evaluator response")
        checked = response["evidence"]
        _closed(checked, ("identity", "archive", "publication_seq", "verification_seq", "tip"),
                "evaluator response evidence")
        tip = checked["tip"]
        _require(checked["identity"] == evaluator_pin["identity"]
                 and checked["archive"] == evaluator_pin["artifacts"]["archive"]["sha256"]
                 and type(tip) is list and len(tip) == 2 and type(tip[0]) is int and _is_digest(tip[1])
                 and type(checked["verification_seq"]) is int and type(checked["publication_seq"]) is int
                 and 0 < checked["verification_seq"] < checked["publication_seq"] <= tip[0],
                 "Evaluator response names different or invalid bound originals")
        evidence["observed"] = checked
        assessment = response["assessment"]
        validate_assessment(transition, assessment)
        assessment_bytes = canonical_bytes(assessment)
        _require(len(assessment_bytes) <= output_limit, "Assessment exceeds the evaluator output limit")
        installed.recheck()
        return AssessmentRun(input_bytes, assessment_bytes, canonical_bytes(evidence))
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        raise AssessmentRefusal(str(exc), input_bytes=input_bytes, output_bytes=output_bytes,
                                evidence=evidence) from exc
