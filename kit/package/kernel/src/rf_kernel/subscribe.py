""













import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from . import canonical, member_ports

BATCH = 200
POLL = 0.05         # seconds between PRAGMA data_version checks while idle
KEEPALIVE = 15.0    # seconds between comment lines, so a closed client is noticed
ZERO = "0" * 64


class End(Exception):
    """The stream cannot continue without a silent gap. The message is the stated reason."""


def connect(database):
    db = sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True,
                         isolation_level=None, check_same_thread=False)
    db.execute("PRAGMA query_only=1")
    return db


def tip(db):
    row = db.execute("SELECT seq, hash FROM event ORDER BY seq DESC LIMIT 1").fetchone()
    return tuple(row) if row else (-1, ZERO)


def _containing(db, seq):
    ""

    row = db.execute("SELECT first_seq, last_seq FROM receipt WHERE first_seq <= ? "
                     "ORDER BY first_seq DESC LIMIT 1", (seq,)).fetchone()
    return (row[0], row[1]) if row and row[1] >= seq else None


def _batches(db, lo, hi):
    """[(first, last)] covering lo..hi: the receipt ranges there (one
    indexed range read), and every event outside a receipt (bootstrap,
    writes made before the service) as a batch of its own."""
    spans = {}
    first = _containing(db, lo)
    if first:
        spans[first[0]] = first
    for a, b in db.execute("SELECT first_seq, last_seq FROM receipt WHERE first_seq BETWEEN ? AND ? "
                           "ORDER BY first_seq", (lo, hi)):
        spans[a] = (a, b)
    out, seq = [], lo
    for a, b in sorted(spans.values()):
        while seq < a:
            out.append((seq, seq))
            seq += 1
        if b >= seq:
            out.append((max(a, seq), b) if a >= seq else (a, b))
            seq = b + 1
    while seq <= hi:
        out.append((seq, seq))
        seq += 1
    return out


def rows_after(db, last, limit=BATCH):
    """Events after seq `last` in seq order, never stopping inside a batch."""
    sql = ("SELECT seq, hash, kind, task_id, actor, prev_hash, body, step FROM event "
           "WHERE seq > ? ORDER BY seq LIMIT ?")
    rows = db.execute(sql, (last, limit)).fetchall()
    if rows:
        span = _containing(db, rows[-1][0])
        if span and span[1] > rows[-1][0]:
            rows += db.execute("SELECT seq, hash, kind, task_id, actor, prev_hash, body, step "
                               "FROM event WHERE seq > ? AND seq <= ? ORDER BY seq",
                               (rows[-1][0], span[1])).fetchall()
    return rows


def _event(row, db=None):
    seq, hash_, kind, task, actor, _, body, *step = row
    out = dict(seq=seq, hash=hash_, kind=kind, task=task, actor=actor)
    if kind == "rollback":
        out["target"] = json.loads(body).get("target")
    if kind == "step_output" and db is not None and (members := member_ports.changed(db, task, step[0], body)):
        out["members"] = members        # derived: the variables this step wrote
    return out


def message(span, rows, db=None):
    ""

    data = canonical.text({"batch": list(span), "events": [_event(r, db) for r in rows]}, separators=(",", ":"))
    return f"id: {span[1]}\ndata: {data}\n\n"


def end(reason):
    return "event: end\ndata: " + json.dumps(dict(reason=reason), ensure_ascii=False) + "\n\n"


def start(db, last):
    ""


    seq, hash_ = tip(db)
    if last is None:
        return seq, hash_
    if last == -1:
        return -1, ZERO
    if last > seq or last < -1:
        raise End(f"The store has no event {last}; its last event is {seq}.")
    span = _containing(db, last)
    if span is not None and span[1] > last:
        last = span[0] - 1
        if last == -1:
            return -1, ZERO
    return last, db.execute("SELECT hash FROM event WHERE seq=?", (last,)).fetchone()[0]


def read(db, last, last_hash):
    """One consistent read of the next events, with the no-gap checks;
    returns [(batch end, its hash, message)], one message per batch."""
    db.execute("BEGIN")
    try:
        if last >= 0:
            still = db.execute("SELECT hash FROM event WHERE seq=?", (last,)).fetchone()
            if still is None or still[0] != last_hash:
                raise End(f"Event {last} is no longer the event this stream sent; "
                          "reopen from the current tip.")
        rows = rows_after(db, last)
        previous, previous_hash = last, last_hash
        for row in rows:
            seq, hash_, prev_hash = row[0], row[1], row[5]
            if seq != previous + 1 or prev_hash != previous_hash:
                raise End(f"Gap or broken chain after event {previous}.")
            previous, previous_hash = seq, hash_
        if not rows:
            return []
        by_seq = {r[0]: r for r in rows}
        out = []
        for a, b in _batches(db, rows[0][0], rows[-1][0]):
            part = [by_seq[q] for q in range(a, b + 1) if q in by_seq]
            out.append((b, by_seq[b][1], message((a, b), part, db)))
        return out
    finally:
        db.execute("COMMIT")


def stream(database, last=None, *, stopping=None, poll=POLL, keepalive=KEEPALIVE,
           clock=time.monotonic):
    """Yield SSE text chunks, each a whole batch. Ends with an `end` event
    (stated reason) instead of skipping anything."""
    with closing(connect(database)) as db:
        try:
            last, last_hash = start(db, last)
        except End as reason:
            yield end(str(reason))
            return
        yield f"retry: 1000\n: from {last}\n\n"
        version, quiet = None, clock()
        while not (stopping and stopping.is_set()):
            current = db.execute("PRAGMA data_version").fetchone()[0]
            if current != version:
                version = current
                try:
                    chunks = read(db, last, last_hash)
                except End as reason:
                    yield end(str(reason))
                    return
                for seq, hash_, text in chunks:
                    last, last_hash = seq, hash_
                    yield text          # one whole batch per write
                if chunks:
                    quiet = clock()
                    version = None          # there may be more to read now
                    continue
            if clock() - quiet >= keepalive:
                quiet = clock()
                yield ": keep\n\n"
            time.sleep(poll)
