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
    upper = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    lower = "abcdefghijklmnopqrstuvwxyz"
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
        steps = None
        if str(f) != f and str(f).startswith("{"):
            d = f.get("definition")
            steps = f.get("steps")
        if str(d) == d or not str(d).startswith("{"):
            d = {}
        joined = ""
        if str(steps) != steps and str(steps).startswith("["):
            parts = []
            for st in steps:
                if str(st) != st and str(st).startswith("{") and \
                        str(st.get("meaning")) == st.get("meaning"):
                    parts.append(st["meaning"])
            joined = " ".join(parts)
        values = {"name": d.get("name"), "meaning": d.get("meaning"), "steps": joined}
        words = {}
        for key in ["name", "meaning", "steps"]:
            v = values[key]
            w = {}
            if str(v) == v:
                t = v
                k = 0
                while k < 26:
                    t = t.replace(upper[k], lower[k])
                    k = k + 1
                t = t.replace("\t", " ").replace("\n", " ").replace("\r", " ")
                for x in t.split(" "):
                    if x != "":
                        w[x] = True
            words[key] = w
        info[p] = {"kind": m.get("kind"), "made": m.get("made") is True, "values": values,
                   "words": words}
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
            entry = {"a": a, "b": b}
            for key in ["name", "meaning", "steps"]:
                va = ia["values"][key]
                vb = ib["values"][key]
                wa = ia["words"][key]
                wb = ib["words"][key]
                both = 0
                for x in wa.keys():
                    if x in wb:
                        both = both + 1
                either = len(wa) + len(wb) - both
                entry[key] = {"equal": str(va) == va and str(vb) == vb and va == vb,
                              "degree": {"equal": both, "of": either}}
            out.append(entry)
        i = i + 1
    return {"text": out}
