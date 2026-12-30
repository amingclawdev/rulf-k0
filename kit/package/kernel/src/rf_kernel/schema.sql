-- Event source. Append-only.
-- The writer trigger calls rf_kernel_pending_hash.

CREATE TABLE event (
  seq          INTEGER PRIMARY KEY,
  stream       TEXT NOT NULL CHECK (stream IN ('words','library','runs')),
  kind         TEXT NOT NULL,
  subject      TEXT NOT NULL,
  task_id      TEXT,
  step         TEXT,
  execution    TEXT,
  actor        TEXT NOT NULL,
  by_hand      INTEGER NOT NULL DEFAULT 0,
  from_digest  TEXT,
  to_digest    TEXT,
  body         TEXT NOT NULL,
  prev_hash    TEXT NOT NULL,
  hash         TEXT NOT NULL UNIQUE,
  at           TEXT NOT NULL
);

CREATE INDEX events_by_subject ON event (stream, subject, seq);
CREATE INDEX events_by_task ON event (task_id, seq);
CREATE INDEX rollbacks ON event (seq) WHERE kind = 'rollback';

CREATE TRIGGER immutable_update BEFORE UPDATE ON event
BEGIN
  SELECT RAISE(ABORT, 'event is append-only');
END;

CREATE TRIGGER immutable_delete BEFORE DELETE ON event
BEGIN
  SELECT RAISE(ABORT, 'event is append-only');
END;

CREATE TRIGGER append_only_writer BEFORE INSERT ON event
WHEN NEW.hash IS NOT rf_kernel_pending_hash()
BEGIN
  SELECT RAISE(ABORT, 'use Store.append');
END;

-- Only a host that registers
-- this function (format 2 or later) can append an event; an older host
-- stops here, before its write, without knowing anything new. The
-- format is also PRAGMA user_version, read at open (store.STORE_FORMAT).
CREATE TRIGGER store_format_2 BEFORE INSERT ON event
BEGIN
  SELECT rf_kernel_store_format_2();
END;

CREATE TRIGGER contiguous_insert BEFORE INSERT ON event
WHEN NEW.seq <> COALESCE((SELECT max(seq) + 1 FROM event), 0)
  OR NEW.prev_hash <> COALESCE((SELECT hash FROM event ORDER BY seq DESC LIMIT 1),
                               printf('%064d', 0))
  OR EXISTS (SELECT 1 FROM event WHERE hash = NEW.hash)
BEGIN
  SELECT RAISE(ABORT, 'event must extend the chain');
END;

-- The receipt of each committed command, written in the
-- transaction of its events and kept with the physical history (not
-- derived, never rebuilt, never undone by a rollback); immutable.
CREATE TABLE receipt (
  command_id      TEXT PRIMARY KEY,
  request_digest  TEXT NOT NULL,
  first_seq       INTEGER NOT NULL,
  last_seq        INTEGER NOT NULL,
  result          TEXT NOT NULL
);
-- A batch is found by position (subscription, rollback check).
CREATE UNIQUE INDEX IF NOT EXISTS receipt_range ON receipt (first_seq, last_seq);

CREATE TRIGGER receipt_update BEFORE UPDATE ON receipt
BEGIN
  SELECT RAISE(ABORT, 'receipt is immutable');
END;

CREATE TRIGGER receipt_delete BEFORE DELETE ON receipt
BEGIN
  SELECT RAISE(ABORT, 'receipt is immutable');
END;

-- Format 10. The records beside the events, in one hash chain (store.ledger_add):
-- each receipt, each refused hand-back of an agent or a person. Like receipts: not derived, never rebuilt, never undone by a rollback.
CREATE TABLE ledger (
  n           INTEGER PRIMARY KEY,
  kind        TEXT NOT NULL CHECK (kind IN ('receipt','refusal')),
  key         TEXT NOT NULL,
  content     TEXT NOT NULL,
  event_seq   INTEGER NOT NULL,
  event_hash  TEXT NOT NULL,
  prev_hash   TEXT NOT NULL,
  hash        TEXT NOT NULL
);
CREATE TRIGGER ledger_extends BEFORE INSERT ON ledger
WHEN NEW.n <> COALESCE((SELECT max(n) + 1 FROM ledger), 0)
  OR NEW.prev_hash <> COALESCE((SELECT hash FROM ledger ORDER BY n DESC LIMIT 1),
                               printf('%064d', 0))
BEGIN
  SELECT RAISE(ABORT, 'a record must extend the ledger');
END;
CREATE TRIGGER ledger_update BEFORE UPDATE ON ledger
BEGIN
  SELECT RAISE(ABORT, 'the ledger is append-only');
