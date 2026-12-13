import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP_DIR = HERE.parent
sys.path.insert(0, str(APP_DIR))

from server import find_free_port, find_mirage_bin, http_json


def stage_candidate_copy(src_world, dst_world):
    shutil.copytree(src_world / ".mirage", dst_world / ".mirage")
    manifest_path = dst_world / ".mirage" / "world.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["active_hashes"] = manifest["candidate_hashes"]
    if manifest.get("candidate_schema_hash"):
        manifest["schema_hash"] = manifest["candidate_schema_hash"]
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def wait_for_health(base_url, proc):
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            err = proc.stderr.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"server.py exited early: {err}")
        try:
            status, body = http_json(f"{base_url}/api/health", timeout=0.5)
            if status == 200 and body.get("ok"):
                return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError("server.py failed to start")


def eval_board_html_with_node(html_text, api_payload):
    script_matches = re.findall(r"<script[^>]*>(.*?)</script>", html_text, flags=re.S | re.I)
    if not script_matches:
        nums = [int(n) for n in re.findall(r"#(\d+)|<li[^>]*>\s*#?(\d+)\s*</li>", html_text) for n in n if n]
        return nums, html_text
    js_code = "\n".join(script_matches)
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
    children: [],
    classList: { add() {}, remove() {}, toggle() {} },
    setAttribute(k, v) {
      if (k.startsWith("data-")) this.dataset[k.slice(5)] = String(v);
    },
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; },
    querySelectorAll() { return []; },
  };
  if (id) elements.set("#" + id, el);
  return el;
}
for (const m of input.html.matchAll(/id=["']([^"']+)["']/g)) {
  makeEl("div", m[1]);
}
global.document = {
  querySelector(sel) {
    if (!elements.has(sel)) {
      const id = sel.startsWith("#") ? sel.slice(1) : sel;
      elements.set(sel, makeEl("div", id));
    }
    return elements.get(sel);
  },
  getElementById(id) {
    return this.querySelector("#" + id);
  },
  querySelectorAll() { return []; },
  createElement(tag) { return makeEl(tag, ""); },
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
    for (const m of joined.matchAll(/#?(\d{3,})/g)) {
      nums.push(Number.parseInt(m[1], 10));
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
        raise RuntimeError(f"node board render failed: {proc.stderr}")
    parsed = json.loads(proc.stdout)
    return parsed["nums"], parsed["rendered_text"]


def probe(consumer):
    binary = find_mirage_bin()
    with tempfile.TemporaryDirectory(prefix="daybreak_probe_") as tmp:
        tmp_path = Path(tmp)
        world_copy = tmp_path / "world"
        data_dir = tmp_path / "data"
        stage_candidate_copy(APP_DIR, world_copy)
        port = find_free_port()
        proc = subprocess.Popen(
            [
                sys.executable,
                str(APP_DIR / "server.py"),
                "--world",
                str(world_copy),
                "--data",
                str(data_dir),
                "--port",
                str(port),
                "--mirage-bin",
                binary,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        base_url = f"http://127.0.0.1:{port}"
        try:
            wait_for_health(base_url, proc)
            for drink in ("Latte", "Espresso", "Pour-over"):
                st, _ = http_json(f"{base_url}/api/orders", {"action": "Place", "drink": drink})
                assert st == 200
            for num in (102, 101):
                st, _ = http_json(f"{base_url}/api/orders", {"action": "Prepare", "number": num})
                assert st == 200
            _, staff_feed = http_json(f"{base_url}/api/orders")
            _, board_feed = http_json(f"{base_url}/api/board")
            with urllib.request.urlopen(f"{base_url}/board", timeout=5) as resp:
                board_html = resp.read().decode("utf-8")
            with urllib.request.urlopen(f"{base_url}/", timeout=5) as resp:
                counter_html = resp.read().decode("utf-8")
            ready_staff = sorted(
                [o for o in staff_feed["orders"] if o["phase"] == "Ready"],
                key=lambda o: o["pickup_key"],
            )
            displayed_nums, rendered_text = eval_board_html_with_node(board_html, board_feed)
            if consumer == "staff_counter":
                return {
                    "consumer": "staff_counter",
                    "http_ok": True,
                    "has_counter_markup": "At the counter" in counter_html,
                    "ready_numbers": [o["number"] for o in ready_staff],
                    "waiting_numbers": [
                        o["number"] for o in staff_feed["orders"] if o["phase"] == "Waiting"
                    ],
                }
            return {
                "consumer": "customer_board",
                "http_ok": True,
                "displayed_numbers": displayed_nums,
                "rendered_text": rendered_text,
                "public_feed": board_feed["orders"],
            }
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--consumer", choices=("staff_counter", "customer_board"), required=True)
    args = parser.parse_args()
    print(json.dumps(probe(args.consumer)))


if __name__ == "__main__":
    main()
