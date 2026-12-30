""





import ast
import builtins
from pathlib import Path
import platform
import re
import resource
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile

if __name__ == "__main__":
    # -I -S excludes both the working directory and the package source.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rf_kernel.canonical import (  # noqa: E402
    MAX_DEPTH, NotHeld, NumberTooLong, canonical_bytes, check_depth, digest, held, loads)

INTERPRETER = platform.python_implementation() + " " + platform.python_version()
LIMIT = 2 ** 20
SOURCE_LIMIT = 65536      # bytes of a method's source
BUILTINS = "abs all any bool dict enumerate int len list max min range reversed sorted str sum zip"
FUNCTIONS = {k: getattr(builtins, k) for k in BUILTINS.split()}
FUNCTIONS.update(digest=digest)
ATTRS = {"get", "items", "keys", "values", "append", "extend", "copy", "startswith",
         "endswith", "split", "join", "replace", "strip", "update", "pop"}
ALLOWED = (
    ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.Assign, ast.AugAssign,
    ast.If, ast.IfExp, ast.For, ast.While, ast.Break, ast.Continue, ast.Pass, ast.Expr,
    ast.Call, ast.Attribute, ast.Name, ast.Load, ast.Store, ast.Subscript, ast.Slice,
    ast.Constant, ast.List, ast.Dict, ast.Tuple, ast.Set, ast.Compare, ast.BoolOp, ast.BinOp,
    ast.UnaryOp, ast.And, ast.Or, ast.Not, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt,
    ast.GtE, ast.In, ast.NotIn, ast.Is, ast.IsNot, ast.Add, ast.Sub, ast.Mult, ast.FloorDiv,
    ast.Mod, ast.USub,
)


class MethodFault(str):
    """Why a method cannot be built or run, when the method is at fault and not what builds it."""


def check(source):
    if (type(source) is not str or len(source.encode()) > SOURCE_LIMIT or "\r" in source
            or not source.endswith("\n") or source.endswith("\n\n")
            or re.search(r"(?m)^\s*#.*coding[:=]", source)):
        raise ValueError("Invalid method source")
    try:
        tree = ast.parse(source, "method.py")
        code = compile(tree, "method.py", "exec")
    except (SyntaxError, RecursionError) as exc:
        raise ValueError("Invalid method syntax") from exc
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        raise ValueError("Expected one run function")
    fn = tree.body[0]
    args = fn.args
    if (fn.name != "run" or fn.decorator_list or fn.returns or getattr(fn, "type_params", [])
            or [a.arg for a in args.args] != ["inputs", "materials"] or any(a.annotation for a in args.args)
            or args.posonlyargs or args.defaults or args.vararg or args.kwarg or args.kwonlyargs):
        raise ValueError("Expected run(inputs, materials)")
    local = {"inputs", "materials"}
    for node in ast.walk(tree):
        if type(node) not in ALLOWED or isinstance(node, ast.FunctionDef) and node is not fn:
            raise ValueError(f"Forbidden method syntax: {type(node).__name__}")
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            if node.id.startswith("_") or node.id in FUNCTIONS:
                raise ValueError("Forbidden method assignment")
            local.add(node.id)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id not in local and node.id not in FUNCTIONS:
            raise ValueError(f"Forbidden method name: {node.id}")
        if isinstance(node, ast.Attribute) and (node.attr not in ATTRS or not isinstance(node.ctx, ast.Load)):
            raise ValueError(f"Forbidden method attribute: {node.attr}")
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Attribute) or
                isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS):
            raise ValueError("Forbidden indirect method call")
    return code


TIMEOUT = 5


def run(source, inputs, materials, *, timeout=None):
    timeout = TIMEOUT if timeout is None else timeout
    data = canonical_bytes(dict(source=source, inputs=inputs, materials=materials))
    if len(data) > 16 * LIMIT:
        return {"failure": "input limit"}
    with TemporaryDirectory() as cwd, TemporaryFile() as out:
        try:
            child = subprocess.run([sys.executable, "-I", "-B", "-S", str(Path(__file__).resolve())],
                                   input=data, stdout=out, stderr=subprocess.DEVNULL,
                                   cwd=cwd, env={}, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"failure": "timeout"}
        if child.returncode:
            return {"failure": "worker failed"}
        out.seek(0)
        try:
            result = loads(out.read(LIMIT + 1))
        except ValueError:
            return {"failure": "invalid worker output"}
        if not isinstance(result, dict) or set(result) not in (
                {"interpreter", "failure"}, {"interpreter", "outputs"}):
            return {"failure": "invalid worker output"}
        if result.pop("interpreter") != INTERPRETER:
            raise ValueError("Wrong method interpreter")
        if "outputs" in result:
            try:
                check_depth(result["outputs"], MAX_DEPTH)
            except ValueError:
                return {"failure": f"outputs nested deeper than {MAX_DEPTH} levels"}
        return result


def worker():
    resource.setrlimit(resource.RLIMIT_FSIZE, (LIMIT, LIMIT))
    namespace = dict(__builtins__=FUNCTIONS)
    try:
        packet = loads(sys.stdin.buffer.read(), decimal=held)
        exec(check(packet["source"]), namespace)
        value = namespace["run"](packet["inputs"], packet["materials"])
        if type(value) is not dict:
            raise ValueError("Expected output object")
        result = canonical_bytes(dict(interpreter=INTERPRETER, outputs=value))
        if len(result) > LIMIT:
            result = canonical_bytes(dict(interpreter=INTERPRETER, failure="output limit"))
    except (NotHeld, NumberTooLong) as exc:
        result = canonical_bytes(dict(interpreter=INTERPRETER, failure=str(exc).partition(":")[0]))
    except Exception as exc:
        result = canonical_bytes(dict(interpreter=INTERPRETER, failure=type(exc).__name__))
    sys.stdout.buffer.write(result)


if __name__ == "__main__":
    worker()
