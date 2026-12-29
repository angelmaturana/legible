#!/usr/bin/env python3
"""legible: local dev server that rebuilds .dev-dist/ when src/ or tools/ changes."""
import argparse
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

REPO = Path(__file__).resolve().parent.parent
DEV_DIST = REPO / '.dev-dist'

class DevHandler(SimpleHTTPRequestHandler):
    """Serve only from .dev-dist, regardless of the cwd."""
    def translate_path(self, path):
        raw_path = unquote(urlsplit(path).path)
        parts = [part for part in raw_path.split('/') if part not in ('', '.', '..')]
        candidate = (DEV_DIST / Path(*parts)).resolve()
        try:
            candidate.relative_to(DEV_DIST.resolve())
        except ValueError:
            return str(DEV_DIST / '__blocked_path__')
        return str(candidate)

    def _prepare(self):
        """Resolve redirects, indexes and 404s. Return True if it already responded on its own."""
        parts = urlsplit(self.path)
        path = self.translate_path(self.path)
        if os.path.isdir(path):
            if not parts.path.endswith('/'):
                location = parts.path + '/' + (f'?{parts.query}' if parts.query else '')
                self.send_response(301)
                self.send_header('Location', location)
                self.send_header('Content-Length', '0')
                self.end_headers()
                return True
            if os.path.exists(os.path.join(path, 'index.html')):
                # Only the path is rewritten (parts.path already ends in "/"); concatenating another "/" would give
                # "//index.html", which urlsplit reads as a host and caused a 301 to http://index.html/.
                self.path = parts.path + 'index.html'
        elif not os.path.exists(path):
            notfound = DEV_DIST / '404.html'
            if notfound.exists():
                body = notfound.read_bytes()
                self.send_response(404)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                if self.command != 'HEAD':
                    self.wfile.write(body)
                return True
        return False

    def do_GET(self):
        if not self._prepare():
            super().do_GET()

    def do_HEAD(self):
        if not self._prepare():
            super().do_HEAD()

def build_dev(minify):
    args = [sys.executable, str(REPO / 'legible' / 'build.py'), '--out', str(DEV_DIST), '--minify', 'true' if minify else 'false']
    result = subprocess.run(args, cwd=REPO, capture_output=True, text=True)
    return result.returncode, result.stdout, result.stderr

def watch_sources(callback, interval=0.5, debounce=0.15):
    def _scan():
        current = {}
        for p in (p for folder in ('src', 'tools') for p in (REPO / folder).rglob('*')):
            try:
                if p.is_file():
                    current[p] = p.stat().st_mtime
            except OSError:
                pass  # a file vanished mid-scan (editor temp files); it will be picked up on the next poll
        return current

    mtimes = _scan()
    while True:
        time.sleep(interval)
        current = _scan()
        if current != mtimes:
            if debounce > 0:
                time.sleep(debounce)
                current = _scan()
            mtimes = current
            callback()

def main():
    parser = argparse.ArgumentParser(description='Development server for the configured static site')
    parser.add_argument('--port', type=int, default=3001)
    parser.add_argument('--minify', action='store_true')
    args = parser.parse_args()

    class ReusableHTTPServer(ThreadingHTTPServer):  # browsers open connections in advance and leave them idle
        allow_reuse_address = True
    try:
        server = ReusableHTTPServer(('localhost', args.port), DevHandler)
    except OSError as exc:
        sys.exit(f'Cannot use port {args.port}: {exc.strerror}. Stop the other server or choose another one with --port.')
    print(f'Serving .dev-dist on http://localhost:{args.port}')

    def rebuild():
        code, out, err = build_dev(args.minify)
        if code != 0:
            print('Build failed:')
            print(out + err)
        else:
            print('Build OK')

    rebuild()

    def signal_handler(sig, frame):
        print('\nStopping dev server')
        server.server_close()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)

    def watcher():
        watch_sources(rebuild)

    t = threading.Thread(target=watcher, daemon=True)
    t.start()

    server.serve_forever()

if __name__ == '__main__':
    main()
