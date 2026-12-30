""




import sys
from pathlib import Path

from . import _loader, values
from .canonical import file_digest

LANGUAGE = "host native"
SOURCE = Path(_loader.path)
LOADED = getattr(values, "_source_digest", None)
BINDINGS = _loader.bindings
RESTART = "restart the host"


def source_digest():
    # reload() reuses the module dictionary, including _source_digest.
    # Check all four functions together: they can call one another.
    if (sys.modules.get(_loader.name) is not values or values is not _loader.module
            or getattr(values.__spec__, "loader", None) is not _loader
            or any(getattr(values, fn.__name__, None) is not fn for fn in BINDINGS.values())):
        return None
    try:
        return file_digest(SOURCE)
    except OSError:
        return None


def current(rule, method):
    """Check both the function and source file. Several bindings share one file."""
    fn = BINDINGS.get(rule)
    return (fn is not None and method["entry"] == f"{fn.__module__}.{fn.__name__}"
            and LOADED is not None and method["digest"] == LOADED == source_digest())
