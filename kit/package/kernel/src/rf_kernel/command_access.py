'''Isolated command authorization over recorded permission bindings.

A task records at creation the appointment tables that govern it: the pinned
snapshot permissions for a run, the published tree appointment policies for a
library task. Controlled manual commands of a bound task are then authorized
against that recorded fact, on append and on replay alike. Nothing is inferred
from labels, roles, proposals or candidates; the acting identity is the event
actor, proven outside this module. No actor or package is named here.'''

from collections.abc import Mapping

from . import appointments, canonical, library, loader

KEY = 'permission_binding'
FORMAT = 'rf-permission-binding/1'
ACTS = {'node_written': 'write', 'step_output': 'hand_back', 'branch_returned': 'hand_back',
        'node_attached': 'attach', 'verification_recorded': 'verify',
        'snapshot_assembled': 'publish'}


def _p():
    from . import projections
    return projections


def _install():
    from . import install_access
    return install_access


def _enabled(ctx):
    return getattr(ctx, 'permission_contracts', False) is True


def _denied(message, location='actor'):
    return _p().Refused(appointments.DENIED, message, location)


def _locked(db, ctx):
    if not (getattr(ctx, 'writer_locked', False) and db.in_transaction):
        raise RuntimeError('permission checks run under the writer lock in one transaction')


def _task(db, task_id):
    return db.execute('SELECT * FROM task WHERE id=?', (task_id,)).fetchone()


def _address(*parts):
    if not all(isinstance(part, str) for part in parts):
        raise _denied('the command has no known target', 'checkpoint')
    return ''.join(parts)


def _material(db, ctx, b, tree, snap):
    '''The binding determined by the historical materials of a task start.'''
    run = b.get('process') is not None
    pub = library.current(db)
    if run:
        if snap is None:
            raise ValueError('A bound run is started from an execution version')
        perms = snap.get('permissions', {})
    elif pub is None:
        perms = {}
    else:
        perms = appointments.policies(ctx.tree(db, tree, verify=True))
    if not isinstance(perms, Mapping):
        raise ValueError('permissions must map packages to policies')
    perms = canonical.loads(canonical.text(perms, sort_keys=True))
    paths = set()
    for src, policy in perms.items():
        rule = policy.get('rule') if isinstance(policy, Mapping) else None
        if not isinstance(rule, str):
            raise ValueError(f'{src}: invalid permission policy')
        paths.update((src + '/' + loader.DECLARATION_FILE, rule,
                      appointments.package_of(rule) + '/' + loader.DECLARATION_FILE))
    if paths:
        library.check_files(db, tree, paths)
    return {'format': FORMAT, 'snapshot': b.get('snapshot') if run else None,
            'publication': pub['commit_oid'] if pub else None, 'tree': tree,
            'permissions': perms, 'digest': canonical.digest(perms)}


def bind(db, e, ctx, fill, tree, snap):
    '''Record (fill, opt-in) or re-derive and compare (replay) a task binding.'''
    b = e['body']
    if fill:
        if KEY in b:
            raise ValueError(KEY + ' is recorded by the system only')
        if not _enabled(ctx):
            return None
        _locked(db, ctx)
        b[KEY] = _material(db, ctx, b, tree, snap)
        return b[KEY]
    if KEY not in b:
        return None
    if b[KEY] != _material(db, ctx, b, tree, snap):
        raise ValueError(KEY + ' differs from the historical materials of the task')
    return b[KEY]


def _binding(db, task):
    '''The binding recorded by the creation event of a task (None if legacy).'''
    row = db.execute('SELECT body FROM event WHERE seq=?', (task['created_seq'],)).fetchone()
    if row is None:
        raise ValueError('task ' + task['id'] + ' has no creation event')
    body = canonical.loads(row[0])
    found = body.get(KEY) if isinstance(body, Mapping) else None
    if found is not None and not (isinstance(found, Mapping) and found.get('format') == FORMAT
                                  and isinstance(found.get('permissions'), Mapping)):
        raise ValueError('task ' + task['id'] + ' records an invalid permission binding')
    return found


