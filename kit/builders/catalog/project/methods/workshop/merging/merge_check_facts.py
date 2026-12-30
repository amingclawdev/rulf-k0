def run(inputs, materials):
    request = inputs["request"]
    head = inputs["head"]
    relations = inputs["relations"]
    outside = inputs["outside_relations"]
    changes = inputs["changes"]
    library = inputs["library"]
    first = "abcdefghijklmnopqrstuvwxyz"
    rest = first + "0123456789_"
    p = request.get("parent")
    if str(p) != p:
        p = ""
    p = p.strip("/")
    moved = []
    for pair in [["head_before", inputs["head_before"]], ["read_at", inputs["read_at"]],
                 ["relations.head", relations.get("head")],
                 ["outside_relations.head", outside.get("head")],
                 ["changes.head", changes.get("head")]]:
        if str(pair[1]) != pair[1] or pair[1] != head:
            moved.append("moved " + pair[0])
    incomplete = []
    for pair in [[relations, "incomplete relations"], [outside, "incomplete outside"],
                 [changes, "incomplete changes"]]:
        rec = pair[0]
        if rec.get("complete") is True:
            continue
        why = rec.get("why")
        lines = []
        if str(why) != why and str(why).startswith("[") and len(why) > 0:
            for item in why:
                if str(item) == item:
                    lines.append("incomplete " + item)
                else:
                    lines.append("incomplete " + str(item))
        else:
            lines.append(pair[1])
        for line in lines:
            if line not in incomplete:
                incomplete.append(line)
    if len(moved) > 0:
        return {"facts": "moved", "findings": moved + incomplete}
    if len(incomplete) > 0:
        return {"facts": "incomplete", "findings": incomplete}
    unsound = []
    for rec in [relations, outside, changes]:
        form = rec.get("form")
        if not (str(form) != form and str(form) == "1"):
            if "unsound form" not in unsound:
                unsound.append("unsound form")
    if relations.get("parent") != p.split("/")[0]:
        unsound.append("unsound parent")
    if changes.get("parent") != p:
        unsound.append("unsound changes_parent")
    made = changes.get("made")
    good = str(made) != made and str(made).startswith("[")
    if good:
        for item in made:
            if str(item) == item or not str(item).startswith("{"):
                good = False
            else:
                path = item.get("path")
                kind = item.get("kind")
                att = item.get("attached")
                if str(path) != path or str(kind) != kind or str(att) == att \
                        or not str(att).startswith("{"):
                    good = False
    if not good:
        unsound.append("unsound made")
    members = relations.get("members")
    if str(members) == members or not str(members).startswith("{"):
        members = {}
    addresses = sorted(members.keys())
    uses = {}
    users = {}
    kinds = {}
    for a in addresses:
        fact = members[a]
        u = []
        r = []
        k = None
        if str(fact) != fact and str(fact).startswith("{"):
            k = fact.get("kind")
            x = fact.get("uses")
            if str(x) != x and str(x).startswith("["):
                u = x
            x = fact.get("users")
            if str(x) != x and str(x).startswith("["):
                r = x
        uses[a] = u
        users[a] = r
        kinds[a] = k
    for s in addresses:
        if kinds[s] != "step":
            continue
        for item in uses[s]:
            if str(item) == item or not str(item).startswith("[") or len(item) != 2:
                continue
            k = item[0]
            t = item[1]
            if str(t) != t or t not in members:
                continue
            found = False
            for u in users[t]:
                if str(u) != u and str(u).startswith("{") and u.get("step") == s \
                        and u.get("relation") == k:
                    found = True
            if not found:
                unsound.append("unsound missing_user " + t + " " + s)
    for t in addresses:
        for u in users[t]:
            if str(u) == u or not str(u).startswith("{") or u.get("outside") is not False:
                continue
            s = u.get("step")
            k = u.get("relation")
            found = False
            if str(s) == s and s in members and kinds[s] == "step":
                for item in uses[s]:
                    if str(item) != item and str(item).startswith("[") and len(item) == 2 \
                            and item[0] == k and item[1] == t:
                        found = True
            if not found:
                unsound.append("unsound missing_use " + str(s) + " " + t)
    lib = []
    procs = []
    for key in sorted(library.keys()):
        if not key.startswith(p + "/"):
            continue
        name = key[len(p) + 1:]
        ident = None
        if name.endswith(".rule.json"):
            ident = name[0:len(name) - len(".rule.json")]
        elif name.endswith(".process.json"):
            ident = name[0:len(name) - len(".process.json")]
        ok = ident is not None and ident != "" and ident[0] in first
        if ok:
            for ch in ident:
                if ch not in rest:
                    ok = False
        if ok:
            lib.append(key)
            if key.endswith(".process.json"):
                procs.append(key)
    named = []
    for key in lib:
        named.append(key)
        if key not in members:
            unsound.append("unsound missing_member " + key)
    extra = []
    if str(made) != made and str(made).startswith("["):
        for item in made:
            if str(item) != item and str(item).startswith("{"):
                path = item.get("path")
                kind = item.get("kind")
                if (kind == "rule" or kind == "process") and str(path) == path \
                        and path not in named and path not in extra:
                    extra.append(path)
    for path in sorted(extra):
        if path not in members:
            unsound.append("unsound missing_member " + path)
    for key in procs:
        f = library[key]
        if str(f) == f or not str(f).startswith("{"):
            continue
        steps = f.get("steps")
        if str(steps) == steps or not str(steps).startswith("["):
            continue
        for step in steps:
            if str(step) == step or not str(step).startswith("{"):
                continue
            ident = step.get("id")
            if str(ident) != ident:
                continue
            s = key + "#" + ident
            for pair in [["binds", step.get("rule")], ["calls", step.get("call")]]:
                t = pair[1]
                if str(t) != t:
                    continue
                found = False
                if s in members:
                    for item in uses.get(s, []):
                        if str(item) != item and str(item).startswith("[") and len(item) == 2 \
                                and item[0] == pair[0] and item[1] == t:
                            found = True
                if not found:
                    unsound.append("unsound missing_relation " + s + " " + t)
    if len(unsound) > 0:
        return {"facts": "unsound", "findings": unsound}
    return {"facts": "sound", "findings": []}
