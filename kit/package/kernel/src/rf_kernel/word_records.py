"""Verbatim records in the existing words stream.

The owner supplies the writer identity and appointments outside the record.
They cover transcription only. A successful reference check establishes the
identity of the source text and makes no decision about its interpretation.
"""

import hashlib
import re
from contextlib import closing
from types import MappingProxyType

from .canonical import digest, loads


_FIELDS = {"id", "text", "source", "speaker", "said_at", "question"}
_OPTIONAL = {"note", "corrects"}
_STAMP = {"owner", "recorder", "digest"}
_SHA256 = re.compile("[0-9a-f]{64}")


def _refuse(code, message, path):
    # Loader and projection code both use this module.
    from .projections import Refused
    raise Refused(code, message, path)


def text_digest(text):
    """Hash the literal UTF-8 bytes, retaining whitespace and line endings."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _identifier(value, path):
    from .loader import valid_id
    if not valid_id(value):
        _refuse("bad_word_ref", "Expected a word id matching [a-z][a-z0-9_]*", path)


def _reference(ref, path):
    if type(ref) is not dict or ref.keys() != {"id", "digest"}:
        _refuse("bad_word_ref", "A word reference requires exactly id and digest", path)
    _identifier(ref["id"], path + "/id")
    if type(ref["digest"]) is not str or not _SHA256.fullmatch(ref["digest"]):
        _refuse("bad_word_ref", "Expected a lowercase SHA-256 text digest", path + "/digest")


def validate_refs(refs, path="word_refs"):
    """Check the declared array alone. Call only when the field is present."""
    if type(refs) is not list or not refs:
        _refuse("bad_word_ref", "Expected a nonempty array of word references", path)
    seen = set()
    for n, ref in enumerate(refs):
        here = f"{path}/{n}"
        _reference(ref, here)
        if ref["id"] in seen:
            _refuse("bad_word_ref", "Duplicate word id", here + "/id")
        seen.add(ref["id"])


def _named(value, roles):
    if type(value) is not str:
        return False
    role, _, name = value.partition(":")
    return role in roles and bool(name.strip())


def _record_fields(record):
    if (type(record) is not dict or not _FIELDS <= record.keys()
            or record.keys() - _FIELDS - _OPTIONAL):
        _refuse("bad_word_record", "Expected id, text, source, speaker, said_at, question "
                "and optionally note and corrects", "params/record")
    _identifier(record["id"], "params/record/id")
    for key in ("text", "source", "speaker", "said_at", "question", "note"):
        if (key == "note" and key not in record) or (key == "question" and record[key] is None):
            continue
        if type(record[key]) is not str or not record[key].strip():
            _refuse("bad_word_record", f"Expected nonblank {key}", "params/record/" + key)
    if "corrects" in record:
        _reference(record["corrects"], "params/record/corrects")


def make_event(record, *, actor, owner, authorized=()):
    """Build the owner-stamped event. Appending requires the plan in record()."""
    from .store import Event
    if (not _named(owner, ("person",)) or not _named(actor, ("person", "agent"))
            or type(authorized) not in (tuple, list, set, frozenset)
            or not all(_named(name, ("person", "agent")) for name in authorized)
            or (actor != owner and actor not in authorized)):
        _refuse("recorder_denied", "Recording requires the owner or an appointed recorder",
                "actor")
    _record_fields(record)
    body = dict(record, recorder=actor, owner=owner, digest=text_digest(record["text"]))
    if "corrects" in body:
        body["corrects"] = dict(body["corrects"])
    subject = "words/" + body["id"]
    return Event("words_recorded", subject, subject, body, stream="words",
                 actor=actor, by_hand=True)


def record(store, record, *, actor, owner, authorized=()):
    """Append one record under the store writer lock. Return its committed event."""
    if store.repo is not None and not store.disk_owner():
        _refuse("recorder_denied",
                "Recording is restricted to isolated memory stores or an active disk owner",
                "actor")
    event = make_event(record, actor=actor, owner=owner, authorized=authorized)

    def plan(writer):
        ctx = writer.ctx
        if getattr(ctx, "pending_words", None) is not None:
            raise ValueError("Another word record is pending")
        seq = writer.db.execute("SELECT max(seq)+1 FROM event").fetchone()[0]
        ctx.pending_words = (seq, actor, digest(event.body))
        try:
            yield event
        finally:
            ctx.pending_words = None

    # A failed append can retain the suspended generator in a traceback.
    # Clear the claim on exit even when Store never asks for a second event.
    with closing(plan(store)) as pending:
        return store.append(plan=lambda _: pending)[0]


def _read(db, identifier, path):
    # Only the physical row survives every rollback. The two head lookups see
    # the projection *at this event* even when replay has preloaded future rows.
    row = db.execute(
        "SELECT e.seq, e.at, e.body, e.to_digest, h.digest "
        "FROM event e LEFT JOIN subject_head h ON h.stream=e.stream AND h.subject=e.subject "
        "WHERE e.stream='words' AND e.subject=?", ("words/" + identifier,)).fetchone()
    if row is None:
        _refuse("word_missing", f"Missing word record {identifier}", path)
    seq, at, raw, expected, head = row
    body = loads(raw)
    if body["id"] != identifier or body["digest"] != text_digest(body["text"]):
        _refuse("word_mismatch", f"Inconsistent word record {identifier}", path)
    if head is not None and head != expected:
        _refuse("word_mismatch", f"Inconsistent word head {identifier}", path)
    status, successor = "rolled_back", None
    if head is not None:
        # IDs are ASCII. This range uses the existing (stream, subject) index
        # and cannot include a longer original id with the same prefix.
        prefix = "corrected/" + identifier + "/"
        marker = db.execute(
            "SELECT subject FROM subject_head WHERE stream='words' AND subject>=? AND subject<?",
            (prefix, prefix + "\uffff")).fetchone()
        status = "active" if marker is None else "corrected"
        if marker is not None:
            successor = marker[0].rsplit("/", 1)[1]
    return dict(body, seq=seq, at=at, status=status, corrected_by=successor)


def get(db, identifier):
    """Read the physical original and its status within the caller's snapshot."""
    _identifier(identifier, "params/id")
    return _read(db, identifier, "params/id")