def _handback(db, task, target):
    pairs = [(task, target)]
    row = db.execute('SELECT carrier FROM task_carrier WHERE task=?', (task['id'],)).fetchone()
    if row is not None:
        carrier = _task(db, row[0])
        if carrier is None:
            raise _denied('the carrier of the run is unknown', 'task_id')
        pairs.append((carrier, target))
    return pairs


def _write(db, task, b):
    p = _p()
    path = b.get('path')
    if not isinstance(path, str) or task['state'] == 'ended':
        return None
    try:
        p.check_path(path)
    except ValueError:
        return None
    branch = db.execute('SELECT oid, tree FROM branch WHERE task=?', (task['id'],)).fetchone()
    head, tree = (branch[0], branch[1]) if branch else (task['publication'], task['tree'])
    if b.get('head') != head:
        return None
    step = 'step' in b
    targets = {_address(path, '#', b['step'])} if step else {path}
    if not step and 'text' in b and b['text'] is None and p.is_declaration(path):
        here = path.rpartition('/')[0]
        gone = library.tree_at(db, tree, here)
        if gone is not None and library.tree_at(db, tree, path) is not None:
            targets.update(library.files(db, gone, here + '/'))
    pairs = [(task, t) for t in sorted(targets)]
    f = b.get('for')
    run = _task(db, f['task']) if isinstance(f, Mapping) and isinstance(f.get('task'), str) else None
    if run is not None and run['process'] is not None:
        pairs += [(run, t) for t in sorted(targets)]
    return pairs


def _step_output(db, task, b):
    cid = b.get('checkpoint')
    if not isinstance(cid, str):
        return None
    cp = db.execute('SELECT * FROM checkpoint WHERE task_id=? AND id=? AND state IN (?, ?)',
                    (task['id'], cid, 'open', 'calling')).fetchone()
    if cp is None:
        return None
    pl = db.execute('SELECT w.process, w.step, w.at, w.wrapper FROM wrapper_checkpoint c '
                    'JOIN task_wrapper w ON w.task=c.task AND w.n=c.n WHERE c.id=?',
                    (cp['id'],)).fetchone()
    here = _p().here_of(db, task, cp['frame'])
    if pl is not None:
        target = _address(here['process'], '#', pl['step'], '@', pl['at'], ':', pl['wrapper'])
    else:
        target = _address(here['process'], '#', cp['step'])
    return _handback(db, task, target)


def _branch_returned(db, task, b):
    token = b.get('checkpoint')
    issue = db.execute('SELECT grp, name FROM branch_issue WHERE checkpoint=? AND task=?',
                       (token, task['id'])).fetchone() if isinstance(token, str) else None
    group = db.execute('SELECT fork_step FROM branch_group WHERE grp=?',
                       (issue['grp'],)).fetchone() if issue is not None else None
    if group is None:
        raise _denied('the branch return has no known target', 'checkpoint')
    return _handback(db, task, _address(task['process'], '#', group['fork_step'],
                                        '@branch:', issue['name']))


def _diff(db, old, new, at, out):
    '''Every file path whose presence or content differs between two trees.'''
    a = library.read_tree(db, old) if old else {}
    b = library.read_tree(db, new) if new else {}
    for name in sorted(set(a) | set(b)):
        x, y = a.get(name), b.get(name)
        if x == y:
            continue
        dx = x is not None and x[0] == library.DIR
        dy = y is not None and y[0] == library.DIR
        if dx or dy:
            _diff(db, x[1] if dx else None, y[1] if dy else None, at + name + '/', out)
        if (x is not None and not dx) or (y is not None and not dy):
            out.add(at + name)


