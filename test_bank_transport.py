import gzip
import io
import json
import unittest
from types import SimpleNamespace
from clipping_app import handler_for

class BankTransport(unittest.TestCase):
    def test_catalog_negotiates_gzip_without_changing_json(self):
        rows = [{'title': 'Clip', 'id': str(i)} for i in range(1000)]
        studio = SimpleNamespace(token='test', bank=lambda **kw: rows)
        cls = handler_for(studio)
        for route in ('bank', 'assembly/catalog'):
            for accept in ('identity', 'gzip;q=0, identity', 'gzip'):
                h = object.__new__(cls)
                h.headers = {'Accept-Encoding': accept}
                h.route = lambda: 'api/' + route
                h.wfile = io.BytesIO()
                headers = {}
                h.send_response = lambda status: self.assertEqual(status, 200)
                h.send_header = headers.__setitem__
                h.end_headers = lambda: None
                h.do_GET()
                expected = 'gzip' if accept == 'gzip' else None
                self.assertEqual(headers.get('Content-Encoding'), expected)
                body = h.wfile.getvalue()
                self.assertEqual(json.loads(gzip.decompress(body) if expected else body), rows)
