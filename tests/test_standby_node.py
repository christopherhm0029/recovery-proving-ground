# Node warm-up and slow-fault tests for apps/pool/node.py (task 4); stdlib only.
# Split from test_standby.py to keep that file under the 649-line limit (C6).
# Run: python3 -m unittest tests.test_standby_node -v
import os
import subprocess
import socket
import time
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class NodeWarmup(unittest.TestCase):
    """node.py warm-up (503 on both endpoints) and the slow fault."""

    def start_node(self, warmup):
        # Start node.py on a free port chosen by the OS; always killed in cleanup.
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        args = ["/usr/bin/python3", os.path.join(ROOT, "apps", "pool", "node.py"), str(port), "shallow"]
        if warmup is not None:
            args.append(str(warmup))
        proc = subprocess.Popen(args)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return port

    def get(self, port, path, retries=50):
        # GET until the node answers; an HTTP error status is returned, not raised.
        for _ in range(retries):
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path), timeout=5) as r:
                    return r.status, r.read().decode()
            except urllib.error.HTTPError as e:
                e.close()
                return e.code, ""
            except OSError:
                time.sleep(0.1)
        self.fail("node did not answer")

    def test_warmup_then_ready(self):
        port = self.start_node(1.0)
        self.assertEqual(self.get(port, "/health")[0], 503)  # first answer is inside the warm-up
        self.assertEqual(self.get(port, "/work/3")[0], 503)
        time.sleep(1.1)
        self.assertEqual(self.get(port, "/health")[0], 200)
        self.assertEqual(self.get(port, "/work/3"), (200, "9"))

    def test_default_has_no_warmup(self):
        port = self.start_node(None)
        self.assertEqual(self.get(port, "/health")[0], 200)
        self.assertEqual(self.get(port, "/work/4"), (200, "16"))

    def test_slow_fault(self):
        port = self.start_node(None)
        self.get(port, "/health")
        t = time.time()
        self.get(port, "/work/2")
        fast = time.time() - t
        self.get(port, "/admin/fault/slow")
        t = time.time()
        self.assertEqual(self.get(port, "/work/2"), (200, "4"))
        slow = time.time() - t
        self.assertGreater(slow, 0.25)
        self.assertGreater(slow, fast)
        self.assertEqual(self.get(port, "/health")[0], 200)  # health unchanged
        self.get(port, "/admin/fault/none")
        t = time.time()
        self.get(port, "/work/2")
        self.assertLess(time.time() - t, 0.25)


if __name__ == "__main__":
    unittest.main()
