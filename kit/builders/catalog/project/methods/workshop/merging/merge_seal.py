def run(inputs, materials):
    plan = inputs["plan"]
    files = inputs["files"]
    tc = inputs["tree_changes"]
    protocols = inputs["protocols"]
    way = inputs["way"]
    if str(files) == files or not str(files).startswith("{"):
        files = {}
    if str(protocols) == protocols or not str(protocols).startswith("{"):
        protocols = {}
    before = plan.get("before")
    if str(before) != before and str(before).startswith("{"):
        out_plan = plan
    else:
        snaps = {}
        for p in sorted(files.keys()):
            f = files[p]
            if str(f) == f or not str(f).startswith("{"):
                continue
            base = {}
            for k, v in f.items():
                base[k] = v
            targets = []
            steps = f.get("steps")
            if str(steps) != steps and str(steps).startswith("["):
                new = []
                for st in steps:
                    if str(st) != st and str(st).startswith("{"):
                        c = {}
                        for k, v in st.items():
                            c[k] = v
                        t = None
                        if str(st.get("rule")) == st.get("rule"):
                            t = st["rule"]
                        elif str(st.get("call")) == st.get("call"):
                            t = st["call"]
                        targets.append(t)
                        for k in ["rule", "call"]:
                            if str(c.get(k)) == c.get(k):
                                c[k] = None
                        new.append(c)
                    else:
                        new.append(st)
                base["steps"] = new
            snaps[p] = {"base": digest(base), "targets": targets}
        removed = []
        items = tc.get("removed")
        if str(items) != items and str(items).startswith("["):
            for x in items:
                px = x
                if str(x) != x:
                    px = None
                    if str(x).startswith("{"):
                        px = x.get("path")
                if str(px) == px and px not in removed:
                    removed.append(px)
        prots = []
        for key in ["made", "changed"]:
            items = tc.get(key)
            if str(items) == items or not str(items).startswith("["):
                continue
            for x in items:
                px = x
                if str(x) != x:
                    px = None
                    if str(x).startswith("{"):
                        px = x.get("path")
                if str(px) == px and (px.endswith(".rule.json") or px.endswith(".process.json")):
                    continue
                if str(px) == px and px not in prots:
                    prots.append(px)
        purposes = {}
        on = plan.get("on")
        sc = None
        if str(on) != on and str(on).startswith("{"):
            sc = on.get("scope")
        plist = []
        if str(sc) != sc and str(sc).startswith("{"):
            plist = sc.get("protocols")
            if str(plist) == plist or not str(plist).startswith("["):
                plist = []
        for item in plist:
            if str(item) == item or not str(item).startswith("{"):
                continue
            q = item.get("protocol")
            if str(q) != q:
                continue
            d = protocols.get(q + "/protocol.json")
            name = None
            meaning = None
            if str(d) != d and str(d).startswith("{"):
                name = d.get("name")
                meaning = d.get("meaning")
            purposes[q] = digest({"name": name, "meaning": meaning})
        unknown = []
        current = []
        texts = []
        given = None
        if str(on) != on and str(on).startswith("{"):
            given = on.get("open")
        if str(given) != given and str(given).startswith("["):
            for t in given:
                if str(t) == t and t not in texts:
                    texts.append(t)
                    current.append({"item": t, "from": {"task": None, "head": plan.get("head")}})
        else:
            unknown.append("open_unknown")
        prior = []
        dropped = []
        resumed = inputs.get("resumed")
        fresh = []
        partial = False
        if way == "new" and str(resumed) != resumed and str(resumed).startswith("{"):
            why = resumed.get("why")
            if str(why) != why and str(why).startswith("[") and len(why) > 0:
                partial = True
                for line in why:
                    if str(line) != line or not line.startswith("fresh "):
                        partial = False
                if partial:
                    for line in why:
                        if line[6:] not in fresh:
                            fresh.append(line[6:])
        rnd = "full"
        if partial:
            rnd = "partial"
            earlier = inputs.get("earlier")
            status = "unknown"
            erecord = str(earlier) != earlier and str(earlier).startswith("{")
            if erecord:
                form = earlier.get("form")
                task = earlier.get("task")
                if earlier.get("complete") is True and str(form) == "1" and form != "1":
                    if str(task) == task:
                        status = "other"
                        if (task == resumed.get("task")
                                and digest(earlier.get("ended")) == digest(resumed.get("ended"))):
                            status = "judged"
            if status == "other":
                unknown.append("earlier_other " + earlier["task"])
            elif status == "unknown":
                place = "form"
                if erecord:
                    why = earlier.get("why")
                    if str(why) != why and str(why).startswith("[") and len(why) > 0:
                        lines = True
                        for line in why:
                            if str(line) != line:
                                lines = False
                        if lines:
                            place = " ".join(why)
                unknown.append("earlier_unknown " + place)
            k = None
            if status == "judged":
                ep = earlier.get("plan")
                if str(ep) != ep and str(ep).startswith("{"):
                    k = ep.get("carry")
                ok = str(k) != k and str(k).startswith("{")
                if ok:
                    form = k.get("form")
                    ok = str(form) == "1" and form != "1"
                if ok:
                    for key in ["current", "prior", "unknown"]:
                        lst = k.get(key)
                        if str(lst) == lst or not str(lst).startswith("["):
                            ok = False
                if ok:
                    for key in ["current", "prior"]:
                        for x in k[key]:
                            if str(x) == x or not str(x).startswith("{"):
                                ok = False
                            elif str(x.get("item")) != x.get("item"):
                                ok = False
                            else:
                                fr = x.get("from")
                                if str(fr) == fr or not str(fr).startswith("{"):
                                    ok = False
                if not ok:
                    unknown.append("earlier_carry " + earlier["task"])
                    k = None
            if k is not None:
                etask = earlier["task"]
                e = []
                for key in ["current", "prior"]:
                    for x in k[key]:
                        fr = dict(x["from"])
                        if key == "current" and fr.get("task") is None:
                            fr["task"] = etask
                        e.append({"item": x["item"], "from": fr, "via": etask})
                seen = list(texts)
                for x in e:
                    if x["item"] in seen:
                        continue
                    seen.append(x["item"])
                    words = x["item"].split(" ")
                    evidence = []
                    for p in fresh:
                        if p in words:
                            evidence.append("fresh " + p)
                    if len(evidence) > 0:
                        x["evidence"] = evidence
                        dropped.append(x)
                    else:
                        prior.append(x)
                if len(k["unknown"]) > 0:
                    unknown.append("earlier_carry_unknown " + etask)
        out_plan = {}
        for k2, v in plan.items():
            out_plan[k2] = v
        out_plan["before"] = {"files": snaps, "removed": sorted(removed),
                              "protocols": sorted(prots)}
        out_plan["purposes"] = purposes
        out_plan["carry"] = {"form": 1, "round": rnd, "current": current, "prior": prior,
                             "dropped": dropped, "unknown": unknown}
    paths = []
    for key in ["joins", "leaves"]:
        lst = out_plan.get(key)
        if str(lst) == lst or not str(lst).startswith("["):
            continue
        for item in lst:
            if str(item) != item and str(item).startswith("{"):
                for f in ["member", "into"]:
                    if str(item.get(f)) == item.get(f) and item[f] not in paths:
                        paths.append(item[f])
    lst = out_plan.get("copies")
    if str(lst) != lst and str(lst).startswith("["):
        for item in lst:
            if str(item) != item and str(item).startswith("{"):
                for f in ["to", "from"]:
                    if str(item.get(f)) == item.get(f) and item[f] not in paths:
                        paths.append(item[f])
    reads = []
    for p in sorted(paths):
        reads.append({"path": p})
    empty = True
    for key in ["publics", "joins", "copies", "leaves"]:
        lst = out_plan.get(key)
        if str(lst) != lst and str(lst).startswith("[") and len(lst) > 0:
            empty = False
    nxt = "change"
    if way == "settled" or empty:
        nxt = "none"
    return {"next": nxt, "plan": out_plan, "reads": {"writes": reads}}
