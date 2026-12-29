"""The development server, run as a command on a copy of the starter website.

    python3 -B -m unittest tests.test_dev
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixtures  # noqa: E402


class TestDevServer(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = fixtures.copy_starter(temp.name, engine=True)
        with socket.socket() as free:
            free.bind(('localhost', 0))
            self.port = free.getsockname()[1]
        self.command = [sys.executable, '-B', str(self.root / 'legible' / 'dev.py'), '--port', str(self.port)]
        self.server = subprocess.Popen(self.command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       env={k: v for k, v in os.environ.items() if k != 'SITE_URL'})
        self.addCleanup(self.server.wait, 30)
        self.addCleanup(self.server.kill)

    def connect(self):
        """An open connection to the server, once it listens."""
        limit = time.monotonic() + 30
        while True:
            try:
                return socket.create_connection(('localhost', self.port), timeout=5)
            except OSError:
                if time.monotonic() > limit or self.server.poll() is not None:
                    raise
                time.sleep(0.05)

    def test_an_idle_connection_does_not_block_the_others(self):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with self.connect():  # it asks for nothing, like the ones a browser opens in advance
            try:
                status = opener.open(f'http://localhost:{self.port}/', timeout=15).status
            except urllib.error.HTTPError as exc:  # the first build has not finished yet: it answers all the same
                status = exc.code
        self.assertIn(status, (200, 404))

    def test_it_serves_the_built_site(self):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.connect().close()
        limit = time.monotonic() + 30
        while True:
            try:
                with opener.open(f'http://localhost:{self.port}/', timeout=15) as answer:
                    self.assertIn('<title>', answer.read().decode('utf-8'))
                return
            except urllib.error.HTTPError:  # the first build has not finished yet
                if time.monotonic() > limit:
                    raise
                time.sleep(0.1)

    @unittest.skipIf(sys.platform == 'win32', 'Windows may let two servers share a port')
    def test_a_busy_port_says_what_to_do(self):
        self.connect().close()
        second = subprocess.run(self.command, capture_output=True, text=True, timeout=60)
        self.assertEqual(second.returncode, 1)
        self.assertIn(f'Cannot use port {self.port}', second.stderr)
        self.assertIn('--port', second.stderr)
        self.assertNotIn('Traceback', second.stderr)


if __name__ == '__main__':
    unittest.main()
