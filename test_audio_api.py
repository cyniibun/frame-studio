import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.request
import urllib.error
import wave
from http.server import ThreadingHTTPServer
import clipping_app as app


class AudioAPITests(unittest.TestCase):
    def test_referenced_audio_ranges_updates_and_snapshot_are_scoped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'song.wav'
            with wave.open(str(source),'wb') as f:f.setparams((1,2,8000,0,'NONE',''));f.writeframes(b'\0\0'*16000)
            with patch.object(app,'ROOT',root):
                studio=app.Studio();song=studio.audio_store.add(source)
                server=ThreadingHTTPServer(('127.0.0.1',0),app.handler_for(studio));thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
                base=f'http://127.0.0.1:{server.server_port}/{studio.token}/'
                def post(route,body):
                    with urllib.request.urlopen(urllib.request.Request(base+'api/'+route,data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})) as response:return json.load(response)
                try:
                    with urllib.request.urlopen(urllib.request.Request(base+'audio-media/'+song['id'],headers={'Range':'bytes=0-3'})) as response:
                        self.assertEqual(response.status,206);self.assertEqual(response.read(),b'RIFF')
                    with self.assertRaises(urllib.error.HTTPError):urllib.request.urlopen(base+'audio-media/not-known')
                    saved=post('audio/save',{'id':song['id'],'revision':0,'changes':{'sections':[{'name':'Cut','start':.125,'end':1.5}]}})
                    snapshot=post('audio/snapshot',{'id':song['id'],'section':saved['sections'][0]['id']})
                    self.assertEqual(snapshot['snapshot']['duration'],1.375)
                    self.assertEqual(len(list((root/'output'/'drafts').glob('audio_*.json'))),1)
                    source.write_bytes(b'changed')
                    with self.assertRaises(urllib.error.HTTPError):urllib.request.urlopen(base+'audio-media/'+song['id'])
                finally:server.shutdown();server.server_close()
