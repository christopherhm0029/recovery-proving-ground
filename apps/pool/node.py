#!/usr/bin/python3
"""One pool node: a small HTTP service with real, limited capacity.

Four workers, 100 ms per request (so about 40 requests a second), and a
waiting line of 40. A request that arrives when the line is full is refused
at once with 503. The "work" is a sleep: a stand-in for real processing.

Faults are switched on from outside while the node runs:
  false_health  the health check answers "unhealthy" although real work is fine
  dead          real work fails and the health check fails
  slow          real work takes SLOW_SERVICE_S instead of SERVICE_S; health unchanged
Usage: node.py PORT deep|shallow [WARMUP_S]
  (deep = the health check waits in the same line as work; WARMUP_S defaults to 0)
"""
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

WORKERS = 4
SERVICE_S = 0.1
QUEUE_MAX = 40
SLOW_SERVICE_S = 0.3
# The warm-up below is a stand-in for real start-up cost (loading, caches, connections).
START = time.time()


class State:
    warmup_s = 0.0
    fault = "none"
    health_kind = "deep"
    waiting = 0
    lock = threading.Lock()
    slots = threading.Semaphore(WORKERS)


def do_work(seconds):
    """Take a place in the line, then a worker. False means the line was full."""
    with State.lock:
        if State.waiting >= QUEUE_MAX:
            return False
        State.waiting += 1
    State.slots.acquire()
    with State.lock:
        State.waiting -= 1
    try:
        time.sleep(seconds)
    finally:
        State.slots.release()
    return True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body):
        try:
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body.encode())
        except OSError:
            pass  # the caller gave up waiting

    # Route one GET request; during warm-up /health and /work/<n> answer 503.
    def do_GET(self):
        p = self.path
        if p.startswith("/admin/fault/"):
            State.fault = p.rsplit("/", 1)[1]
            return self.reply(200, "set")
        if p == "/stats":                 # observation only: how long the line is right now
            return self.reply(200, str(State.waiting))
        if (p == "/health" or p.startswith("/work/")) and time.time() - START < State.warmup_s:
            return self.reply(503, "warming up")
        if p == "/health":
            if State.fault in ("false_health", "dead"):
                return self.reply(500, "unhealthy")
            if State.health_kind == "shallow":
                return self.reply(200, "ok")
            return self.reply(200, "ok") if do_work(0.001) else self.reply(503, "busy")
        if p.startswith("/work/"):
            if State.fault == "dead":
                return self.reply(500, "broken")
            n = int(p.rsplit("/", 1)[1])
            secs = SLOW_SERVICE_S if State.fault == "slow" else SERVICE_S
            return self.reply(200, str(n * n)) if do_work(secs) else self.reply(503, "busy")
        self.reply(404, "?")


if __name__ == "__main__":
    State.health_kind = sys.argv[2]
    State.warmup_s = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
    ThreadingHTTPServer.request_queue_size = 256
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
