// Read-only navigation. The protocol declaration gives the order and local visibility.
(() => {
  'use strict';
  const sections = [
    ['Kernel contracts', ['kernel']],
    ['External contracts', ['workshop', 'dispatch']],
    ['Workspace', ['user']],
    ['Demo examples', ['hello', 'clock_review']]
  ];
  const storageKey = 'rulf-contract-tree-v1';
  let open = new Set(sections.map(([name]) => name));
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey));
    if (Array.isArray(saved)) open = new Set(saved);
  } catch { /* The preview also works with storage disabled. */ }
  function remember() {
    try { sessionStorage.setItem(storageKey, JSON.stringify([...open])); } catch {}
  }
  const icons = {
    chevron: 'M6 3.5 10.5 8 6 12.5',
    find: 'M11.5 7A4.75 4.75 0 1 1 2 7a4.75 4.75 0 1 1 9.5 0ZM10.3 10.3 14 14',
    Protocol: 'M1.5 12.5v-9a1 1 0 0 1 1-1h4l1.8 2h5.2a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1ZM2 7h12',
    Process: 'M1.5 2h8v5h-8ZM6.5 9h8v5h-8ZM3 7v4.5h3.5M13 9V4.5H9.5',
    Rule: 'm4.5 4-3.5 4 3.5 4M11.5 4 15 8l-3.5 4M9.5 2l-3 12'
  };
  function icon(name) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg'), path = document.createElementNS(ns, 'path');
    svg.setAttribute('viewBox', '0 0 16 16');
    svg.setAttribute('class', 'ct-icon ct-' + name.toLowerCase());
    svg.setAttribute('aria-hidden', 'true');
    path.setAttribute('d', icons[name]);
    svg.append(path);
    return svg;
  }
  function el(tag, cls, ...children) {
    const node = document.createElement(tag);
    node.className = cls;
    node.append(...children);
    return node;
  }
  function catalog(archive, demo) {
    const source = path => archive.members[path]?.source || demo.library[path]?.source || demo.protocols[path];
    function protocol(dir) {
      const path = dir + '/protocol.json', def = source(path);
      const children = def.protocols.map(id => protocol(dir + '/' + id));
      for (const id of def.processes) {
        const file = dir + '/' + id + '.process.json';
        const steps = source(file).steps.map((s,i) => ({
          name:s.id, path:file + '/' + s.id, kind:'Step', number:i + 1
        }));
        children.push({name:id, path:file, kind:'Process', children:steps});
      }
      const rules = def.rules.map(id => ({name:id, path:dir + '/' + id + '.rule.json', kind:'Rule'}));
      for (const item of [...children, ...rules]) {
        item.scope = (def.public.includes(item.name) ? 'Public' : 'Private') + ' in ' + dir;
      }
      // Keep long sets of private rules within reach without burying the next protocol.
      if (rules.length > 3) children.push({name:'Rules', key:dir + '/rules', count:rules.length, children:rules});
      else children.push(...rules);
      return {name:def.id, path, kind:'Protocol', children};
    }
    const count = node => (node.path ? 1 : 0) +
      (node.kind === 'Process' ? 0 : (node.children || []).reduce((n,c) => n + count(c), 0));
    return sections.map(([name,dirs]) => {
      const children = dirs.map(protocol);
      return {name, key:name, children, count:count({children})};
    });
  }

  function mount(container, archive, demo, activePath, stepId) {
    const oldScroll = container.querySelector('.ct-list')?.scrollTop || 0;
    const restore = container.contains(document.activeElement);
    const label = el('span', 'ct-selection');
    const trigger = el('button', 'ct-trigger', 'Contracts', label, icon('chevron'));
    trigger.type = 'button';
    trigger.setAttribute('aria-expanded', 'false');
    const field = el('input', 'ct-input');
    field.type = 'search';
    field.autocomplete = 'off';
    field.placeholder = 'Find a contract or step';
    field.setAttribute('aria-label', field.placeholder);
    const search = el('div', 'ct-search', icon('find'), field);
    const list = el('ul', 'ct-list');
    const empty = el('div', 'ct-empty', 'No matching contracts or steps');
    empty.setAttribute('role', 'status');
    const panel = el('div', 'ct-panel', search, list, empty);
    panel.setAttribute('role', 'navigation');
    panel.setAttribute('aria-label', 'Contract tree');
    const target = stepId ? activePath + '/' + stepId : activePath;
    let selected;

    function add(node, parent, ancestors) {
      const {name, kind, path, count} = node, key = path || node.key;
      const branch = node.children?.length > 0;
      const row = el('div', 'ct-row');
      const sub = el('ul', 'ct-sub');
      const item = el('li', ancestors.length ? 'ct-item' : 'ct-section', row);
      const button = branch && el('button', path ? 'ct-toggle' : 'ct-group', icon('chevron'));
      if (branch) {
        button.type = 'button';
        row.append(button);
        item.append(sub);
        button.onclick = () => {
          if (open.has(key)) open.delete(key);
          else open.add(key);
          remember();
          refresh();
        };
      }
      if (path) {
        if (branch) button.setAttribute('aria-label', 'Toggle ' + name + (kind === 'Process' ? ' steps' : ' members'));
        const link = el('a', 'ct-link');
        link.href = '#contracts/' + path;
        link.title = [path, node.scope].filter(Boolean).join(' · ');
        link.setAttribute('aria-label', [name, kind, node.scope].filter(Boolean).join(', '));
        if (kind === 'Step') {
          link.append(el('span', 'ct-number', String(node.number).padStart(2,'0')));
          // A search can expose a step even when its process was folded.
          link.onclick = () => { open.add(ancestors.at(-1).path); remember(); };
        } else link.append(icon(kind));
        link.append(el('span', 'ct-name', name));
        if (kind !== 'Step') link.append(el('span', 'ct-kind', kind));
        row.append(link);
        node.link = link;
        if (path === activePath) {
          label.textContent = name;
          // The graph already lists steps. Expand them here only on explicit request.
          for (const ancestor of ancestors) open.add(ancestor.path || ancestor.key);
        }
      } else {
        button.append(el('span', 'ct-name', name), el('span', 'ct-count', String(count)));
      }
      parent.append(item);
      const children = (node.children || []).map(c => add(c, sub, [...ancestors, node]));
      return (query, visible) => {
        const expanded = branch && open.has(key);
        const match = !query || [name, path, kind].join(' ').toLowerCase().includes(query);
        let childMatch = false;
        for (const visit of children) if (visit(query, visible && (expanded || !!query))) childMatch = true;
        item.hidden = !(match || childMatch);
        if (branch) {
          sub.hidden = query ? !childMatch : !expanded;
          button.setAttribute('aria-expanded', String(!sub.hidden));
          button.disabled = !!query;
        }
        if (path) {
          const current = visible && !item.hidden && (path === target || (path === activePath && sub.hidden));
          if (current) {
            node.link.setAttribute('aria-current', 'page');
            selected = node.link;
          } else node.link.removeAttribute('aria-current');
          row.classList.toggle('ct-current', current);
        }
        return !item.hidden;
      };
    }
    const roots = catalog(archive, demo).map(node => add(node, list, []));
    function refresh() {
      selected = null;
      const query = field.value.trim().toLowerCase();
      empty.hidden = roots.map(visit => visit(query, true)).some(Boolean);
    }
    function reveal() {
      if (!selected || !list.clientHeight) return;
      const a = selected.getBoundingClientRect(), b = list.getBoundingClientRect();
      if (a.top < b.top || a.bottom > b.bottom) list.scrollTop += a.top - b.top - list.clientHeight / 3;
    }
    trigger.onclick = () => {
      const expanded = trigger.getAttribute('aria-expanded') !== 'true';
      trigger.setAttribute('aria-expanded', String(expanded));
      if (expanded) reveal();
    };
    field.oninput = () => { refresh(); list.scrollTop = 0; if (!field.value) reveal(); };
    // Native links and buttons retain Tab/Enter behavior. Arrows move one row at a time.
    panel.onkeydown = event => {
      const {key, target} = event;
      if (event.altKey || event.metaKey || event.ctrlKey) return;
      if (key === 'Escape') {
        if (field.value) {
          field.value = '';
          refresh();
          field.focus();
          reveal();
        } else if (trigger.clientHeight) {
          trigger.setAttribute('aria-expanded', 'false');
          trigger.focus();
        }
        return;
      }
      if (target === field && key !== 'ArrowDown') return;
      if (!['ArrowDown','ArrowUp','Home','End','ArrowRight','ArrowLeft'].includes(key)) return;
      event.preventDefault();
      const row = target.closest('.ct-row');
      const rows = [...list.querySelectorAll('.ct-row')].filter(r => r.offsetHeight && r.querySelector('a,button:enabled'));
      const at = rows.indexOf(row);
      const focus = r => r?.querySelector('a,.ct-group:enabled')?.focus();
      if (key === 'Home') focus(rows[0]);
      if (key === 'End') focus(rows.at(-1));
      if (key === 'ArrowDown') focus(rows[at + 1]);
      if (key === 'ArrowUp') at <= 0 ? field.focus() : focus(rows[at - 1]);
      if (key === 'ArrowLeft' || key === 'ArrowRight') {
        const toggle = row.querySelector('button');
        const right = key === 'ArrowRight';
        if (toggle && !toggle.disabled && toggle.getAttribute('aria-expanded') === String(!right)) toggle.click();
        else if (!right) focus(row.closest('.ct-sub')?.previousElementSibling);
        else if (row.nextElementSibling?.contains(rows[at + 1])) focus(rows[at + 1]);
      }
    };
    container.classList.add('ct-host');
    container.replaceChildren(trigger, panel);
    refresh();
    list.scrollTop = oldScroll;
    reveal();
    if (restore) (trigger.clientHeight ? trigger : selected)?.focus({preventScroll:true});
  }
  window.RulfTree = {mount};
})();
