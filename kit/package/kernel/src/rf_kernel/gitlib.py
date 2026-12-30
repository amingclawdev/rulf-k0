""








import hashlib
import os
import re
import subprocess
import zlib
from datetime import datetime
from tempfile import NamedTemporaryFile

MAIN = "refs/heads/main"
EMPTY_TREE_DATA = b""
NAME = re.compile(r"[0-9a-f]{64}")


class ObjectError(ValueError):
    """A named object is absent or has invalid source bytes."""


def verify_raw(oid, raw, kind=None):
    """Check the Git name, type and exact header of one object."""
    if raw is None:
        raise ObjectError(f"absent_name {oid}")
    if not isinstance(raw, bytes) or hashlib.sha256(raw).hexdigest() != oid:
        raise ObjectError(f"wrong_hash {oid}")
    header, sep, payload = raw.partition(b"\0")
    held_kind, _, _ = header.partition(b" ")
    if (not sep or held_kind not in (b"blob", b"tree", b"commit")
            or header != held_kind + b" " + str(len(payload)).encode()
            or (kind is not None and held_kind != kind.encode())):
        raise ObjectError(f"wrong_kind_or_header {oid} (expected {kind or 'Git object'})")
    return payload


def links(oid, raw, kind):
    data = verify_raw(oid, raw, kind)
    if kind == "blob":
        return ()
    try:
        if kind == "tree":
            entries = parse_tree(raw)
            if tree_data(entries) != data or any(
                    mode not in (b"40000", b"100644") or not NAME.fullmatch(child)
                    for mode, child in entries.values()):
                raise ValueError("invalid tree entries")
            return tuple((child, "tree" if mode == b"40000" else "blob")
                         for mode, child in entries.values())
        header, sep, _ = data.partition(b"\n\n")
        if not sep:
            raise ValueError("missing commit header")
        first, *rest = header.split(b"\n")
        if not first.startswith(b"tree "):
            raise ValueError("missing commit tree")
        children = [(first[5:].decode("ascii"), "tree")]
        children.extend((line[7:].decode("ascii"), "commit")
                        for line in rest if line.startswith(b"parent "))
        if any(not NAME.fullmatch(child) for child, _ in children):
            raise ValueError("invalid commit link")
        return tuple(children)
    except ValueError as exc:
        raise ObjectError(f"invalid_{kind} {oid}: {exc}") from None


def branch_ref(task):
    return f"refs/heads/task/{task}"


def object_id(kind, data):
    raw = f"{kind} {len(data)}\0".encode() + data
    return hashlib.sha256(raw).hexdigest(), raw


def put(objects, kind, data):
    oid, raw = object_id(kind, data)
    objects[oid] = raw
    return oid


def tree_data(entries):
    """entries: {name: (mode, oid)} with mode b"40000" or b"100644"."""
    out = {}
    for name, (mode, oid) in entries.items():
        key = name.encode() + (b"/" if mode == b"40000" else b"")
        out[key] = mode + b" " + name.encode() + b"\0" + bytes.fromhex(oid)
    return b"".join(out[k] for k in sorted(out))


def parse_tree(raw):
    """raw object bytes of a tree -> {name: (mode, oid)}."""
    header, data = raw.split(b"\0", 1)
    if not header.startswith(b"tree "):
        raise ValueError("Not a tree object")
    out, i = {}, 0
    while i < len(data):
        sp = data.index(b" ", i)
        nul = data.index(b"\0", sp)
        mode, name = data[i:sp], data[sp + 1:nul].decode()
        out[name] = (mode, data[nul + 1:nul + 33].hex())
        i = nul + 33
    return out


def content(raw):
    return raw.split(b"\0", 1)[1]


def commit_data(tree, parent, seconds, message):
    identity = f"RF-KERNEL <rf-kernel@local.invalid> {seconds} +0000"
    ancestry = f"parent {parent}\n" if parent else ""
    return (f"tree {tree}\n{ancestry}author {identity}\ncommitter {identity}\n\n"
            f"{message}\n").encode()


def commit_tree(raw):
    text = content(raw).decode()
    if not text.startswith("tree "):
        raise ValueError("Not a commit object")
    return text[5:5 + 64]


def seconds(at):
    return int(datetime.fromisoformat(at).timestamp())


