def run(inputs, materials):
    request = inputs["request"]
    library = inputs["library"]
    rule_keys = ["id", "version", "name", "meaning", "text", "group", "inputs", "outputs",
                 "access", "basis", "owner", "primitive", "governs"]
    process_keys = ["id", "version", "name", "meaning", "description", "wrapper", "inputs",
                    "outputs", "exits", "failure_exits", "child_failure", "entry", "exports",
                    "output_sources", "routes", "slot", "reads", "handles", "basis", "why",
                    "owner", "assembly_only", "back", "front", "records", "redo", "guidance",
                    "gate_policy", "restart_policy", "advisory_scope", "reuse", "iteration",
                    "operation"]
    entry_keys = {"rules": ["definition", "public"], "processes": ["definition", "steps", "public"],
                  "protocols": ["id", "name", "meaning", "version", "public"]}
    parent = request.get("parent")
    if parent is None or str(parent) != parent or parent.strip("/") == "":
        return {"plan": {"writes": []}, "findings": ["bad_request "]}
    parent = parent.strip("/")
    decl_path = parent + "/protocol.json"
    current_decl = library.get(decl_path)
    if current_decl is None:
        return {"plan": {"writes": []}, "findings": ["bad_request " + decl_path]}
    base = parent + "/"
    suffix = {"rules": ".rule.json", "processes": ".process.json", "protocols": "/protocol.json"}
    shape = []
    for key in request.keys():
        if key not in ["parent", "protocols", "processes", "rules"]:
            shape.append([decl_path, "bad_request"])
    for kind in ["rules", "processes", "protocols"]:
        coll = request.get(kind, [])
        if str(coll) == coll or not str(coll).startswith("["):
            shape.append([decl_path, "bad_request"])
            continue
        for entry in coll:
            if str(entry) == entry or not str(entry).startswith("{"):
                shape.append([decl_path, "bad_request"])
                continue
            ident = entry.get("id")
            defn = None
            if kind != "protocols":
                defn = entry.get("definition")
                ident = None
                if str(defn) != defn and str(defn).startswith("{"):
                    ident = defn.get("id")
            place = decl_path
            if ident is not None and str(ident) == ident and ident != "":
                place = base + ident + suffix[kind]
            ok = place != decl_path
            for key in entry.keys():
                if key not in entry_keys[kind]:
                    ok = False
            if "public" in entry and not (entry["public"] is True or entry["public"] is False):
                ok = False
            if kind != "protocols":
                if str(defn) == defn or not str(defn).startswith("{"):
                    ok = False
                else:
                    known = rule_keys
                    if kind == "processes":
                        known = process_keys
                    for key in defn.keys():
                        if key not in known:
                            ok = False
                    for key in ["routes", "exits"]:
                        if kind == "processes" and key in defn and (
                                str(defn[key]) == defn[key] or not str(defn[key]).startswith("[")):
                            ok = False
            if kind == "processes":
                steps = entry.get("steps", [])
                if str(steps) == steps or not str(steps).startswith("["):
                    ok = False
                else:
                    for st in steps:
                        if str(st) == st or not str(st).startswith("{"):
                            ok = False
                        elif st.get("id") is None or str(st.get("id")) != st.get("id"):
                            ok = False
            if not ok:
                shape.append([place, "bad_request"])
    if len(shape) > 0:
        findings = []
        for item in sorted(shape):
            line = item[1] + " " + item[0]
            if line not in findings:
                findings.append(line)
        return {"plan": {"writes": []}, "findings": findings}
    found = []
    decl = dict(current_decl)
    for key in ["protocols", "processes", "rules", "public"]:
        decl[key] = list(current_decl.get(key, []))
    public_before = current_decl.get("public", [])
    writes_by_kind = {"rules": [], "processes": [], "protocols": []}
    contents = {}
    named = []
    added = {}
    for kind in ["rules", "processes", "protocols"]:
        for ident in current_decl.get(kind, []):
            if library.get(base + ident + suffix[kind]) is None:
                found.append([base + ident + suffix[kind], "bad_request"])
    for kind in ["rules", "processes", "protocols"]:
        for entry in request.get(kind, []):
            flag = entry.get("public") == True
            if kind == "protocols":
                ident = entry["id"]
            else:
                defn = entry["definition"]
                ident = defn["id"]
            path = base + ident + suffix[kind]
            twice = path in named
            if twice:
                found.append([path, "duplicate"])
            else:
                named.append(path)
            current = library.get(path)
            listed = ident in current_decl.get(kind, [])
            if listed and flag != (ident in public_before):
                found.append([path, "not_additive"])
            if listed and current is None:
                found.append([path, "bad_request"])
                continue
            if kind == "rules":
                target = {"format": "rf-kernel/1", "kind": "rule", "definition": defn}
            elif kind == "processes":
                steps = []
                given = []
                seen = []
                for st in entry.get("steps", []):
                    if "rule" not in st and "call" not in st and "expansion" not in st:
                        st = dict(st)
                        st["expansion"] = "pending"
                    given.append(st)
                    if st["id"] in seen:
                        found.append([path + "#" + st["id"], "duplicate"])
                        continue
                    seen.append(st["id"])
                    steps.append(st)
                target = {"format": "rf-kernel/1", "kind": "process", "definition": defn,
                          "steps": steps}
            else:
                if current is None or not listed:
                    if entry.get("name") is None or entry.get("meaning") is None:
                        found.append([path, "bad_request"])
                        continue
                    target = {"format": "rf-kernel/1", "kind": "protocol", "id": ident,
                              "version": entry.get("version", 1), "name": entry["name"],
                              "meaning": entry["meaning"], "protocols": [], "processes": [],
                              "rules": [], "public": []}
            if not listed:
                if current is not None and digest(current) != digest(target):
                    found.append([path, "exists"])
                    continue
                if twice:
                    continue
                if current is None:
                    writes_by_kind[kind].append(path)
                    contents[path] = target
                decl[kind].append(ident)
                if flag and ident not in decl["public"]:
                    decl["public"].append(ident)
                added[path] = flag
                if ident in public_before:
                    found.append([path, "public_clash"])
                continue
            if kind == "rules":
                if digest(current) != digest(target):
                    found.append([path, "exists"])
            elif kind == "protocols":
                for key in ["name", "meaning", "version"]:
                    if key in entry and entry[key] != current.get(key):
                        found.append([path, "not_additive"])
            else:
                old_def = current.get("definition", {})
                old_steps = {}
                old_order = []
                for st in current.get("steps", []):
                    old_steps[st.get("id")] = st
                    old_order.append(st.get("id"))
                for st in given:
                    if st["id"] in old_steps and digest(old_steps[st["id"]]) != digest(st):
                        found.append([path + "#" + st["id"], "exists"])
                kept = []
                for st in steps:
                    if st["id"] in old_steps:
                        kept.append(st["id"])
                additive = kept == old_order
                for key in list(defn.keys()) + list(old_def.keys()):
                    if key not in ["routes", "exits"]:
                        if (key in defn) != (key in old_def):
                            additive = False
                        elif digest(defn.get(key)) != digest(old_def.get(key)):
                            additive = False
                for key in ["routes", "exits"]:
                    k = 0
                    new_items = defn.get(key, [])
                    for item in old_def.get(key, []):
                        while k < len(new_items) and digest(new_items[k]) != digest(item):
                            k = k + 1
                        if k >= len(new_items):
                            additive = False
                        k = k + 1
                core = {}
                extra = False
                for key in current.keys():
                    if key in ["format", "kind", "definition", "steps"]:
                        core[key] = current[key]
                    else:
                        extra = True
                if not additive:
                    found.append([path, "not_additive"])
                elif not twice and digest(target) != digest(core):
                    if extra:
                        found.append([path, "not_additive"])
                    else:
                        writes_by_kind[kind].append(path)
                        contents[path] = target
    public_after = decl["public"]
    for kind in ["rules", "processes", "protocols"]:
        for ident in decl[kind]:
            path = base + ident + suffix[kind]
            now = ident in public_after
            if path in added:
                if now != added[path]:
                    found.append([path, "public_clash"])
            elif now and ident not in public_before:
                found.append([path, "public_clash"])
    writes = []
    for kind in ["rules", "processes", "protocols"]:
        for p in sorted(writes_by_kind[kind]):
            writes.append({"path": p, "content": contents[p]})
    if digest(decl) != digest(current_decl):
        writes.append({"path": decl_path, "content": decl})
    findings = []
    for item in sorted(found):
        line = item[1] + " " + item[0]
        if line not in findings:
            findings.append(line)
    if len(findings) > 0:
        writes = []
    return {"plan": {"writes": writes}, "findings": findings}
