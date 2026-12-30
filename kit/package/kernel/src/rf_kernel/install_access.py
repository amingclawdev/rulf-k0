'''Owner-scoped temporary approvals for the isolated memory experiment.

A trusted custodian outside the kernel authenticates the owner, checks the
full mandate and only then calls permit(). The approval lives on the ctx of
one memory store for one synchronous call, like the pending words claim.
It is never part of a model, role or command surface.
'''
import hashlib
import os
import re
import threading
from collections.abc import Mapping
from contextlib import contextmanager

from . import canonical

_HEX = re.compile('[0-9a-f]{64}')
_PURPOSES = ('initial', 'lifeboat')
_INTENT = {'write': ('for', 'head', 'text'), 'attach': ('cases', 'head', 'method'),
           'verify': ('head',), 'publish': ('base', 'head'),
           'hand_back': ('checkpoint', 'outputs')}
_RECORD = ('act', 'actor', 'intent', 'mandate', 'prev', 'publication', 'purpose',
           'seq', 'targets', 'task')
_TASK = ('created_seq', 'hash', 'id')
_PRIVATE = ('_install', '_install_used')


def _no(message, field='install_approval'):
    from . import projections as p
    raise p.Refused('install_denied', message, field)


def _dump(value):
    return canonical.text(value, sort_keys=True, separators=(',', ':'))


def _copy(value):
    try:
        return canonical.loads(_dump(value))
    except (TypeError, ValueError):
        _no('the approval holds a value that is not plain JSON')


def _hex(v):
    return type(v) is str and _HEX.fullmatch(v) is not None


def _int(v):
    return type(v) is int and v > 0


def _name(v):
    return type(v) is str and v != '' and v == v.strip() and v.isprintable()


def _targets(targets, act):
    if (not isinstance(targets, list) or not targets or not all(_name(t) for t in targets)
            or targets != sorted(set(targets)) or (len(targets) > 1 and act != 'publish')):
        _no('the approval needs an exact sorted unique target list', 'targets')
    return targets


def _load(record):
    '''Validate and copy one approval record.'''
    if not isinstance(record, Mapping) or tuple(sorted(record)) != _RECORD:
        _no('malformed approval record')
    r = _copy(dict(record))
    t, act, pub, intent = r['task'], r['act'], r['publication'], r['intent']
    if (r['purpose'] not in _PURPOSES or not _hex(r['mandate']) or act not in _INTENT
            or not _name(r['actor']) or not _int(r['seq']) or not _name(r['prev'])
            or not isinstance(t, dict) or tuple(sorted(t)) != _TASK or not _name(t['id'])
            or not _int(t['created_seq']) or not _name(t['hash'])
            or t['created_seq'] >= r['seq']
            or not (pub is None or (isinstance(pub, list) and len(pub) == 2 and _int(pub[0])
                                    and _name(pub[1]) and pub[0] < r['seq']))
            or not isinstance(intent, dict) or tuple(sorted(intent)) != _INTENT[act]):
        _no('malformed approval record')
    if act == 'write' and not _hex(intent['text']):
        _no('the approved write names no text digest', 'intent')
    if r['purpose'] == 'initial' and act == 'hand_back':
        _no('the initial mandate cannot hand back', 'purpose')
    _targets(r['targets'], act)
    return r


def _grant(ctx):
    return None if ctx is None else getattr(ctx, 'pending_install', None)


def _live(grant):
    return (grant['used'] is False and grant['pid'] == os.getpid()
            and grant['thread'] == threading.get_ident())


def _hash(db, seq):
    row = db.execute('SELECT hash FROM event WHERE seq = ?', (seq,)).fetchone()
    return None if row is None else row[0]


def _publication(db, limit):
    pubs = [tuple(r) for r in db.execute(
        'SELECT seq, task FROM publication WHERE seq < ? ORDER BY seq', (limit,))]
    return pubs, (None if not pubs else [pubs[-1][0], _hash(db, pubs[-1][0])])


