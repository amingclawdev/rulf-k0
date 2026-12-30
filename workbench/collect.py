"""Export one fresh Studio installation. Run with python3 -IBS inside Studio."""

import hashlib
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path


BUILDERS = Path("/opt/builders")
PACKAGE = Path("/opt/rulf")
# Pin the two manifests in kit/Dockerfile before importing either source tree.
ASSETS = "e886c0ea78ce2f906d4346d77f2a9708bd3e55792a8d7c1469e3d3b58009d948"
KERNEL = "eb8cd17a7a0278ad0535a7825502c7c01bdeb5ebc8b4d79c209529457b398fb3"


def check(ok, label):
    if not ok:
        raise ValueError(f"Evidence mismatch: {label}")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check_manifest(card, expected):
    check(not card.is_symlink() and sha(card.read_bytes()) == expected, card.name)
    lines = card.read_text(encoding="utf-8").splitlines()
    wanted = {name: digest for digest, name in (line.split("  ", 1) for line in lines)}
    found = {}
    for file in card.parent.rglob("*"):
        check(not file.is_symlink(), card.name)
        if file.is_file() and file != card:
            found[file.relative_to(card.parent).as_posix()] = sha(file.read_bytes())
    check(len(lines) == len(wanted) and found == wanted, card.name)


def attachments(kernel, project, tree, load):
    """Only return source bytes that match both the project and the K0 artifact."""
    def read(ref):
        blob = (project / ref["location"]).read_bytes()
        row = kernel.db.execute("SELECT content FROM artifact WHERE digest=?",
                                (ref["digest"],)).fetchone()
        check(sha(blob) == ref["digest"] and row and row[0].encode() == blob, ref["location"])
        return row[0]

    items = {}
    for item in load((project / "index.json").read_bytes())["entries"]:
        path = item.get("rule") or item["process"]
        check(path not in items, path)
        if "rule" in item:
            check(item["interface_digest"] == tree.rules[path].interface_digest, path)
        else:
            check(item["subtree_digest"] == tree.subtree[path], path)
        cases = load(read(item["cases"]))["cases"]
        check(cases and len({c["id"] for c in cases}) == len(cases), path)
        method = read(item["method"]) if "method" in item else None
        items[path] = dict(method=method, cases=cases, method_digest=item.get("method", {}).get("digest"),
                           cases_digest=item["cases"]["digest"])
    return items


def evidence(kernel, tree, report, items, load):
    """Read counted records after publication, including each rule-bound step."""
    bindings = {p: step.data["rule"] for p, step in tree.steps.items() if "rule" in step.data}
    check(set(report["verified"]) == set(items) | set(bindings), "verification targets")
    records = {}
    events = kernel.db.execute(
        "SELECT seq, body FROM event WHERE kind='verification_recorded' ORDER BY seq")
    for seq, text in events:
        event = load(text)
        path = event["path"]
        check(path in report["verified"] and path not in records, path)
        status = kernel.verification(None, path)
        record = status["record"]
        node = tree.node(path)
        check(status["counts"] is True and status["record_seq"] == seq and record
              and record["path"] == path and record["member"] == node.digest
              and record["passed"] is True and all(event.get(k) == v for k, v in record.items()), path)
        owner = bindings.get(path, path)
        item = items[owner]
        check(record["cases"] == item["cases_digest"]
              and record.get("method") == item["method_digest"], path)
        if path in bindings:
            check(record["rule"] == owner and record["rule_member"] == tree.rules[owner].digest, path)
        else:
            check(status["cases"] == record["cases"]
                  and (status["method"] or {}).get("digest") == record.get("method"), path)
        if path in tree.processes:
            steps = {s: tree.steps[s].digest for s in node.steps}
            used = {s: dict(rule=r, rule_member=tree.rules[r].digest,
                            method=items[r]["method_digest"], cases=items[r]["cases_digest"])
                    for s, r in bindings.items() if s in steps}
            calls = {tree.steps[s].data.get("call") for s in steps} - {None, path}
            check(record["steps"] == steps and record["system_steps"] == used
                  and record.get("calls", []) == sorted(calls), path)
        results = [dict(id=r["case"], passed=r["passed"]) for r in record["results"]]
        check([r["id"] for r in results] == [c["id"] for c in item["cases"]]
              and all(r["passed"] is True for r in results)
              and len(results) == report["verified"][path], path)
        records[path] = dict(state=status["state"], counts=status["counts"], record_seq=seq,
                             digest=record["member"], interface_digest=node.interface_digest,
                             method_digest=record.get("method"), cases_digest=record["cases"],
                             results=results)
    check(records.keys() == report["verified"].keys()
          and sum(len(r["results"]) for r in records.values()) == report["cases"], "result totals")
    return records


