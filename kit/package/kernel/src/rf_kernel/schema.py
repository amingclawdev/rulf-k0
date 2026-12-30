""

from collections.abc import Mapping

FORMAT = "rf-kernel/1"

PROTOCOL_FIELDS = ("format", "kind", "id", "version", "name", "meaning",
                   "protocols", "processes", "rules", "public")
PROCESS_FILE_FIELDS = ("format", "kind", "definition", "steps")
RULE_FILE_FIELDS = ("format", "kind", "definition")





PROCESS_DEFINITION = (
    "id", "version", "name", "meaning", "description", "wrapper",
    "inputs", "outputs", "exits", "failure_exits", "child_failure", "entry",
    "exports", "output_sources", "routes", "slot", "reads", "handles",
    "basis", "why", "owner", "assembly_only", "back", "front",
    "records", "redo", "guidance", "gate_policy", "restart_policy",
    "advisory_scope", "reuse", "iteration", "operation", "members")


PUBLICATION_REVIEW = ("gate_policy", "publication_review")
STEP_DEFINITION = (
    "id", "version", "name", "meaning", "role", "rule", "call", "expansion",
    "inputs", "outputs", "sources", "input_source", "input_sources",
    "access", "access_note", "requirements", "requirement_source", "basis",
    "effect", "before", "after", "instructions", "execution", "projection",
    "reads", "parallel", "members", "refusal_limit")



PARALLEL = "parallel"
RULE_DEFINITION = (
    "id", "version", "name", "meaning", "text", "group", "inputs", "outputs",
    "access", "basis", "owner", "primitive", "governs", "members")

DEFINITION_FIELDS = {"process": PROCESS_DEFINITION, "step": STEP_DEFINITION,
                     "rule": RULE_DEFINITION}

PORT_FIELDS = ("name", "type", "meaning", "optional_when", "required")
ROUTE_FIELDS = ("from", "to", "value")
GATE_FIELDS = ("wrapper", "process")
TEXT_OBJECT_FIELDS = ("text", "refs")




_COMMON = (
    ("name",), ("meaning",),
    ("inputs", "[]", "meaning"), ("inputs", "[]", "optional_when"),
    ("outputs", "[]", "meaning"), ("outputs", "[]", "optional_when"),
    ("basis", "material", "[]"),
)
TEXT_POSITIONS = {
    "process": _COMMON + (
        ("description",), ("why",), ("records",), ("redo",), ("iteration",),
        ("operation",), ("exports", "*"), ("output_sources", "*"),
        ("slot", "meaning"), ("reads", "[]", "meaning"),
        ("handles", "[]", "note"), ("advisory_scope", "meaning"),
        ("gate_policy", "meaning"), ("restart_policy", "meaning"),
        ("guidance", "decomposition"), ("guidance", "flow"),
        ("guidance", "interface"), ("guidance", "merge"),
        ("guidance", "semantics"),
        ("reuse", "guard"), ("reuse", "input"), ("reuse", "meaning"),
        ("reuse", "output"), ("members", "[]", "meaning")),
    "step": _COMMON + (
        ("sources", "*"), ("access", "note"), ("access", "items", "[]", "data"),
        ("access", "items", "[]", "where"), ("access_note",),
        ("requirement_source",), ("requirements", "[]", "governs", "sentence"),
        ("projection", "[]", "from"), ("projection", "[]", "meaning"),
        ("projection", "[]", "mapping"), ("reads", "[]", "meaning"),
        ("reads", "[]", "source"), ("execution", "assembly_request_item"),
        ("instructions",), ("input_source",)),
    "rule": _COMMON + (
        ("text",), ("members", "[]", "meaning")),
    "protocol": (("name",), ("meaning",)),
}


INTERFACE_FIELDS = ("inputs", "outputs", "exits", "failure_exits", "child_failure",
                    "routes", "entry", "input_sources", "sources",
                    "output_sources", "exports", "slot")


def is_text(value):
    if isinstance(value, str):
        return True
    return (isinstance(value, Mapping) and isinstance(value.get("text"), str)
            and set(value) <= set(TEXT_OBJECT_FIELDS)
            and isinstance(value.get("refs", []), (list, tuple))
            and all(isinstance(r, str) for r in value.get("refs", [])))


def text_string(value):
    return value if isinstance(value, str) else value["text"]


def text_positions(kind, data):
    """Yield (path tuple, value) for every text present at a text position.

    A value at a text position that is not a text (e.g. {"ref": ...} under
    `sources`) is not a text and is not yielded."""
    for pattern in TEXT_POSITIONS[kind]:
        for path, value in _match(data, pattern, ()):
            if is_text(value):
                yield path, value


def _match(value, pattern, path):
    if not pattern:
        yield path, value
        return
    head, rest = pattern[0], pattern[1:]
    if head == "[]":
        if isinstance(value, (list, tuple)):
            for i, item in enumerate(value):
                yield from _match(item, rest, path + (i,))
    elif head == "*":
        if isinstance(value, Mapping):
            for k in value:
                yield from _match(value[k], rest, path + (k,))
    elif isinstance(value, Mapping) and head in value:
        yield from _match(value[head], rest, path + (head,))


def text_paths(kind, data):
    return {p for p, _ in text_positions(kind, data)}




ROUTE_START, ROUTE_END, ROUTE_SLOT, EXIT_PREFIX = "start", "end", "wrapped_slot", "exit:"
RESERVED_STEP_IDS = (ROUTE_START, ROUTE_END, ROUTE_SLOT)
