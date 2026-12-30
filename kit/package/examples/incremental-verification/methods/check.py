def run(inputs, materials):
    work = inputs["work"]
    lines = inputs["lines"]
    label = work["todo"][0]
    for part in inputs["packet"]["parts"]:
        if part["id"] == label:
            break
    rows = part["rows"]
    key = digest({"part": part, "lines": lines})
    valid = part["id"] == label and lines > 0 and len(rows) == 2 * lines + 1
    peak = -1
    if valid:
        for index, row in enumerate(rows):
            if index == 2 * lines:
                fields = {"ended", "bytes at most", "more"}
            elif index % 2 == 0:
                fields = {"line", "sent", "bytes", "calls"}
            else:
                fields = {"line", "nanoseconds", "bytes", "own"}
            if row.keys() != fields:
                valid = False
                break
            for name, value in row.items():
                if name == "calls":
                    valid = value is True or value is False
                elif value == str(value) or str(value)[0] not in "0123456789":
                    valid = False
                else:
                    valid = digest(value) == digest(int(value)) and value <= 9223372036854775807
                if not valid:
                    break
            if not valid:
                break
            if index == 2 * lines:
                valid = row["ended"] == 0 and row["more"] == 0
            elif row["line"] != index // 2 + 1:
                valid = False
                break
            elif index % 2 == 1:
                peak = max(peak, row["nanoseconds"])

    slots = work["slots"].copy()
    slots[label] = {"key": key, "peak": peak if valid else -1, "valid": valid}
    todo = work["todo"][1:]
    return {"work": {"slots": slots, "todo": todo}, "measured": label, "go": "more" if todo else "sum"}