def _publish(db, ctx, task, b):
    '''(pairs, (base, current policies)) of every package this publication changes.'''
    branch = db.execute('SELECT * FROM branch WHERE task=?', (task['id'],)).fetchone()
    if branch is None or branch['oid'] == branch['base'] or b.get('head') != branch['oid']:
        return None
    pub = library.current(db)
    if (pub['commit_oid'] if pub else None) != branch['base']:
        return None
    old = pub['tree'] if pub else None
    changed = set()
    _diff(db, old, branch['tree'], '', changed)
    for table in ('candidate_state', 'candidate_attach'):
        changed.update(row[0] for row in db.execute(
            'SELECT address FROM ' + table + ' WHERE task=?', (task['id'],)))
    new = ctx.tree(db, branch['tree'])
    members = _p().tree_members(new)
    for row in db.execute('SELECT address, kind FROM published_state WHERE to_seq IS NULL'):
        if members.get(row[0]) != row[1]:
            changed.add(row[0])
    before = appointments.policies(ctx.tree(db, old)) if old else {}
    after = appointments.policies(new)
    packages = {src for src in set(before) | set(after) if before.get(src) != after.get(src)}
    for address in changed:
        try:
            packages.add(appointments.package_of(address))
        except (ValueError, IndexError):
            raise _denied(address + ' belongs to no package', 'task_id') from None
    if not packages:
        raise _denied('the publication has no effective target', 'task_id')
    return [(task, pkg) for pkg in sorted(packages)], (branch['base'], before)


def check(db, e, ctx, fill):
    '''Authorize one controlled event before its reducer; side effect free.'''
    kind = e['kind']
    if kind not in ACTS:
        return None
    if kind == 'step_output' and not e.get('by_hand'):
        return None
    if kind == 'branch_returned' and not e.get('by_hand') and e.get('actor') == 'system':
        return None
    if fill and not _enabled(ctx):
        return None
    task = _task(db, e['task_id'])
    if task is None:
        return None
    binding = _binding(db, task)
    if binding is None and not (fill and _enabled(ctx)):
        return None
    if fill:
        _locked(db, ctx)
    b = e['body']
    act, pairs, current = ACTS[kind], None, None
    if kind == 'node_written':
        pairs = _write(db, task, b)
    elif kind == 'step_output':
        pairs = _step_output(db, task, b)
    elif kind == 'branch_returned':
        pairs = _branch_returned(db, task, b)
    elif kind == 'snapshot_assembled':
        found = _publish(db, ctx, task, b)
        if found is not None:
            pairs, current = found
    else:
        path = b.get('path')
        if not isinstance(path, str):
            raise _denied('the command names no exact target', 'params/path')
        pairs = [(task, path)]
    if pairs is None:
        return None
    targets = sorted({target for _, target in pairs})
    if _install().permitted(db, e, ctx, fill, act, targets) is True:
        return None
    actor = e.get('actor')
    for owner, target in pairs:
        bound = binding if owner['id'] == task['id'] else _binding(db, owner)
        if bound is None:
            raise _denied('task ' + owner['id'] + ' has no permission binding', 'task_id')
        appointments.require(bound['permissions'], act, target, actor)
        if current is not None and bound['publication'] != current[0]:
            appointments.require(current[1], act, target, actor)
    return None


def precheck(store, task, actor, act, target):
    '''Early refusal of a planned attach or verify, before any attachment is
    read or test code runs; the reducer check still decides under the lock.'''
    if act not in ('attach', 'verify'):
        raise ValueError('precheck covers attach and verify only')
    db = getattr(store, 'db', store)
    ctx = getattr(store, 'ctx', None)
    if not _enabled(ctx):
        return None
    if isinstance(task, str):
        task = _task(db, task)
    if task is None:
        raise _denied('unknown task', 'task_id')
    binding = _binding(db, task)
    if binding is None and not _enabled(ctx):
        return None
    locked = getattr(ctx, 'writer_locked', False) and db.in_transaction
    if locked and _install().early(store, task, actor, act, target) is True:
        return None
    if binding is None:
        raise _denied('task ' + task['id'] + ' has no permission binding', 'task_id')
    return appointments.require(binding['permissions'], act, target, actor)
