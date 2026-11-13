#!/usr/bin/env python3
"""Application 2: the orders service that gets broken and repaired.

A tiny orders API (stdlib only) that can really fail: it reads its config once
at start-up and its data file on every request, so a bad config or a bad record
produces real HTTP 500s until someone repairs it and restarts the process.
"""
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # apps/orders
PORT = 8765


def log(msg):
    # Errors go to stdout, which svc.sh redirects to state/orders-service.log for diagnosis.
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def load_orders(cfg):
    """Read the data file named in config; raise on a bad record unless told to skip."""
    path = os.path.join(ROOT, cfg["data_file"])
    if not os.path.exists(path):          # name the file as the config names it, never an absolute path
        raise FileNotFoundError("data file not found: %s" % cfg["data_file"])
    with open(path) as f:
        rows = json.load(f)
    good = []
    for r in rows:
        if "amount" not in r:
            if cfg.get("skip_bad_records"):
                continue
            raise ValueError("bad record id=%s: missing amount" % r.get("id"))
        good.append(r)
    return good


class Handler(BaseHTTPRequestHandler):
    cfg = {}

    def _send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path not in ("/health", "/orders"):
            return self._send(404, {"error": "not found"})
        try:
            orders = load_orders(self.cfg)
        except Exception as e:  # the real failure path
            log("ERROR %s %s: %s" % (self.path, type(e).__name__, e))
            return self._send(500, {"error": "%s: %s" % (type(e).__name__, e)})
        if self.path == "/health":
            return self._send(200, {"status": "ok"})
        total = round(sum(o["amount"] for o in orders), 2)
        return self._send(200, {"count": len(orders), "total": total})

    def log_message(self, *args):
        pass  # keep the log to our own lines


if __name__ == "__main__":
    with open(os.path.join(ROOT, "service", "config.json")) as f:
        Handler.cfg = json.load(f)
    log("START config=%s" % json.dumps(Handler.cfg))
    try:
        HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    except OSError as e:
        log("FATAL %s" % e)
        sys.exit(1)
