def run(inputs, materials):
    plan = inputs["plan"]
    relations = inputs["relations"]
    members = relations.get("members")
    if str(members) == members or not str(members).startswith("{"):
        members = {}
    others = inputs["outside_relations"].get("members")
    if str(others) == others or not str(others).startswith("{"):
        others = {}
    facts = {}
    for a in others.keys():
        if str(others[a]) != others[a] and str(others[a]).startswith("{"):
            facts[a] = others[a]
    for a in members.keys():
        if str(members[a]) != members[a] and str(members[a]).startswith("{"):
            facts[a] = members[a]
    lists = {}
    for key in ["joins", "leaves", "copies", "publics"]:
        lst = plan.get(key)
        good = []
        if str(lst) != lst and str(lst).startswith("["):
            for item in lst:
                if str(item) != item and str(item).startswith("{"):
                    good.append(item)
        lists[key] = good
    baseline = plan.get("baseline")
    if str(baseline) == baseline or not str(baseline).startswith("{"):
        baseline = {}
    findings = []
    if relations.get("complete") is not True:
        why = relations.get("why")
        if str(why) != why and str(why).startswith("[") and len(why) > 0:
            for item in why:
                findings.append("incomplete " + str(item))
        else:
            findings.append("incomplete relations")
    gone = {}
    leave_into = {}
    for key in ["joins", "leaves"]:
        for item in lists[key]:
            m = item.get("member")
            if str(m) == m:
                gone[m] = True
                if key == "leaves":
                    leave_into[m] = item.get("into")
                if m in facts:
                    findings.append("left " + m)
    targets = []
    for item in lists["joins"]:
        t = item.get("into")
        if str(t) == t:
            targets.append(leave_into.get(t, t))
    for item in lists["leaves"]:
        targets.append(item.get("into"))
    for item in lists["copies"]:
        targets.append(item.get("to"))
    seen = {}
    for a in targets:
        if str(a) != a or a in seen:
            continue
        seen[a] = True
        if a not in facts:
            findings.append("missing " + a)
    for s in sorted(facts.keys()):
        if facts[s].get("kind") != "step":
            continue
        us = facts[s].get("uses")
        if str(us) == us or not str(us).startswith("["):
            us = []
        named = []
        for u in us:
            if str(u) != u and str(u).startswith("[") and len(u) == 2 and str(u[1]) == u[1] \
                    and u[1] in gone and u[1] not in named:
                named.append(u[1])
                findings.append("refers " + s + " " + u[1])
    for item in lists["publics"]:
        f = facts.get(str(item.get("address")))
        if f is None or f.get("public") is not True:
            findings.append("not_public " + str(item.get("declaration")) + " " + str(item.get("id")))
    pub = baseline.get("public")
    if str(pub) == pub or not str(pub).startswith("["):
        pub = []
    for a in pub:
        f = facts.get(str(a))
        if f is None or f.get("public") is not True:
            findings.append("lost_public " + str(a))
    for item in lists["copies"]:
        f = facts.get(str(item.get("to")))
        if item.get("public") is True and (f is None or f.get("public") is not True):
            findings.append("not_public " + str(item.get("to")))
    for item in lists["copies"]:
        f = facts.get(str(item.get("to")))
        if item.get("public") is not True and f is not None and f.get("public") is True:
            findings.append("unneeded_public " + str(item.get("to")))
    cycles = baseline.get("cycles")
    if str(cycles) == cycles or not str(cycles).startswith("["):
        cycles = []
    out = {}
    for s in facts.keys():
        if facts[s].get("kind") != "step":
            continue
        sp = s.split("#")
        proc = "#".join(sp[0:len(sp) - 1])
        us = facts[s].get("uses")
        if str(us) == us or not str(us).startswith("["):
            us = []
        for u in us:
            if str(u) != u and str(u).startswith("[") and len(u) == 2 and u[0] == "calls" and \
                    str(u[1]) == u[1] and u[1] != proc:
                if proc not in out:
                    out[proc] = []
                out[proc].append(u[1])
    for a in sorted(members.keys()):
        f = members[a]
        if str(f) == f or not str(f).startswith("{") or f.get("kind") != "process":
            continue
        on = False
        seen = {}
        stack = []
        for t in out.get(a, []):
            stack.append(t)
        while len(stack) > 0 and not on:
            t = stack.pop()
            if t == a:
                on = True
                continue
            if t in seen:
                continue
            seen[t] = True
            for t2 in out.get(t, []):
                stack.append(t2)
        if on and a not in cycles:
            findings.append("new_cycle " + a)
    status = "sound"
    if len(findings) > 0:
        status = "broken"
    return {"status": status, "findings": findings}
