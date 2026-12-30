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
    found = {}
    for key in ["ports", "wiring", "text"]:
        lst = inputs[key]
        table = {}
        if str(lst) != lst and str(lst).startswith("["):
            for e in lst:
                if str(e) == e or not str(e).startswith("{"):
                    continue
                k = str(e.get("a")) + "|" + str(e.get("b"))
                if k in table:
                    continue
                c = {}
                for f, v in e.items():
                    if f != "a" and f != "b":
                        c[f] = v
                table[k] = c
        found[key] = table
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
        mean = d.get("meaning")
        w = {}
        if str(mean) == mean:
            t = mean
            k = 0
            while k < 26:
                t = t.replace(upper[k], lower[k])
                k = k + 1
            t = t.replace("\t", " ").replace("\n", " ").replace("\r", " ")
            for x in t.split(" "):
                if x != "":
                    w[x] = True
        info[p] = {"kind": m.get("kind"), "made": m.get("made") is True,
                   "class": m.get("class"), "name": d.get("name"), "meaning": mean,
                   "words": w}
        order.append(p)
    order = sorted(order)
    compared = 0
    pairs = []
    by_meaning = []
    in_pairs = []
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
            compared = compared + 1
            k = a + "|" + b
            whole = digest(ia["class"]) == digest(ib["class"])
            pe = found["ports"].get(k)
            we = None
            if ia["kind"] != "rule":
                we = found["wiring"].get(k)
            te = found["text"].get(k)
            alike = False
            if str(te) != te and str(te).startswith("{"):
                nm = te.get("name")
                if str(nm) != nm and str(nm).startswith("{") and nm.get("equal") is True:
                    alike = True
                mn = te.get("meaning")
                if str(mn) != mn and str(mn).startswith("{"):
                    dg = mn.get("degree")
                    if str(dg) != dg and str(dg).startswith("{"):
                        eq = dg.get("equal")
                        of = dg.get("of")
                        if str(eq) != eq and str(of) != of and of is not None and \
                                eq is not None and of > 0 and eq * 2 >= of:
                            alike = True
            if alike:
                by_meaning.append([a, b])
            ports_same = str(pe) != pe and str(pe).startswith("{") and pe.get("same") is True
            if not (alike or whole or ports_same):
                continue
            only_a = []
            only_b = []
            same_text = str(ia["meaning"]) == ia["meaning"] and \
                str(ib["meaning"]) == ib["meaning"] and ia["meaning"] == ib["meaning"]
            if not same_text:
                for x in ia["words"].keys():
                    if x not in ib["words"]:
                        only_a.append(x)
                for x in ib["words"].keys():
                    if x not in ia["words"]:
                        only_b.append(x)
            pairs.append({"a": a, "b": b, "text": te,
                          "words": {"only_a": sorted(only_a), "only_b": sorted(only_b)},
                          "whole": whole, "ports": pe, "wiring": we})
            for x in [a, b]:
                if x not in in_pairs:
                    in_pairs.append(x)
        i = i + 1
    texts = {}
    for x in in_pairs:
        texts[x] = {"name": info[x]["name"], "meaning": info[x]["meaning"]}
    matrix = {"by": {"whole": "members", "ports": "like_ports", "wiring": "like_wiring",
                     "text": "like_text", "words": "matrix", "list": "matrix"},
              "floor": {"meaning": {"equal": 1, "of": 2}}, "compared": compared,
              "listed": len(pairs), "pairs": pairs, "texts": texts}
    return {"matrix": matrix, "by_meaning": by_meaning}
