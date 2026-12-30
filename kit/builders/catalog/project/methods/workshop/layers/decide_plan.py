def run(inputs, materials):
    if len(inputs["findings"]) > 0:
        return {"decision": "refused"}
    if len(inputs["plan"]["writes"]) == 0:
        return {"decision": "unchanged"}
    return {"decision": "write"}