END;
CREATE TRIGGER ledger_delete BEFORE DELETE ON ledger
BEGIN
  SELECT RAISE(ABORT, 'the ledger is append-only');
END;
-- n: its place in the ledger. answer: digest of the outputs that were refused.
-- message: as answered. detail: what the finding says beyond it, or empty.
-- failed_seq, failed_hash: the event this refusal caused, or null.
-- counted: 1 when the holder's own answer at the open checkpoint was refused.
CREATE TABLE refusal (
  n               INTEGER PRIMARY KEY,
  task_id         TEXT NOT NULL,
  checkpoint      TEXT NOT NULL,
  step            TEXT NOT NULL,
  execution       TEXT NOT NULL,
  actor           TEXT NOT NULL,
  command_id      TEXT,
  request_digest  TEXT,
  code            TEXT NOT NULL,
  path            TEXT NOT NULL,
  message         TEXT NOT NULL,
  detail          TEXT NOT NULL,
  answer          TEXT,
  counted         INTEGER NOT NULL CHECK (counted IN (0,1)),
  failed_seq      INTEGER UNIQUE,
  failed_hash     TEXT,
  at              TEXT NOT NULL
);
CREATE INDEX refusals_by_task ON refusal (task_id, checkpoint, n);
CREATE INDEX refusals_by_command ON refusal (command_id) WHERE command_id IS NOT NULL;
CREATE TRIGGER refusal_update BEFORE UPDATE ON refusal
BEGIN
  SELECT RAISE(ABORT, 'refusal is immutable');
END;
CREATE TRIGGER refusal_delete BEFORE DELETE ON refusal
BEGIN
  SELECT RAISE(ABORT, 'refusal is immutable');
END;

-- Format 9. Set alongside the format and keep outside the derived schema.
CREATE TABLE store_requirement (id INTEGER PRIMARY KEY CHECK (id = 1), profile TEXT NOT NULL);
CREATE TRIGGER store_requirement_insert BEFORE INSERT ON store_requirement
WHEN EXISTS (SELECT 1 FROM store_requirement)
BEGIN
  SELECT RAISE(ABORT, 'store requirement is immutable');
END;
CREATE TRIGGER store_requirement_update BEFORE UPDATE ON store_requirement
BEGIN
  SELECT RAISE(ABORT, 'store requirement is immutable');
END;
CREATE TRIGGER store_requirement_delete BEFORE DELETE ON store_requirement
BEGIN
  SELECT RAISE(ABORT, 'store requirement is immutable');
END;

-- Rebuilt from events and the objects their step references require.
CREATE TABLE verified_tip (seq INTEGER NOT NULL, event_hash TEXT NOT NULL);
CREATE TABLE subject_head (stream TEXT NOT NULL, subject TEXT NOT NULL, digest TEXT,
  PRIMARY KEY (stream, subject));
-- Physical history, including undone events, determines these export roots.
CREATE TABLE value_ref (oid TEXT PRIMARY KEY, kind TEXT NOT NULL);
-- Format 8. Typed closure of every physical reference, derived from the events
-- and source objects. An existing entry also prevents recreation on append.
CREATE TABLE physical_object (oid TEXT PRIMARY KEY, kind TEXT NOT NULL);
-- Git objects (raw, with header). Physical references make these source data.
CREATE TABLE object (oid TEXT PRIMARY KEY, raw BLOB NOT NULL);
CREATE TRIGGER protect_physical_object BEFORE INSERT ON object
WHEN EXISTS (SELECT 1 FROM physical_object WHERE oid = NEW.oid)
 AND NOT EXISTS (SELECT 1 FROM object WHERE oid = NEW.oid)
BEGIN
  SELECT RAISE(ABORT, 'missing physical source object');
END;
-- Subtree digest of a file blob or protocol directory tree, by object id.
-- own: the file's or declaration's own digest; parts: the cached parts the
-- digest is made of (a process: [[step id, digest]]; a protocol: declared
-- member lists and member digests), so one write recomputes only its path.
CREATE TABLE subtree (oid TEXT NOT NULL, kind TEXT NOT NULL, digest TEXT, own TEXT, parts TEXT,
  PRIMARY KEY (oid, kind));     -- By object and the kind it was read as.
CREATE TABLE publication (seq INTEGER PRIMARY KEY, task TEXT NOT NULL, base TEXT,
  commit_oid TEXT NOT NULL, tree TEXT NOT NULL, roots TEXT NOT NULL);
CREATE INDEX publication_commit ON publication (commit_oid);
CREATE TABLE branch (task TEXT PRIMARY KEY, ref TEXT NOT NULL, base TEXT,
  oid TEXT, tree TEXT NOT NULL, last_write INTEGER);
