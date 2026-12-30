def run(inputs, materials):
    tc = inputs["tree_changes"]
    relations = inputs["relations"]
    members = relations.get("members")
    if str(members) == members or not str(members).startswith("{"):
        members = {}
    others = inputs["outside_relations"].get("members")
    if str(others) == others or not str(others).startswith("{"):
        others = {}
    made = tc.get("made")
    changed = tc.get("changed")
    paths = {}
    if str(made) != made and str(made).startswith("["):
        if str(changed) == changed or not str(changed).startswith("["):
            changed = []
        made_paths = []
        for group in [made, changed]:
            for x in group:
                p = x
                if str(x) != x:
                    p = None
                    if str(x).startswith("{"):
                        p = x.get("path")
                if str(p) == p and (p.endswith(".rule.json") or p.endswith(".process.json")):
                    paths[p] = True
                    if group is made:
                        made_paths.append(p)
        for p in made_paths:
            fact = members.get(p)
            if fact is None:
                fact = others.get(p)
            if fact is None:
                continue
            users = fact.get("users")
            if str(users) == users or not str(users).startswith("["):
                continue
            for u in users:
                if str(u) == u or not str(u).startswith("{"):
                    continue
                step = u.get("step")
                if str(step) != step or "#" not in step:
                    continue
                parts = step.split("#")
                paths["#".join(parts[0:len(parts) - 1])] = True
    read = []
    for p in sorted(paths.keys()):
        read.append({"path": p})
    decls = []
    for q in sorted(members.keys()):
        fact = members[q]
        if str(fact) != fact and str(fact).startswith("{") and fact.get("kind") == "protocol":
            decls.append({"path": q + "/protocol.json"})
    return {"read": {"writes": read}, "read_at": tc.get("head"),
            "declarations": {"writes": decls}}
