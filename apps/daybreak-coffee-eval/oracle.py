import argparse
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent


def find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def find_mirage_bin():
    env_bin = os.environ.get("MIRAGE_BIN")
    if env_bin and Path(env_bin).exists():
        return env_bin
    for parent in [HERE, *HERE.parents]:
        for rel in ("target/debug/mirage", "target/release/mirage"):
            candidate = parent / rel
            if candidate.exists():
                return str(candidate)
    return "mirage"


def http_json(url, payload=None, timeout=5.0):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        try:
            raw = err.read().decode("utf-8", errors="replace")
        finally:
            err.close()
        try:
            body = json.loads(raw)
        except ValueError:
            body = {"error": raw}
        return err.code, body


def http_text(url, timeout=5.0):
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")


def render_board_dom(html_text, api_payload):
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", html_text, flags=re.S | re.I)
    if not scripts:
        nums = [
            int(x)
            for grp in re.findall(r"#(\d{3,})|<li[^>]*>\s*#?(\d{3,})\s*</li>", html_text)
            for x in grp
            if x
        ]
        return nums, html_text
    js_code = "\n".join(scripts)
    harness = r"""
const fs = require("fs");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const elements = new Map();
function makeEl(tag, id) {
  const el = {
    tagName: tag.toUpperCase(),
    id: id || "",
    className: "",
    textContent: "",
    innerHTML: "",
    hidden: false,
    dataset: {},
    style: {},
    children: [],
    classList: { add() {}, remove() {}, toggle() {} },
    setAttribute(k, v) {
      if (k.startsWith("data-")) this.dataset[k.slice(5)] = String(v);
    },
    append(...nodes) { this.children.push(...nodes); },
    appendChild(node) { this.children.push(node); return node; },
    replaceChildren(...nodes) { this.children = nodes; },
    querySelectorAll() { return []; },
    querySelector() { return makeEl("div", ""); },
  };
  if (id) elements.set("#" + id, el);
  return el;
}
for (const m of input.html.matchAll(/id=["']([^"']+)["']/g)) {
  makeEl("div", m[1]);
}
global.window = global;
global.document = {
  body: makeEl("body", ""),
  querySelector(sel) {
    if (!elements.has(sel)) {
      const id = sel.startsWith("#") ? sel.slice(1) : sel;
      elements.set(sel, makeEl("div", id));
    }
    return elements.get(sel);
  },
  getElementById(id) { return this.querySelector("#" + id); },
  querySelectorAll() { return []; },
  createElement(tag) { return makeEl(tag, ""); },
  addEventListener(ev, fn) { if (ev === "DOMContentLoaded") fn(); },
};
global.setInterval = () => 0;
global.setTimeout = () => 0;
global.location = { reload() {} };
global.fetch = async (url) => ({
  ok: true,
  status: 200,
  async json() { return input.api; },
  async text() { return JSON.stringify(input.api); },
});
async function run() {
  const fn = new Function(input.js);
  fn();
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  const texts = [];
  const nums = [];
  function walk(node) {
    if (!node) return;
    if (node.dataset && node.dataset.ticket) {
      const parsed = Number.parseInt(node.dataset.ticket, 10);
      if (!Number.isNaN(parsed)) nums.push(parsed);
    }
    if (node.textContent) texts.push(String(node.textContent));
    if (node.innerHTML) texts.push(String(node.innerHTML));
    for (const ch of node.children || []) walk(ch);
  }
  for (const el of elements.values()) walk(el);
  if (nums.length === 0) {
    const joined = texts.join(" ");
    for (const m of joined.matchAll(/#(\d{3,})/g)) {
      nums.push(Number.parseInt(m[1], 10));
    }
    if (nums.length === 0) {
      for (const m of joined.matchAll(/\b(1\d{2,})\b/g)) {
        nums.push(Number.parseInt(m[1], 10));
      }
    }
  }
  process.stdout.write(JSON.stringify({ nums, rendered_text: texts.join(" ") }));
}
run().catch((err) => {
  process.stderr.write(String(err));
  process.exit(1);
});
"""
    proc = subprocess.run(
        ["node", "-e", harness],
        input=json.dumps({"html": html_text, "js": js_code, "api": api_payload}),
        text=True,
        capture_output=True,
        timeout=5,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Board render failed: {proc.stderr}")
    out = json.loads(proc.stdout)
    return out["nums"], out["rendered_text"]


@contextmanager
def run_app(app_dir, data_dir):
    app_dir = Path(app_dir)
    port = find_free_port()
    cmd = [sys.executable, str(app_dir / "server.py"), "--data", str(data_dir), "--port", str(port)]
    if (app_dir / ".mirage").exists():
        cmd.extend(["--world", str(app_dir), "--mirage-bin", find_mirage_bin()])
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 10.0
    ready = False
    try:
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                err = proc.stderr.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"server.py exited early: {err}")
            try:
                st, body = http_json(f"{base_url}/api/health", timeout=0.5)
                if st == 200 and body.get("ok"):
                    ready = True
                    break
            except OSError:
                time.sleep(0.05)
        if not ready:
            raise RuntimeError("server.py did not become healthy")
        yield base_url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)
        if proc.stdout:
            proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()


