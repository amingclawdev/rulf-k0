""








import fcntl
import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from . import canonical

PROTOCOL = "rf-kernel-service/1"


class ServiceUnavailable(OSError):
    """No reply: the service could not be reached or closed the connection.
    `envelope` is the request to send again (same command_id)."""

    def __init__(self, message, envelope=None):
        super().__init__(message)
        self.envelope = envelope


class NoService(Exception):
    ""


class StaleService(NoService):
    ""


class WrongStore(NoService):
    ""


class Client:
    def __init__(self, url, *, actor, timeout=60.0):
        self.url = url.rstrip("/")
        self.actor = actor
        self.timeout = timeout

    @classmethod
    def for_store(cls, var_dir, *, actor, timeout=60.0):
        ""




        var = Path(var_dir).resolve()
        info = var / "service.json"
        try:
            data = json.loads(info.read_text())
        except FileNotFoundError:
            raise NoService(f"No service for {var}: {info} is absent") from None
        except ValueError:
            raise NoService(f"{info} is not a service file") from None
        port = data.get("port") if type(data) is dict else None
        if type(port) is not int or not 0 < port < 65536:
            raise NoService(f"{info} is not a service file (no usable port)")
        owner = var / "events.sqlite3.owner"
        try:
            f = owner.open("rb")
        except FileNotFoundError:
            raise StaleService(f"{info} names port {data.get('port')}, but {var} has no "
                               "owner lock") from None
        with f:
            try:        # a shared lock is had only when no service holds the store
                fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                fcntl.flock(f, fcntl.LOCK_UN)
                raise StaleService(f"{info} names port {data.get('port')} (pid "
                                   f"{data.get('pid')}), but no service owns {var}")
        c = cls(f"http://127.0.0.1:{port}", actor=actor, timeout=timeout)
        got = (c.read("tip").get("data") or {}).get("store")
        if got != str(var):
            raise WrongStore(f"The service on port {port} answers for {got}, not {var}")
        return c

    # -- the write entry -------------------------------------------------
    def envelope(self, kind, *, task_id=None, read=None, params=None, command_id=None):


        env = {"protocol": PROTOCOL, "kind": kind,
               "command_id": uuid.uuid4().hex if command_id is None else command_id,
               "actor": self.actor, "read": {} if read is None else read,
               "params": {} if params is None else params}
        if task_id is not None:
            env["task_id"] = task_id
        return env

    def send(self, envelope, *, retries=0, wait=0.2):
        """POST the envelope; on no reply, send the same envelope again up to
        `retries` times; then ServiceUnavailable (carrying the envelope)."""
        data = canonical.text(envelope, separators=(",", ":"), ensure_ascii=True).encode()
        for attempt in range(retries + 1):
            req = urllib.request.Request(self.url + "/command", data=data, method="POST",
                                         headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return canonical.loads(r.read())
            except urllib.error.HTTPError as exc:
                return canonical.loads(exc.read() or b"{}")
            except (urllib.error.URLError, ConnectionError, socket.timeout,
                    http_errors()) as exc:
                if attempt == retries:
                    raise ServiceUnavailable(f"No reply from {self.url}: {exc}", envelope)
                time.sleep(wait)

    def command(self, kind, **kw):
        return self.send(self.envelope(kind, **kw))

    def assemble(self, *, publication, process, parameters=None, series_id=None, name=None,
                 description=None, command_id=None):
        params = {"process": process}
        for field, value in (("parameters", parameters), ("series_id", series_id),
                             ("name", name), ("description", description)):
            if value is not None:
                params[field] = value
        return self.command("start", read={"publication": publication}, params={"assemble": params},
                            command_id=command_id)

    def update_series(self, series_id, *, publication, name=None, description=None, command_id=None):
        params = {"series_id": series_id}
        if name is not None:
            params["name"] = name
        if description is not None:
            params["description"] = description
        return self.command("start", read={"publication": publication}, params={"update_series": params},
                            command_id=command_id)

    def start(self, *, publication, label=None, process=None, inputs=None, wrappers=None,
              carrier=None, snapshot=None, parameters=None, requirement=None, command_id=None):
        ""







        params = {k: v for k, v in (("label", label), ("process", process), ("inputs", inputs),
                                    ("wrappers", wrappers), ("snapshot", snapshot),
                                    ("parameters", parameters), ("requirement", requirement))
                  if v is not None}
        read = {"publication": publication}
        if carrier is not None:
            read["carrier"] = carrier
        return self.command("start", read=read, params=params, command_id=command_id)

    def write(self, task_id, path, text, *, head, for_=None, command_id=None):
        params = {"path": path, "text": text}
        if for_ is not None:
            params["for"] = for_
        return self.command("write", task_id=task_id, read={"head": head},
                            params=params, command_id=command_id)

    def write_step(self, task_id, path, definition, *, head, before, for_=None,
                   command_id=None):
        params = {"path": path, "definition": definition}
        if for_ is not None:
            params["for"] = for_
        return self.command("write_step", task_id=task_id, read={"head": head, "before": before},
                            params=params, command_id=command_id)

    def publish(self, task_id, *, head, base, command_id=None):
        return self.command("publish", task_id=task_id, read={"head": head, "base": base},
                            command_id=command_id)

    def hand_back(self, task_id, checkpoint, outputs, *, command_id=None):
        return self.command("hand_back", task_id=task_id, read={"checkpoint": checkpoint},
                            params={"outputs": outputs}, command_id=command_id)

    def attach(self, task_id, path, *, head, command_id=None):
        return self.command("attach", task_id=task_id, read={"head": head},
                            params={"path": path}, command_id=command_id)

    def verify(self, task_id, path, *, head, command_id=None):
        return self.command("verify", task_id=task_id, read={"head": head},
                            params={"path": path}, command_id=command_id)

    def abandon(self, task_id, *, command_id=None):
        ""
        return self.command("abandon", task_id=task_id, command_id=command_id)

    def retry(self, task_id, failure, *, command_id=None):
        ""






        return self.command("retry", task_id=task_id, read={"failure": failure},
                            command_id=command_id)

    def rollback(self, target, *, tip, command_id=None):
        return self.command("rollback", read={"tip": tip}, params={"target": target},
                            command_id=command_id)

    # -- reads -----------------------------------------------------------
    def read(self, kind, **args):
        q = urllib.parse.urlencode(dict(args, kind=kind))
        try:
            with urllib.request.urlopen(f"{self.url}/read?{q}", timeout=self.timeout) as r:
                return canonical.loads(r.read())
        except urllib.error.HTTPError as exc:
            return canonical.loads(exc.read() or b"{}")
        except (urllib.error.URLError, ConnectionError, socket.timeout, http_errors()) as exc:
            raise ServiceUnavailable(f"No reply from {self.url}: {exc}")

    def certification(self, digest):
        ""
        return self.read("certification", digest=digest)

    def run_evidence(self, task_id):
        ""
        return self.read("run_evidence", task_id=task_id)

    def branches(self, task_id):
        ""


        return self.read("branches", task_id=task_id)

    def stats(self):
        with urllib.request.urlopen(f"{self.url}/stats", timeout=self.timeout) as r:
            return canonical.loads(r.read())

    # -- subscription ----------------------------------------------------
    def subscribe(self, last=None, *, timeout=None):
        ""





        headers = {} if last is None else {"Last-Event-ID": str(last)}
        req = urllib.request.Request(self.url + "/events", headers=headers)
        with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
            event, data = None, []
            for raw in r:
                if not raw.endswith(b"\n"):
                    break
                try:
                    line = raw.decode("utf-8").rstrip("\n")
                except UnicodeDecodeError:
                    break
                if line == "":
                    if data:
                        obj = canonical.loads("\n".join(data))
                        if event == "end":
                            yield {"end": obj.get("reason")}
                            return
                        yield obj
                    event, data = None, []
                elif line.startswith("data: "):
                    data.append(line[6:])
                elif line.startswith("event: "):
                    event = line[7:]


            raise ServiceUnavailable("The event stream closed without an end event; resume "
                                     "from the last batch end received")


def http_errors():
    import http.client
    return http.client.HTTPException
