def run(inputs, materials):
    change = inputs["change"]
    target = inputs["target"]
    path = target["path"]
    content = change.get("content")
    current = target["current"]
    if content is None:
        writes = [{"path": path, "content": None}]
        parent = target["parent"]
        if parent is not None:
            lists = {"rule": "rules", "process": "processes", "protocol": "protocols"}
            own = lists[target["kind"]]
            decl = dict(target["parent_current"])
            kept = []
            for i in decl.get(own, []):
                if i != target["id"]:
                    kept.append(i)
            decl[own] = kept
            elsewhere = False
            for key in ["rules", "processes", "protocols"]:
                if key != own and target["id"] in decl.get(key, []):
                    elsewhere = True
            if not elsewhere:
                public = []
                for i in decl.get("public", []):
                    if i != target["id"]:
                        public.append(i)
                decl["public"] = public
            writes.append({"path": parent, "content": decl})
        return {"proposal": {"writes": writes, "changes": ["removed"]}}
    if digest(content) == digest(current):
        return {"proposal": {"writes": [], "changes": []}}
    changes = []
    names = []
    for key in list(current.keys()) + list(content.keys()):
        if key not in names:
            names.append(key)
    for key in sorted(names):
        if target["kind"] != "protocol" and key == "definition":
            old = current.get("definition", {})
            new = content.get("definition", {})
            fields = []
            for field in list(old.keys()) + list(new.keys()):
                if field not in fields:
                    fields.append(field)
            for field in sorted(fields):
                if (field in old) != (field in new):
                    changes.append("definition/" + field)
                elif digest(old.get(field)) != digest(new.get(field)):
                    changes.append("definition/" + field)
        elif (key in current) != (key in content):
            changes.append(key)
        elif digest(current.get(key)) != digest(content.get(key)):
            changes.append(key)
    return {"proposal": {"writes": [{"path": path, "content": content}],
                         "changes": sorted(changes)}}
