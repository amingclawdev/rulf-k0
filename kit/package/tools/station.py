"""Local demonstration host. K0 owns the stores, scheduling, cases and replay."""
import contextlib
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from rf_kernel import install_access, runner
from rf_kernel.kernel import Kernel
from rf_kernel.store import Event, FORMAT
from rf_kernel.loader import load_files

INSTALLER = "agent:installer"


def save(filename, obj):
    with Path(filename).open("x", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def artifact(folder, path, target):
    raw = path.read_bytes()
    dest = folder / target
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("xb") as f:
        f.write(raw)
    return {"location": target, "digest": digest(raw)}


def project(folder, root):
    """Build the local attachment index from a single example's exact bytes."""
    definitions = root / "definitions"
    files = {p.relative_to(definitions).as_posix(): p.read_bytes()
             for p in sorted(definitions.glob("*/*.json"))}
    tree = load_files(files, strict=True)
    require(files and not tree.errors, f"Invalid declarations: {tree.errors}")
    folder.mkdir()
    entries = {}
    for path in sorted((root / "cases").glob("*/*.json")):
        address = path.relative_to(root / "cases").as_posix()
        cases = artifact(folder, path, "cases/" + address)
        if address in tree.processes:
            entry = dict(process=address, subtree_digest=tree.subtree[address], cases=cases)
        else:
            name = path.name.removesuffix(".rule.json") + ".py"
            source = root / "methods" / name
            runner.check(source.read_text(encoding="utf-8"))
            method = artifact(folder, source, "methods/" + name)
            method.update(language="python", entry="run", interpreter=runner.INTERPRETER)
            entry = dict(rule=address, interface_digest=tree.rules[address].interface_digest,
                         method=method, cases=cases)
        entries[address] = entry
    save(folder / "index.json", dict(format=1, project="rulf-preview", entries=list(entries.values())))
    return files, tree, entries


class Station:
    """Each instance owns one new in-memory station, with no persisted credentials."""

    def __init__(self, folder):
        self.folder = folder
        self.kernel = None
        self.host = folder / "project"

    def close(self):
        if self.kernel is not None:
            self.kernel.close()

    def open(self):
        # The CLI owns the lifetime so the rule-change demo can inspect both versions.
        require(self.kernel is not None, "Seed this station first")
        return contextlib.nullcontext(self.kernel)

    def set_project(self, root):
        # Only the host index changes. New declarations still go through normal write/publish.
        target = self.folder / "next-project"
        _, _, entries = project(target, root)
        self.host.rename(self.folder / "previous-project")
        target.rename(self.host)
        return entries

    def start_task(self, k, process, inputs):
        requirement = {
            "requirement": f"Execute {process} with the supplied example inputs.",
            "acceptance": ["Report the actual exit and outputs.", "Require an exact event replay."],
            "cited_words": ["Local developer preview example"],
            "confirmation": {"words": "Synthetic fixture only. No authority outside this example.",
                             "at": datetime.now(timezone.utc).isoformat()}
        }
        return k.start(process=process, inputs=inputs, publication=k.published()["commit_oid"],
                       actor="person:owner", requirement=requirement).task

    def seed(self, root):
        require(self.kernel is None, "Cannot reuse an initialized station")
        files, tree, entries = project(self.host, root)
        k = self.kernel = Kernel(":memory:", host_dir=self.host, owner=True, permission_contracts=True)
        k.store.append(Event("bootstrap", "bootstrap", None, {"format": FORMAT}))
        packages = sorted({name.split("/")[0] for name in files})
        mandate = digest(json.dumps(["Synthetic local initial installation only",
                                     {p: digest(v) for p, v in files.items()}, entries],
                                    sort_keys=True).encode())
        def begin(label, publication):
            t = k.start(label, publication=publication, actor=INSTALLER).task
            seq, h = k.db.execute("SELECT seq, hash FROM event WHERE task_id=? AND kind='task_created'",
                                  (t,)).fetchone()
            return dict(id=t, created_seq=seq, hash=h)

        def authorize(act, targets, **intent):
            return install_access.permit(k, purpose="initial", mandate=mandate, task=task,
                                         actor=INSTALLER, act=act, targets=targets, intent=intent)

        def head():
            return k.candidate_head(task["id"])[0]

        def publish():
            intent = dict(head=head(), base=k.candidate_base(task["id"]))
            with authorize("publish", packages, **intent):
                k.publish(task["id"], actor=INSTALLER, **intent)

        task = begin("Install declarations", None)
        for addr, raw in files.items():
            h = head()
            with authorize("write", [addr], head=h, text=digest(raw), **{"for": None}):
                k.write(task["id"], addr, raw.decode("utf-8"), actor=INSTALLER, head=h)
        publish()
        task = begin("Attach methods and run cases", k.published()["commit_oid"])
        # These examples use only local bindings, with no nested process calls.
        nodes = sorted(p for p in entries if p in tree.rules)
        nodes.extend(p for p in sorted(tree.steps) if tree.steps[p].data.get("rule") in entries)
        nodes.extend(sorted(p for p in entries if p in tree.processes))
        for addr in nodes:
            if addr in entries:
                entry = entries[addr]
                h = head()
                with authorize("attach", [addr], head=h, cases=entry["cases"]["digest"],
                               method=entry.get("method", {}).get("digest")):
                    k.attach(task["id"], addr, actor=INSTALLER, head=h)
            h = head()
            with authorize("verify", [addr], head=h):
                k.verify(task["id"], addr, actor=INSTALLER, head=h)
            state = k.verification(task["id"], addr)
            require(state["counts"], f"Verification failed for {addr}: {state['reason']}")
        publish()
        states = {p: k.verification(None, p) for p in nodes}
        require(all(x["counts"] for x in states.values()), "Missing published verification")
        save(self.folder / "verification.json", states)
        return entries
