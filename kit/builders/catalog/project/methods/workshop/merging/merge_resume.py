def run(inputs, materials):
    earlier = inputs.get("earlier")
    request = inputs["request"]
    tc = inputs["tree_changes"]
    files = inputs["files"]
    protocols = inputs["protocols"]
    if str(files) == files or not str(files).startswith("{"):
        files = {}
    if str(protocols) == protocols or not str(protocols).startswith("{"):
        protocols = {}
    p_req = request.get("parent")
    if str(p_req) != p_req:
        p_req = ""
    big_p = p_req.strip("/")
    outside = request.get("outside")
    prot_outside = None
    if str(outside) == outside:
        prot_outside = outside.strip("/")
    made_items = {}
    items = tc.get("made")
    if str(items) == items or not str(items).startswith("["):
        items = []
    for item in items:
        if str(item) == item or not str(item).startswith("{"):
            continue
        path = item.get("path")
        if item.get("kind") in ["rule", "process"] and str(path) == path:
            made_items[path] = item
    made = sorted(made_items.keys())
    present = {}
    for p in files.keys():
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
        present[p] = {"base": digest(base), "targets": targets}
    why = []
    nxt = "new"
    plan = None
    settled_out = []
    is_record = str(earlier) != earlier and str(earlier).startswith("{")
    stop = False
    if is_record and earlier.get("complete") is not True:
        w = earlier.get("why")
        if str(w) != w and str(w).startswith("[") and len(w) > 0:
            for x in w:
                why.append("incomplete " + str(x))
        else:
            why.append("incomplete earlier")
        stop = True
    if not stop:
        pl = None
        if is_record:
            pl = earlier.get("plan")
        if not is_record or str(pl) == pl or not str(pl).startswith("{"):
            why.append("no_plan")
            stop = True
    if not stop:
        pl = earlier["plan"]
        bad = digest(earlier.get("form")) != digest(1) or digest(pl.get("form")) != digest(4)
        for key in ["publics", "joins", "copies", "leaves"]:
            v = pl.get(key)
            if str(v) == v or not str(v).startswith("["):
                bad = True
        bf = pl.get("before")
        if str(bf) == bf or not str(bf).startswith("{"):
            bad = True
        else:
            v = bf.get("files")
            if str(v) == v or not str(v).startswith("{"):
                bad = True
            for key in ["removed", "protocols"]:
                v = bf.get(key)
                if str(v) == v or not str(v).startswith("["):
                    bad = True
        for key in ["request", "purposes"]:
            v = pl.get(key)
            if str(v) == v or not str(v).startswith("{"):
                bad = True
        if bad:
            why.append("form")
            stop = True
    if not stop:
        pl = earlier["plan"]
        if request.get("again") is True:
            why.append("again")
        if pl["request"].get("parent") != big_p or pl["request"].get("outside") != prot_outside:
            why.append("request")
        eb = earlier.get("base")
        tb = tc.get("base")
        if str(eb) != eb or str(tb) != tb or eb != tb:
            why.append("base")
        rt = earlier.get("rules_then")
        rn = earlier.get("rules_now")
        if str(rt) == rt or not str(rt).startswith("{") or str(rn) == rn or \
                not str(rn).startswith("{") or digest(rt) != digest(rn):
            why.append("rules_changed")
        if tc.get("complete") is not True:
            why.append("incomplete_changes")
        for q in sorted(pl["purposes"].keys()):
            d = protocols.get(q + "/protocol.json")
            if str(d) == d or not str(d).startswith("{"):
                why.append("purpose_changed " + q)
            elif pl["purposes"][q] != digest({"name": d.get("name"), "meaning": d.get("meaning")}):
                why.append("purpose_changed " + q)
        if len(why) > 0:
            stop = True
    if not stop:
        pl = earlier["plan"]
        before = pl["before"]
        bfiles = before["files"]
        gone = {}
        into = {}
        n = 0
        for key in ["joins", "leaves"]:
            for item in pl[key]:
                n = n + 1
                if str(item) != item and str(item).startswith("{"):
                    m = item.get("member")
                    if str(m) == m:
                        gone[m] = True
                        if m not in into:
                            into[m] = item.get("into")
        copy_paths = {}
        for item in pl["copies"]:
            if str(item) != item and str(item).startswith("{"):
                for key in ["from", "to"]:
                    if str(item.get(key)) == item.get(key):
                        copy_paths[item[key]] = True
        attached = {}
        for p in made:
            flags = made_items[p].get("attached")
            if str(flags) == flags or not str(flags).startswith("{"):
                continue
            if flags.get("method") is not True and flags.get("cases") is not True:
                continue
            if p in gone or p in copy_paths:
                attached[p] = True
                continue
            b = bfiles.get(p)
            if str(b) != b and str(b).startswith("{"):
                targets = b.get("targets")
                if str(targets) != targets and str(targets).startswith("["):
                    for t in targets:
                        if str(t) == t and t in gone:
                            attached[p] = True
        reached = earlier.get("exit") == "merged" or earlier.get("exit") == "unchanged"
        left_as = {}
        for p in present.keys():
            ok = False
            now = present[p]
            if p in bfiles and (p not in gone or not reached):
                b = bfiles[p]
                if str(b) != b and str(b).startswith("{") and now["base"] == b.get("base"):
                    bt = b.get("targets")
                    if str(bt) != bt and str(bt).startswith("[") and \
                            len(bt) == len(now["targets"]):
                        ok = True
                        k = 0
                        while k < len(bt):
                            t_now = now["targets"][k]
                            t_before = bt[k]
                            good = False
                            if t_now is None and t_before is None:
                                good = True
                            else:
                                x = t_before
                                c = 0
                                while c <= n and not good:
                                    if x is not None and digest(x) == digest(t_now):
                                        good = True
                                    if str(x) == x and x in into:
                                        x = into[x]
                                    else:
                                        x = None
                                        c = n
                                    c = c + 1
                            if not good:
                                ok = False
                            k = k + 1
            if not ok:
                for item in pl["copies"]:
                    if ok or str(item) == item or not str(item).startswith("{"):
                        continue
                    if item.get("to") != p:
                        continue
                    fr = item.get("from")
                    if str(fr) != fr or fr not in bfiles:
                        continue
                    b = bfiles[fr]
                    if str(b) == b or not str(b).startswith("{") or now["base"] != b.get("base"):
                        continue
                    bt = b.get("targets")
                    if str(bt) == bt or not str(bt).startswith("["):
                        continue
                    want = []
                    for t in bt:
                        x = t
                        c = 0
                        while str(x) == x and x in into and c <= n:
                            x = into[x]
                            c = c + 1
                        want.append(x)
                    if digest(want) == digest(now["targets"]):
                        ok = True
            left_as[p] = ok
        if not reached:
            for p in sorted(bfiles.keys()):
                if p not in present:
                    if p not in gone:
                        why.append("missing " + p)
                elif not left_as[p]:
                    why.append("changed " + p)
            for p in sorted(present.keys()):
                if p not in bfiles and not left_as[p]:
                    why.append("unexpected " + p)
            now_removed = []
            items = tc.get("removed")
            if str(items) != items and str(items).startswith("["):
                for x in items:
                    px = x
                    if str(x) != x:
                        px = None
                        if str(x).startswith("{"):
                            px = x.get("path")
                    if str(px) == px and px not in now_removed:
                        now_removed.append(px)
            was_removed = []
            for x in before["removed"]:
                if str(x) == x and x not in was_removed:
                    was_removed.append(x)
            odd = []
            for x in now_removed:
                if x not in was_removed and x not in odd:
                    odd.append(x)
            for x in was_removed:
                if x not in now_removed and x not in odd:
                    odd.append(x)
            for x in sorted(odd):
                why.append("unexpected_removed " + x)
            dirs = {}
            for item in pl["copies"]:
                if str(item) != item and str(item).startswith("{") and \
                        str(item.get("to")) == item.get("to"):
                    tp = item["to"].split("/")
                    dirs["/".join(tp[0:len(tp) - 1])] = True
            for m in gone.keys():
                mp = m.split("/")
                dirs["/".join(mp[0:len(mp) - 1])] = True
            for item in pl["publics"]:
                if str(item) != item and str(item).startswith("{") and \
                        str(item.get("declaration")) == item.get("declaration"):
                    dp = item["declaration"].split("/")
                    dirs["/".join(dp[0:len(dp) - 1])] = True
            unexpected_protocols = {}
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
                    if str(px) != px:
                        continue
                    if px.endswith(".rule.json") or px.endswith(".process.json"):
                        continue
                    if px not in before["protocols"] and px not in dirs:
                        unexpected_protocols[px] = True
            for px in sorted(unexpected_protocols.keys()):
                why.append("unexpected_protocol " + px)
            for p in sorted(attached.keys()):
                why.append("attached " + p)
            if len(why) == 0:
                nxt = "use"
                plan = pl
        else:
            covered = []
            fresh = []
            for p in made:
                if p in present and left_as[p] and p not in attached:
                    covered.append(p)
                else:
                    fresh.append(p)
            if len(fresh) == 0:
                nxt = "settled"
                plan = pl
            else:
                for p in fresh:
                    why.append("fresh " + p)
                settled_out = covered
    fresh_out = []
    for p in made:
        if p not in settled_out:
            fresh_out.append({"path": p})
    task = None
    exit_ = None
    ended = None
    if is_record:
        task = earlier.get("task")
        exit_ = earlier.get("exit")
        ended = earlier.get("ended")
    out = {"next": nxt, "settled": settled_out, "fresh": {"writes": fresh_out},
           "resumed": {"next": nxt, "task": task, "exit": exit_, "ended": ended, "why": why}}
    if plan is not None:
        out["plan"] = plan
    return out
