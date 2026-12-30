def run(inputs, materials):
    return {"passed": 0 <= inputs["elapsed_ms"] <= 5000}
