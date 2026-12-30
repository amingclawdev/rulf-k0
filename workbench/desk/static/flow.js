/* Adapted from the Rulf process page's layout and drawGraph.
   One level per diagram. Calls and review wrappers stay attached to their step. */
(() => {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const CX = 254, W = 204, H = 56, LEFT = CX-W/2, RIGHT = CX+W/2;
  let sequence = 0;
  function el(tag, attrs, ...children) {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    for (const child of children) n.append(child);
    return n;
  }
  const text = (x, y, value, cls) => el("text", {x, y, class: cls}, value);
  const leaf = path => path.split("/").pop().replace(/\.(process|rule)\.json$/, "");
  const name = id => id === "start" ? "Start" : id === "end" ? "End" : id.replace(/^exit:/, "");

  function layout(def, steps) {
    const nodes = new Map();
    function add(id, step) {
      if (!nodes.has(id)) nodes.set(id, {id, step, x: CX, w: step ? W : id === "start" ? 78 : 105,
        h: step ? H : 28, incoming: [], outgoing: [], left: [], right: []});
      return nodes.get(id);
    }
    const start = add("start");
    steps.forEach(step => add(step.id, step));
    const routes = [...(def.routes || [])];
    if (def.entry && !routes.some(r => r.from === "start")) routes.unshift({from:"start", to:def.entry});
    const merged = new Map();
    for (const r of routes) {
      const key = r.from + "\0" + r.to;
      if (!merged.has(key)) {
        const a = add(r.from), b = add(r.to);
        const e = {a, b, values: []};
        merged.set(key, e);
        a.outgoing.push(e);
        b.incoming.push(e);
      }
      if (r.value !== undefined) merged.get(key).values.push(String(r.value));
    }
    const edges = [...merged.values()];
    // Keep the declared order within a level. Adjacent rows share a vertical
    // connector only when the source actually names that destination.
    const rows = [start, ...steps.map(s => nodes.get(s.id))];
    let y = 34;
    rows.forEach((n, i) => {
      n.y = y;
      const next = n.outgoing.find(e => e.b === rows[i+1]);
      const primary = next || n.outgoing.find(e => !e.b.step && e.b.incoming.length === 1);
      if (primary) {
        primary.direct = true;
        const offset = n.h/2 + (primary.values.length ? 39 : 29);
        if (!next) {
          primary.b.y = y + offset + primary.b.h/2;
          y = primary.b.y + primary.b.h/2 + 34 + H/2;
        } else y += offset + H/2;
      } else y += H + 36;
    });

    // Intervals with disjoint vertical ranges can reuse the same outside rail.
    function rail() {
      const intervals = [];
      return (a,b) => {
        const lo = Math.min(a,b), hi = Math.max(a,b);
        let i = 0;
        while (intervals.some(t => t.i === i && t.lo <= hi && t.hi >= lo)) i++;
        intervals.push({lo,hi,i});
        return i;
      };
    }
    const leftRail = rail(), rightRail = rail();
    function port(e, n, side, key) {
      n[side].push({e,key});
    }
    // Give enclosing loops an outer lane so a shorter optional branch
    // inside a loop need not cross it on the way out and back.
    const span = e => e.b.step ? Math.abs(e.a.y-e.b.y) : 0;
    for (const e of [...edges].sort((a,b) => span(b)-span(a))) {
      if (e.direct) continue;
      if (e.b.step) {
        e.track = 16 + 12*leftRail(e.a.y,e.b.y);
        port(e, e.a, "left", "start");
        port(e, e.b, "left", "end");
      } else if (e.b.incoming.length > 1) {
        const b = e.b;
        if (!b.y) {
          const ys = b.incoming.map(x => x.a.y);
          b.y = Math.max(...ys)+46;
          b.track = 492 - 12*rightRail(Math.min(...ys),b.y);
          b.x = b.track - b.w/2 - 17;
        }
        e.track = b.track;
        port(e,e.a,"right","start");
      }
    }
    // Single exits use a short elbow. A final fan-out can use both the
    // upper and lower shelf on either side of the step.
    for (const e of edges) {
      if (e.direct || e.track) continue;
      const a = e.a;
      e.side = a.right.length <= a.left.length ? "right" : "left";
      const ports = a[e.side];
      e.up = ports.some(p => p.e.side || (p.e.track && !p.e.b.step));
      e.b.x = CX + (e.side === "right" ? 1 : -1)*165;
      e.b.y = a.y + (e.up ? -49 : 49);
      port(e,a,e.side,"start");
    }
    for (const n of rows) {
      for (const side of ["left","right"]) {
        const ports = n[side];
        const rank = p => p.e.up ? -1 : p.e.side ? 2 : p.key === "end" ? 1 : 0;
        ports.sort((a,b) => rank(a)-rank(b));
        ports.forEach((p,i) => { p.e[p.key] = n.y + (i-(ports.length-1)/2)*18; });
      }
    }
    for (const e of edges) {
      const {a,b} = e;
      if (e.direct) {
        const top = a.y+a.h/2, bottom = b.y-b.h/2;
        e.path = [[CX,top],[CX,bottom-2]];
        e.label = [CX+10,(top+bottom)/2+4,"start"];
      } else if (e.side) {
        const left = e.side === "left";
        e.path = [[left ? LEFT : RIGHT,e.start],[b.x,e.start],[b.x,b.y+(e.up ? 16 : -16)]];
        e.label = [left ? LEFT-8 : RIGHT+8,e.start-7,left ? "end" : "start"];
      } else if (b.step) {
        e.path = [[LEFT,e.start],[e.track,e.start],[e.track,e.end],[LEFT-2,e.end]];
        e.label = [LEFT-9,e.start-7,"end"];
      } else {
        e.path = [[RIGHT,e.start],[e.track,e.start],[e.track,b.y],[b.x+b.w/2+2,b.y]];
        e.label = [RIGHT+9,e.start-7,"start"];
      }
    }
    return {nodes, edges, height: Math.max(...[...nodes.values()].map(n=>n.y+n.h/2))+30};
  }

  // Round the turns while retaining horizontal and vertical endpoint tangents.
  function path(points) {
    const near = ([x,y],[u,v]) => [x+Math.sign(u-x)*6,y+Math.sign(v-y)*6];
    let d = "M"+points[0];
    for (let i=1;i<points.length-1;i++) {
      const p = points[i];
      d += " L"+near(p,points[i-1])+" Q"+p+" "+near(p,points[i+1]);
    }
    return d+" L"+points[points.length-1];
  }
  const icons = {
    call: "M3 4h9v6H3z M6 14h9V8 M8 7h1",
    rule: "M5.5 4 1.5 9l4 5 M12.5 4l4 5-4 5 M10.5 2.5l-3 13",
    agent: "M12 5.5a3 3 0 1 1-6 0 3 3 0 0 1 6 0 M3.5 15v-1a5.6 4 0 0 1 11 0v1"
  };
  function drawNode(n) {
    const s = n.step;
    const attrs = {"data-id":n.id, transform:"translate("+(n.x-n.w/2)+","+(n.y-n.h/2)+")"};
    if (!s) {
      const start = n.id === "start";
      return el("g",{...attrs,class:"rf-end"+(start?" rf-start":"")},
        el("rect",{width:n.w,height:n.h,rx:14}),
        el("path",{d:start?"M16 10v8l7-4z":"M12 11h6v6h-6z"}),
        text(n.w/2+6,18,name(n.id),"rf-end-label"));
    }
    const kind = s.call ? "call" : s.rule ? "rule" : "agent";
    const note = s.call ? "Call · "+leaf(s.call) : s.rule ? "Rule · "+leaf(s.rule) : s.role === "human" ? "Human" : "Agent";
    const reviews = ["before","after"].flatMap(side => (s[side]||[]).map(r => side+" · "+r.wrapper.replaceAll("_"," ")));
    const desc = [s.id, note, ...reviews].join(", ");
    const g = el("g",{...attrs,class:"rf-step rf-"+kind,role:"button",tabindex:0,"data-step":s.id,
      "aria-label":desc,"aria-pressed":"false"},
      el("title",{},[s.name || s.id,s.call || s.rule,...reviews].filter(Boolean).join("\n")),
      el("rect",{class:"rf-box",width:W,height:H,rx:10}),
      el("rect",{class:"rf-tile",x:12,y:13,width:30,height:30,rx:8}),
      el("path",{class:"rf-icon",d:icons[kind],transform:"translate(18,19)"}),
      text(52,24,s.id,"rf-id"),text(52,41,note,note.length>24 ? "rf-note rf-long" : "rf-note"));
    if (reviews.length) {
      g.append(el("path",{class:"rf-review",transform:"translate(178,9)",
        d:"M8 1 14 3v4.5Q14 12 8 15 2 12 2 7.5V3z M5.5 7.5 7.5 9.5 11 6"}));
      if (reviews.length>1) g.append(text(193,24,String(reviews.length),"rf-count"));
    }
    return g;
  }
  function draw(source) {
    const def = source.definition || {};
    const {nodes,edges,height} = layout(def, source.steps || []);
    const token = "rulf-flow-"+(++sequence);
    const svg = el("svg",{class:"rulf-flow",width:508,height,viewBox:"0 0 508 "+height,
      role:"group","aria-label":(def.name||def.id||"Process")+" flow"});
    const defs = el("defs",{});
    for (const [suffix,color] of [["","#8698b2"],["-active","#2659dc"]]) {
      defs.append(el("marker",{id:token+suffix,viewBox:"0 0 8 8",refX:7.5,refY:4,
        markerWidth:8,markerHeight:8,orient:"auto",markerUnits:"userSpaceOnUse"},
        el("path",{d:"M0 0 8 4 0 8 1.5 4z",fill:color})));
    }
    const wires = el("g",{class:"rf-wires","data-marker":token});
    svg.append(defs,wires);
    for (const e of edges) {
      const a = e.a.id, b = e.b.id;
      const g = el("g",{class:"rf-edge","data-from":a,"data-to":b},
        el("title",{},[a,...e.values,b].join(" → ")),
        el("path",{d:path(e.path),"marker-end":"url(#"+token+")"}));
      const [x,y,anchor] = e.label;
      e.values.forEach((v,i) => {
        const t = text(x,y-13*(e.values.length-1-i),v.split(".").pop(),"rf-condition");
        t.setAttribute("text-anchor",anchor);
        g.append(t);
      });
      wires.append(g);
    }
    for (const n of nodes.values()) svg.append(drawNode(n));
    return svg;
  }
  function select(svg, stepId) {
    const wires = svg.querySelector(".rf-wires");
    for (const g of svg.querySelectorAll("[data-step]")) {
      g.setAttribute("aria-pressed",String(g.getAttribute("data-step")===stepId));
    }
    for (const edge of svg.querySelectorAll(".rf-edge")) {
      const active = edge.getAttribute("data-from")===stepId || edge.getAttribute("data-to")===stepId;
      edge.classList.toggle("rf-active",active);
      edge.querySelector("path").setAttribute("marker-end","url(#"+wires.getAttribute("data-marker")+(active?"-active":"")+")");
      if (active) wires.append(edge);
    }
  }
  window.RulfFlow = {draw,select};
})();
