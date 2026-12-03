#!/usr/bin/env python3
"""SERVE: local dashboard server with manual status moves.

  python3 pipeline/serve.py [--port 8765]

Serves the project folder on 127.0.0.1 (so cover-letter / bullet links work) and adds:
  GET  /api/ping                      -> {"ok": true}
  POST /api/move {"id":..., "status":...}
       sets the job's status in jobs.json, stamps status_manual (so rank / find /
       intern_list / notion_sync never override it), and rebuilds dashboard.html.
"""
import argparse
import http.server
import json
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, STATUS_ORDER, load_jobs, log, now_iso, save_jobs, today  # noqa: E402
import dashboard  # noqa: E402

LOCK = threading.Lock()


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, fmt, *args):  # quiet static-file noise
        if self.path.startswith("/api/"):
            super().log_message(fmt, *args)

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self.send_response(302)
            self.send_header("Location", "/dashboard.html")
            self.end_headers()
            return
        if self.path == "/api/ping":
            return self._json(200, {"ok": True})
        return super().do_GET()

    def end_headers(self):
        if self.path.startswith("/dashboard.html"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_POST(self):
        if self.path != "/api/move":
            return self._json(404, {"error": "not found"})
        # only accept same-origin requests from this page
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        if origin and origin.split("://", 1)[-1] != host:
            return self._json(403, {"error": "cross-origin"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            req = json.loads(self.rfile.read(min(n, 10_000)) or b"{}")
            jid, status = req["id"], req["status"]
        except Exception:  # noqa: BLE001
            return self._json(400, {"error": "bad request"})
        if status not in STATUS_ORDER:
            return self._json(400, {"error": "unknown status %r" % status})
        with LOCK:
            db = load_jobs()
            job = next((j for j in db["jobs"] if j["id"] == jid), None)
            if job is None:
                return self._json(404, {"error": "unknown job"})
            old = job["status"]
            job["status"] = status
            job["status_manual"] = now_iso()
            if status == "Applied" and not job.get("applied_date"):
                job["applied_date"] = today()
            if status != "Closed?":
                job.pop("status_before_closed", None)
            save_jobs(db)
            log("SERVE: moved %s  %s -> %s (manual)" % (jid, old, status))
            try:
                dashboard.main()
            except Exception as e:  # noqa: BLE001
                log("SERVE WARN dashboard rebuild failed: %s" % e)
        return self._json(200, {"ok": True, "id": jid, "from": old, "status": status,
                                "applied_date": job.get("applied_date")})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    dashboard.main()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print("Dashboard: http://127.0.0.1:%d/dashboard.html" % a.port, flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
