def run(inputs, materials):
    request = inputs["request"]
    first = "abcdefghijklmnopqrstuvwxyz"
    rest = "abcdefghijklmnopqrstuvwxyz0123456789_"
    lines = []
    for kind in ["rules", "processes", "protocols"]:
        coll = request.get(kind)
        if str(coll) == coll or not str(coll).startswith("["):
            continue
        i = 0
        for entry in coll:
            place = kind + "/" + str(i)
            i = i + 1
            if str(entry) == entry or not str(entry).startswith("{"):
                continue
            ident = None
            if kind == "protocols":
                ident = entry.get("id")
            else:
                d = entry.get("definition")
                if str(d) != d and str(d).startswith("{"):
                    ident = d.get("id")
            if ident is not None and str(ident) == ident:
                good = len(ident) > 0 and ident[0] in first
                for ch in ident:
                    if ch not in rest:
                        good = False
                if not good:
                    lines.append("bad_id " + place)
            if kind != "processes":
                continue
            steps = entry.get("steps")
            if str(steps) == steps or not str(steps).startswith("["):
                continue
            j = 0
            for st in steps:
                spot = place + "#" + str(j)
                j = j + 1
                if str(st) == st or not str(st).startswith("{"):
                    continue
                sid = st.get("id")
                if sid is None or str(sid) != sid:
                    continue
                good = len(sid) > 0 and sid[0] in first
                for ch in sid:
                    if ch not in rest:
                        good = False
                if not good:
                    lines.append("bad_id " + spot)
    if len(lines) > 0:
        return {"next": "stop", "findings": lines}
    return {"next": "go", "findings": []}
