""









from .canonical import canonical_bytes

_TYPES = {"text": str, "integer": int, "boolean": bool, "record": dict, "list": list}


def choose_route(routes, position, supplied):
    """Return the one outgoing route whose condition holds, even for one edge."""
    if type(routes) is not list or type(supplied) is not dict:
        raise ValueError("Expected a route list and an output object")
    matches = []
    for route in routes:
        if type(route) is not dict or route.keys() - {"from", "to", "value"}:
            raise ValueError("Invalid route declaration")
        if any(type(route.get(k)) is not str or not route[k] for k in ("from", "to")):
            raise ValueError("Route endpoints must be nonempty strings")
        if "value" in route:
            condition = route["value"]
            if type(condition) is not str:
                raise ValueError("Invalid route condition")
            field, _, member = condition.rpartition(".")
            if not field or not member:
                raise ValueError("Expected a field.member route condition")
            if supplied.get(field) != member:
                continue
        if route["from"] == position:
            matches.append(route)
    if len(matches) != 1:
        raise ValueError(f"No unique route from {position!r} ({len(matches)} matches)")
    return matches[0]


def check_output(declarations, values) -> None:
    """Check the supplied names and their actual JSON types against the interface."""
    if type(declarations) is not list or type(values) is not dict:
        raise ValueError("Expected a declaration list and an output object")
    canonical_bytes(values)
    declared = set()
    for item in declarations:
        if type(item) is not dict or item.keys() - {"name", "type", "required", "meaning",
                                                    "optional_when"}:
            raise ValueError("Invalid output declaration")
        name, typ = item.get("name"), item.get("type")
        required = item.get("required", True)
        if type(name) is not str or not name or name in declared:
            raise ValueError("Output names must be unique nonempty strings")
        declared.add(name)
        if type(typ) is not str or not typ or type(required) is not bool:
            raise ValueError(f"Invalid declaration for {name!r}")
        if name not in values:
            if required:
                raise ValueError(f"Required output {name!r} is missing")
        elif typ in _TYPES and type(values[name]) is not _TYPES[typ]:
            raise ValueError(f"Expected {typ} for output {name!r}")
    if values.keys() - declared:
        raise ValueError(f"Undeclared outputs {sorted(values.keys() - declared)!r}")
