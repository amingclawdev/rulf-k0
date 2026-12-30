def run(inputs, materials):
    target = inputs["target"]
    proposal = inputs["proposal"]
    library = inputs["library"]
    path = target["path"]
    deleted = False
    for w in proposal["writes"]:
        if w["path"] == path and w["content"] is None:
            deleted = True
    under = None
    if target["kind"] == "protocol" and deleted and target["parent"] is not None:
        under = path[:len(path) - len("protocol.json")]
    found = []
    wheres = []
    if str(library) != library and str(library).startswith("{"):
        wheres = library.keys()
    for where in wheres:
        f = library[where]
        if str(where) != where or not where.endswith(".process.json"):
            continue
        if f is None or str(f) == f or not str(f).startswith("{"):
            continue
        steps = f.get("steps", [])
        if str(steps) == steps or not str(steps).startswith("["):
            continue
        for step in steps:
            if str(step) == step or not str(step).startswith("{"):
                continue
            uses = False
            if target["kind"] == "rule" and step.get("rule") == path:
                uses = True
            if target["kind"] == "process" and step.get("call") == path:
                uses = True
            if under is not None and not where.startswith(under):
                for ref in [step.get("rule"), step.get("call")]:
                    if ref is not None and str(ref).startswith(under):
                        uses = True
            if uses:
                found.append([where, str(step.get("id"))])
    users = []
    for item in sorted(found):
        users.append(item[0] + "#" + item[1])
    new = None
    written = False
    for w in proposal["writes"]:
        if w["path"] == path:
            new = w["content"]
            written = True
    if not written:
        return {"users": users, "interface_changed": False}
    if new is None:
        return {"users": users, "interface_changed": True}
    faces = []
    for f in [target["current"], new]:
        face = []
        if target["kind"] == "protocol":
            face.append(sorted(f.get("public", [])))
        else:
            d = f.get("definition", {})
            for key in ["inputs", "outputs"]:
                ports = []
                for p in d.get(key, []):
                    ports.append([p.get("name"), p.get("type"), p.get("required", True)])
                face.append(ports)
            if target["kind"] == "process":
                face.append(sorted(d.get("exits", [])))
        faces.append(face)
    return {"users": users, "interface_changed": digest(faces[0]) != digest(faces[1])}