CREATE TABLE task (
  id TEXT PRIMARY KEY, process TEXT, publication TEXT, publication_seq INTEGER, tree TEXT NOT NULL,
  index_digest TEXT, inputs TEXT NOT NULL,
  state TEXT NOT NULL,          -- library | running | waiting | ended
  position TEXT, exit TEXT, created_seq INTEGER NOT NULL, ended_seq INTEGER,
  label TEXT                    -- The caller supplies the label. The id is the key.
);
-- Separate task indexes serve version grouping and the library-task page.
CREATE INDEX process_task_order ON task (created_seq, id) WHERE process IS NOT NULL;
CREATE INDEX library_task_order ON task (created_seq DESC, id DESC) WHERE process IS NULL;
-- Effective library task count. Seed it on creation and each derived reset;
-- the task_created reducer accounts for each library start in the same transaction.
CREATE TABLE library_task_count (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  total INTEGER NOT NULL CHECK (typeof(total) = 'integer' AND total >= 0)
);
INSERT INTO library_task_count VALUES (1, 0);
-- The carrier of each run (from task_created). Open runs on a
-- carrier are found by one indexed query
CREATE TABLE task_carrier (task TEXT PRIMARY KEY, carrier TEXT NOT NULL);
CREATE INDEX runs_by_carrier ON task_carrier (carrier);
-- The writes made for a write checkpoint (`for`), in order.
CREATE TABLE write_for (checkpoint TEXT NOT NULL, seq INTEGER NOT NULL, path TEXT NOT NULL,
  after TEXT, PRIMARY KEY (checkpoint, seq));
CREATE TABLE checkpoint (
  id TEXT PRIMARY KEY, task_id TEXT NOT NULL, step TEXT NOT NULL, execution TEXT NOT NULL,
  holder TEXT NOT NULL, state TEXT NOT NULL,   -- open | closed
  issued_seq INTEGER NOT NULL, closed_seq INTEGER,
  frame TEXT NOT NULL DEFAULT ''               -- Empty at the top level, otherwise the invocation id.
);                                             -- state 'calling': a call step's, while it runs
CREATE INDEX open_checkpoints ON checkpoint (task_id) WHERE state = 'open';
CREATE INDEX checkpoint_by_task ON checkpoint (task_id, issued_seq);
-- The last outputs of each step of a task (the sources of later steps),
-- per invocation (an empty invocation id denotes the top process).
CREATE TABLE step_value (task_id TEXT NOT NULL, step TEXT NOT NULL, seq INTEGER NOT NULL,
  outputs TEXT NOT NULL, frame TEXT NOT NULL DEFAULT '', PRIMARY KEY (task_id, frame, step));
-- One row per invocation of a called process inside a task. id: the
-- call step's execution id; parent: '' (the top process) or the caller's
-- invocation; inputs_seq: the call's checkpoint_issued; state running |
-- returned.
CREATE TABLE frame (task TEXT NOT NULL, id TEXT NOT NULL, parent TEXT NOT NULL,
  process TEXT NOT NULL, inputs TEXT NOT NULL, inputs_seq INTEGER NOT NULL,
  depth INTEGER NOT NULL, position TEXT NOT NULL, state TEXT NOT NULL, exit TEXT,
  PRIMARY KEY (task, id));
-- State per rule, step and process. Published states keep their
-- validity range, so a task reads the states of the publication it pinned.
CREATE TABLE published_state (address TEXT NOT NULL, kind TEXT NOT NULL, state TEXT NOT NULL,
  digest TEXT, from_seq INTEGER NOT NULL, to_seq INTEGER, PRIMARY KEY (address, from_seq));
CREATE INDEX open_states ON published_state (address) WHERE to_seq IS NULL;
-- Every address ever published: a pinned read looks each one up by key
-- (address, from_seq), never scanning other publications.
CREATE TABLE published_node (address TEXT PRIMARY KEY);
-- A task's own writes, not yet published (its candidate).
CREATE TABLE candidate_state (task TEXT NOT NULL, address TEXT NOT NULL, kind TEXT NOT NULL,
  state TEXT NOT NULL, digest TEXT, seq INTEGER NOT NULL, PRIMARY KEY (task, address));
-- The methods a task pinned at its start, by digest.
CREATE TABLE task_method (task TEXT NOT NULL, rule TEXT NOT NULL, digest TEXT NOT NULL,
  language TEXT, entry TEXT, interpreter TEXT, PRIMARY KEY (task, rule));
