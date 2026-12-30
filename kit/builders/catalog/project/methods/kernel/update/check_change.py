def run(inputs, materials):
    step = inputs["step"]
    action = inputs["action"]
    settlement = inputs["settlement"]
    lines = []
    if action != "settle" and action != "descend":
        lines.append("bad_action action")
    if inputs["judged"] != step:
        lines.append("other_step step")
    path = step
    if "#" in step:
        parts = step.split("#")
        path = "#".join(parts[0:len(parts) - 1])
    dirs = path.split("/")
    parent = "/".join(dirs[0:len(dirs) - 1])
    exp = settlement.get("expansion")
    settled = exp == "rule" or exp == "call" or exp == "act"
    if not settled:
        lines.append("not_settled settlement")
    else:
        bad = []
        for k in settlement.keys():
            if k not in ["expansion", "rule", "call", "role", "inputs", "outputs", "sources"]:
                bad.append(str(k))
        for k in ["rule", "call"]:
            v = settlement.get(k)
            if exp == k:
                if v is None or str(v) != v or v == "":
                    bad.append(k)
            elif k in settlement:
                bad.append(k)
        if "role" in settlement:
            v = settlement["role"]
            if v is None or str(v) != v:
                bad.append("role")
        for k in ["inputs", "outputs"]:
            if k in settlement:
                v = settlement[k]
                if str(v) == v or not str(v).startswith("["):
                    bad.append(k)
        if "sources" in settlement:
            v = settlement["sources"]
            if str(v) == v or not str(v).startswith("{"):
                bad.append("sources")
        for k in sorted(bad):
            lines.append("bad_settlement " + k)
    inner_open = None
    if action == "descend":
        request = inputs.get("request")
        entries = None
        if request is not None and str(request) != request and str(request).startswith("{"):
            entries = request.get("processes")
        good = str(entries) != entries and str(entries).startswith("[") and len(entries) > 0
        if good:
            for e in entries:
                if str(e) == e or not str(e).startswith("{"):
                    good = False
                else:
                    d = e.get("definition")
                    if str(d) == d or not str(d).startswith("{"):
                        good = False
                    elif d.get("id") is None or str(d.get("id")) != d.get("id"):
                        good = False
        open_paths = inputs.get("open", [])
        layer = inputs["layer"]
        if not good:
            lines.append("no_request request")
        else:
            rparent = request.get("parent")
            textual = rparent is not None and str(rparent) == rparent
            rpaths = []
            if textual:
                rparent = rparent.strip("/")
                for e in entries:
                    p = rparent + "/" + e["definition"]["id"] + ".process.json"
                    if p not in rpaths:
                        rpaths.append(p)
            if not textual or rparent != parent:
                lines.append("other_parent request")
            if settled and textual:
                if exp != "call" or settlement.get("call") not in rpaths:
                    lines.append("not_called step")
            if textual:
                for p in rpaths:
                    if p in layer or p in open_paths:
                        lines.append("open_layer " + p)
        inner_open = []
        for p in open_paths:
            inner_open.append(p)
        for p in layer:
            if p not in inner_open:
                inner_open.append(p)
    if len(lines) > 0:
        return {"next": "wrong", "findings": lines}
    out = {"next": action, "findings": []}
    if action == "descend":
        out["inner_open"] = inner_open
    return out
