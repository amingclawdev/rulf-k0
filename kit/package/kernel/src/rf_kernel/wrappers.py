""
import re

ACTOR = re.compile(r"(agent|person):[^\s\x00-\x1f\x7f-\x9f]{1,200}\Z")

WRAPPERS = {"independent_review": ("agent", ("accept", "return")),
            "supervision": ("agent", ("accept", "return", "stop")),
            "person_review": ("person", ("accept", "return"))}