def _facts(db, r, limit):
    '''Compare the approval with the store as of the prefix before seq limit.'''
    t = r['task']
    row = db.execute('SELECT process, state, created_seq, publication FROM task WHERE id = ?',
                     (t['id'],)).fetchone()
    born = db.execute('SELECT hash, kind, task_id FROM event WHERE seq = ?',
                      (t['created_seq'],)).fetchone()
    if (row is None or row[2] != t['created_seq'] or t['created_seq'] >= limit or born is None
            or tuple(born) != (t['hash'], 'task_created', t['id'])):
        _no('the approved task birth does not match', 'task_id')
    pubs, current = _publication(db, limit)
    if current != r['publication']:
        _no('the approved publication is not current', 'publication')
    carriers = [tuple(c) for c in db.execute(
        'SELECT id, process FROM task WHERE created_seq < ? ORDER BY created_seq, id LIMIT 2',
        (limit,))]
    snaps, first = db.execute('SELECT count(*), min(seq) FROM event WHERE kind = ? AND seq < ?',
                              ('snapshot_assembled', limit)).fetchone()
    slot = None
    if carriers and carriers[0][1] is None:
        if not pubs and not snaps and carriers[0][0] == t['id']:
            slot = 0
        elif (len(pubs) == 1 and snaps == 1 and pubs[0][1] == carriers[0][0]
              and len(carriers) == 2 and carriers[1][0] == t['id']
              and carriers[1][1] is None):
            slot = 1
    if r['purpose'] == 'initial':
        acts = {0: ('write', 'publish'), 1: ('attach', 'verify', 'publish')}.get(slot, ())
        if r['act'] not in acts:
            _no('the initial mandate covers only the two seed carriers', 'purpose')
    elif (not pubs or first is None or row[1] == 'ended' or t['created_seq'] < first
          or (carriers and carriers[0][0] == t['id'])):
        _no('the lifeboat mandate covers only a commissioned task', 'purpose')
    if 'head' in r['intent']:
        branch = db.execute('SELECT oid FROM branch WHERE task = ?', (t['id'],)).fetchone()
        head = row[3] if branch is None else branch[0]
        if head != r['intent']['head']:
            _no('the approved head is not the actual branch head', 'head')


def _intent(db, e, act, fill):
    b, kind = e.get('body'), e.get('kind')
    if not isinstance(b, dict):
        _no('the event has no body', 'body')
    try:
        if act == 'write':
            if kind != 'node_written' or type(b['text']) is not str or b.get('delete'):
                _no('only a plain text write is approved', 'body')
            v = {'head': b['head'], 'for': b.get('for'),
                 'text': hashlib.sha256(b['text'].encode('utf-8')).hexdigest()}
        elif act == 'attach':
            method = b.get('method') or {}
            if not isinstance(method, dict):
                _no('the attached method is malformed', 'body')
            v = {'head': b['head'], 'method': method.get('digest'), 'cases': b['cases']}
        elif act == 'verify':
            v = {'head': b['head']}
        elif act == 'publish':
            if kind != 'snapshot_assembled':
                _no('only a snapshot publication is approved', 'body')
            v = {'head': b['head'], 'base': b['base']}
        elif act == 'hand_back':
            if kind != 'step_output' or not e.get('by_hand'):
                _no('only a step output hand back is approved', 'body')
            from . import values as step_values
            outputs = b['outputs'] if fill else step_values.resolve(db, b['outputs'])
            v = {'checkpoint': b['checkpoint'], 'outputs': canonical.digest(outputs)}
        else:
            _no('no temporary grant covers this act', 'act')
    except KeyError:
        _no('the event lacks an approved intent field', 'body')
    return _copy(v)


@contextmanager
def permit(kernel, *, purpose, mandate, task, actor, act, targets, intent):
    '''Owner-only temporary approval for one synchronous call on one memory
    store. The external custodian has already checked the full mandate.'''
    from . import command_access as ca
    store = getattr(kernel, 'store', None)
    db = getattr(store, '_db', None)
    owner = getattr(kernel, '_tool_owner', None)
    if (store is None or db is None
            or (getattr(store, 'repo', True) is not None
                and not (callable(getattr(store, 'disk_owner', None)) and store.disk_owner()))
            or owner is None or owner != (os.getpid(), getattr(store, '_owner', False))):
        _no('temporary approval is restricted to the memory or active disk owner kernel', 'owner')
    ctx = store.ctx
    if not ca._enabled(ctx):
        _no('permission contracts are not enabled', 'owner')
    if (_grant(ctx) is not None or getattr(ctx, 'pending_words', None) is not None
            or getattr(ctx, 'writer_locked', False) or db.in_transaction):
        _no('temporary approvals cannot nest', 'owner')
    if not isinstance(task, Mapping) or tuple(sorted(task)) != _TASK:
        _no('the approval names one exact task birth', 'task')
    tip = db.execute('SELECT seq, hash FROM event ORDER BY seq DESC LIMIT 1').fetchone()
    if tip is None:
        _no('the store has no task to approve', 'task')
    seq = tip[0] + 1
    record = _load({'purpose': purpose, 'mandate': mandate, 'task': dict(task),
                    'actor': actor, 'act': act, 'targets': targets, 'intent': intent,
                    'publication': _publication(db, seq)[1], 'seq': seq, 'prev': tip[1]})
    _facts(db, record, seq)
    ctx.pending_install = {'json': _dump(record), 'pid': os.getpid(),
                           'thread': threading.get_ident(), 'used': False}
    try:
        yield
    finally:
        ctx.pending_install = None


