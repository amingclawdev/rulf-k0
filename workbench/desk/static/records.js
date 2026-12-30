// Task records come from the demo station. Studio only supplies installation records.
(() => {
  'use strict';
  const esc = x => String(x ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;').replaceAll('"', '&quot;');
  const code = x => '<code>' + esc(x) + '</code>';
  const link = (route, text) => '<a href="#' + esc(route) + '">' + esc(text) + '</a>';
  const tag = (text, css = '') => '<span class="tag ' + css + '">' + esc(text) + '</span>';
  const title = t => t.name === 'clock' ? 'Clock review' : t.name === 'welcome' ? 'Welcome' : t.name;
  const state = t => tag(t.state, t.state === 'ended' ? 'ok' : 'wait');
  const short = id => id.slice(0, 12) + '…';
  const snapshot = name => 'tasks/snapshots/' + name;
  const refused = t => t.members.filter(p => t.readback[p]?.status === 'snapshot_mismatch').length;

  function menu(route, active, history, count) {
    function item(path, label, caption = '', badge = '') {
      return '<a class="sel" href="#' + esc(path) + '"' + (route === path ? ' aria-current="page"' : '') +
        '><div class="row"><strong>' + esc(label) + '</strong>' + badge + '</div>' +
        (caption ? '<small>' + esc(caption) + '</small>' : '') + '</a>';
    }
    const runs = list => list.map(t => item('tasks/' + t.name, title(t), t.task, state(t))).join('');
    return '<aside aria-label="Task records">' + item('tasks', 'Overview') +
      '<h3>Assembled snapshots</h3>' + item('tasks/snapshots', 'All snapshots', '', tag(count)) +
      '<h3>Running</h3>' + runs(active) + '<h3>History</h3>' + runs(history) + '</aside>';
  }

  function run(t) {
    const result = t.checkpoint
      ? 'Waiting for ' + code(t.appointed) + ' at ' + code(t.checkpoint.step) + '.'
      : 'Returned ' + code(t.outputs.outputs.greeting) + ' at ' + code(t.outputs.exit) + '.';
    return '<div class="rec-run"><div><div class="rec-line">' + link('tasks/' + t.name, title(t)) +
      state(t) + '</div><p>' + result + '</p></div>' +
      link(snapshot(t.name), 'Pinned snapshot ' + short(t.snapshot)) + '</div>';
  }

  function snapshotRow(s) {
    const mismatch = s.task && refused(s.task);
    const reads = s.task && s.task.members.filter(path => s.task.readback[path]?.status === 'ok').length;
    const info = mismatch ? tag(mismatch + ' refused', 'wait') : s.task
      ? tag(reads + ' of ' + s.task.members.length + ' read', reads === s.task.members.length ? 'ok' : '') : '';
    return '<a class="rec-snapshot" href="#' + esc(snapshot(s.name)) + '"><span><strong>' +
      esc(s.label) + '</strong><small>' + esc(s.path) + '</small></span><span class="rec-line">' +
      info + '<code title="' + esc(s.id) + '">' + esc(short(s.id)) + '</code></span></a>';
  }

  function index(demoRows, studioRows) {
    return '<h3>Demo station · ' + demoRows.length + '</h3><p>Each task pins one snapshot at start.</p>' +
      demoRows.map(snapshotRow).join('') +
      '<h3>Recorded Studio installation · ' + studioRows.length + '</h3>' +
      '<p>These initial snapshots come from a separate installation. The archive gives no task or member list for them.</p>' +
      studioRows.map(snapshotRow).join('');
  }

  function member(t, path) {
    const status = t.readback[path]?.status;
    const read = 'supervisor/' + t.name + '/task.member/' + path;
    return '<li><div class="row">' + code(path) + tag(status ?? 'No read recorded', status === 'ok' ? 'ok' : 'wait') +
      '</div><div class="rec-line">' + link(read, status === 'snapshot_mismatch' ? 'Inspect refusal' : 'Supervisor read') +
      link('rules/' + path, 'Library source') + '</div></li>';
  }

  function detail(s) {
    const t = s.task;
    let html = '<div class="rec-back">' + link('tasks/snapshots', '← All snapshots') + '</div>' +
      '<div class="label">' + (t ? 'Demo station · Pinned snapshot' : 'Recorded Studio installation · Initial snapshot') + '</div>' +
      '<h2>' + esc(s.label) + '</h2><div class="facts"><div>Snapshot ID</div><div>' + code(s.id) + '</div>' +
      '<div>Publication</div><div>' + code(s.publication) + '</div>' +
      '<div>' + (t ? 'Library process' : 'Contract') + '</div><div>' +
      link((t ? 'rules/' : 'contracts/') + s.path, s.path) + '</div>' +
      (t ? '<div>Task</div><div>' + link('tasks/' + t.name, title(t) + ' · ' + t.task) + '</div>' : '') + '</div>';
    if (!t) {
      html += '<p>The archive includes the initial snapshot ID. It supplies no task association or snapshot member list.</p>';
      if (s.preset) html += '<h3>Preset parameters</h3><pre>' + esc(JSON.stringify(s.preset, null, 2)) + '</pre>';
      return html;
    }
    const n = refused(t);
    html += '<h3>Snapshot members · ' + t.members.length + '</h3>';
    if (n) html += '<div class="notice">K0 refused ' + n + ' of ' + t.members.length +
      ' member reads with ' + code('snapshot_mismatch') + '. Library sources are separate and cannot replace a refused read.</div>';
    return html + '<ul class="rec-members">' + t.members.map(p => member(t, p)).join('') + '</ul>';
  }

  function render(demo, archive, hash, taskView) {
    const route = hash.split('?')[0];
    const tasks = [...demo.tasks].sort((a, b) => b.seq - a.seq);
    const active = tasks.filter(t => t.state !== 'ended');
    const history = tasks.filter(t => t.state === 'ended');
    const pinned = tasks.map(t => ({
      name: t.name, label: title(t), path: t.process, id: t.snapshot, publication: demo.publication, task: t
    }));
    const studio = Object.entries(archive.installation.snapshots).map(([path, id]) => ({
      name: path.split('/').pop().split('.')[0], path, id, publication: archive.installation.publication,
      label: archive.members[path].source.definition.name, preset: archive.presets?.[path]
    }));
    const all = [...pinned, ...studio];
    const selected = all.find(s => snapshot(s.name) === route);
    const sidebar = menu(selected ? 'tasks/snapshots' : route, active, history, all.length);
    const task = tasks.find(t => 'tasks/' + t.name === route);
    if (task) {
      // Keep the workbench's execution trace, inputs and output disclosures intact.
      return taskView(task, false).replace(/<aside\b[^>]*>[\s\S]*?<\/aside>/, () => sidebar)
        .replace('<div class="actions">', start => start + link(snapshot(task.name), 'Pinned snapshot'));
    }
    const overview = route === 'tasks';
    if (!overview && !selected && route !== 'tasks/snapshots') return '<p>This record is outside the preview. '+link('tasks', 'Open Tasks')+'</p>';
    const body = overview
      ? '<section><h2>Running</h2>' + active.map(run).join('') + '</section>' +
        '<section><h2>History</h2>' + history.map(run).join('') + '</section>' +
        '<section><div class="row"><h2>Assembled snapshots</h2>' + link('tasks/snapshots', 'View all ' + all.length + ' →') +
        '</div>' + index(pinned, studio) + '</section>'
      : selected ? detail(selected) : '<h2>Assembled snapshots</h2>' + index(pinned, studio);
    return '<div class="hero"><div><h1>Tasks</h1><p>' +
      (overview ? 'Open a task to inspect its steps. Tasks waiting for a handoff stay under Running.'
        : 'Inspect assembled snapshots and their publication records.') +
      '</p></div></div><div class="grid">' + sidebar + '<article class="card rec">' + body + '</article></div>';
  }
  window.RulfRecords = { render };
})();