def loses_number_type(value, decimal):
    """ECMAScript Number cannot display all distinctions used by K0 cases."""
    if isinstance(value, dict):
        return any(loses_number_type(x, decimal) for x in value.values())
    if isinstance(value, list):
        return any(loses_number_type(x, decimal) for x in value)
    return isinstance(value, (decimal, float)) or (isinstance(value, int) and abs(value) >= 2**53)


def collect():
    check_manifest(BUILDERS / "manifest.sha256", ASSETS)
    check_manifest(PACKAGE / "SHA256SUMS", KERNEL)
    sys.path.insert(0, str(BUILDERS / "host"))
    import install
    from rf_kernel import appointments, canonical, library

    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        work = Path(tmp)
        kernel, report = install.prepare(work)
        with kernel:
            print("Checking published declarations, attachments and verification records.", flush=True)
            publication = kernel.published()
            check(report["manifest"] == ASSETS and report["publication"] == publication["commit_oid"],
                  "installation")
            files = library.files(kernel.db, publication["tree"])
            expected, tree = install.catalog()
            check(files == expected, "published files")
            items = attachments(kernel, work / "project", tree, canonical.loads)
            records = evidence(kernel, tree, report, items, canonical.loads)
            members = {}
            for path, data in files.items():
                original = install.CAT / "definitions" / path
                raw = original.read_bytes() if original.is_file() else None
                source = canonical.loads(data)
                item = items.get(path, {})
                members[path] = dict(
                    source=source, source_sha256=sha(data),
                    origin="generated" if raw is None else "catalog" if raw == data else "modified",
                    raw=canonical.loads(raw) if raw is not None and raw != data else None,
                    raw_sha256=sha(raw) if raw is not None else None,
                    method=item.get("method"), cases=item.get("cases", []),
                    numeric_text={c["id"]: canonical.text(c, ensure_ascii=False, indent=2)
                                  for c in item.get("cases", []) if loses_number_type(c, canonical.Number)},
                    verification=records.get(path),
                    steps={s["id"]: records.get(path + "#" + s["id"]) for s in source.get("steps", [])})

            policies = appointments.policies(tree)
            presets = install.cfg.PRESETS
            check(report["snapshots"].keys() == presets.keys(), "presets")
            for path, key in report["snapshots"].items():
                check(kernel.snapshot(key)["entry"] == path, path)
            summary = {k: report[k] for k in ("manifest", "publication", "interpreter", "cases",
                                              "verified", "snapshots")}
            summary.update(package_manifest=KERNEL, verifiedCount=len(records))
            return install.encode(dict(format="rulf-builders/1", installation=summary,
                                       members=members, presets=presets,
                                       appointments={p: v["appointments"] for p, v in policies.items()}))


if __name__ == "__main__":
    # Keep installer progress off the data stream. Finish all checks and cleanup
    # before emitting anything, including the first byte of the JSON object.
    with redirect_stdout(sys.stderr):
        output = collect()
    sys.stdout.buffer.write(output + b"\n")
