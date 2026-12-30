def run(inputs, materials):
    n = inputs["rounds"]
    go = "start" if 1 <= n <= 9223372036854775807 else "invalid"
    return {"bank": {"round": 0, "accepted": 0, "slots": {}}, "go": go, "empty": {}, "negative": False}