def _resolve(db, ref, path):
    source = _read(db, ref["id"], path + "/id")
    if source["status"] != "active":
        _refuse("word_inactive", f"Inactive word record {ref['id']}", path + "/id")
    if source["digest"] != ref["digest"]:
        _refuse("word_mismatch", f"Wrong text digest for {ref['id']}", path + "/digest")


def check_refs(db, refs, path="word_refs"):
    """Verify explicit references at admission, including frozen loader data."""
    if type(refs) is tuple and all(type(r) is MappingProxyType for r in refs):
        refs = [dict(r) for r in refs]
    validate_refs(refs, path)
    for n, ref in enumerate(refs):
        _resolve(db, ref, f"{path}/{n}")


def apply(db, e, ctx=None, fill=False):
    """Reduce a record. Store handles its primary head and the event insert.

    The secondary correction marker is derived in the same transaction. The
    same savepoints and resets as other heads undo and reconstruct it. Replay
    checks the historical stamp without consulting today's appointment list.
    """
    body = e["body"]
    if fill and getattr(ctx, "pending_words", None) != (e["seq"], e["actor"], digest(body)):
        _refuse("recorder_denied", "No matching owner recording plan", "actor")
    if (e["kind"] != "words_recorded" or e["stream"] != "words"
            or e["by_hand"] != 1 or e["from_digest"] is not None
            or not _STAMP <= body.keys() or e["actor"] != body["recorder"]
            or not _named(body["owner"], ("person",))
            or not _named(e["actor"], ("agent", "person"))):
        _refuse("bad_word_record", "Invalid word recording stamp", "params/record")
    _record_fields({k: v for k, v in body.items() if k not in _STAMP})
    subject = "words/" + body["id"]
    if (e["task_id"] != subject or e["subject"] != subject
            or body["digest"] != text_digest(body["text"])):
        _refuse("bad_word_record", "Word identity or text digest differs", "params/record")
    # Include earlier physical records even when rolled back. Exclude this
    # event itself and all future rows already present in a replay copy.
    if db.execute("SELECT 1 FROM event WHERE stream='words' AND subject=? AND seq<? LIMIT 1",
                  (subject, e["seq"])).fetchone():
        _refuse("word_id_used", "A word id may only be recorded once", "params/record/id")
    if "corrects" in body:
        old = body["corrects"]
        _resolve(db, old, "params/record/corrects")
        marker = f"corrected/{old['id']}/{body['id']}"
        db.execute("INSERT INTO subject_head VALUES ('words', ?, ?)", (marker, digest(body)))
    return body