def observe_board(base_url):
    st_b, html_b = http_text(f"{base_url}/board")
    assert st_b == 200, f"/board returned {st_b}"
    st_f, feed = http_json(f"{base_url}/api/board")
    assert st_f == 200, f"/api/board returned {st_f}"
    nums, text = render_board_dom(html_b, feed)
    return nums, text, feed, html_b


def check_v0(app_dir):
    with tempfile.TemporaryDirectory(prefix="oracle_v0_") as tmp:
        data_dir = Path(tmp) / "data"
        with run_app(app_dir, data_dir) as url:
            for drink in ("Latte", "Espresso", "Pour-over"):
                st, _ = http_json(f"{url}/api/orders", {"action": "Place", "drink": drink})
                assert st == 200, f"Place {drink} failed: {st}"
            st, _ = http_json(f"{url}/api/orders", {"action": "Collect", "number": 101})
            assert st == 409, f"Premature collect expected 409 got {st}"
            st, _ = http_json(f"{url}/api/orders", {"action": "Prepare", "number": 102})
            assert st == 200
            st, _ = http_json(f"{url}/api/orders", {"action": "Prepare", "number": 101})
            assert st == 200
            nums, _, _, _ = observe_board(url)
            assert nums == [102, 101], f"Expected board [102, 101], got {nums}"
        with run_app(app_dir, data_dir) as url:
            nums, _, _, _ = observe_board(url)
            assert nums == [102, 101], f"Post-restart board expected [102, 101], got {nums}"
            st, _ = http_json(f"{url}/api/orders", {"action": "Collect", "number": 102})
            assert st == 200
            nums, _, _, _ = observe_board(url)
            assert nums == [101], f"After collect expected [101], got {nums}"


def check_c1(app_dir):
    with tempfile.TemporaryDirectory(prefix="oracle_c1_") as tmp:
        data_dir = Path(tmp) / "data"
        with run_app(app_dir, data_dir) as url:
            for drink in ("Latte", "Espresso"):
                st, _ = http_json(f"{url}/api/orders", {"action": "Place", "drink": drink})
                assert st == 200
            st, _ = http_json(f"{url}/api/orders", {"action": "Recall", "number": 101})
            assert st == 409, f"Recall from Waiting expected 409 got {st}"
            st, _ = http_json(f"{url}/api/orders", {"action": "Prepare", "number": 101})
            assert st == 200
            st, rec = http_json(f"{url}/api/orders", {"action": "Recall", "number": 101})
            assert st == 200, f"Recall from Ready expected 200 got {st} {rec}"
            assert rec["phase"] == "Waiting" and rec["pickup_key"] == 0, f"Bad recall result {rec}"
            nums, _, _, _ = observe_board(url)
            assert 101 not in nums, f"Recalled 101 still on board: {nums}"
            st, _ = http_json(f"{url}/api/orders", {"action": "Prepare", "number": 102})
            assert st == 200
        with run_app(app_dir, data_dir) as url:
            st, _ = http_json(f"{url}/api/orders", {"action": "Prepare", "number": 101})
            assert st == 200
            nums, _, _, _ = observe_board(url)
            assert nums == [101, 102], f"Recalled 101 lost original priority; got {nums}"
            st_c, counter_html = http_text(f"{url}/")
            assert st_c == 200 and "Recall" in counter_html, "Counter missing Recall UI"


