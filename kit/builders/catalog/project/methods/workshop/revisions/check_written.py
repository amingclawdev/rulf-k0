def run(inputs, materials):
    proposal = inputs["proposal"]
    written = inputs["written"]
    present = inputs["present"]
    planned = {}
    writes = proposal.get("writes")
    if str(writes) != writes and str(writes).startswith("["):
        for w in writes:
            if str(w) != w and str(w).startswith("{"):
                path = w.get("path")
                if str(path) == path:
                    planned[path] = w.get("content")
    done = {}
    for w in written:
        if str(w) != w and str(w).startswith("{"):
            path = w.get("path")
            if str(path) == path:
                done[path] = True
    found = []
    for path in planned.keys():
        if path not in done:
            found.append([path, 1, path + ": not written"])
        if digest(present.get(path)) != digest(planned[path]):
            found.append([path, 2, path + ": present content differs from the proposal"])
    for path in done.keys():
        if path not in planned:
            found.append([path, 3, path + ": written but not in the proposal"])
    differences = []
    for item in sorted(found):
        differences.append(item[2])
    status = "covered"
    if len(differences) > 0:
        status = "differs"
    return {"status": status, "differences": differences}
