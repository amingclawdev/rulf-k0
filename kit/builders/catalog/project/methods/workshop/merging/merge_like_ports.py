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
        p = m["path"]
        f = made_files.get(p)
        if str(f) == f or not str(f).startswith("{"):
            f = home.get(p)
        d = None
        if str(f) != f and str(f).startswith("{"):
            d = f.get("definition")
        if str(d) == d or not str(d).startswith("{"):
            d = {}
        lists = []
        for key in ["inputs", "outputs"]:
            x = d.get(key)
            ports = []
            if str(x) != x and str(x).startswith("["):
                for it in x:
                    if str(it) != it and str(it).startswith("{"):
                        ports.append([it.get("name"), it.get("type"),
                                      not (it.get("required") is False)])
            lists.append(ports)
        ex = d.get("exits")
        if str(ex) == ex or not str(ex).startswith("["):
            ex = []
        info[p] = {"kind": m.get("kind"), "made": m.get("made") is True,
                   "finished": m.get("finished") is True, "inputs": lists[0],
                   "outputs": lists[1], "exits": ex}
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
            if ia["kind"] != ib["kind"] or not (ia["made"] or ib["made"]):
                continue
            entry = {"a": a, "b": b, "finished": ia["finished"] and ib["finished"]}
            total_equal = 0
            total_other = 0
            for key in ["inputs", "outputs"]:
                la = ia[key]
                lb = ib[key]
                firsts = []
                for side in [la, lb]:
                    seen = []
                    byname = []
                    for port in side:
                        found = False
                        for s in seen:
                            if digest(s) == digest(port[0]):
                                found = True
                        if not found:
                            seen.append(port[0])
                            byname.append(port)
                    firsts.append(byname)
                equal = 0
                differ = []
                only_a = []
                only_b = []
                for pa in firsts[0]:
                    match = None
                    for pb in firsts[1]:
                        if match is None and digest(pa[0]) == digest(pb[0]):
                            match = pb
                    if match is None:
                        only_a.append(pa[0])
                    elif digest(pa) == digest(match):
                        equal = equal + 1
                    else:
                        differ.append(pa[0])
                for pb in firsts[1]:
                    match = False
                    for pa in firsts[0]:
                        if digest(pa[0]) == digest(pb[0]):
                            match = True
                    if not match:
                        only_b.append(pb[0])
                entry[key] = {"same": digest(la) == digest(lb), "equal": equal,
                              "differ": differ, "only_a": only_a, "only_b": only_b}
                total_equal = total_equal + equal
                total_other = total_other + len(differ) + len(only_a) + len(only_b)
            if ia["kind"] == "process":
                ta = []
                for x in ia["exits"]:
                    if str(x) == x and x not in ta:
                        ta.append(x)
                tb = []
                for x in ib["exits"]:
                    if str(x) == x and x not in tb:
                        tb.append(x)
                equal = 0
                only_a = []
                only_b = []
                for x in ta:
                    if x in tb:
                        equal = equal + 1
                    else:
                        only_a.append(x)
                for x in tb:
                    if x not in ta:
                        only_b.append(x)
                exits = {"same": digest(ia["exits"]) == digest(ib["exits"]), "equal": equal,
                         "only_a": only_a, "only_b": only_b}
            else:
                exits = {"same": True, "equal": 0, "only_a": [], "only_b": []}
            entry["exits"] = exits
            total_equal = total_equal + exits["equal"]
            total_other = total_other + len(exits["only_a"]) + len(exits["only_b"])
            entry["same"] = entry["inputs"]["same"] and entry["outputs"]["same"] and \
                exits["same"]
            entry["degree"] = {"equal": total_equal, "of": total_equal + total_other}
            out.append(entry)
        i = i + 1
    return {"ports": out}