def _git(repo, *args, data=None):
    env = dict(PATH=os.environ.get("PATH", ""), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull,
               GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")
    run = subprocess.run(["git", "--git-dir=.", "-c", "core.hooksPath=/dev/null", *args],
                         cwd=repo, env=env, input=data, capture_output=True)
    if run.returncode:
        raise ValueError(f"Git {args[0]} failed: {run.stderr.decode(errors='replace').strip()}")
    return run.stdout


class LooseObjectError(ValueError):
    """A loose file exists at the object name with invalid compressed bytes."""


def read_loose(path):
    try:
        encoded = path.read_bytes()
    except FileNotFoundError:
        return None
    try:
        decoder = zlib.decompressobj()
        raw = decoder.decompress(encoded)
        if decoder.eof and not decoder.unused_data:
            return raw
    except zlib.error:
        pass
    raise LooseObjectError(f"Invalid loose object {path.parent.name}{path.name}")


def install(repo, objects, *, replace_damaged=False):
    for oid, raw in objects.items():
        if not NAME.fullmatch(oid):
            raise ValueError(f"invalid_name {oid!r}")
        folder = repo / "objects" / oid[:2]
        folder.mkdir(exist_ok=True)
        path = folder / oid[2:]
        if replace_damaged:
            try:
                if read_loose(path) == raw:
                    continue
            except LooseObjectError:
                pass
        elif path.exists():
            continue
        with NamedTemporaryFile(dir=folder, delete=False) as out:
            try:
                out.write(zlib.compress(raw))
                out.flush()
                os.fsync(out.fileno())
            except BaseException:
                os.unlink(out.name)
                raise
        try:
            os.replace(out.name, path)
        except BaseException:
            os.unlink(out.name)
            raise


def references(repo, *, symbolic=False):
    ""

    refs, sym = {}, []
    for line in _git(repo, "for-each-ref",
                     "--format=%(objectname) %(refname) %(symref)").decode().splitlines():
        oid, name, *target = line.split()
        refs[name] = oid
        if target:
            sym.append(name)
    return (refs, sym) if symbolic else refs


def all_object_ids(repo):
    out = _git(repo, "cat-file", "--batch-all-objects", "--batch-check=%(objectname)")
    return set(out.decode().split())


def _read_batch(repo, ids):
    result = {}
    raw = _git(repo, "cat-file", "--batch", data="".join(oid + "\n" for oid in ids).encode())
    at = 0
    for oid in ids:
        end = raw.index(b"\n", at)
        fields = raw[at:end].split(b" ")
        at = end + 1
        if fields[0] != oid.encode():
            raise ValueError(f"Unexpected Git object response for {oid}")
        if fields[1:] == [b"missing"]:
            result[oid] = None
            continue
        if len(fields) != 3 or not fields[2].isdigit():
            raise ValueError(f"Unexpected Git object response for {oid}")
        size = int(fields[2])
        if raw[at + size:at + size + 1] != b"\n":
            raise ValueError(f"Incomplete Git object response for {oid}")
        result[oid] = b" ".join(fields[1:]) + b"\0" + raw[at:at + size]
        at += size + 1
    if at != len(raw):
        raise ValueError("Unexpected trailing Git object data")
    return result


def read_exported(repo, names, batch=2000):
    """Raw bytes, loose membership, damage and retrieval errors."""
    objects, damaged, errors, packed = {}, {}, {}, []
    for oid in sorted(names):
        try:
            raw = read_loose(repo / "objects" / oid[:2] / oid[2:])
            if raw is None:
                packed.append(oid)
            else:
                objects[oid] = raw
        except LooseObjectError as exc:
            damaged[oid] = str(exc)
        except OSError as exc:
            errors[oid] = str(exc)

    loose = set(objects) | damaged.keys()

    def read(part):
        try:
            objects.update(_read_batch(repo, part))
        except OSError as exc:
            errors.update(dict.fromkeys(part, str(exc)))
        except ValueError as exc:
            if len(part) == 1:
                errors[part[0]] = str(exc)
            else:
                # A failed batch must not hide other independently readable objects.
                mid = len(part) // 2
                read(part[:mid])
                read(part[mid:])

    for start in range(0, len(packed), batch):
        read(packed[start:start + batch])
    return objects, loose, damaged, errors


def repository_checks(repo):
    ""

    out = []
    if _git(repo, "rev-parse", "--is-bare-repository", "--show-object-format") != b"true\nsha256\n":
        out.append("git repository is not bare SHA-256")
    if (repo / "objects" / "info" / "alternates").exists():
        out.append("git repository borrows objects (alternates)")
    return out


def head(repo):
    try:
        return _git(repo, "symbolic-ref", "--no-recurse", "HEAD").decode().strip()
    except ValueError:
        return None


def temporary_files(repo):
    ""

    out = []
    objects = repo / "objects"
    for folder in objects.iterdir() if objects.is_dir() else ():
        if folder.is_dir() and len(folder.name) == 2:
            out.extend(str(p.relative_to(repo)) for p in folder.iterdir()
                       if len(p.name) != 62)
    return sorted(out)


def compare(repo, objects, batch=2000):
    """The repository holds exactly these bytes for these ids; read in
    batches, so only one batch of repository bytes is held at a time."""
    ids = list(objects)
    for i in range(0, len(ids), batch):
        part = ids[i:i + batch]
        actual = _git(repo, "cat-file", "--batch", data="".join(o + "\n" for o in part).encode())
        expected = bytearray()
        for oid in part:
            header, data = objects[oid].split(b"\0", 1)
            expected.extend(oid.encode() + b" " + header + b"\n" + data + b"\n")
        if actual != expected:
            raise ValueError("Git objects differ from the event history")
