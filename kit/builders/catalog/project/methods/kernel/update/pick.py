def run(inputs, materials):
    request = inputs["request"]
    library = inputs["library"]
    missing = {"status": "missing", "scope": "settle"}
    parent = request.get("parent")
    if parent is None or str(parent) != parent:
        return missing
    parent = parent.strip("/")
    if parent == "":
        return missing
    entries = request.get("processes", [])
    if str(entries) == entries or not str(entries).startswith("["):
        return missing
    paths = {}
    for e in entries:
        if str(e) == e or not str(e).startswith("{"):
            return missing
        d = e.get("definition")
        if str(d) == d or not str(d).startswith("{"):
            return missing
        ident = d.get("id")
        if ident is None or str(ident) != ident:
            return missing
        paths[parent + "/" + ident + ".process.json"] = True
    layer = sorted(paths.keys())
    files = []
    for path in layer:
        f = library.get(path)
        if str(f) == f or not str(f).startswith("{"):
            return missing
        steps = f.get("steps")
        if str(steps) == steps or not str(steps).startswith("["):
            return missing
        files.append([path, steps])
    for item in files:
        for st in item[1]:
            if str(st) == st or not str(st).startswith("{"):
                continue
            ident = st.get("id")
            if ident is not None and str(ident) == ident and st.get("expansion") == "pending":
                return {"status": "found", "step": item[0] + "#" + ident, "layer": layer,
                        "scope": "settle"}
    return {"status": "none", "layer": layer, "scope": "settle"}
