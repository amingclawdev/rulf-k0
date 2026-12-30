def run(inputs, materials):
    plan = inputs["plan"]
    relations = inputs["relations"]
    files = inputs["files"]
    if str(files) == files or not str(files).startswith("{"):
        files = {}
    members = relations.get("members")
    if str(members) == members or not str(members).startswith("{"):
        members = {}
    others = inputs["outside_relations"].get("members")
    if str(others) == others or not str(others).startswith("{"):
        others = {}
    lists = {}
    for key in ["joins", "leaves", "copies", "publics"]:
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
    publics = lists["publics"]
    bad = []
    for item in joins:
        if digest(item.get("into")) == digest(item.get("member")):
            bad.append("bad_plan " + str(item.get("member")))
    for item in leaves:
        if digest(item.get("into")) == digest(item.get("member")):
            bad.append("bad_plan " + str(item.get("member")))
    if len(bad) > 0:
        return {"status": "blocked", "findings": bad}
    if relations.get("complete") is not True:
        lines = []
        why = relations.get("why")
        if str(why) != why and str(why).startswith("[") and len(why) > 0:
            for item in why:
                lines.append("incomplete " + str(item))
        else:
            lines.append("incomplete relations")
        return {"status": "blocked", "findings": lines}
    facts = {}
    for a in others.keys():
        facts[a] = others[a]
    for a in members.keys():
        facts[a] = members[a]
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
    lines = []
    for item in leaves:
        m = item.get("member")
        if m not in facts:
            continue
        f = files.get(m)
        if str(f) == f or not str(f).startswith("{"):
            lines.append("source_missing " + str(m))
        elif item.get("into") in files and files[item["into"]] is not None and \
                digest(files[item["into"]]) != digest(copied[m]):
            lines.append("not_the_copy " + str(item.get("into")))
    for item in joins:
        if item.get("member") in facts and item.get("into") not in facts:
            lines.append("missing " + str(item.get("into")))
    for item in joins + leaves:
        m = item.get("member")
        if m not in facts and m in files and files[m] is not None:
            lines.append("half_removed " + str(m))
    if len(lines) > 0:
        return {"status": "blocked", "findings": lines}
    missing = []
    for item in copies:
        if item.get("to") not in facts:
            missing.append(item)
    needs = []
    dirs = []
    for item in missing:
        tp = str(item.get("to")).split("/")
        dirs.append("/".join(tp[0:len(tp) - 1]))
        f = copied.get(item.get("from"))
        ns = []
        if f is not None:
            steps = f.get("steps")
            if str(steps) != steps and str(steps).startswith("["):
                for st in steps:
                    if str(st) == st or not str(st).startswith("{"):
                        continue
                    for k in ["rule", "call"]:
                        t = st.get(k)
                        if str(t) != t:
                            continue
                        j = 0
                        for other in copies:
                            if other is not item and other.get("to") == t and j not in ns:
                                ns.append(j)
                            j = j + 1
        needs.append(ns)
    in_s = []
    k = 0
    while k < len(missing):
        in_s.append(missing[k].get("from") in copied)
        k = k + 1
    changed = True
    while changed:
        changed = False
        k = 0
        while k < len(missing):
            if in_s[k]:
                for j in needs[k]:
                    other = copies[j]
                    if other.get("to") in facts:
                        continue
                    ok = False
                    n = 0
                    while n < len(missing):
                        if missing[n] is other and in_s[n] and dirs[n] == dirs[k]:
                            ok = True
                        n = n + 1
                    if not ok:
                        in_s[k] = False
                        changed = True
            k = k + 1
    ready = []
    k = 0
    while k < len(missing):
        if in_s[k]:
            ready.append(k)
        k = k + 1
    lines = []
    for item in missing:
        if item.get("from") not in copied:
            lines.append("source_missing " + str(item.get("from")))
        elif len(ready) == 0:
            lines.append("no_order " + str(item.get("from")))
    if len(lines) > 0:
        return {"status": "blocked", "findings": lines}
    lines = []
    for item in publics:
        if item.get("address") not in facts:
            lines.append("missing " + str(item.get("address")))
    if len(lines) > 0:
        return {"status": "blocked", "findings": lines}
    for item in publics:
        if facts[item["address"]].get("public") is not True:
            decl = item.get("declaration")
            ids = []
            for other in publics:
                if digest(other.get("declaration")) == digest(decl) and \
                        facts[other["address"]].get("public") is not True:
                    ids.append(other.get("id"))
            parts = str(decl).split("/")
            return {"status": "op", "findings": [],
                    "op": {"kind": "declare", "declaration": decl, "ids": ids},
                    "where": {"parent": "/".join(parts[0:len(parts) - 1])}}
    first_join = None
    for item in joins:
        m = item.get("member")
        if m not in facts:
            continue
        if first_join is None:
            first_join = item
        us = facts[m].get("users")
        if str(us) == us or not str(us).startswith("["):
            us = []
        for u in us:
            if str(u) == u or not str(u).startswith("{") or str(u.get("step")) != u.get("step"):
                continue
            up = u["step"].split("#")
            proc = "#".join(up[0:len(up) - 1])
            if proc != m:
                fp = proc.split("/")
                return {"status": "op", "findings": [],
                        "op": {"kind": "point", "file": proc, "member": m, "to": item.get("into")},
                        "where": {"parent": "/".join(fp[0:len(fp) - 1])}}
    if first_join is not None:
        m = first_join["member"]
        mp = m.split("/")
        return {"status": "op", "findings": [],
                "op": {"kind": "remove", "member": m, "to": first_join.get("into")},
                "where": {"parent": "/".join(mp[0:len(mp) - 1])}}
    if len(ready) > 0:
        d = dirs[ready[0]]
        froms = []
        for k in ready:
            if dirs[k] == d:
                froms.append(missing[k].get("from"))
        return {"status": "op", "findings": [],
                "op": {"kind": "make", "parent": d, "members": froms},
                "where": {"parent": d}}
    present_leaving = {}
    for item in leaves:
        if item.get("member") in facts:
            present_leaving[item["member"]] = True
    for item in leaves:
        m = item.get("member")
        if m not in facts:
            continue
        us = facts[m].get("users")
        if str(us) == us or not str(us).startswith("["):
            us = []
        for u in us:
            if str(u) == u or not str(u).startswith("{") or str(u.get("step")) != u.get("step"):
                continue
            up = u["step"].split("#")
            proc = "#".join(up[0:len(up) - 1])
            if proc not in present_leaving:
                fp = proc.split("/")
                return {"status": "op", "findings": [],
                        "op": {"kind": "point", "file": proc, "member": m, "to": item.get("into")},
                        "where": {"parent": "/".join(fp[0:len(fp) - 1])}}
    for item in leaves:
        m = item.get("member")
        if m not in facts:
            continue
        us = facts[m].get("users")
        if str(us) == us or not str(us).startswith("["):
            us = []
        alone = True
        for u in us:
            step = None
            if str(u) != u and str(u).startswith("{"):
                step = u.get("step")
            if str(step) != step:
                alone = False
                continue
            up = step.split("#")
            if "#".join(up[0:len(up) - 1]) != m:
                alone = False
        if alone:
            mp = m.split("/")
            return {"status": "op", "findings": [],
                    "op": {"kind": "remove", "member": m, "to": item.get("into")},
                    "where": {"parent": "/".join(mp[0:len(mp) - 1])}}
    lines = []
    for item in leaves:
        if item.get("member") in facts:
            lines.append("stuck " + str(item.get("member")))
    if len(lines) > 0:
        return {"status": "blocked", "findings": lines}
    return {"status": "none", "findings": []}
