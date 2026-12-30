def run(inputs, materials):
    request = inputs["request"]
    relations = inputs["relations"]
    scope = inputs["scope"]
    groups = inputs["groups"]
    p_req = request.get("parent")
    if str(p_req) != p_req:
        p_req = ""
    big_p = p_req.strip("/")
    out_req = request.get("outside")
    outside = None
    if str(out_req) == out_req:
        outside = out_req.strip("/")
    findings = []
    if inputs.get("complete") is not True:
        findings.append("incomplete_changes")
    elif str(groups) == groups or not str(groups).startswith("["):
        findings.append("bad_groups groups")
    basis = []
    apart = []
    open_items = []
    plan = {"form": 4, "request": {"parent": big_p, "outside": outside}, "parent": big_p,
            "head": relations.get("head"), "baseline": {"cycles": [], "public": []},
            "groups": [], "on": {"scope": scope, "basis": basis, "apart": apart,
                                 "open": open_items},
            "publics": [], "joins": [], "copies": [], "leaves": []}
    if len(findings) > 0:
        return {"next": "refused", "findings": findings, "differences": [], "open": open_items,
                "basis": basis, "apart": apart, "plan": plan}
    by_meaning = inputs["by_meaning"]
    rel = relations.get("members")
    if str(rel) == rel or not str(rel).startswith("{"):
        rel = {}
    others = inputs["outside_relations"].get("members")
    if str(others) == others or not str(others).startswith("{"):
        others = {}
    facts = {}
    for a in others.keys():
        if str(others[a]) != others[a] and str(others[a]).startswith("{"):
            facts[a] = others[a]
    for a in rel.keys():
        if str(rel[a]) != rel[a] and str(rel[a]).startswith("{"):
            facts[a] = rel[a]
    outside_ok = False
    if outside is not None:
        of = others.get(outside)
        outside_ok = str(of) != of and str(of).startswith("{") and of.get("kind") == "protocol"
    mem = {}
    items = inputs["members"]
    if str(items) == items or not str(items).startswith("["):
        items = []
    for m in items:
        if str(m) != m and str(m).startswith("{") and str(m.get("path")) == m.get("path") \
                and m["path"] not in mem:
            mem[m["path"]] = m
    paths = sorted(mem.keys())
    free = {}
    for x in paths:
        if mem[x].get("free") is True:
            free[x] = True
    if str(scope) == scope or not str(scope).startswith("{"):
        scope = {}
    in_s = {}
    sp = scope.get("protocols")
    if str(sp) != sp and str(sp).startswith("["):
        for it in sp:
            if str(it) != it and str(it).startswith("{") and str(it.get("protocol")) == \
                    it.get("protocol"):
                in_s[it["protocol"]] = True
    kinds = scope.get("kind")
    if str(kinds) == kinds or not str(kinds).startswith("{"):
        kinds = {}
    purposes = scope.get("purpose")
    if str(purposes) == purposes or not str(purposes).startswith("{"):
        purposes = {}
    entries = {}
    for key in ["ports", "wiring", "text"]:
        lst = inputs[key]
        table = {}
        if str(lst) != lst and str(lst).startswith("["):
            for e in lst:
                if str(e) == e or not str(e).startswith("{"):
                    continue
                k = str(e.get("a")) + "|" + str(e.get("b"))
                if k not in table:
                    table[k] = e
        entries[key] = table
    big_o = []
    for x in paths:
        xp = x.split("/")
        if x in free and x in facts and "/".join(xp[0:len(xp) - 1]) == big_p:
            big_o.append(x)
    good = []
    good_undecided = []
    good_alike = []
    named = {}
    i = 0
    for g in groups:
        line = None
        ok = str(g) != g and str(g).startswith("{")
        if ok:
            ms = g.get("members")
            ok = str(ms) != ms and str(ms).startswith("[") and len(ms) > 0
            if ok:
                for x in ms:
                    if str(x) != x:
                        ok = False
            ok = ok and str(g.get("stays")) == g.get("stays") and \
                g.get("says") in ["same", "needs_change"]
            if ok and g.get("says") == "same":
                ok = str(g.get("place")) == g.get("place")
        if not ok:
            line = "bad_group " + str(i)
        if line is None:
            for x in g["members"]:
                if line is None and x not in mem:
                    line = "unknown_member " + x
        if line is None:
            for x in g["members"]:
                if line is None and x not in facts:
                    line = "no_fact " + x
        if line is None:
            seen = {}
            for x in g["members"]:
                if line is None and (x in seen or x in named):
                    line = "twice " + x
                seen[x] = True
        s = None
        if line is None:
            s = g["stays"]
            if s not in g["members"]:
                line = "bad_stays " + str(i)
        if line is None:
            k0 = mem[g["members"][0]].get("kind")
            for x in g["members"]:
                if digest(mem[x].get("kind")) != digest(k0):
                    line = "kinds " + str(i)
        if line is None:
            for x in g["members"]:
                if line is None and x != s and x not in free:
                    line = "fixed " + x
        if line is None and len(g["members"]) > 1:
            bs = g.get("basis")
            ok = str(bs) != bs and str(bs).startswith("[")
            if ok:
                for r in bs:
                    good_r = str(r) != r and str(r).startswith("{")
                    if good_r:
                        pr = r.get("pair")
                        good_r = str(pr) != pr and str(pr).startswith("[") and len(pr) == 2 \
                            and pr[0] in g["members"] and pr[1] in g["members"] and \
                            pr[0] != pr[1] and r.get("item") in ["whole", "ports", "wiring", "text"]
                    if not good_r:
                        ok = False
            if ok:
                for x in g["members"]:
                    if x == s:
                        continue
                    has = False
                    has_text = False
                    for r in bs:
                        pr = r["pair"]
                        if (pr[0] == x and pr[1] == s) or (pr[0] == s and pr[1] == x):
                            has = True
                            if r["item"] == "text":
                                has_text = True
                    if not has:
                        ok = False
                    if digest(mem[x].get("class")) != digest(mem[s].get("class")) and not has_text:
                        ok = False
            if not ok:
                line = "no_basis " + s
        if line is None:
            one = True
            for x in g["members"]:
                if digest(mem[x].get("class")) != digest(mem[g["members"][0]].get("class")):
                    one = False
            jd = g.get("judgment")
            if not one and (str(jd) != jd or jd == ""):
                line = "no_judgment " + s
        if line is None:
            good.append(g)
            for x in g["members"]:
                named[x] = s
        else:
            findings.append(line)
        i = i + 1
    if "undecided" in inputs:
        und = inputs["undecided"]
        if str(und) == und or not str(und).startswith("["):
            findings.append("bad_undecided undecided")
        else:
            i = 0
            for u in und:
                if str(u) == u or not str(u).startswith("{") or \
                        str(u.get("member")) != u.get("member") or \
                        str(u.get("basis")) != u.get("basis") or u.get("basis") == "":
                    findings.append("bad_undecided " + str(i))
                elif u["member"] not in free:
                    findings.append("unknown_member " + u["member"])
                elif u["member"] in named:
                    findings.append("undecided_grouped " + u["member"])
                else:
                    good_undecided.append(u)
                i = i + 1
    if "alike" in inputs:
        al = inputs["alike"]
        if str(al) == al or not str(al).startswith("["):
            findings.append("bad_alike alike")
        else:
            i = 0
            for u in al:
                ok = str(u) != u and str(u).startswith("{")
                if ok:
                    pr = u.get("pair")
                    rs = u.get("reason")
                    ok = str(pr) != pr and str(pr).startswith("[") and len(pr) == 2 and \
                        str(pr[0]) == pr[0] and str(pr[1]) == pr[1] and pr[0] in mem and \
                        pr[1] in mem and pr[0] != pr[1] and str(rs) == rs and rs != ""
                if ok:
                    good_alike.append(u)
                else:
                    findings.append("bad_alike " + str(i))
                i = i + 1
    alike_pair = {}
    for u in good_alike:
        alike_pair[u["pair"][0] + "|" + u["pair"][1]] = True
        alike_pair[u["pair"][1] + "|" + u["pair"][0]] = True
    und_named = {}
    for u in good_undecided:
        und_named[u["member"]] = True
    judged = []
    for g in good:
        place = None
        if str(g.get("place")) == g.get("place"):
            place = g["place"].strip("/")
        judged.append({"members": g["members"], "stays": g["stays"], "place": place,
                       "says": g["says"], "given": g})
    for x in big_o:
        if x not in named and x not in und_named:
            xp = x.split("/")
            judged.append({"members": [x], "stays": x, "place": "/".join(xp[0:len(xp) - 1]),
                           "says": "same", "given": None})
    same_groups = []
    group_of = {}
    fin = {}
    fins_of_groups = {}
    for g in judged:
        if g["says"] != "same":
            continue
        same_groups.append(g)
        sp = g["stays"].split("/")
        g["fin"] = g["place"] + "/" + sp[len(sp) - 1]
        fins_of_groups[g["fin"]] = True
        n = len(same_groups) - 1
        for x in g["members"]:
            if x not in group_of:
                group_of[x] = n
                fin[x] = g["fin"]
    unfinished_groups = {}
    for g in judged:
        if g["given"] is None:
            continue
        s = g["stays"]
        is_proc = mem[s].get("kind") == "process"
        g["pairs"] = []
        for m in g["members"]:
            if m == s and len(g["members"]) > 1:
                continue
            pe = {}
            we = {}
            if m != s:
                key = "|".join(sorted([m, s]))
                pe = entries["ports"].get(key, {})
                we = entries["wiring"].get(key, {})
            pending = mem[m].get("finished") is False or mem[s].get("finished") is False or \
                pe.get("finished") is False or (is_proc and we.get("finished") is False)
            if pending:
                unfinished_groups[s] = True
            g["pairs"].append([m, pe, we, pending])
    silent = []
    k = 0
    while k < len(paths):
        a = paths[k]
        j = k + 1
        while j < len(paths):
            b = paths[j]
            j = j + 1
            if a not in facts or b not in facts:
                continue
            if digest(mem[a].get("class")) != digest(mem[b].get("class")):
                continue
            if a not in free and b not in free:
                continue
            if a in group_of and b in group_of and group_of[a] == group_of[b]:
                continue
            if a in named and named[a] == named.get(b) and named[a] in unfinished_groups:
                continue
            if (a + "|" + b) in alike_pair:
                continue
            line = "silent " + a + " " + b
            if line not in silent:
                silent.append(line)
        k = k + 1
    bm = by_meaning
    if str(bm) == bm or not str(bm).startswith("["):
        bm = []
    for pr in bm:
        if str(pr) == pr or not str(pr).startswith("[") or len(pr) != 2:
            continue
        a = pr[0]
        b = pr[1]
        if str(a) != a or str(b) != b or a not in mem or b not in mem:
            continue
        if a not in facts or b not in facts or (a not in free and b not in free):
            continue
        together = a in named and named[a] == named.get(b)
        if together or (a + "|" + b) in alike_pair:
            continue
        line = "silent " + a + " " + b
        if line not in silent:
            silent.append(line)
    for line in silent:
        findings.append(line)
    differences = []
    unfinished = []
    for g in judged:
        if g["given"] is None:
            continue
        s = g["stays"]
        is_proc = mem[s].get("kind") == "process"
        for m, pe, we, pending in g["pairs"]:
            if pending:
                line = "unfinished " + m + " " + s
                if g["says"] == "same":
                    findings.append(line)
                else:
                    unfinished.append(line)
                continue
            if m == s:
                continue
            if g["says"] == "needs_change":
                if s not in unfinished_groups and pe.get("same") is True and \
                        (not is_proc or we.get("same") is True):
                    findings.append("no_difference " + m + " " + s)
                if pe.get("finished") is True and (not is_proc or we.get("finished") is True):
                    for part in ["inputs", "outputs", "exits"]:
                        v = pe.get(part)
                        if str(v) == v or not str(v).startswith("{") or v.get("same") is not True:
                            differences.append(m + " " + s + " " + part)
                    if is_proc and we.get("same") is not True:
                        differences.append(m + " " + s + " wiring")
                continue
            one = digest(mem[m].get("class")) == digest(mem[s].get("class"))
            tg = we.get("targets")
            if str(tg) == tg or not str(tg).startswith("["):
                tg = []
            if not one:
                if pe.get("same") is not True:
                    findings.append("not_same " + m + " " + s + " ports")
                if is_proc:
                    if we.get("same") is not True:
                        findings.append("not_same " + m + " " + s + " wiring")
                    bad = False
                    for t in tg:
                        if str(t) == t or not str(t).startswith("[") or len(t) != 2:
                            bad = True
                            continue
                        ta = t[0]
                        tb = t[1]
                        ok = False
                        if str(ta) == ta and str(tb) == tb and ta in mem and tb in mem and \
                                digest(mem[ta].get("class")) == digest(mem[tb].get("class")):
                            ok = True
                        if ta in group_of and tb in group_of and group_of[ta] == group_of[tb]:
                            ok = True
                        if not ok:
                            bad = True
                    if bad:
                        findings.append("not_same " + m + " " + s + " binds")
            elif is_proc:
                bad = False
                for t in tg:
                    if str(t) == t or not str(t).startswith("[") or len(t) != 2:
                        bad = True
                        continue
                    fa = t[0]
                    fb = t[1]
                    if fa in fin:
                        fa = fin[fa]
                    if fb in fin:
                        fb = fin[fb]
                    if digest(fa) != digest(fb):
                        bad = True
                if bad:
                    findings.append("not_same " + m + " " + s + " binds")
    steps_of = {}
    for a in sorted(facts.keys()):
        if facts[a].get("kind") != "step":
            continue
        ap = a.split("#")
        proc = "#".join(ap[0:len(ap) - 1])
        if proc not in steps_of:
            steps_of[proc] = []
        steps_of[proc].append(a)
    open_place = []
    joins = []
    leaves = []
    copies = []
    plan_groups = []
    gi = 0
    for g in same_groups:
        s = g["stays"]
        cls = mem[s].get("class")
        sp = s.split("/")
        dir_s = "/".join(sp[0:len(sp) - 1])
        file_s = sp[len(sp) - 1]
        ups = []
        for x in g["members"]:
            f = facts.get(x)
            us = []
            if str(f) != f and str(f).startswith("{"):
                us = f.get("users")
                if str(us) == us or not str(us).startswith("["):
                    us = []
            for u in us:
                if str(u) == u or not str(u).startswith("{") or str(u.get("step")) != u.get("step"):
                    continue
                up = u["step"].split("#")
                proc = "#".join(up[0:len(up) - 1])
                if proc in g["members"]:
                    continue
                fp = proc
                if fp in fin:
                    fp = fin[fp]
                fpp = fp.split("/")
                d = "/".join(fpp[0:len(fpp) - 1])
                if d not in ups:
                    ups.append(d)
        kind_s = kinds.get(s)
        required = dir_s
        by = "none"
        x_cand = None
        x_by = None
        if s not in free:
            by = "existing"
        elif len(ups) == 0:
            gv = g["given"]
            ob = None
            if gv is not None:
                ob = gv.get("outside_basis")
            if outside_ok and g["place"] == outside and str(ob) == ob and ob != "":
                x_cand = outside
                x_by = "outside"
            else:
                open_place.append("no_user " + s)
                if kind_s == "A":
                    open_place.append("purpose_place " + s + " " + str(purposes.get(s)))
        elif kind_s == "A":
            x_cand = purposes.get(s)
            x_by = "purpose"
        elif kind_s == "B":
            common = ups[0].split("/")
            for u in ups:
                upp = u.split("/")
                k = 0
                while k < len(common) and k < len(upp) and common[k] == upp[k]:
                    k = k + 1
                common = common[0:k]
            if len(common) == 0:
                open_place.append("no_common_parent " + s)
            else:
                c = "/".join(common)
                cf = rel.get(c)
                if str(cf) == cf or not str(cf).startswith("{") or cf.get("kind") != "protocol":
                    open_place.append("place_unknown " + s)
                elif c not in in_s:
                    open_place.append("place_not_in_scope " + s + " " + c)
                else:
                    x_cand = c
                    x_by = "users"
        elif kind_s == "D":
            open_place.append("unclear " + s)
        if str(x_cand) == x_cand:
            if x_cand == dir_s:
                required = x_cand
                by = x_by
            else:
                empty = False
                if x_by != "outside":
                    empty = True
                    for a in facts.keys():
                        if facts[a].get("kind") in ["rule", "process", "protocol"]:
                            ap = a.split("/")
                            if "/".join(ap[0:len(ap) - 1]) == x_cand:
                                empty = False
                there = x_cand + "/" + file_s
                reusable = there in g["members"] and digest(mem[there].get("class")) == digest(cls)
                if empty:
                    open_place.append("empty_protocol " + s + " " + x_cand)
                elif (there in facts or there in mem) and not reusable:
                    open_place.append("name_taken " + s + " " + x_cand)
                elif x_by == "outside":
                    required = x_cand
                    by = x_by
                else:
                    reach = True
                    xparts = x_cand.split("/")
                    for st in steps_of.get(s, []):
                        us = facts[st].get("uses")
                        if str(us) == us or not str(us).startswith("["):
                            us = []
                        for u in us:
                            if str(u) == u or not str(u).startswith("[") or len(u) != 2 or \
                                    str(u[1]) != u[1]:
                                continue
                            t = u[1]
                            if t in g["members"]:
                                continue
                            ft = t
                            if ft in fin:
                                ft = fin[ft]
                            fparts = ft.split("/")
                            tparts = fparts[0:len(fparts) - 1]
                            tp = "/".join(tparts)
                            if tp == x_cand or x_cand.startswith(tp + "/"):
                                continue
                            if ft in fins_of_groups and ft not in mem:
                                reach = False
                            ff = facts.get(ft)
                            if str(ff) == ff or not str(ff).startswith("{") or \
                                    ff.get("public") is not True:
                                reach = False
                            k = 0
                            while k < len(xparts) and k < len(tparts) and xparts[k] == tparts[k]:
                                k = k + 1
                            q = k + 1
                            while q <= len(tparts):
                                if q >= 2:
                                    qf = facts.get("/".join(tparts[0:q]))
                                    if str(qf) == qf or not str(qf).startswith("{") or \
                                            qf.get("public") is not True:
                                        reach = False
                                q = q + 1
                    if not reach:
                        open_place.append("own_dependency " + s + " " + x_cand)
                    else:
                        required = x_cand
                        by = x_by
        g["by"] = by
        if g["place"] != required:
            findings.append("wrong_place " + s + " " + required)
        k = 0
        while k < gi:
            if same_groups[k]["fin"] == g["fin"]:
                findings.append("same_place " + g["fin"])
                k = gi
            k = k + 1
        gi = gi + 1
        for m in g["members"]:
            if digest(mem[m].get("class")) != digest(cls):
                joins.append({"member": m, "into": s})
            elif m != g["fin"]:
                leaves.append({"member": m, "into": g["fin"]})
        if g["fin"] not in mem:
            copies.append({"from": s, "to": g["fin"], "public": False})
        plan_groups.append({"members": g["members"], "stays": s, "place": g["place"], "by": by,
                            "at": g["fin"], "content": {"of": s, "class": cls,
                                                        "digest": mem[s].get("digest")}})
    refs = []
    for g in same_groups:
        s = g["stays"]
        for m in g["members"]:
            if digest(mem[m].get("class")) == digest(mem[s].get("class")):
                continue
            us = facts[m].get("users")
            if str(us) == us or not str(us).startswith("["):
                us = []
            for u in us:
                if str(u) == u or not str(u).startswith("{") or str(u.get("step")) != u.get("step"):
                    continue
                up = u["step"].split("#")
                proc = "#".join(up[0:len(up) - 1])
                if proc == m:
                    continue
                pp = proc.split("/")
                refs.append(["/".join(pp[0:len(pp) - 1]), s])
    for g in same_groups:
        for m in g["members"]:
            if m == g["fin"]:
                continue
            us = facts[m].get("users")
            if str(us) == us or not str(us).startswith("["):
                us = []
            for u in us:
                if str(u) == u or not str(u).startswith("{") or str(u.get("step")) != u.get("step"):
                    continue
                up = u["step"].split("#")
                proc = "#".join(up[0:len(up) - 1])
                if proc in g["members"] or (proc in fin and fin[proc] != proc):
                    continue
                pp = proc.split("/")
                refs.append(["/".join(pp[0:len(pp) - 1]), g["fin"]])
    needs = []
    need_keys = {}
    reach_lines = []
    for ref in refs:
        frm = ref[0]
        tgt = ref[1]
        tparts0 = tgt.split("/")
        tparts = tparts0[0:len(tparts0) - 1]
        tp = "/".join(tparts)
        if tp == frm or frm.startswith(tp + "/"):
            continue
        fparts = frm.split("/")
        k = 0
        while k < len(fparts) and k < len(tparts) and fparts[k] == tparts[k]:
            k = k + 1
        q = k + 1
        while q <= len(tparts):
            if q >= 2:
                qa = "/".join(tparts[0:q])
                if qa not in facts:
                    line = "reach_unknown " + qa
                    if line not in reach_lines:
                        reach_lines.append(line)
                elif facts[qa].get("public") is not True:
                    need = {"declaration": "/".join(tparts[0:q - 1]) + "/protocol.json",
                            "id": tparts[q - 1], "address": qa}
                    nk = need["declaration"] + " " + need["id"]
                    if nk not in need_keys:
                        need_keys[nk] = True
                        needs.append(need)
            q = q + 1
        is_copy = False
        for c in copies:
            if c["to"] == tgt:
                c["public"] = True
                is_copy = True
        if is_copy:
            continue
        if tgt not in facts:
            line = "reach_unknown " + tgt
            if line not in reach_lines:
                reach_lines.append(line)
        elif facts[tgt].get("public") is not True:
            name = tparts0[len(tparts0) - 1]
            if name.endswith(".rule.json"):
                name = name[0:len(name) - len(".rule.json")]
            elif name.endswith(".process.json"):
                name = name[0:len(name) - len(".process.json")]
            need = {"declaration": tp + "/protocol.json", "id": name, "address": tgt}
            nk = need["declaration"] + " " + need["id"]
            if nk not in need_keys:
                need_keys[nk] = True
                needs.append(need)
    for line in reach_lines:
        findings.append(line)
    if "public" in inputs:
        wishes = inputs["public"]
        if str(wishes) == wishes or not str(wishes).startswith("["):
            findings.append("bad_public public")
        else:
            i = 0
            for w in wishes:
                if str(w) == w or not str(w).startswith("{") or \
                        str(w.get("declaration")) != w.get("declaration") or \
                        str(w.get("id")) != w.get("id") or \
                        not (w.get("public") is True or w.get("public") is False):
                    findings.append("bad_public " + str(i))
                elif w["public"] is False:
                    findings.append("narrows_public " + w["declaration"] + " " + w["id"])
                elif (w["declaration"] + " " + w["id"]) not in need_keys:
                    dp = w["declaration"].split("/")
                    dd = "/".join(dp[0:len(dp) - 1])
                    hit = False
                    for c in copies:
                        if c["public"] is True and (c["to"] == dd + "/" + w["id"] + ".rule.json" or
                                                    c["to"] == dd + "/" + w["id"] + ".process.json"):
                            hit = True
                    if not hit:
                        findings.append("public_not_needed " + w["declaration"] + " " + w["id"])
                i = i + 1
    nodes = []
    for a in sorted(rel.keys()):
        if str(rel[a]) != rel[a] and str(rel[a]).startswith("{") and rel[a].get("kind") == "process":
            nodes.append(a)
    edges = []
    for s in sorted(rel.keys()):
        if str(rel[s]) == rel[s] or not str(rel[s]).startswith("{") or rel[s].get("kind") != "step":
            continue
        sp = s.split("#")
        proc = "#".join(sp[0:len(sp) - 1])
        us = rel[s].get("uses")
        if str(us) == us or not str(us).startswith("["):
            us = []
        for u in us:
            if str(u) != u and str(u).startswith("[") and len(u) == 2 and u[0] == "calls" and \
                    str(u[1]) == u[1]:
                edges.append([proc, u[1]])
    graphs = []
    for mapped in [False, True]:
        out = {}
        gn = []
        for a in nodes:
            x = a
            if mapped and x in fin:
                x = fin[x]
            if x not in gn:
                gn.append(x)
        for e in edges:
            x = e[0]
            y = e[1]
            if mapped and x in fin:
                x = fin[x]
            if mapped and y in fin:
                y = fin[y]
            if x == y:
                continue
            if x not in out:
                out[x] = []
            out[x].append(y)
        cyc = {}
        for a in gn:
            seen = {}
            stack = []
            for t in out.get(a, []):
                stack.append(t)
            while len(stack) > 0:
                t = stack.pop()
                if t == a:
                    cyc[a] = True
                    break
                if t in seen:
                    continue
                seen[t] = True
                for t2 in out.get(t, []):
                    stack.append(t2)
        graphs.append([gn, cyc])
    before = {}
    for a in graphs[0][1].keys():
        x = a
        if x in fin:
            x = fin[x]
        before[x] = True
    for a in sorted(graphs[1][0]):
        if a in graphs[1][1] and a not in before:
            findings.append("new_cycle " + a)
    for u in good_undecided:
        open_items.append("not_decided " + u["member"])
    for x in paths:
        xp = x.split("/")
        if "/".join(xp[0:len(xp) - 1]) == big_p and mem[x].get("made") is True and x not in free:
            open_items.append("attached " + x)
    for line in open_place:
        open_items.append(line)
    for u in good_alike:
        pr = sorted([u["pair"][0], u["pair"][1]])
        open_items.append("alike " + pr[0] + " " + pr[1])
    sg = scope.get("suggested")
    if str(sg) != sg and str(sg).startswith("["):
        for it in sg:
            if str(it) == it or not str(it).startswith("{"):
                continue
            ms = it.get("members")
            if str(ms) == ms or not str(ms).startswith("["):
                ms = []
            for x in ms:
                if str(x) != x and str(x).startswith("{"):
                    open_items.append("suggested " + str(it.get("suggest")) + " " + str(x.get("member")))
    un = scope.get("unstated")
    if str(un) != un and str(un).startswith("["):
        for it in un:
            if str(it) != it and str(it).startswith("{"):
                open_items.append("unstated " + str(it.get("member")) + " " + str(it.get("protocol")))
    for line in unfinished:
        open_items.append(line)
    in_o = {}
    for x in big_o:
        in_o[x] = True
    for x in sorted(facts.keys()):
        if facts[x].get("kind") != "rule" and facts[x].get("kind") != "process":
            continue
        if x in mem and mem[x].get("made") is True:
            continue
        used = False
        for o in big_o:
            for st in steps_of.get(o, []):
                us = facts[st].get("uses")
                if str(us) == us or not str(us).startswith("["):
                    us = []
                for u in us:
                    if str(u) != u and str(u).startswith("[") and len(u) == 2 and u[1] == x:
                        used = True
        if not used:
            continue
        ups = []
        us = facts[x].get("users")
        if str(us) == us or not str(us).startswith("["):
            us = []
        for u in us:
            if str(u) == u or not str(u).startswith("{") or str(u.get("step")) != u.get("step"):
                continue
            up = u["step"].split("#")
            proc = "#".join(up[0:len(up) - 1])
            if proc in fin:
                proc = fin[proc]
            pp = proc.split("/")
            ups.append(pp[0:len(pp) - 1])
        if len(ups) == 0:
            continue
        common = ups[0]
        for up in ups:
            k = 0
            while k < len(common) and k < len(up) and common[k] == up[k]:
                k = k + 1
            common = common[0:k]
        if len(common) == 0:
            continue
        c = "/".join(common)
        xp = x.split("/")
        dir_x = "/".join(xp[0:len(xp) - 1])
        if c != dir_x and dir_x.startswith(c + "/"):
            open_items.append("existing_needs_lift " + x + " " + c)
    steps_by = {"whole": "members", "ports": "like_ports", "wiring": "like_wiring",
                "text": "like_text"}
    for which in ["groups", "alike"]:
        src = []
        if which == "groups":
            for g in judged:
                if g["given"] is not None:
                    src.append(g["given"])
        else:
            src = good_alike
        for g in src:
            rows = []
            bs = g.get("basis")
            if str(bs) == bs or not str(bs).startswith("["):
                bs = []
            for r in bs:
                if str(r) == r or not str(r).startswith("{"):
                    continue
                pr = r.get("pair")
                if str(pr) == pr or not str(pr).startswith("[") or len(pr) != 2:
                    continue
                if str(pr[0]) != pr[0] or str(pr[1]) != pr[1] or pr[0] not in mem or \
                        pr[1] not in mem or r.get("item") not in steps_by:
                    continue
                pair = sorted([pr[0], pr[1]])
                item = r["item"]
                if item == "whole":
                    value = digest(mem[pair[0]].get("class")) == digest(mem[pair[1]].get("class"))
                else:
                    value = entries[item].get(pair[0] + "|" + pair[1])
                row = {"pair": pair, "item": item, "step": steps_by[item], "value": value}
                if which == "groups":
                    row = {"stays": g["stays"], "says": g["says"], "pair": pair, "item": item,
                           "step": steps_by[item], "value": value}
                rows.append(row)
            if which == "groups":
                for row in rows:
                    basis.append(row)
            else:
                apart.append({"pair": sorted([g["pair"][0], g["pair"][1]]),
                              "reason": g["reason"], "basis": rows})
    cycles = sorted(before.keys())
    public = []
    for a in sorted(facts.keys()):
        if facts[a].get("public") is True and a not in free:
            public.append(a)
    plan["baseline"] = {"cycles": cycles, "public": public}
    if len(findings) == 0 and len(differences) == 0:
        rows = []
        for j in joins:
            rows.append([j["member"], j["into"]])
        plan["joins"] = []
        for r in sorted(rows):
            plan["joins"].append({"member": r[0], "into": r[1]})
        rows = []
        for j in leaves:
            rows.append([j["member"], j["into"]])
        for r in sorted(rows):
            plan["leaves"].append({"member": r[0], "into": r[1]})
        rows = []
        for c in copies:
            rows.append([c["to"], c["from"], c["public"]])
        for r in sorted(rows):
            plan["copies"].append({"from": r[1], "to": r[0], "public": r[2]})
        rows = []
        for need in needs:
            rows.append([need["declaration"], need["id"], need["address"]])
        for r in sorted(rows):
            plan["publics"].append({"declaration": r[0], "id": r[1], "address": r[2]})
        plan["groups"] = plan_groups
    nxt = "accept"
    if len(findings) > 0:
        nxt = "refused"
    elif len(differences) > 0:
        nxt = "returned"
    return {"next": nxt, "findings": findings, "differences": differences, "open": open_items,
            "basis": basis, "apart": apart, "plan": plan}
