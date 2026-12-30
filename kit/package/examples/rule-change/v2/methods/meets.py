def run(inputs, materials):
    return {"passed": 0 <= inputs["elapsed_ms"] <= 3000}