-- Pinned contents, stored once by digest (the first task that pinned
-- a content carries it in its task_created body).
CREATE TABLE artifact (digest TEXT PRIMARY KEY, content TEXT NOT NULL);
-- What is attached to a member (method by digest and
-- its run fields, as JSON; cases by digest) and the verification record that
-- counts for it (seq of a passed `verification_recorded`). A step row holds
-- only `verified` (its method and cases are its bound rule's). Candidate rows
-- belong to a task's branch; published rows keep their validity range, as
-- published_state.
CREATE TABLE candidate_attach (task TEXT NOT NULL, address TEXT NOT NULL, kind TEXT NOT NULL,
  method TEXT, cases TEXT, verified INTEGER, seq INTEGER NOT NULL, PRIMARY KEY (task, address));
CREATE TABLE published_attach (address TEXT NOT NULL, kind TEXT NOT NULL, method TEXT,
  cases TEXT, verified INTEGER, from_seq INTEGER NOT NULL, to_seq INTEGER,
  PRIMARY KEY (address, from_seq));
CREATE INDEX open_attach ON published_attach (address) WHERE to_seq IS NULL;
-- Every verification run, passed or failed, as recorded by its event.
CREATE TABLE verification (seq INTEGER PRIMARY KEY, task TEXT NOT NULL, address TEXT NOT NULL,
  passed INTEGER NOT NULL, record TEXT NOT NULL);
-- Wrappers given at task start (default none), one row per
-- placement, and the placements a task must pass before it goes on.
CREATE TABLE task_wrapper (task TEXT NOT NULL, n INTEGER NOT NULL, wrapper TEXT NOT NULL,
  process TEXT NOT NULL, step TEXT NOT NULL, at TEXT NOT NULL, holder TEXT NOT NULL,
  PRIMARY KEY (task, n));
CREATE TABLE task_gate (task TEXT PRIMARY KEY, gate TEXT NOT NULL);
CREATE TABLE wrapper_checkpoint (id TEXT PRIMARY KEY, task TEXT NOT NULL, n INTEGER NOT NULL);
CREATE INDEX wrapper_checkpoint_by_task ON wrapper_checkpoint (task);

-- seq points to the latest assembly request, evidence_seq to the
-- latest assembly or start. Only the events carry the raw parameters.
CREATE TABLE assembly (digest TEXT PRIMARY KEY, oid TEXT NOT NULL, seq INTEGER NOT NULL,
  evidence_seq INTEGER NOT NULL);
CREATE TABLE assembly_series (series_id TEXT PRIMARY KEY, name TEXT NOT NULL,
  description TEXT NOT NULL, seq INTEGER NOT NULL);
CREATE TABLE assembly_version (series_id TEXT NOT NULL, digest TEXT NOT NULL, seq INTEGER NOT NULL,
  PRIMARY KEY (series_id, digest));
CREATE INDEX version_order ON assembly_version (series_id, seq);
CREATE INDEX version_series ON assembly_version (digest, seq);
CREATE TABLE task_snapshot (task TEXT PRIMARY KEY, digest TEXT NOT NULL);
-- A task placement only applies at the top, even for recursive entry.
CREATE TABLE gate_plan (task TEXT NOT NULL, process TEXT NOT NULL, step TEXT NOT NULL,
  at TEXT NOT NULL, top INTEGER NOT NULL, pending TEXT NOT NULL,
  PRIMARY KEY (task, process, step, at, top));
CREATE INDEX running_frame ON frame (task, depth DESC) WHERE state='running';
-- Run form for the runs that carry it on task_created.
-- declared: 1 when the pinned entry declares `gate_policy.publication_review: true`.
CREATE TABLE run_form (task TEXT PRIMARY KEY, declared INTEGER NOT NULL);
-- The logical work of each step execution of such a run. key:
-- the invocation's key, '/', the step id, '#', its n-th fresh execution in
-- that invocation; a return's redo keeps the key (work_redo).
CREATE TABLE work (checkpoint TEXT PRIMARY KEY, task TEXT NOT NULL, frame TEXT NOT NULL,
  step TEXT NOT NULL, execution TEXT NOT NULL, key TEXT NOT NULL, fresh INTEGER NOT NULL,
  seq INTEGER NOT NULL);
CREATE INDEX work_by_key ON work (task, key, seq);
CREATE INDEX work_by_step ON work (task, frame, step, seq);
CREATE INDEX work_by_execution ON work (task, execution);
CREATE INDEX work_by_seq ON work (task, seq);
-- next_work reads the latest fresh row of a step, without counting rows.
CREATE INDEX work_fresh ON work (task, frame, step, seq) WHERE fresh = 1;
CREATE TABLE work_redo (task TEXT NOT NULL, frame TEXT NOT NULL, step TEXT NOT NULL,
  key TEXT NOT NULL, PRIMARY KEY (task, frame, step));
-- Each gate checkpoint of such a run, what it was bound to
-- and its decision. returns: the returns of this placement and work so far.
CREATE TABLE review (checkpoint TEXT PRIMARY KEY, task TEXT NOT NULL, n INTEGER NOT NULL,
  wrapper TEXT NOT NULL, frame TEXT NOT NULL, step TEXT NOT NULL, at TEXT NOT NULL,
  key TEXT NOT NULL, issued_seq INTEGER NOT NULL, head TEXT, authors TEXT NOT NULL,
  decision TEXT, decided_seq INTEGER, decided_head TEXT, returns INTEGER NOT NULL);
CREATE INDEX review_by_task ON review (task, issued_seq);
CREATE INDEX review_count ON review (task, n, key);
-- Runs started with a confirmed requirement (`requirement` on
-- task_created); a task without one has no row and is never judged.
-- verified: {member: the verification seq that counted at the pinned publication
-- for the pinned method, or null}, as task_created records it. unverified: the
-- executed rules (a pinned method) whose entry is null. unverified_seq/_rule:
-- the first system step output of such a rule. stop: the exceptional
-- end a gate decided (stopped, nonconvergent) until task_ended. end_kind:
-- declared | end | abandoned | stopped | nonconvergent | call_depth.
-- paused: the seq of the open run_failed, or null.
CREATE TABLE run_evidence (task TEXT PRIMARY KEY, digest TEXT NOT NULL,
  created_seq INTEGER NOT NULL, verified TEXT NOT NULL, unverified TEXT NOT NULL,
  unverified_seq INTEGER, unverified_rule TEXT, stop TEXT, end_kind TEXT, end_exit TEXT,
  end_seq INTEGER, paused INTEGER);
CREATE INDEX run_evidence_by_digest ON run_evidence (digest, created_seq);
-- Every exception of such a run, at the event that
-- recorded it. kind: method_failed | system_budget (run_failed; the task stays
-- open) | abandoned | stopped | nonconvergent | call_depth. retried_seq: the
-- run_retried that continued a run_failed.
CREATE TABLE run_exception (seq INTEGER PRIMARY KEY, task TEXT NOT NULL, digest TEXT NOT NULL,
  kind TEXT NOT NULL, frame TEXT NOT NULL, step TEXT, checkpoint TEXT, work TEXT,
  reason TEXT NOT NULL, retried_seq INTEGER);
CREATE INDEX run_exception_by_digest ON run_exception (digest, seq);
CREATE INDEX run_exception_by_task ON run_exception (task, seq);
-- The tasks of one execution version for the earlier-task count.
CREATE INDEX snapshot_tasks ON task_snapshot (digest);
-- The fork/join pair of a run, since format 7.
-- as its task_created records it (`parallel`); no row: no pair semantics.
CREATE TABLE branch_run (task TEXT PRIMARY KEY, fork TEXT NOT NULL, join_step TEXT NOT NULL);
-- One row per fork activation (grp: the fork checkpoint's execution).
-- state: open | joined | ended (abandoned); outstanding: open branches.
CREATE TABLE branch_group (grp TEXT PRIMARY KEY, task TEXT NOT NULL, fork_checkpoint TEXT NOT NULL,
  fork_step TEXT NOT NULL, join_step TEXT NOT NULL, fork_seq INTEGER NOT NULL,
  version TEXT NOT NULL, basis TEXT NOT NULL, binding TEXT NOT NULL, outstanding INTEGER NOT NULL,
  state TEXT NOT NULL, join_checkpoint TEXT, closed_seq INTEGER);
CREATE UNIQUE INDEX open_group ON branch_group (task) WHERE state = 'open';
-- One row per issued branch attempt; checkpoint: its opaque token, issued in
-- the fork's step_output (`issue`). state: open | completed | terminated.
-- receipt: the normalized receipt of its branch_returned.
CREATE TABLE branch_issue (checkpoint TEXT PRIMARY KEY, task TEXT NOT NULL, grp TEXT NOT NULL,
  n INTEGER NOT NULL, name TEXT NOT NULL, actor TEXT NOT NULL, instructions TEXT NOT NULL,
  inputs TEXT NOT NULL, inputs_digest TEXT NOT NULL, attempt INTEGER NOT NULL,
  state TEXT NOT NULL, issued_seq INTEGER NOT NULL, receipt TEXT, returned_seq INTEGER,
  UNIQUE (grp, n));
