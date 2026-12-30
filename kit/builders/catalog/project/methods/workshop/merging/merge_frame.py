def run(inputs, materials):
    request = inputs["request"]
    head = inputs["head"]
    first = "abcdefghijklmnopqrstuvwxyz"
    rest = first + "0123456789_"
    lines = []
    out = {"next": "stop", "findings": lines, "head_before": head}
    if str(request) == request or not str(request).startswith("{"):
        lines.append("bad_request request")
        return out
    raw = request.get("parent")
    parent = None
    ok = False
    if str(raw) == raw:
        parent = raw.strip("/")
        ok = parent != ""
        for part in parent.split("/"):
            if part == "" or part[0] not in first:
                ok = False
            for ch in part:
                if ch not in rest:
                    ok = False
    if not ok:
        lines.append("bad_request parent")
        return out
    outside = None
    if "outside" in request:
        raw = request["outside"]
        good = False
        if str(raw) == raw:
            outside = raw.strip("/")
            good = outside != ""
            for part in outside.split("/"):
                if part == "" or part[0] not in first:
                    good = False
                for ch in part:
                    if ch not in rest:
                        good = False
            if outside == parent or outside.startswith(parent + "/") \
                    or parent.startswith(outside + "/"):
                good = False
        if not good:
            lines.append("bad_request outside")
    if len(lines) > 0:
        return out
    out["next"] = "go"
    out["scope"] = {"parent": parent.split("/")[0]}
    if "outside" in request:
        out["outside_scope"] = {"parent": outside}
    else:
        out["outside_scope"] = {"parent": ""}
    out["tree_scope"] = {"parent": ""}
    return out
