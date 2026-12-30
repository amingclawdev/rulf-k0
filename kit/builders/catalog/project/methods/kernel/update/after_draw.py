def run(inputs, materials):
    if inputs["exit"] == "expanded" or inputs["exit"] == "unchanged":
        return {"next": "go"}
    return {"next": "stop"}
