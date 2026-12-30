def run(inputs, materials):
    request = inputs["request"]
    tc = inputs["tree_changes"]
    relations = inputs["relations"]
    protocols = inputs["protocols"]
    settled = inputs["settled"]
    tags = inputs["tags"]
    purposes = inputs["purposes"]
    first = "abcdefghijklmnopqrstuvwxyz"
    rest = first + "0123456789_"
    members = relations.get("members")
    if str(members) == members or not str(members).startswith("{"):
        members = {}
    others = inputs["outside_relations"].get("members")
    if str(others) == others or not str(others).startswith("{"):
        others = {}
    facts = {}
    for a in others.keys():
        facts[a] = others[a]
    for a in members.keys():
        facts[a] = members[a]
    if str(protocols) == protocols or not str(protocols).startswith("{"):
        protocols = {}
    if str(settled) == settled or not str(settled).startswith("["):
        settled = []
    p = request.get("parent")
    if str(p) != p:
        p = ""
    p = p.strip("/")
    made = []
    items = tc.get("made")
    if str(items) == items or not str(items).startswith("["):
        items = []
    for item in items:
        if str(item) == item or not str(item).startswith("{"):
            continue
        path = item.get("path")
        if (item.get("kind") == "rule" or item.get("kind") == "process") and str(path) == path \
                and path not in settled and path not in made:
            made.append(path)
    made = sorted(made)
    is_made = {}
    for m in made:
        is_made[m] = True
    exists = {}
    for a in facts.keys():
        f = facts[a]
        if str(f) != f and str(f).startswith("{") and f.get("kind") == "protocol":
            exists[a] = True
    findings = []
    good_purposes = []
    good_tags = []
    by_purpose = {}
    if str(tags) == tags or not str(tags).startswith("["):
        findings.append("bad_tags tags")
    if str(purposes) == purposes or not str(purposes).startswith("["):
        findings.append("bad_purposes purposes")
    if len(findings) == 0:
        i = 0
        for item in purposes:
            line = None
            ok = str(item) != item and str(item).startswith("{")
            if ok:
                pu = item.get("purpose")
                ok = str(pu) == pu and pu != ""
            if ok:
                pr = item.get("protocol")
                if str(pr) == pr:
                    ok = True
                elif pr is None:
                    reason = item.get("reason")
                    sug = item.get("suggest")
                    ok = str(reason) == reason and reason != "" and str(sug) == sug and sug != ""
                    if ok:
                        for part in sug.split("/"):
                            if part == "" or part[0] not in first:
                                ok = False
                            for ch in part:
                                if ch not in rest:
                                    ok = False
                else:
                    ok = False
            if not ok:
                line = "bad_purpose " + str(i)
            elif item["purpose"] in by_purpose:
                line = "twice_purpose " + item["purpose"]
            elif str(item.get("protocol")) == item.get("protocol") and \
                    item["protocol"].strip("/") not in exists:
                line = "unknown_protocol " + item["purpose"] + " " + item["protocol"].strip("/")
            if line is None:
                good_purposes.append(item)
                by_purpose[item["purpose"]] = item
            else:
                findings.append(line)
            i = i + 1
        named = {}
        i = 0
        for item in tags:
            line = None
            ok = str(item) != item and str(item).startswith("{")
            if ok:
                mem = item.get("member")
                tg = item.get("tag")
                bs = item.get("basis")
                pu = item.get("purpose")
                ok = str(mem) == mem and tg in ["A", "B", "C", "D"] and str(bs) == bs and bs != ""
                if ok and (tg == "A" or tg == "C"):
                    ok = str(pu) == pu and pu != ""
                if ok and "also" in item:
                    al = item.get("also")
                    if str(al) == al or not str(al).startswith("["):
                        ok = False
                    else:
                        for x in al:
                            if str(x) != x or x == "":
                                ok = False
            if not ok:
                line = "bad_tag " + str(i)
            elif item["member"] not in is_made:
                line = "unknown_member " + item["member"]
            elif item["member"] in named:
                line = "twice " + item["member"]
            else:
                wanted = []
                if str(item.get("purpose")) == item.get("purpose"):
                    wanted.append(item["purpose"])
                for x in item.get("also", []):
                    wanted.append(x)
                for x in wanted:
                    if line is None and x not in by_purpose:
                        line = "no_purpose " + item["member"] + " " + x
                if line is None:
                    tg = item["tag"]
                    if tg == "A" and str(by_purpose[item["purpose"]].get("protocol")) != \
                            by_purpose[item["purpose"]].get("protocol"):
                        line = "bad_kind " + item["member"]
                    if tg == "C" and str(by_purpose[item["purpose"]].get("protocol")) == \
                            by_purpose[item["purpose"]].get("protocol"):
                        line = "bad_kind " + item["member"]
            if line is None:
                good_tags.append(item)
                named[item["member"]] = True
            else:
                findings.append(line)
            i = i + 1
        for m in made:
            if m not in named:
                findings.append("untagged " + m)
    kind = {}
    purpose_of = {}
    unstated = []
    for item in good_tags:
        tg = item["tag"]
        if tg == "A":
            q = by_purpose[item["purpose"]]["protocol"].strip("/")
            d = protocols.get(q + "/protocol.json")
            stated = str(d) != d and str(d).startswith("{") and \
                str(d.get("meaning")) == d.get("meaning") and d.get("meaning") != ""
            if stated:
                purpose_of[item["member"]] = q
            else:
                tg = "D"
                unstated.append({"member": item["member"], "protocol": q})
        kind[item["member"]] = tg
    order = []
    for u in unstated:
        order.append(u["member"])
    order = sorted(order)
    ordered = []
    for m in order:
        for u in unstated:
            if u["member"] == m:
                ordered.append(u)
    unstated = ordered
    reasons = {}
    seq = []
    add = []
    add.append([p, "task"])
    parts = p.split("/")
    k = 1
    while k < len(parts):
        add.append(["/".join(parts[0:k]), "above"])
        k = k + 1
    for m in made:
        if m in facts:
            mp = m.split("/")
            add.append(["/".join(mp[0:len(mp) - 1]), "made " + m])
    steps_of = {}
    for s in sorted(facts.keys()):
        f = facts[s]
        if str(f) == f or not str(f).startswith("{") or f.get("kind") != "step":
            continue
        sp = s.split("#")
        proc = "#".join(sp[0:len(sp) - 1])
        if proc not in steps_of:
            steps_of[proc] = []
        steps_of[proc].append(s)
    for m in made:
        for s in steps_of.get(m, []):
            ts = []
            for u in facts[s].get("uses", []):
                if str(u) != u and str(u).startswith("[") and len(u) == 2 and u[1] in facts:
                    ts.append(u[1])
            for t in sorted(ts):
                tp = t.split("/")
                add.append(["/".join(tp[0:len(tp) - 1]), "uses " + m + " " + t])
    for m in made:
        if m not in facts:
            continue
        ps = []
        for u in facts[m].get("users", []):
            if str(u) == u or not str(u).startswith("{"):
                continue
            step = u.get("step")
            if str(step) != step:
                continue
            sp = step.split("#")
            proc = "#".join(sp[0:len(sp) - 1])
            if proc in facts:
                ps.append(proc)
        for proc in sorted(ps):
            pp = proc.split("/")
            add.append(["/".join(pp[0:len(pp) - 1]), "used " + m + " " + proc])
    outside = request.get("outside")
    if str(outside) == outside:
        add.append([outside.strip("/"), "outside"])
    xs = []
    for item in good_purposes:
        if str(item.get("protocol")) == item.get("protocol"):
            xs.append([item["purpose"], item["protocol"].strip("/")])
    for x in sorted(xs):
        add.append([x[1], "purpose " + x[0]])
    for pair in add:
        q = pair[0]
        if q not in exists:
            continue
        if q not in reasons:
            reasons[q] = []
            seq.append(q)
        if pair[1] not in reasons[q]:
            reasons[q].append(pair[1])
    in_scope = sorted(seq)
    plist = []
    for q in in_scope:
        plist.append({"protocol": q, "by": reasons[q]})
    not_compared = []
    for a in sorted(members.keys()):
        f = members[a]
        if str(f) != f and str(f).startswith("{") and f.get("kind") == "protocol" \
                and a not in reasons:
            not_compared.append(a)
    suggested = []
    for item in good_purposes:
        if str(item.get("protocol")) == item.get("protocol"):
            continue
        ms = []
        for t in good_tags:
            if t["tag"] == "C" and t.get("purpose") == item["purpose"]:
                ms.append([t["member"], t["basis"]])
        mlist = []
        for x in sorted(ms):
            mlist.append({"member": x[0], "basis": x[1]})
        suggested.append({"purpose": item["purpose"], "suggest": item.get("suggest"),
                          "reason": item.get("reason"), "members": mlist})
    read = []
    for a in sorted(facts.keys()):
        f = facts[a]
        if str(f) == f or not str(f).startswith("{"):
            continue
        if f.get("kind") != "rule" and f.get("kind") != "process":
            continue
        ap = a.split("/")
        if "/".join(ap[0:len(ap) - 1]) in reasons and a not in is_made:
            read.append({"path": a})
    scope = {"protocols": plist, "not_compared": not_compared, "kind": kind,
             "purpose": purpose_of, "unstated": unstated, "suggested": suggested,
             "tags": good_tags, "purposes": good_purposes}
    nxt = "go"
    if len(findings) > 0:
        nxt = "stop"
    return {"next": nxt, "findings": findings, "scope": scope, "read": {"writes": read}}
