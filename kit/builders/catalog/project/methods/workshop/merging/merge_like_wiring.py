def run(inputs, materials):
    members = inputs["members"]
    made_files = inputs["made"]
    home = inputs["home"]
    if str(made_files) == made_files or not str(made_files).startswith("{"):
        made_files = {}
    if str(home) == home or not str(home).startswith("{"):
        home = {}
    if str(members) == members or not str(members).startswith("["):
        members = []
    info = {}
    order = []
    for m in members:
        if str(m) == m or not str(m).startswith("{") or str(m.get("path")) != m.get("path"):
            continue
        if m.get("kind") != "process":
            continue
        p = m["path"]
        f = made_files.get(p)
        if str(f) == f or not str(f).startswith("{"):
            f = home.get(p)
        if str(f) == f or not str(f).startswith("{"):
            f = {}
        d = f.get("definition")
        if str(d) == d or not str(d).startswith("{"):
            d = {}
        pid = d.get("id")
        prefix = None
        if str(pid) == pid:
            prefix = pid + ".inputs."
        steps = []
        raw_steps = f.get("steps")
        if str(raw_steps) != raw_steps and str(raw_steps).startswith("["):
            for st in raw_steps:
                if str(st) != st and str(st).startswith("{"):
                    steps.append(st)
        to_norm = [d.get("output_sources")]
        for st in steps:
            to_norm.append(st.get("sources"))
        normed = []
        for value in to_norm:
            holder = {"v": None}
            stack = [[holder, "v", value]]
            while len(stack) > 0:
                job = stack.pop()
                box = job[0]
                key = job[1]
                v = job[2]
                if str(v) != v and str(v).startswith("{"):
                    new = {}
                    box[key] = new
                    for k, x in v.items():
                        if (k == "ref" or k == "of") and str(x) == x and prefix is not None \
                                and x.startswith(prefix):
                            new[k] = "self" + x[len(pid):]
                        else:
                            new[k] = None
                            stack.append([new, k, x])
                elif str(v) != v and str(v).startswith("["):
                    new = []
                    box[key] = new
                    n = 0
                    for x in v:
                        new.append(None)
                        stack.append([new, n, x])
                        n = n + 1
                else:
                    box[key] = v
            normed.append(holder["v"])
        shapes = []
        ids = []
        targets = []
        k = 0
        for st in steps:
            row = [st.get("id"), st.get("role"), st.get("expansion")]
            for key in ["inputs", "outputs"]:
                x = st.get(key)
                ports = []
                if str(x) != x and str(x).startswith("["):
                    for it in x:
                        if str(it) != it and str(it).startswith("{"):
                            ports.append([it.get("name"), it.get("type"),
                                          not (it.get("required") is False)])
                row.append(ports)
            row.append(normed[k + 1])
            shapes.append(row)
            ids.append(st.get("id"))
            t = None
            if str(st.get("rule")) == st.get("rule"):
                t = st["rule"]
            elif str(st.get("call")) == st.get("call"):
                t = st["call"]
            targets.append(t)
            k = k + 1
        routes = []
        r = d.get("routes")
        if str(r) != r and str(r).startswith("["):
            for it in r:
                if str(it) != it and str(it).startswith("{"):
                    routes.append([it.get("from"), it.get("to"), it.get("value")])
        info[p] = {"made": m.get("made") is True, "finished": m.get("finished") is True,
                   "entry": d.get("entry"), "routes": routes, "os": normed[0],
                   "shapes": shapes, "ids": ids, "targets": targets}
        order.append(p)
    order = sorted(order)
    out = []
    i = 0
    while i < len(order):
        a = order[i]
        j = i + 1
        while j < len(order):
            b = order[j]
            j = j + 1
            ia = info[a]
            ib = info[b]
            if not (ia["made"] or ib["made"]):
                continue
            entry_eq = digest(ia["entry"]) == digest(ib["entry"])
            ka = {}
            for t in ia["routes"]:
                ka[digest(t)] = True
            kb = {}
            for t in ib["routes"]:
                kb[digest(t)] = True
            both = 0
            for x in ka.keys():
                if x in kb:
                    both = both + 1
            routes = {"equal": both, "of": len(ka) + len(kb) - both}
            oa = ia["os"]
            ob = ib["os"]
            if str(oa) == oa or not str(oa).startswith("{"):
                oa = {}
            if str(ob) == ob or not str(ob).startswith("{"):
                ob = {}
            both = 0
            for x in oa.keys():
                if x in ob and digest(oa[x]) == digest(ob[x]):
                    both = both + 1
            either = len(oa)
            for x in ob.keys():
                if x not in oa:
                    either = either + 1
            osrc = {"equal": both, "of": either}
            sa = {}
            for row in ia["shapes"]:
                key = digest(row[0])
                if key not in sa:
                    sa[key] = row
            sb = {}
            for row in ib["shapes"]:
                key = digest(row[0])
                if key not in sb:
                    sb[key] = row
            both = 0
            for x in sa.keys():
                if x in sb and digest(sa[x]) == digest(sb[x]):
                    both = both + 1
            either = len(sa)
            for x in sb.keys():
                if x not in sa:
                    either = either + 1
            steps = {"equal": both, "of": either}
            same = entry_eq and digest(ia["routes"]) == digest(ib["routes"]) and \
                digest(ia["os"]) == digest(ib["os"]) and digest(ia["shapes"]) == digest(ib["shapes"])
            eq = routes["equal"] + osrc["equal"] + steps["equal"]
            if entry_eq:
                eq = eq + 1
            degree = {"equal": eq, "of": 1 + routes["of"] + osrc["of"] + steps["of"]}
            targets = []
            n = min(len(ia["targets"]), len(ib["targets"]))
            k = 0
            while k < n:
                ta = ia["targets"][k]
                tb = ib["targets"][k]
                k = k + 1
                if ta is None and tb is None:
                    continue
                if ta is not None and ta == tb:
                    continue
                if ta == a and tb == b:
                    continue
                targets.append([ta, tb])
            out.append({"a": a, "b": b, "finished": ia["finished"] and ib["finished"],
                        "same": same, "degree": degree, "entry": entry_eq, "routes": routes,
                        "output_sources": osrc, "steps": steps, "targets": targets})
        i = i + 1
    return {"wiring": out}
