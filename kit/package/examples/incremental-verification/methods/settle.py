def run(inputs, materials):
    bank = inputs["bank"].copy()
    bank["round"] += 1
    report = inputs["report"]
    accepted = (
        inputs["vote"] == "adopt"
        and 1 <= bank["round"] <= inputs["rounds"] <= 9223372036854775807
        and inputs["ticket"] == digest(report)
        and report["passed"] is True
        and digest(report["round"]) == digest(bank["round"])
        and digest(report["base"]) == digest(bank["accepted"])
    )
    if accepted:
        bank["accepted"] = bank["round"]
        bank["slots"] = inputs["work"]["slots"]
    go = "again" if bank["round"] < inputs["rounds"] else "done"
    return {"bank": bank, "accepted": accepted, "go": go}
