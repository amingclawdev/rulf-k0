def run(inputs, materials):
    merge_exit = inputs["exit"]
    if str(merge_exit) != merge_exit:
        return {}["port exit is not a text"]
    if merge_exit in ["refused", "returned", "reported", "failed"]:
        return {"outcome": merge_exit, "findings": []}
    if merge_exit != "merged" and merge_exit != "unchanged":
        return {"outcome": "failed", "findings": ["merge_exit " + merge_exit]}
    changes = inputs.get("changes")
    carry = None
    if str(changes) != changes and str(changes).startswith("{"):
        carry = changes.get("carry")
    known = str(carry) != carry and str(carry).startswith("{")
    if known:
        form = carry.get("form")
        known = str(form) == "1" and form != "1" and carry.get("round") in ["full", "partial"]
    if known:
        for key in ["current", "prior", "dropped", "unknown"]:
            lst = carry.get(key)
            if str(lst) == lst or not str(lst).startswith("["):
                known = False
    if known:
        for key in ["current", "prior", "dropped"]:
            for x in carry[key]:
                if str(x) == x or not str(x).startswith("{"):
                    known = False
                elif str(x.get("item")) != x.get("item"):
                    known = False
                else:
                    fr = x.get("from")
                    if str(fr) == fr or not str(fr).startswith("{"):
                        known = False
                    elif key == "dropped":
                        ev = x.get("evidence")
                        if str(ev) == ev or not str(ev).startswith("[") or len(ev) == 0:
                            known = False
        for line in carry["unknown"]:
            if str(line) != line:
                known = False
    if not known:
        return {"outcome": "reported", "findings": ["carry_unknown form"], "pending": [],
                "confirm": [], "retired": []}
    findings = []
    for line in carry["unknown"]:
        findings.append("carry_unknown " + line)
    resumed = inputs.get("resumed")
    way = "none"
    rtask = None
    if str(resumed) != resumed and str(resumed).startswith("{"):
        rtask = resumed.get("task")
        if "next" in resumed:
            way = resumed["next"]
            if str(way) != way:
                return {}["port resumed/next is not a text"]
    if way != "new" and way != "use" and way != "settled":
        findings.append("open_unknown " + way)
    if way == "new" and "open" in inputs:
        given = inputs["open"]
        if str(given) != given and str(given).startswith("["):
            texts = []
            for t in given:
                if str(t) == t and t not in texts:
                    texts.append(t)
            ctexts = []
            for x in carry["current"]:
                ctexts.append(x["item"])
            if texts != ctexts:
                findings.append("carry_mismatch")
    pending = []
    to_judge = []
    if way == "new":
        for x in carry["current"]:
            entry = {"item": x["item"], "from": x["from"], "reason": "this_round"}
            if "via" in x:
                entry["via"] = x["via"]
            pending.append(entry)
    elif way == "use" or way == "settled":
        for x in carry["current"]:
            fr = dict(x["from"])
            if fr.get("task") is None:
                fr["task"] = rtask
            entry = {"item": x["item"], "from": fr}
            if rtask is not None:
                entry["via"] = rtask
            to_judge.append(entry)
    for x in carry["prior"]:
        entry = {"item": x["item"], "from": x["from"]}
        if "via" in x:
            entry["via"] = x["via"]
        to_judge.append(entry)
    relations = inputs.get("relations")
    relations_read = False
    members = {}
    if str(relations) != relations and str(relations).startswith("{"):
        if relations.get("complete") is True:
            relations_read = True
            members = relations.get("members")
            if str(members) == members or not str(members).startswith("{"):
                return {}["port relations/members is not a record"]
    confirm = []
    retired = []
    for entry in to_judge:
        text = entry["item"]
        words = text.split(" ")
        code = words[0]
        judged = dict(entry)
        place = ""
        if (code == "no_user" and len(words) == 2) or (code == "purpose_place" and len(words) == 3):
            member = words[1]
            if not relations_read:
                judged["reason"] = "relations_not_read"
                place = "confirm"
            elif member not in members:
                judged["reason"] = "not_read " + member
                place = "confirm"
            else:
                facts = members[member]
                if str(facts) == facts or not str(facts).startswith("{"):
                    return {}["port relations/members entry is not a record"]
                users = facts.get("users")
                if str(users) == users or not str(users).startswith("["):
                    return {}["port relations/members users is not a list"]
                lines = []
                for user in users:
                    if str(user) == user or not str(user).startswith("{"):
                        return {}["port relations/members user is not a record"]
                    if str(user.get("step")) != user.get("step"):
                        return {}["port relations/members user step is not a text"]
                    lines.append("user " + user["step"])
                if code == "no_user":
                    if len(users) > 0:
                        judged["evidence"] = lines
                        place = "retired"
                    else:
                        judged["reason"] = "no_user_holds"
                        place = "pending"
                elif len(users) == 0:
                    judged["reason"] = "purpose_place_holds"
                    place = "pending"
                elif "/".join(member.split("/")[:-1]) == words[2]:
                    judged["evidence"] = ["at_purpose " + words[2]] + lines
                    place = "retired"
                else:
                    judged["reason"] = "user_gained " + member
                    place = "confirm"
        else:
            judged["reason"] = "no_test " + code
            place = "confirm"
        if place == "pending":
            pending.append(judged)
        elif place == "confirm":
            confirm.append(judged)
        else:
            retired.append(judged)
    for x in carry["dropped"]:
        entry = {"item": x["item"], "from": x["from"], "evidence": x["evidence"]}
        if "via" in x:
            entry["via"] = x["via"]
        retired.append(entry)
    result = {"outcome": "reported", "findings": findings, "pending": pending,
              "confirm": confirm, "retired": retired}
    if len(findings) == 0:
        remaining = []
        for entry in pending + confirm:
            remaining.append(entry["item"])
        if len(remaining) == 0:
            result["outcome"] = "created"
        result["remaining"] = remaining
    return result
