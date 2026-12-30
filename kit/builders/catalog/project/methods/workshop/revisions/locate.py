def run(inputs, materials):
    change = inputs["change"]
    library = inputs["library"]
    path = change.get("path")
    parts = path.split("/")
    name = parts[-1]
    kind = None
    ident = None
    parent = None
    if len(parts) >= 2 and name.endswith(".rule.json"):
        kind = "rule"
        ident = name[:len(name) - len(".rule.json")]
        parent = "/".join(parts[:-1]) + "/protocol.json"
    elif len(parts) >= 2 and name.endswith(".process.json"):
        kind = "process"
        ident = name[:len(name) - len(".process.json")]
        parent = "/".join(parts[:-1]) + "/protocol.json"
    elif len(parts) >= 2 and name == "protocol.json" and "i18n" not in parts:
        kind = "protocol"
        ident = parts[-2]
        if len(parts) > 2:
            parent = "/".join(parts[:-2]) + "/protocol.json"
    current = library.get(path)
    parent_current = None
    if parent is not None:
        parent_current = library.get(parent)
    status = "found"
    if kind is None or current is None:
        status = "missing"
    if change.get("content") is None and parent_current is None:
        status = "missing"
    if "content" not in change:
        status = "missing"
    target = {"path": path, "kind": kind, "id": ident, "parent": parent,
              "current": current, "parent_current": parent_current}
    return {"status": status, "target": target}