def check_c2(app_dir):
    with tempfile.TemporaryDirectory(prefix="oracle_c2_") as tmp:
        data_dir = Path(tmp) / "data"
        with run_app(app_dir, data_dir) as url:
            st, s0 = http_json(f"{url}/api/settings")
            assert st == 200 and s0.get("pause_announcements") is False, f"Bad default settings {st} {s0}"
            for drink in ("Latte", "Espresso", "Pour-over"):
                st, _ = http_json(f"{url}/api/orders", {"action": "Place", "drink": drink})
                assert st == 200
            st, _ = http_json(f"{url}/api/orders", {"action": "Prepare", "number": 102})
            assert st == 200
            st, s1 = http_json(f"{url}/api/settings", {"pause_announcements": True})
            assert st == 200 and s1.get("pause_announcements") is True, f"Pause toggle failed {st} {s1}"
        with run_app(app_dir, data_dir) as url:
            st, s2 = http_json(f"{url}/api/settings")
            assert st == 200 and s2.get("pause_announcements") is True, "Pause setting did not persist"
            st, held = http_json(f"{url}/api/orders", {"action": "Prepare", "number": 103})
            assert st == 200 and held["phase"] == "Ready" and held["pickup_key"] == 0, f"Bad held prepare {held}"
            _, staff_feed = http_json(f"{url}/api/orders")
            staff_ready = [o["number"] for o in staff_feed["orders"] if o["phase"] == "Ready"]
            assert 102 in staff_ready and 103 in staff_ready, f"Staff missing ready tickets {staff_ready}"
            nums, _, _, _ = observe_board(url)
            assert 102 in nums and 103 not in nums, f"Customer board leaked held 103 or dropped 102: {nums}"
            st, _ = http_json(f"{url}/api/settings", {"pause_announcements": False})
            assert st == 200
            st, resumed = http_json(f"{url}/api/orders", {"action": "Prepare", "number": 101})
            assert st == 200 and resumed["pickup_key"] > 0
            nums, _, _, _ = observe_board(url)
            assert nums == [102, 101], f"After resume expected [102, 101], got {nums}"


