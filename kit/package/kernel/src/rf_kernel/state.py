""







VERIFIED = "Verified"


def protocol_state(tree, protocol_path, states=None):
    ""

    states = states or {}
    p = tree.protocols[protocol_path]
    out = {"protocol": protocol_path, "version": p.data.get("version"),
           "processes": {}, "steps": {}, "rules": {}, "protocols": {}}
    for member in p.members:
        if member in tree.processes:
            out["processes"][member] = states.get(member)
            for addr in tree.processes[member].steps:
                out["steps"][addr] = states.get(addr)
        elif member in tree.rules:
            out["rules"][member] = states.get(member)
        elif member in tree.protocols:
            out["protocols"][member] = protocol_state(tree, member, states)
    out["process_count"] = (len(out["processes"])
                            + sum(s["process_count"] for s in out["protocols"].values()))


    out["all_processes_verified"] = (
        out["process_count"] > 0
        and all(s == VERIFIED for s in out["processes"].values())
        and all(sub["all_processes_verified"] or sub["process_count"] == 0
                for sub in out["protocols"].values()))
    return out
