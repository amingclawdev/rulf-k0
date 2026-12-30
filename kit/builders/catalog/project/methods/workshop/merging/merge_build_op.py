def run(inputs, materials):
    op = inputs["op"]
    plan = inputs["plan"]
    files = inputs["files"]
    there = inputs["there"]
    if str(files) == files or not str(files).startswith("{"):
        files = {}
    if str(there) == there or not str(there).startswith("{"):
        there = {}
    lists = {}
    for key in ["joins", "leaves", "copies"]:
        lst = plan.get(key)
        good = []
        if str(lst) != lst and str(lst).startswith("["):
            for item in lst:
                if str(item) != item and str(item).startswith("{"):
                    good.append(item)
        lists[key] = good
    joins = lists["joins"]
    leaves = lists["leaves"]
    copies = lists["copies"]
    mapping = {}
    leave_into = {}
    for item in leaves:
        m = item.get("member")
        if str(m) == m and m not in leave_into:
            leave_into[m] = item.get("into")
    for m in leave_into.keys():
        mapping[m] = leave_into[m]
    for item in joins:
        m = item.get("member")
        if str(m) != m or m in mapping:
            continue
        t = item.get("into")
        if str(t) == t and t in leave_into:
            t = leave_into[t]
        mapping[m] = t
    copied = {}
    for p in files.keys():
        f = files[p]
        if str(f) == f or not str(f).startswith("{"):
            continue
        steps = f.get("steps")
        if str(steps) == steps or not str(steps).startswith("["):
            copied[p] = f
            continue
        c = {}
        for k, v in f.items():
            c[k] = v
        new = []
        for st in steps:
            if str(st) != st and str(st).startswith("{"):
                s2 = {}
                for k, v in st.items():
                    s2[k] = v
                for k in ["rule", "call"]:
                    t = st.get(k)
                    if str(t) == t and t in mapping:
                        s2[k] = mapping[t]
                new.append(s2)
            else:
                new.append(st)
        c["steps"] = new
        copied[p] = c
    kind = op.get("kind")
    findings = []
    if kind == "declare":
        decl = op.get("declaration")
        d = None
        if str(decl) == decl:
            d = there.get(decl)
        if str(d) == d or not str(d).startswith("{") or str(d.get("public")) == d.get("public") \
                or not str(d.get("public")).startswith("["):
            return {"next": "stop", "findings": ["missing " + str(decl)]}
        content = {}
        for k, v in d.items():
            content[k] = v
        public = []
        for x in d["public"]:
            public.append(x)
        ids = op.get("ids")
        if str(ids) == ids or not str(ids).startswith("["):
            ids = []
        for x in ids:
            found = False
            for y in public:
                if digest(x) == digest(y):
                    found = True
            if not found:
                public.append(x)
        content["public"] = public
        return {"next": "apply", "findings": [], "change": {"path": decl, "content": content}}
    if kind == "make":
        parent = op.get("parent")
        ms = op.get("members")
        chosen = []
        ok = str(ms) != ms and str(ms).startswith("[") and len(ms) > 0 and str(parent) == parent
        if ok:
            for m in ms:
                hit = None
                for item in copies:
                    to = item.get("to")
                    if hit is None and digest(item.get("from")) == digest(m) and str(to) == to \
                            and to.startswith(parent + "/") and "/" not in to[len(parent) + 1:]:
                        hit = item
                if hit is None:
                    ok = False
                else:
                    for other in chosen:
                        if other is hit:
                            ok = False
                    chosen.append(hit)
        if not ok:
            return {"next": "stop", "findings": ["bad_op members"]}
        for item in chosen:
            f = files.get(item["from"])
            if str(f) == f or not str(f).startswith("{") or str(f.get("definition")) == \
                    f.get("definition") or not str(f.get("definition")).startswith("{"):
                findings.append("source_missing " + str(item["from"]))
        for item in chosen:
            if item["to"] in files and files[item["to"]] is not None:
                findings.append("exists " + item["to"])
        if len(findings) > 0:
            return {"next": "stop", "findings": findings}
        rules = []
        processes = []
        for item in chosen:
            f = files[item["from"]]
            public = item.get("public") is True
            if item["to"].endswith(".rule.json"):
                rules.append({"definition": f["definition"], "public": public})
            elif item["to"].endswith(".process.json"):
                c = copied[item["from"]]
                processes.append({"definition": c.get("definition"), "steps": c.get("steps"),
                                  "public": public})
        return {"next": "make", "findings": [],
                "request": {"parent": parent, "rules": rules, "processes": processes,
                            "protocols": []}}
    if kind != "point" and kind != "remove":
        return {"next": "stop", "findings": ["bad_op kind"]}
    member = op.get("member")
    to = op.get("to")
    if digest(to) == digest(member):
        return {"next": "stop", "findings": ["bad_op in_place"]}
    in_leaves = False
    for item in leaves:
        if digest(item.get("member")) == digest(member) and digest(item.get("into")) == digest(to):
            in_leaves = True
    in_joins = False
    for item in joins:
        if digest(item.get("member")) == digest(member) and digest(item.get("into")) == digest(to):
            in_joins = True
    if in_leaves:
        f = files.get(member)
        if str(f) == f or not str(f).startswith("{"):
            return {"next": "stop", "findings": ["source_missing " + str(member)]}
        if to not in files or files[to] is None or digest(files[to]) != digest(copied[member]):
            return {"next": "stop", "findings": ["not_the_copy " + str(to)]}
    elif in_joins:
        t = files.get(to)
        if str(t) == t or not str(t).startswith("{"):
            return {"next": "stop", "findings": ["missing " + str(to)]}
    else:
        return {"next": "stop", "findings": ["bad_op member"]}
    if kind == "remove":
        return {"next": "apply", "findings": [], "change": {"path": member, "content": None}}
    path = op.get("file")
    f = None
    if str(path) == path:
        f = there.get(path)
    if str(f) == f or not str(f).startswith("{") or str(f.get("steps")) == f.get("steps") \
            or not str(f.get("steps")).startswith("["):
        return {"next": "stop", "findings": ["missing " + str(path)]}
    content = {}
    for k, v in f.items():
        content[k] = v
    new = []
    for s in f["steps"]:
        if str(s) != s and str(s).startswith("{"):
            c = {}
            for k, v in s.items():
                c[k] = v
            for k in ["rule", "call"]:
                if digest(c.get(k)) == digest(member) and k in c:
                    c[k] = to
            new.append(c)
        else:
            new.append(s)
    content["steps"] = new
    return {"next": "apply", "findings": [], "change": {"path": path, "content": content}}
