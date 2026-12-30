def run(inputs, materials):
    files = dict(inputs["library"])
    for w in inputs["plan"]["writes"]:
        files[w["path"]] = w["content"]
    parent = inputs["request"].get("parent", "").strip("/")
    prefix = ""
    if parent != "":
        prefix = parent + "/"
    pending = []
    for path in sorted(files.keys()):
        f = files[path]
        if f is None or not path.endswith(".process.json") or not path.startswith(prefix):
            continue
        for st in f.get("steps", []):
            if st.get("expansion") == "pending":
                pending.append(path + "#" + str(st.get("id")))
    return {"pending": pending}
