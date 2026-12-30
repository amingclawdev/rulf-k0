def run(inputs, materials):
    report = inputs["meta"].copy()
    work = inputs["work"]
    slots = work["slots"]
    expected = {}
    invalid = []
    late = []
    for label in inputs["ids"]:
        if label != str(label):
            invalid.append(label)
            continue
        expected[label] = True
        if label not in slots or slots[label]["valid"] is not True:
            invalid.append(label)
        elif slots[label]["peak"] > report["limit"]:
            late.append(label)
    report["invalid"] = invalid
    report["late"] = late
    report["passed"] = (
        report["ok"] is True and not invalid and not late
        and not work["todo"] and slots.keys() == expected.keys()
    )
    return {"report": report}
