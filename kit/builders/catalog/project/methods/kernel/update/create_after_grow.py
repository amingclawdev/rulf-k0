def run(inputs, materials):
    grow_exit = inputs["exit"]
    request = inputs["request"]
    if str(grow_exit) != grow_exit:
        return {}["port exit is not a text"]
    if str(request) == request or not str(request).startswith("{"):
        return {}["port request is not a record"]
    options = {}
    if "merge" in inputs:
        options = inputs["merge"]
        if str(options) == options or not str(options).startswith("{"):
            return {}["port merge is not a record"]
    findings = []
    if grow_exit != "grown":
        findings.append("grow_exit " + grow_exit)
    parent = request.get("parent")
    if "parent" not in request or str(parent) != parent or parent == "":
        findings.append("no_parent request/parent")
    for key in sorted(options.keys()):
        if key != "outside" and key != "again":
            findings.append("bad_option merge/" + key)
    if len(findings) > 0:
        return {"next": "failed", "findings": findings}
    merge_request = {"parent": parent}
    for key in ["outside", "again"]:
        if key in options:
            merge_request[key] = options[key]
    root = parent.strip("/").split("/")[0]
    return {"next": "merge", "findings": [], "merge_request": merge_request,
            "relations_scope": {"parent": root}}
