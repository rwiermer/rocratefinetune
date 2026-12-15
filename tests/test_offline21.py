"""Use disposable processes because the network lock cannot be reversed."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from crateprep import offline


def run(*args, enabled="0"):
    return subprocess.run(
        [sys.executable, "-m", "crateprep", *args],
        capture_output=True, text=True, timeout=30,
        env={**os.environ, "CRATEPREP_OFFLINE": enabled},
    )


class OfflineTests(unittest.TestCase):
    def test_explicit_network_actions_rejected_before_io(self):
        for result in (
            run("--offline", "enrich", "--state", "missing", "--resolve-dois"),
            run("validate", "missing", "--offline", "--online"),
            run("validate", "missing", "--online", enabled="1"),
        ):
            self.assertEqual(result.returncode, 4)
            self.assertIn("Offline mode forbids", json.loads(result.stdout)["error"])

    def test_invalid_setting_fails_closed(self):
        result = run("assess", "missing", enabled="yes")
        self.assertIn("CRATEPREP_OFFLINE", result.stdout)

    def test_default_assessment_makes_no_network_attempts(self):
        code = """
import sys
from crateprep.__main__ import main
attempts = []
def audit(event, args):
    if event.startswith("socket."):
        attempts.append(event)
        raise PermissionError("unexpected network activity")
sys.addaudithook(audit)
sys.argv = ["crateprep", "assess", "examples/recorded-crate"]
try:
    main()
finally:
    assert not attempts, attempts
"""
        subprocess.run([sys.executable, "-c", code], check=True,
                       stdout=subprocess.DEVNULL, timeout=15)

    def test_unavailable_kernel(self):
        with patch("platform.machine", return_value="unsupported"):
            with self.assertRaises(OSError):
                offline.restrict()

    @unittest.skipUnless(os.getenv("CRATEPREP_TEST_SANDBOX") == "1", "needs libseccomp")
    def test_cli_pipeline(self):
        with tempfile.TemporaryDirectory() as state:
            for cmd in (
                ["scan", "examples/recorded"], ["enrich", "--research"], ["inspect"]
            ):
                result = run(*cmd, "--state", state, enabled="1")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = run("--offline", "assess", "examples/recorded-crate")
            self.assertEqual(report.returncode, 0, report.stdout)
            self.assertIn("science", json.loads(report.stdout))

    @unittest.skipUnless(os.getenv("CRATEPREP_TEST_SANDBOX") == "1", "needs libseccomp")
    def test_kernel_and_worker(self):
        code = """
import socket, errno, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from crateprep.offline import restrict

def denied(operation):
    try:
        operation()
    except PermissionError as e:
        assert e.errno == errno.EPERM
    else:
        raise AssertionError("network operation allowed")

existing = socket.socket()
with ThreadPoolExecutor(1) as pool:
    pool.submit(int).result()
    restrict()
    denied(lambda: existing.connect(("127.0.0.1", 1)))
    denied(socket.socket)
    pool.submit(denied, lambda: socket.socket(type=socket.SOCK_DGRAM)).result()
    child = subprocess.run([sys.executable, "-c", "import socket; socket.socket()"],
                           capture_output=True)
    assert child.returncode and b"PermissionError" in child.stderr
"""
        subprocess.run([sys.executable, "-c", code], check=True, timeout=15)

    @unittest.skipUnless(os.getenv("CRATEPREP_TEST_SANDBOX") == "1", "needs libseccomp")
    def test_web_listener(self):
        import http.client
        import select
        from urllib.parse import urlparse

        with tempfile.TemporaryDirectory() as folder:
            with subprocess.Popen(
                [sys.executable, "-m", "crateprep.web", "--offline",
                 "--port", "0", "--workspace", folder],
                stdout=subprocess.PIPE, text=True,
            ) as process:
                try:
                    self.assertTrue(select.select([process.stdout], [], [], 10)[0])
                    line = process.stdout.readline()
                    self.assertTrue(line.startswith("Crate Studio "), line)
                    url = urlparse(line.split()[-1])
                    self.assertEqual(url.hostname, "127.0.0.1")
                    conn = http.client.HTTPConnection(url.hostname, url.port, timeout=5)
                    try:
                        conn.request("GET", "/")
                        response = conn.getresponse()
                        self.assertEqual(response.status, 200)
                        self.assertIn(b"Crate Studio", response.read())
                    finally:
                        conn.close()
                finally:
                    process.terminate()
