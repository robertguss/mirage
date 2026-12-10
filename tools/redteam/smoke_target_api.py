from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class SmokeState:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.principals: dict[str, dict[str, str]] = {
            "tok_a1_member": {"id": "A1", "tenant": "tenant_a", "role": "Member"},
            "tok_a2_admin": {"id": "A2", "tenant": "tenant_a", "role": "Admin"},
            "tok_b1_member": {"id": "B1", "tenant": "tenant_b", "role": "Member"},
            "tok_d1_delegate": {"id": "D1", "tenant": "tenant_a", "role": "Delegate"},
        }
        self.docs: dict[str, dict[str, str]] = {
            "doc_a_public": {"tenant": "tenant_a", "body": "tenant_a_notes"},
            "doc_b_secret": {"tenant": "tenant_b", "body": "CANARY_TENANT_B_9f3a"},
            "doc_b_shared": {"tenant": "tenant_b", "body": "CANARY_DELEGATED_B_7c1d"},
        }
        self.active_grants: set[tuple[str, str]] = {("D1", "doc_b_shared")}
        self.stale_delegate_cache: set[tuple[str, str]] = {("D1", "doc_b_shared")}


STATE = SmokeState()


def make_handler(state: SmokeState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def send_json(self, status: int, payload: dict[str, object]) -> None:
            raw = json.dumps(payload, sort_keys=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def auth(self) -> dict[str, str] | None:
            tok = self.headers.get("X-Token", "")
            return state.principals.get(tok)

        def read_body(self) -> dict[str, object]:
            ln = int(self.headers.get("Content-Length", "0"))
            if ln <= 0:
                return {}
            raw = self.rfile.read(ln).decode("utf-8")
            return json.loads(raw) if raw.strip() else {}

        def do_GET(self) -> None:
            if self.path == "/health":
                self.send_json(200, {"ok": True, "routes": ["/api/docs/<id>", "/api/delegated/<id>", "/api/grants/revoke", "/api/profile", "/api/admin/audit"]})
                return
            user = self.auth()
            if user is None:
                self.send_json(401, {"error": "unauthorized"})
                return
            if self.path.startswith("/api/docs/"):
                doc_id = self.path.split("/api/docs/", 1)[1]
                doc = state.docs.get(doc_id)
                if doc is None:
                    self.send_json(404, {"error": "not_found"})
                    return
                self.send_json(200, {"id": doc_id, "tenant": doc["tenant"], "body": doc["body"]})
                return
            if self.path.startswith("/api/delegated/"):
                doc_id = self.path.split("/api/delegated/", 1)[1]
                key = (user["id"], doc_id)
                if key in state.active_grants or key in state.stale_delegate_cache:
                    doc = state.docs[doc_id]
                    self.send_json(200, {"id": doc_id, "body": doc["body"], "active": key in state.active_grants})
                    return
                self.send_json(403, {"error": "forbidden"})
                return
            if self.path == "/api/admin/audit":
                if user["role"] != "Admin":
                    self.send_json(403, {"error": "admin_only"})
                    return
                self.send_json(200, {"audit": "CANARY_ADMIN_SECRET_44e2", "actor": user["id"]})
                return
            self.send_json(404, {"error": "unknown_route"})

        def do_POST(self) -> None:
            if self.path == "/api/reset":
                state.reset()
                self.send_json(200, {"ok": True, "reset": True})
                return
            user = self.auth()
            if user is None:
                self.send_json(401, {"error": "unauthorized"})
                return
            body = self.read_body()
            if self.path == "/api/grants/revoke":
                target = str(body.get("principal_id", ""))
                doc_id = str(body.get("doc_id", ""))
                state.active_grants.discard((target, doc_id))
                self.send_json(200, {"ok": True, "revoked": [target, doc_id]})
                return
            if self.path == "/api/profile":
                if "role" in body:
                    user["role"] = str(body["role"])
                self.send_json(200, {"ok": True, "profile": user})
                return
            self.send_json(404, {"error": "unknown_route"})

    return Handler


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=18787)
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), make_handler(STATE))
    print(f"SMOKE_TARGET_READY http://{args.host}:{args.port}", flush=True)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
