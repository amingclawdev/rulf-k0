def run(inputs, materials):
    if inputs["exit"] == "written" or inputs["exit"] == "grown":
        return {"next": "go"}
    return {"next": "stop"}
