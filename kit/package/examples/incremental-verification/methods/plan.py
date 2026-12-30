def run(inputs, materials):
    bank = inputs["bank"]
    ids = inputs["ids"]
    lines = inputs["lines"]
    packet = inputs["packet"]
    evidence = digest({"ids": ids, "lines": lines, "packet": packet})
    meta = {
        "round": bank["round"] + 1,
        "base": bank["accepted"],
        "evidence": evidence,
        "ok": False,
        "limit": 0,
        "reused": [],
        "changed": [],
    }
    invalid = {"work": {"slots": {}, "todo": []}, "go": "sum", "meta": meta}
    if not ids or packet.keys() != {"limit", "parts"}:
        return invalid
    for count in [lines, packet["limit"]]:
        if count == str(count) or str(count)[0] not in "123456789":
            return invalid
        if digest(count) != digest(int(count)) or count > 9223372036854775807:
            return invalid
    parts = packet["parts"]
    if not parts or parts != list(parts) or len(parts) != len(ids):
        return invalid

    seen = {}
    slots = {}
    reused = []
    todo = []
    for label, part in zip(ids, parts):
        if not label or label != str(label) or label in seen:
            return invalid
        seen[label] = True
        if part.keys() != {"id", "env", "rows"} or part["id"] != label:
            return invalid
        if not part["env"] or part["env"] != str(part["env"]):
            return invalid
        if part["rows"] != list(part["rows"]):
            return invalid
        key = digest({"part": part, "lines": lines})
        slot = bank["slots"].get(label)
        if slot is not None and slot["key"] == key:
            slots[label] = slot
            reused.append(label)
        else:
            todo.append(label)

    meta["ok"] = True
    meta["limit"] = packet["limit"]
    meta["reused"] = reused
    meta["changed"] = todo
    work = {"slots": slots, "todo": todo}
    return {"work": work, "go": "check" if todo else "sum", "meta": meta}
