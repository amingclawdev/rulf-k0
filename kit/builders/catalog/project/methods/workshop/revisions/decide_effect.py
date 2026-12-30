def run(inputs, materials):
    proposal = inputs["proposal"]
    writes = proposal["writes"]
    scope = "any"
    if "scope" in inputs:
        scope = inputs["scope"]
    if scope != "any" and scope != "settle":
        return {"effect": "outside", "findings": ["unknown_scope scope"]}
    if len(writes) == 0:
        return {"effect": "none"}
    if scope == "any":
        return {"effect": "change"}
    target = inputs.get("target")
    if target is None:
        return {"effect": "outside", "findings": ["not_a_process target"]}
    path = target.get("path")
    current = target.get("current")
    found = []
    whole = False
    if target.get("kind") != "process" or current is None:
        found.append("not_a_process " + str(path))
        whole = True
    own = None
    for w in writes:
        if w.get("path") == path:
            own = w
    if own is not None and own.get("content") is None:
        found.append("deletion " + str(path))
        whole = True
    for w in writes:
        if w.get("path") != path:
            found.append("other_file " + str(w.get("path")))
    if not whole and own is not None:
        new = own["content"]
        top = []
        for k in list(current.keys()) + list(new.keys()):
            if k not in top and k != "definition" and k != "steps":
                top.append(k)
        for k in sorted(top):
            if (k in current) != (k in new) or digest(current.get(k)) != digest(new.get(k)):
                found.append("file_differs " + k)
        old_def = current.get("definition", {})
        new_def = new.get("definition", {})
        keys = []
        for k in list(old_def.keys()) + list(new_def.keys()):
            if k not in keys:
                keys.append(k)
        for k in sorted(keys):
            if (k in old_def) != (k in new_def) or digest(old_def.get(k)) != digest(new_def.get(k)):
                found.append("definition_differs " + k)
        lists = True
        for side in [current, new]:
            shown = str(side.get("steps"))
            if "steps" not in side or not shown.startswith("[") or shown == side.get("steps"):
                lists = False
        old_steps = {}
        old_ids = []
        new_ids = []
        if lists:
            for st in current["steps"]:
                old_steps[st.get("id")] = st
                old_ids.append(st.get("id"))
            for st in new["steps"]:
                new_ids.append(st.get("id"))
        if not lists or digest(old_ids) != digest(new_ids):
            found.append("steps_differ " + str(path))
        settled = ["rule", "call", "act"]
        for st in new.get("steps", []) if lists else []:
            sid = st.get("id")
            if sid in old_steps and digest(old_steps[sid]) != digest(st):
                if old_steps[sid].get("expansion") in settled:
                    found.append("step_not_pending " + str(path) + "#" + str(sid))
                if st.get("expansion") not in settled:
                    found.append("step_still_unsettled " + str(path) + "#" + str(sid))
    if len(found) > 0:
        return {"effect": "outside", "findings": found}
    return {"effect": "change"}
