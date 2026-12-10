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
        # Nothing else in the pool: a new section of the same clip instead of an error.
        again=assembly.reroll({**d,'assets':d['assets'][:2]},[0])
        self.assertEqual((again[0]['clip_id'],again[0]['frames']),('a',30));self.assertGreaterEqual(abs(again[0]['in']-0),2)

    def stretch(self,duration,need=15,start=0):
        return {'frames':need*30,'mode':'stretchtok','reuse':True,'sequence':[{'clip_id':'only','in':start,'frames':need*30,'speed':1,'at':0}],
                'assets':[{'id':'only','duration':duration}]}
    def test_single_clip_stretchtok_gets_a_new_section_of_the_same_clip(self):
        import random
        for seed in range(25):
            cut=assembly.reroll(self.stretch(438,start=100),[0],rng=random.Random(seed))[0]
            self.assertEqual((cut['clip_id'],cut['frames']),('only',450))
            self.assertTrue(0<=cut['in']<=438-15,cut['in'])
            self.assertGreaterEqual(abs(cut['in']-100),2,'a new take starts somewhere else')
    def test_a_clip_with_no_room_for_another_section_says_so_plainly(self):
        with self.assertRaisesRegex(ValueError,'No other take fits'):
            assembly.reroll(self.stretch(16),[0])
    def test_bank_clips_come_before_a_new_section_and_are_snapshotted(self):
        import random
        bank=[{'id':'tooshort','duration':9},{'id':'fresh','duration':40}]
        seen=[]
        def snapshot(key):seen.append(key);return {'id':key,'duration':40,'title':'Fresh'}
        seq,assets=assembly.reroll_with_assets(self.stretch(438),[0],extra=bank,snapshot=snapshot,rng=random.Random(1))
        self.assertEqual(seq[0]['clip_id'],'fresh');self.assertEqual(seen,['fresh'])
        self.assertEqual([a['id'] for a in assets],['only','fresh'])
        self.assertTrue(0<=seq[0]['in']<=25)
    def test_bank_clips_already_tried_come_after_unseen_ones(self):
        import random
        bank=[{'id':'tried','duration':40},{'id':'new','duration':40}]
        d={**self.stretch(438),'clip_history':{'tried':2}}
        for seed in range(10):
            seq,_=assembly.reroll_with_assets(d,[0],extra=bank,snapshot=lambda k:{'id':k,'duration':40},rng=random.Random(seed))
            self.assertEqual(seq[0]['clip_id'],'new')
    def test_a_bank_clip_that_turns_out_too_short_is_skipped(self):
        bank=[{'id':'liar','duration':40}]
        seq,assets=assembly.reroll_with_assets(self.stretch(438),[0],extra=bank,snapshot=lambda k:{'id':k,'duration':5})
        self.assertEqual(seq[0]['clip_id'],'only');self.assertEqual([a['id'] for a in assets],['only'])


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

class NewTakeRouteTests(unittest.TestCase):
    def test_new_take_pulls_an_unused_clip_from_the_recipe_collection(self):
        import random
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(Path(tmp)/'assembly');source=Path(tmp)/'fresh.mp4';source.write_bytes(b'clip')
            d=store.create({'title':'GT-R','audio':{'duration':15},'assets':[{'id':'only','duration':438}],'mode':'stretchtok','reuse':True,
                            'sequence':[{'clip_id':'only','in':100,'frames':450}],'frames':450,'recipe_id':'r1'})
            bank=[{'id':'only','duration':438,'source_id':'s1','kind':'clip','title':'Only','source_name':'S'},
                  {'id':'fresh','duration':60,'source_id':'s2','kind':'clip','title':'Fresh','source_name':'S2'},
                  {'id':'elsewhere','duration':90,'source_id':'s3','kind':'clip','title':'Not in recipe','source_name':'S3'}]
            studio=SimpleNamespace(assembly_store=store,bank=lambda:bank,bank_clip=lambda key:source,collections=lambda:[{'id':'c1','clips':['only','fresh']}],
                                   recipe_store=SimpleNamespace(get=lambda key:{'id':'r1','banks':['collection:c1']}))
            with patch('clipper.probe',return_value={'format':{'duration':'60'},'streams':[{'codec_type':'video','duration':'60'}]}):
                saved=assembly.reroll_draft(studio,{'id':d['id'],'revision':1,'indices':[0]},rng=random.Random(3))
            self.assertEqual(saved['sequence'][0]['clip_id'],'fresh')
            self.assertEqual({a['id'] for a in saved['assets']},{'only','fresh'})
            self.assertEqual(saved['clip_history'],{'only':1})
            # The collection is used up: the next New take is a new section of a clip already in the draft.
            again=assembly.reroll_draft(studio,{'id':d['id'],'revision':2,'indices':[0]},rng=random.Random(3))
            self.assertIn(again['sequence'][0]['clip_id'],{'only','fresh'})
            self.assertNotEqual((again['sequence'][0]['clip_id'],again['sequence'][0]['in']),(saved['sequence'][0]['clip_id'],saved['sequence'][0]['in']))

