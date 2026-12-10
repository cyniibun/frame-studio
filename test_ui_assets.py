"""Every local script and stylesheet that ui/index.html loads must actually be served by Frame's server."""
import re
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch


class UiAssetsServed(unittest.TestCase):
    def test_every_script_and_stylesheet_in_index_is_served(self):
        import clipping_app as app
        real_ui = Path(app.ROOT) / 'ui'
        html = (real_ui / 'index.html').read_text(encoding='utf-8')
        found = re.findall(r'<script[^>]*\bsrc="([^"]+)"', html) + re.findall(r'<link[^>]*\bhref="([^"]+\.css)"', html)
        assets = [name for name in found if not re.match(r'^(?:[a-z]+:)?//|^/', name)]
        self.assertTrue(assets, 'index.html should reference local assets')
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        (Path(tmp.name) / 'ui').symlink_to(real_ui)
        patcher = patch.object(app, 'ROOT', Path(tmp.name));patcher.start();self.addCleanup(patcher.stop)
        studio = app.Studio()
        server = ThreadingHTTPServer(('127.0.0.1', 0), app.handler_for(studio))
        thread = threading.Thread(target=server.serve_forever, daemon=True);thread.start()
        self.addCleanup(thread.join, 5);self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        problems = []
        for name in assets:
            url = f'http://127.0.0.1:{server.server_address[1]}/{studio.token}/{name}'
            try:
                with urllib.request.urlopen(url, timeout=10) as reply:
                    kind = reply.headers.get('Content-Type', '')
                    wanted = 'text/css' if name.endswith('.css') else 'text/javascript'
                    if not kind.startswith(wanted):problems.append(f'{name}: content type {kind}')
            except urllib.error.HTTPError as error:
                problems.append(f'{name}: HTTP {error.code}')
        self.assertEqual(problems, [])


if __name__ == '__main__':
    unittest.main()
