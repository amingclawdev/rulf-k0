"""Reproduce the Studio ZIP from a clean extraction."""
import hashlib
import io
from pathlib import Path
from tempfile import NamedTemporaryFile
import zipfile

BUILD = Path(__file__).resolve().parent
NAME = "rulf-k0-dp1-studio"
KERNEL_MANIFEST = "eb8cd17a7a0278ad0535a7825502c7c01bdeb5ebc8b4d79c209529457b398fb3"
DATE = (2026, 12, 30, 0, 0, 0)
EXECUTABLE = {"rulf", "package/rulf"}
def digest(data):
    return hashlib.sha256(data).hexdigest()


def manifest(files):
    return "".join(f"{digest(files[p])}  {p}\n" for p in sorted(files)).encode()


def files_at(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"Expected a source directory at {root}")
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if "__pycache__" in rel.parts or path.name == ".DS_Store" or path.suffix == ".pyc":
            continue
        if path.is_symlink() or any(c in rel.as_posix() for c in "\r\n\\"):
            raise ValueError(f"Unexpected path {path}")
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError(f"Expected a regular file at {path}")
        yield rel.as_posix(), path


def read_tree(root):
    return {name: path.read_bytes() for name, path in files_at(root)}


def verify(files):
    for prefix, index in (("", "SHA256SUMS"), ("package/", "SHA256SUMS"),
                          ("builders/", "manifest.sha256")):
        group = {k[len(prefix):]: v for k, v in files.items() if k.startswith(prefix)}
        if group.pop(index, None) != manifest(group):
            raise ValueError(f"File set differs from {prefix}{index}")
    if digest(files["package/SHA256SUMS"]) != KERNEL_MANIFEST:
        raise ValueError("The K0 preview version differs")


def mode(name):
    return 0o755 if name in EXECUTABLE else 0o644


def archive(files):
    out = io.BytesIO()
    # Stored members make the byte stream independent of the host zlib version.
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as z:
        for path in sorted(files):
            member = zipfile.ZipInfo(NAME + "/" + path, DATE)
            member.create_system = 3
            member.external_attr = (0o100000 | mode(path)) << 16
            z.writestr(member, files[path])
    with zipfile.ZipFile(out) as z:
        if (z.namelist() != [NAME + "/" + p for p in sorted(files)] or
                any(z.read(NAME + "/" + p) != v for p, v in files.items())):
            raise ValueError("Archive readback failed")
    return out.getvalue()


def write_output(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(data)
    Path(temp.name).replace(path)


def main():
    files = read_tree(BUILD)
    output = BUILD.parent / (NAME + ".rebuilt.zip")
    verify(files)
    payload = archive(files)
    line = digest(payload) + "  " + output.name + "\n"
    write_output(output, payload)
    write_output(output.with_suffix(".zip.sha256"), line.encode())
    print(line, end="")
    print(len(files), "files,", len(payload), "bytes")
    print(digest(files["SHA256SUMS"]), " SHA256SUMS")
    print(digest(files["builders/manifest.sha256"]), " builders/manifest.sha256")


if __name__ == "__main__":
    main()
