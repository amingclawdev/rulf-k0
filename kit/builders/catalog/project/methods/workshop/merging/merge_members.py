def run(inputs, materials):
    tc = inputs["tree_changes"]
    made_files = inputs["made"]
    home = inputs["home"]
    settled = inputs["settled"]
    if str(made_files) == made_files or not str(made_files).startswith("{"):
        made_files = {}
    if str(home) == home or not str(home).startswith("{"):
        home = {}
    if str(settled) == settled or not str(settled).startswith("["):
        settled = []
    items = tc.get("made")
    is_list = str(items) != items and str(items).startswith("[")
    if not is_list:
        items = []
    made = []
    attached = {}
    for item in items:
        if str(item) == item or not str(item).startswith("{"):
            continue
        path = item.get("path")
        if (item.get("kind") == "rule" or item.get("kind") == "process") and str(path) == path \
                and path not in settled and path not in made:
            made.append(path)
            att = item.get("attached")
            on = False
            if str(att) != att and str(att).startswith("{"):
                on = att.get("method") is True or att.get("cases") is True
            attached[path] = on
    is_made = {}
    for m in made:
        is_made[m] = True
    files = {}
    origin = {}
    unread = []
    for m in made:
        f = made_files.get(m)
        if str(f) != f and str(f).startswith("{") and str(f.get("definition")) != \
                f.get("definition") and str(f.get("definition")).startswith("{"):
            files[m] = f
            origin[m] = "made"
        else:
            unread.append(m)
    for key in home.keys():
        if key in is_made or not (key.endswith(".rule.json") or key.endswith(".process.json")):
            continue
        f = home[key]
        if str(f) != f and str(f).startswith("{") and str(f.get("definition")) != \
                f.get("definition") and str(f.get("definition")).startswith("{"):
            g = made_files.get(key)
            if str(g) != g and str(g).startswith("{"):
                f = g
            files[key] = f
            origin[key] = "home"
    paths = sorted(files.keys())
    base_d = {}
    targets = {}
    for p in paths:
        f = files[p]
        base = {}
        for k, v in f.items():
            base[k] = v
        ts = []
        steps = f.get("steps")
        if str(steps) != steps and str(steps).startswith("["):
            new = []
            for st in steps:
                if str(st) != st and str(st).startswith("{"):
                    c = {}
                    for k, v in st.items():
                        c[k] = v
                    t = None
                    if str(st.get("rule")) == st.get("rule"):
                        t = st["rule"]
                    elif str(st.get("call")) == st.get("call"):
                        t = st["call"]
                    ts.append(t)
                    for k in ["rule", "call"]:
                        if str(c.get(k)) == c.get(k):
                            c[k] = None
                    new.append(c)
                else:
                    new.append(st)
            base["steps"] = new
        base_d[p] = digest(base)
        targets[p] = ts
    groups = {}
    for p in paths:
        d = base_d[p]
        if d not in groups:
            groups[d] = []
        groups[d].append(p)
    alike = {}
    for d in groups.keys():
        for a in groups[d]:
            for b in groups[d]:
                alike[a + "|" + b] = True
    n = len(paths)
    level = 0
    changed = True
    while changed and level < n:
        changed = False
        nxt = {}
        for key in alike.keys():
            ab = key.split("|")
            a = ab[0]
            b = ab[1]
            ta = targets[a]
            tb = targets[b]
            ok = len(ta) == len(tb)
            k = 0
            while ok and k < len(ta):
                x = ta[k]
                y = tb[k]
                good = False
                if x is None and y is None:
                    good = True
                elif x == a and y == b:
                    good = True
                elif x is not None and x == y:
                    good = True
                elif x is not None and y is not None and (x + "|" + y) in alike:
                    good = True
                if not good:
                    ok = False
                k = k + 1
            if ok:
                nxt[key] = True
            else:
                changed = True
        alike = nxt
        level = level + 1
    out = []
    for p in paths:
        cls = p
        for q in paths:
            if (p + "|" + q) in alike and q < cls:
                cls = q
        kind = "process"
        if p.endswith(".rule.json"):
            kind = "rule"
        f = files[p]
        d = f.get("definition")
        fin = True
        ins = d.get("inputs")
        outs = d.get("outputs")
        ins_ok = str(ins) != ins and str(ins).startswith("[") and len(ins) > 0
        outs_ok = str(outs) != outs and str(outs).startswith("[") and len(outs) > 0
        if not ins_ok and not outs_ok:
            fin = False
        if kind == "process":
            steps = f.get("steps")
            if str(steps) != steps and str(steps).startswith("["):
                for st in steps:
                    if str(st) != st and str(st).startswith("{") and \
                            st.get("expansion") not in ["rule", "call", "act"]:
                        fin = False
        is_a = origin[p] == "made"
        out.append({"path": p, "kind": kind, "made": is_a,
                    "free": is_a and not attached.get(p, False), "finished": fin,
                    "class": cls, "digest": digest(f)})
    return {"members": out, "unread": sorted(unread),
            "complete": tc.get("complete") is True and is_list}
