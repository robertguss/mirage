"""Small client for an isolated Mirage world. Uses only the existing CLI and HTTP API."""
import json
import selectors
import subprocess
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path

HERE = Path(__file__).resolve().parent
SLOT = "Room.request"


def build():
    proc = subprocess.run(
        ["cargo", "build", "--locked", "--bin", "mirage", "--message-format=json"],
        cwd=HERE, stdout=subprocess.PIPE, check=True, text=True, timeout=240,
    )
    for line in proc.stdout.splitlines():
        info = json.loads(line)
        if info.get("executable") and info["target"]["name"] == "mirage":
            return info["executable"]
    raise RuntimeError("Cargo did not report the mirage binary")


def cli(binary, *args):
    p = subprocess.run([binary, *args], capture_output=True, text=True, timeout=30)
    if p.returncode:
        raise RuntimeError(p.stdout + p.stderr)
    return json.loads(p.stdout)


@contextmanager
def serve(binary, path):
    with subprocess.Popen(
        [binary, "serve", path, "--host", "127.0.0.1", "--port", "0"],
        text=True, stdout=subprocess.PIPE,
    ) as proc:
        try:
            with selectors.DefaultSelector() as poll:
                poll.register(proc.stdout, selectors.EVENT_READ)
                if not poll.select(10):
                    raise TimeoutError("Waiting for mirage serve")
            ready = proc.stdout.readline().strip()
            prefix = "MIRAGE_DAEMON_READY http://127.0.0.1:"
            if not ready.startswith(prefix):
                raise RuntimeError(f"Daemon did not start: {ready}")
            client = Client(int(ready[len(prefix):]))
            yield client
            client.control("shutdown", {})
            if proc.wait(timeout=5):
                raise RuntimeError("Daemon exited with error")
        finally:
            if proc.poll() is None:
                proc.kill()


class Client:
    def __init__(self, port):
        self.port = port

    def fetch(self, route, data, expected=200):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            if data is None:
                conn.request("GET", route)
            else:
                conn.request("POST", route, json.dumps(data), {"Content-Type": "application/json"})
            response = conn.getresponse()
            result = json.loads(response.read())
            if response.status != expected:
                raise RuntimeError(f"{route}: {response.status}, expected {expected}: {result}")
            return result
        finally:
            conn.close()

    def control(self, action, data=None, expected=200):
        return self.fetch("/api/_mirage/" + action, data, expected)

    def request(self, event, state=None):
        if state is None:
            args = {"state_key": "room", "state_arg_index": 0, "args": [event]}
        else:
            args = {"args": [state, event], "record_wal": False}
        return self.fetch("/api/call/" + SLOT, args)["output"]["ok"]

    def stage(self, source, expected=200):
        return self.control("swap", {"box": "Room.admit", "source": source, "z3": True}, expected)

    def check(self, blocked_by=None, scars=1):
        report = self.control("fuzz", {"seeds": 16}, 400 if blocked_by else 200)
        assert report["scars_checked"] == scars, report
        if blocked_by:
            assert report["blocked_by"] == "SCAR:" + blocked_by, report
        else:
            assert report["ok"] and report["events_replayed"] > 1, report
        return report

    def publish(self, source):
        z3 = self.stage(source)["z3"]
        assert z3["ok"] and z3["obligations_checked"] > 0, z3
        report = self.check()
        commit = self.control("commit", {})
        assert commit["status"] == "COMMITTED", commit
        return {"version": commit["version"], "obligations": z3["obligations_checked"],
                "events": report["events_replayed"], "scars": report["scars_checked"]}
