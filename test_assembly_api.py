import json
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import clipping_app as app

class AssemblyAPI(unittest.TestCase):
    def test_drafts_hooks_and_media_are_scoped(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(app,'ROOT',Path(tmp)):
            studio=app.Studio()
            server=ThreadingHTTPServer(('127.0.0.1',0),app.handler_for(studio));threading.Thread(target=server.serve_forever,daemon=True).start()
            base=f'http://127.0.0.1:{server.server_port}/{studio.token}/'
            def request(path,data=None):
                req=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'})
                with urllib.request.urlopen(req) as response:return json.load(response)
            try:
                self.assertEqual(request('api/assembly'),[])
                hook=request('api/hooks',{'text':'Test hook'})
                self.assertEqual(request('api/hooks')[0]['id'],hook['id'])
                with self.assertRaises(urllib.error.HTTPError):request('api/assembly/reveal',{'id':'../x'})
                with self.assertRaises(urllib.error.HTTPError):request('api/assembly/media/unknown/preview')
                with self.assertRaises(urllib.error.HTTPError):request('api/assembly/save',{'id':'../x','revision':1,'changes':{}})
            finally:server.shutdown();server.server_close()

    def test_convert_route_turns_a_clip_into_a_stack(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(app,'ROOT',Path(tmp)):
            studio=app.Studio()
            photos=[{'id':f'p{i}','width':1080,'height':1920} for i in range(6)]
            draft=studio.assembly_store.create({'title':'Mixed','audio':{},'assets':[{'id':'a','duration':5},{'id':'b','duration':5}],
                'photo_assets':photos,'photo_sets':[['p0','p1','p2'],['p3','p4','p5']],'photo_bpm':135,'frames':60,
                'sequence':[{'clip_id':'a','in':0,'frames':30},{'clip_id':'b','in':0,'frames':30}]})
            server=ThreadingHTTPServer(('127.0.0.1',0),app.handler_for(studio));threading.Thread(target=server.serve_forever,daemon=True).start()
            base=f'http://127.0.0.1:{server.server_port}/{studio.token}/'
            try:
                req=urllib.request.Request(base+'api/assembly/convert',data=json.dumps({'id':draft['id'],'revision':1,'index':1,'to':'stack'}).encode(),headers={'Content-Type':'application/json'})
                with urllib.request.urlopen(req) as response:saved=json.load(response)
                self.assertEqual((saved['revision'],saved['sequence'][1]['type'],saved['sequence'][1]['frames']),(2,'stack',30))
                stale=urllib.request.Request(base+'api/assembly/convert',data=json.dumps({'id':draft['id'],'revision':1,'index':0,'to':'flash'}).encode(),headers={'Content-Type':'application/json'})
                with self.assertRaises(urllib.error.HTTPError):urllib.request.urlopen(stale)
            finally:server.shutdown();server.server_close()

    def test_live_preview_sources_are_scoped_to_the_draft(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'ROOT', Path(tmp)):
            studio = app.Studio()
            clip = Path(tmp) / 'source.mp4'
            clip.write_bytes(b'test clip')
            source = app.engine.clipper.signature(clip)
            draft = {'audio': {}, 'assets': [{'id': 'known', 'source': source}]}
            with patch.object(studio.assembly_store, 'detail', return_value=draft):
                self.assertEqual(studio.assembly_source('draft', 'known'), clip.resolve())
                with self.assertRaisesRegex(ValueError, 'unavailable'):
                    studio.assembly_source('draft', 'not-in-draft')
                clip.write_bytes(b'changed clip')
                with self.assertRaisesRegex(ValueError, 'missing or changed'):
                    studio.assembly_source('draft', 'known')

    def test_bulk_draft_actions_report_individual_failures(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app,'ROOT',Path(tmp)):
            studio=app.Studio()
            ids=['a'*32,'b'*32,'c'*32]
            for action, method in [('delete','delete_draft'),('export','assembly_job')]:
                with patch.object(studio,method,side_effect=[{}, ValueError('Render in progress'), {}]) as run:
                    result=studio.bulk_drafts({'ids':ids,'action':action})
                    self.assertEqual(result['succeeded'],[ids[0],ids[2]])
                    self.assertEqual(result['failed'],[{'id':ids[1],'error':'Render in progress'}])
                    self.assertEqual(run.call_count,3)
            with patch.object(studio,'delete_draft') as remove:
                with self.assertRaises(ValueError):
                    studio.bulk_drafts({'ids':[ids[0],'../bad'],'action':'delete'})
                remove.assert_not_called()

    def test_disconnected_media_request_does_not_attempt_a_second_response(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app,'ROOT',Path(tmp)):
            studio=app.Studio()
            handler=object.__new__(app.handler_for(studio))
            handler.route=lambda: 'api/assembly/source/draft/clip'
            with patch.object(studio,'assembly_source',return_value=Path(tmp)/'clip.mp4'), \
                    patch.object(handler,'serve_asset',side_effect=BrokenPipeError), \
                    patch.object(handler,'send') as send:
                handler.do_GET()
                send.assert_not_called()

    def test_delete_selected_protects_draft_clips_and_deletes_others(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app,'ROOT',Path(tmp)):
            studio=app.Studio()
            keys=['a'*64,'b'*64]
            rows=[{'id':key,'_path':Path(tmp)/(key+'.mp4'),'source':str(Path(tmp)/'original.mp4')} for key in keys]
            with patch.object(studio,'bank',return_value=rows), patch.object(studio.assembly_store,'all',return_value=[
                {'title':'Protected draft','sequence':[{'clip_id':keys[0]}]}
            ]), patch.object(app,'move_to_trash') as trash:
                result=studio.delete_selected_clips({'clips':keys})
            self.assertEqual(result['deleted'],[keys[1]])
            self.assertEqual(result['failed'][0]['id'],keys[0])
            trash.assert_called_once_with(rows[1]['_path'])

    def test_selected_transcripts_are_scoped_and_reused(self):
        import clip_tag_worker as worker

        with tempfile.TemporaryDirectory() as tmp, patch.object(app,'ROOT',Path(tmp)), patch.object(worker,'ROOT',Path(tmp)):
            studio=app.Studio()
            keys=['a'*64,'b'*64,'c'*64]
            rows=[{'id':key,'_path':Path(tmp)/(key+'.mp4'),'title':key} for key in keys]
            for row in rows:
                row['_path'].write_bytes(b'fixture')
            studio.tag_store.root.mkdir()
            job={'clips':keys[:2]}
            def transcribe(command, check):
                if '_transcribe' in command:
                    Path(command[-1]).write_text('{"segments":[{"start":0,"end":1,"text":"Hello"}]}')
            with patch.object(studio,'bank',return_value=rows), patch.object(worker,'probe',
                    side_effect=[{'streams':[{'codec_type':'audio'}]},{'streams':[]}]), patch.object(worker,'run_cancellable',side_effect=transcribe) as run:
                worker.transcribe_selection(studio,job,lambda:None)
                worker.transcribe_selection(studio,job,lambda:None)
                self.assertEqual(run.call_count,2)
            with patch.object(studio,'bank_clip',side_effect=lambda key:next(row['_path'] for row in rows if row['id']==key)):
                self.assertEqual(studio.clip_transcript(keys[0])['segments'][0]['text'],'Hello')
                self.assertTrue(studio.clip_transcript(keys[1])['no_audio'])
                self.assertEqual(studio.clip_transcript(keys[2]),{})
                rows[0]['_path'].write_bytes(b'changed footage')
                self.assertEqual(studio.clip_transcript(keys[0]),{})


class RecipeAPI(unittest.TestCase):
    def test_recipe_routes_save_list_run_and_refuse_stale_saves(self):
        import assembly
        with tempfile.TemporaryDirectory() as tmp,patch.object(app,'ROOT',Path(tmp)):
            studio=app.Studio()
            server=ThreadingHTTPServer(('127.0.0.1',0),app.handler_for(studio));threading.Thread(target=server.serve_forever,daemon=True).start()
            base=f'http://127.0.0.1:{server.server_port}/{studio.token}/'
            def request(path,data=None):
                req=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'})
                with urllib.request.urlopen(req) as response:return json.load(response)
            recipe={'name':'MONEY','aesthetic':'MONEY','banks':['bank:src1'],'songs':['s1'],'hooks':'One\nTwo\nThree',
                    'look':{'reframe':'3:4','film_bars':23,'hook_style':{**assembly.HOOK_STYLE,'invert':True}},'count':2}
            try:
                saved=request('api/recipes/save',{'recipe':recipe})
                listed=request('api/recipes')
                self.assertEqual([(r['id'],r['hooks_left']) for r in listed['recipes']],[(saved['id'],3)])
                self.assertEqual(listed['job']['phase'],'idle')
                with patch.object(studio.recipe_runner,'start',return_value={'phase':'running','recipe_id':saved['id']}) as start:
                    self.assertEqual(request('api/recipes/run',{'id':saved['id']})['phase'],'running')
                start.assert_called_once_with(saved['id'], None)
                copy=request('api/recipes/duplicate',{'id':saved['id']})
                self.assertEqual(copy['name'],'MONEY copy')
                self.assertEqual(request('api/recipes/delete',{'id':copy['id']}),{'ok':True})
                request('api/recipes/save',{'recipe':{**recipe,'id':saved['id'],'revision':1,'name':'Renamed'}})
                with self.assertRaises(urllib.error.HTTPError) as stale:
                    request('api/recipes/save',{'recipe':{**recipe,'id':saved['id'],'revision':1}})
                self.assertEqual(stale.exception.code,400)
                self.assertIn('another window',json.load(stale.exception)['error'])
                self.assertEqual(request('api/recipes/job')['phase'],'idle')
                self.assertEqual(request('api/recipes/cancel',{})['phase'],'idle')
            finally:server.shutdown();server.server_close()
