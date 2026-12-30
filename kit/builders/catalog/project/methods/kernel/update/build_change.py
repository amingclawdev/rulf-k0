def run(inputs, materials):
    step = inputs["step"]
    settlement = inputs["settlement"]
    library = inputs["library"]
    gone = {"next": "stop", "findings": ["gone " + step]}
    if "#" not in step:
        return gone
    parts = step.split("#")
    sid = parts[len(parts) - 1]
    path = "#".join(parts[0:len(parts) - 1])
    f = library.get(path)
    if str(f) == f or not str(f).startswith("{"):
        return gone
    steps = f.get("steps")
    if str(steps) == steps or not str(steps).startswith("["):
        return gone
    at = -1
    i = 0
    for st in steps:
        if at < 0 and str(st) != st and str(st).startswith("{") and st.get("id") == sid:
            at = i
        i = i + 1
    if at < 0:
        return gone
    old = steps[at]
    if old.get("expansion") != "pending":
        return {"next": "stop", "findings": ["not_pending " + step]}
    new = {}
    for k in old.keys():
        if k != "expansion" and k != "rule" and k != "call":
            new[k] = old[k]
    for k in ["expansion", "rule", "call", "role", "inputs", "outputs", "sources"]:
        if k in settlement:
            new[k] = settlement[k]
    missing = []
    ports = new.get("inputs")
    sources = new.get("sources")
    wired = str(sources) != sources and str(sources).startswith("{")
    if str(ports) != ports and str(ports).startswith("["):
        for p in ports:
            if str(p) == p or not str(p).startswith("{"):
                continue
            name = p.get("name")
            if name is None or str(name) != name:
                continue
            flag = p.get("required")
            if "required" in p and str(flag) == "False" and str(flag) != flag:
                continue
            if not wired or name not in sources:
                missing.append("no_source " + step + " " + name)
    if len(missing) > 0:
        return {"next": "stop", "findings": missing}
    mismatch = []
    target = new.get("call")
    if new.get("expansion") == "call" and target is not None and str(target) == target:
        callee = library.get(target)
        readable = callee is not None and str(callee) != callee and str(callee).startswith("{")
        definition = None
        if readable:
            readable = callee.get("kind") == "process"
        if readable:
            definition = callee.get("definition")
            readable = definition is not None and str(definition) != definition and str(definition).startswith("{")
        if readable:
            for side in ["inputs", "outputs"]:
                declared = definition.get(side)
                if declared is None:
                    continue
                if str(declared) == declared or not str(declared).startswith("["):
                    readable = False
                    continue
                for p in declared:
                    if str(p) == p or not str(p).startswith("{"):
                        readable = False
                    else:
                        pname = p.get("name")
                        if pname is None or str(pname) != pname:
                            readable = False
        if readable:
            projected_in = []
            declared = definition.get("inputs")
            if declared is not None:
                for p in declared:
                    flag = p.get("required")
                    req = not ("required" in p and str(flag) == "False" and str(flag) != flag)
                    projected_in.append([p["name"], "type" in p, p.get("type"), req])
            projected_out = [["exit", True, "text", True]]
            exit_named = False
            declared = definition.get("outputs")
            if declared is not None:
                for p in declared:
                    if p["name"] == "exit":
                        exit_named = True
                    projected_out.append([p["name"], "type" in p, p.get("type"), False])
            for side in ["inputs", "outputs"]:
                want = projected_in
                if side == "outputs":
                    want = projected_out
                got = new.get(side)
                same = True
                if side == "outputs" and exit_named:
                    same = False
                elif got is None:
                    same = len(want) == 0
                elif str(got) == got or not str(got).startswith("["):
                    same = False
                elif len(got) != len(want):
                    same = False
                else:
                    j = 0
                    for q in got:
                        w = want[j]
                        j = j + 1
                        if not same:
                            continue
                        if str(q) == q or not str(q).startswith("{"):
                            same = False
                            continue
                        qname = q.get("name")
                        if qname is None or str(qname) != qname or qname != w[0]:
                            same = False
                            continue
                        if ("type" in q) != w[1]:
                            same = False
                            continue
                        if w[1] and digest([q["type"]]) != digest([w[2]]):
                            same = False
                            continue
                        flag = q.get("required")
                        req = not ("required" in q and str(flag) == "False" and str(flag) != flag)
                        if req != w[3]:
                            same = False
                if not same:
                    mismatch.append("port_mismatch " + step + " " + side)
    if len(mismatch) > 0:
        return {"next": "stop", "findings": mismatch}
    out_steps = []
    i = 0
    for st in steps:
        if i == at:
            out_steps.append(new)
        else:
            out_steps.append(st)
        i = i + 1
    content = {}
    for k in f.keys():
        content[k] = f[k]
    content["steps"] = out_steps
    return {"next": "settle", "findings": [], "change": {"path": path, "content": content}}