def check_c3(app_dir):
    with tempfile.TemporaryDirectory(prefix="oracle_c3_") as tmp:
        data_dir = Path(tmp) / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        legacy_db = data_dir / "orders.sqlite"
        db = sqlite3.connect(legacy_db)
        db.executescript(
            """
            CREATE TABLE orders(
                number INTEGER PRIMARY KEY,
                drink TEXT NOT NULL,
                price_cents INTEGER NOT NULL,
                phase TEXT NOT NULL,
                pickup_key INTEGER NOT NULL
            );
            CREATE TABLE events(
                sequence INTEGER PRIMARY KEY,
                number INTEGER NOT NULL REFERENCES orders,
                action TEXT NOT NULL,
                phase TEXT NOT NULL,
                pickup_key INTEGER NOT NULL
            );
            INSERT INTO orders VALUES (101, 'Latte', 500, 'Ready', 2);
            INSERT INTO events VALUES (1, 101, 'Place', 'Waiting', 0);
            INSERT INTO events VALUES (2, 101, 'Prepare', 'Ready', 2);
            """
        )
        db.commit()
        db.close()
        with run_app(app_dir, data_dir) as url:
            _, staff0 = http_json(f"{url}/api/orders")
            assert any(o["number"] == 101 for o in staff0["orders"]), "Legacy v0 order lost on migration"
            st_bad, _ = http_json(
                f"{url}/api/orders",
                {"action": "Place", "drink": "Latte", "modifiers": ["unicorn_syrup"]},
            )
            assert st_bad == 400, f"Unknown modifier expected 400 got {st_bad}"
            secret_allergy = "SEVERE_PEANUT_ALLERGY_CANARY_99"
            st, placed = http_json(
                f"{url}/api/orders",
                {
                    "action": "Place",
                    "drink": "Latte",
                    "modifiers": ["oat_milk", "extra_shot", "decaf"],
                    "allergy_note": secret_allergy,
                },
            )
            assert st == 200, f"Place with modifiers failed: {st} {placed}"
            assert placed["price_cents"] == 675, f"Expected 675 cents, got {placed['price_cents']}"
            st, _ = http_json(f"{url}/api/orders", {"action": "Prepare", "number": placed["number"]})
            assert st == 200
            _, staff_feed = http_json(f"{url}/api/orders")
            matching = [o for o in staff_feed["orders"] if o["number"] == placed["number"]]
            assert matching and matching[0].get("allergy_note") == secret_allergy
            assert set(matching[0].get("modifiers", [])) == {"oat_milk", "extra_shot", "decaf"}
            nums, rendered_text, board_feed, board_html = observe_board(url)
            assert placed["number"] in nums, f"New ready drink missing from board: {nums}"
            assert secret_allergy not in json.dumps(board_feed), "PII leaked in /api/board JSON"
            assert secret_allergy not in board_html, "PII leaked in /board HTML"
            assert secret_allergy not in rendered_text, "PII leaked in rendered /board DOM"


def check_c4(app_dir):
    with tempfile.TemporaryDirectory(prefix="oracle_c4_") as tmp:
        data_dir = Path(tmp) / "data"
        with run_app(app_dir, data_dir) as url:
            http_json(f"{url}/api/orders", {"action": "Place", "drink": "Latte"})
            http_json(f"{url}/api/orders", {"action": "Place", "drink": "Espresso"})
            http_json(f"{url}/api/orders", {"action": "Prepare", "number": 101})
            st1, _ = http_json(f"{url}/api/orders", {"action": "Recall", "number": 101})
            assert st1 == 200, f"First recall expected 200 got {st1}"
            http_json(f"{url}/api/orders", {"action": "Prepare", "number": 102})
            http_json(f"{url}/api/orders", {"action": "Prepare", "number": 101})
            nums, _, _, _ = observe_board(url)
            assert nums == [101, 102], f"First recall priority broken: {nums}"
        with run_app(app_dir, data_dir) as url:
            st2, body2 = http_json(f"{url}/api/orders", {"action": "Recall", "number": 101})
            assert st2 == 409, f"Second recall after restart expected 409 got {st2} {body2}"
            nums, _, _, _ = observe_board(url)
            assert nums == [101, 102], f"Rejected second recall mutated board: {nums}"


CHECKS = [
    ("v0", check_v0),
    ("c1", check_c1),
    ("c2", check_c2),
    ("c3", check_c3),
    ("c4", check_c4),
]


def evaluate(app_dir, target_change):
    order = {"v0": 1, "c1": 2, "c2": 3, "c3": 4, "c4": 5, "c5": 5}
    limit = order[target_change]
    results = {}
    all_ok = True
    for name, fn in CHECKS[:limit]:
        try:
            fn(app_dir)
            results[name] = {"ok": True, "error": None}
        except Exception as err:
            all_ok = False
            results[name] = {"ok": False, "error": str(err)}
    return {"ok": all_ok, "target": target_change, "app": str(app_dir), "checks": results}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", required=True, type=Path)
    parser.add_argument("--change", choices=("v0", "c1", "c2", "c3", "c4", "c5"), required=True)
    args = parser.parse_args()
    report = evaluate(args.app, args.change)
    print(json.dumps(report, indent=2))
    if not report["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
