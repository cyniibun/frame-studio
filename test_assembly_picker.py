import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import assembly

class PickerTests(unittest.TestCase):
    def test_cross_bank_replacement_snapshots_asset_and_preserves_timing(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(Path(tmp)/'assembly');source=Path(tmp)/'new.mp4';source.write_bytes(b'clip')
            d=store.create({'title':'Test','audio':{'duration':3},'assets':[{'id':'old','duration':5}],'sequence':[{'clip_id':'old','in':0,'frames':90}],'frames':90})
            studio=SimpleNamespace(assembly_store=store,bank=lambda:[{'id':'new','title':'New scene','source_name':'Different bank','source_id':'bank2'}],bank_clip=lambda key:source)
            with patch('clipper.probe',return_value={'format':{'duration':'6'},'streams':[{'codec_type':'video','duration':'6'}]}):
                saved=assembly.replace_clip(studio,{'id':d['id'],'revision':1,'index':0,'clip_id':'new','in':1.25})
            self.assertEqual(saved['sequence'][0],{'clip_id':'new','in':1.25,'frames':90,'at':0,'speed':1});self.assertEqual(saved['assets'][-1]['source']['bytes'],4)
            with self.assertRaisesRegex(ValueError,'another'):assembly.replace_clip(studio,{'id':d['id'],'revision':1,'index':0,'clip_id':'new','in':0})
    def test_reroll_preserves_slot_lengths_and_avoids_current_and_used(self):
        d={'frames':90,'sequence':[{'clip_id':'a','in':0,'frames':30,'at':0},{'clip_id':'b','in':0,'frames':60,'at':30}], 'assets':[{'id':x,'duration':4} for x in 'abcd']}
        result=assembly.reroll(d,[0,1]);self.assertEqual({c['clip_id'] for c in result},{'c','d'});self.assertEqual([c['frames'] for c in result],[30,60])
        with self.assertRaises(ValueError):assembly.reroll({**d,'assets':d['assets'][:2]},[0])


    def test_batch_uses_distinct_hooks_and_draws_from_the_full_pool(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(Path(tmp))
            ids=[str(i) for i in range(320)]
            studio=SimpleNamespace(
                assembly_store=store,
                audio_store=SimpleNamespace(
                    detail=lambda key:{'id':key,'title':'Test song','revision':1,'duration':20,'source':{},'words':[]},
                    media=lambda key:None,
                ),
                bank=lambda:[{'id':key} for key in ids],
            )
            with patch('assembly.asset_snapshot',side_effect=lambda studio,key,bank:{'id':key,'duration':3}) as inspect:
                drafts=assembly.create_draft(studio,{'song_id':'song','clips':ids,'start':0,'end':20,'count':10,
                    'hooks':[f'Hook {i}' for i in range(10)],'aesthetic':'Girlie pop'},batch=True)
            self.assertEqual(inspect.call_count,320)
            self.assertEqual(len({d['hook'] for d in drafts}),10)
            self.assertEqual(len({c['clip_id'] for d in drafts for c in d['sequence']}),100)
            self.assertTrue(all(d['frames']==600 and d['aesthetic']=='Girlie pop' for d in drafts))