def early(store, task, actor, act, target):
    '''Early check of an approved attach or verify inside the transaction,
    before artifacts are read or tests run. False without a grant.'''
    db = getattr(store, 'db', store)
    grant = _grant(getattr(store, 'ctx', None))
    if grant is None:
        return False
    r = canonical.loads(grant['json'])
    if not _live(grant) or act not in ('attach', 'verify') or act != r['act']:
        _no('the temporary approval does not cover this act', 'act')
    if actor != r['actor'] or [target] != r['targets']:
        _no('the temporary approval names another actor or target', 'actor')
    if task['id'] != r['task']['id'] or task['created_seq'] != r['task']['created_seq']:
        _no('the temporary approval names another task', 'task_id')
    tip = db.execute('SELECT seq, hash FROM event ORDER BY seq DESC LIMIT 1').fetchone()
    if tip is None or [tip[0] + 1, tip[1]] != [r['seq'], r['prev']]:
        _no('the approved sequence is no longer next', 'seq')
    _facts(db, r, r['seq'])
    return True


def permitted(db, e, ctx, fill, act, targets):
    '''Validate an attached approval against the exact event facts.'''
    proof = e.get('_install')
    if proof is None:
        return False
    r = _load(proof)
    if fill:
        grant = _grant(ctx)
        if grant is None or not _live(grant) or _dump(r) != grant['json']:
            _no('the temporary approval is not live for this call', 'owner')
    if act != r['act'] or _targets(list(targets), act) != r['targets']:
        _no('the temporary approval does not cover this act or target', 'act')
    if e.get('actor') != r['actor'] or e.get('task_id') != r['task']['id']:
        _no('the temporary approval names another actor or task', 'actor')
    if e.get('seq') != r['seq'] or e.get('prev_hash') != r['prev']:
        _no('the temporary approval binds another sequence', 'seq')
    if _dump(_intent(db, e, act, fill)) != _dump(r['intent']):
        _no('the event intent differs from the approval', 'intent')
    _facts(db, r, e['seq'])
    e['_install_used'] = True
    return True


def checked_apply(reduce, db, e, ctx, *, fill):
    '''Check controlled events, then call the original projections.apply.'''
    from . import command_access as ca
    if any(k in e for k in _PRIVATE):
        _no('private approval flags are reserved')
    body = e.get('body')
    held = isinstance(body, dict) and 'install_approval' in body
    if fill:
        if held:
            _no('install_approval is reserved for recorded facts')
        grant = _grant(ctx)
        r = None if grant is None or grant['used'] else canonical.loads(grant['json'])
        if r is None or e.get('seq') != r['seq'] or e.get('prev_hash') != r['prev']:
            ca.check(db, e, ctx, fill)
            return reduce(db, e, ctx, fill=fill)
        if not (getattr(ctx, 'writer_locked', False) and db.in_transaction):
            _no('the approved event must be applied under the writer lock', 'owner')
        proof = r
    else:
        if not held:
            ca.check(db, e, ctx, fill)
            return reduce(db, e, ctx, fill=fill)
        proof = _load(body['install_approval'])
    stripped = {k: v for k, v in body.items() if k != 'install_approval'}
    local = dict(e, body=stripped, _install=proof)
    ca.check(db, local, ctx, fill)
    if local.get('_install_used') is not True:
        _no('unused temporary approval')
    if fill:
        grant['used'] = True
        record = canonical.loads(grant['json'])
    else:
        record = _copy(body['install_approval'])
    event = dict(e, body=stripped)
    result = reduce(db, event, ctx, fill=fill)
    for key in [k for k in e if k not in event]:
        del e[key]
    e.update(event)
    e['body'] = dict(event['body'], install_approval=record)
    return result
