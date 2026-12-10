import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import assembly

class AssemblyTests(unittest.TestCase):
    def test_film_bars_save_and_reject_invalid_sizes(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(Path(tmp)/'assembly')
            draft=store.create({'title':'Film bars','audio':{},'assets':[{'id':'a','duration':2}],
                                'sequence':[{'clip_id':'a','in':0,'frames':30}], 'frames':30})
            saved=store.update(draft['id'],draft['revision'],{'film_bars':12})
            self.assertEqual(store.detail(draft['id'])['film_bars'],12)
            self.assertIn('h=77:',assembly.film_bars_filter(saved,640))
            self.assertEqual(assembly.film_bars_filter({'film_bars':0},640),'')
            for value in (-1,36,True,float('nan')):
                with self.assertRaisesRegex(ValueError,'film bars'):
                    store.update(draft['id'],saved['revision'],{'film_bars':value})

    def test_mirror_saves_as_a_draft_setting_and_existing_drafts_stay_unflipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(Path(tmp)/'assembly')
            draft=store.create({'title':'Mirror','audio':{},'assets':[{'id':'a','duration':2}],
                                'sequence':[{'clip_id':'a','in':0,'frames':30}], 'frames':30})
            self.assertNotIn('mirror',draft)
            self.assertEqual(assembly.mirror_filter(draft),'')
            saved=store.update(draft['id'],draft['revision'],{'mirror':True})
            self.assertIs(store.detail(draft['id'])['mirror'],True)
            self.assertEqual(assembly.mirror_filter(saved),'hflip,')
            for value in (1,'yes',None):
                with self.assertRaisesRegex(ValueError,'mirror'):
                    store.update(draft['id'],saved['revision'],{'mirror':value})
            off=store.update(draft['id'],saved['revision'],{'mirror':False})
            self.assertEqual(assembly.mirror_filter(off),'')

    def test_sequence_frame_coverage_eligibility_and_shortage(self):
        pool=[{'id':'short','duration':1},{'id':'long','duration':4},{'id':'other','duration':4}]
        seq=assembly.sequence(pool,90,[0,1.5,3],reuse=False)
        self.assertEqual([x['clip_id'] for x in seq],['long','other'])
        self.assertEqual(sum(x['frames'] for x in seq),90)
        with self.assertRaisesRegex(ValueError,'pool'):assembly.sequence(pool,180,[0,2,4,6])
        self.assertEqual(sum(x['frames'] for x in assembly.sequence(pool,180,[0,2,4,6],True)),180)
    def test_validation_reflows_and_rejects_short_coverage(self):
        assets=[{'id':'a','duration':5}]
        seq=assembly.validate_sequence([{'clip_id':'a','in':1,'frames':60},{'clip_id':'a','in':0,'frames':30}],assets,90)
        self.assertEqual(seq[1]['at'],60)
        with self.assertRaises(ValueError):assembly.validate_sequence(seq,assets,100)
        with self.assertRaises(ValueError):assembly.validate_sequence([{'clip_id':'a','in':4,'frames':60}],assets,60)
    def test_store_revisions_whitelist_and_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(Path(tmp))
            draft=store.create({'title':'Draft','audio':{'duration':3},'assets':[{'id':'a','duration':4}], 'sequence':[{'clip_id':'a','in':0,'frames':90}], 'frames':90})
            saved=store.update(draft['id'],1,{'title':'Changed','hook':'Text'})
            self.assertEqual(saved['revision'],2)
            # Created stays put across edits; drafts saved before the field use their folder's creation time.
            self.assertEqual(saved['created'],draft['created']);self.assertGreaterEqual(saved['updated'],saved['created'])
            legacy={k:v for k,v in saved.items() if k!='created'}
            self.assertAlmostEqual(store.created(legacy),os.stat(Path(tmp)/draft['id']).st_birthtime,places=3)
            with self.assertRaisesRegex(ValueError,'another'):store.update(draft['id'],1,{'title':'Old'})
            with self.assertRaises(ValueError):store.update(draft['id'],2,{'audio':{}})
            self.assertEqual(store.detail(draft['id'])['audio']['duration'],3)
            with self.assertRaises(ValueError):store.detail('../x')
    def test_hook_provenance_and_unknown_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(Path(tmp));hook=store.save_hook({'text':'Example','account':'example','url':'https://www.tiktok.com/@example/video/1','observed':'2026-11-14'})
            self.assertEqual(hook['status'],'untested adaptation')
            self.assertNotIn('views',hook)
            with self.assertRaises(ValueError):store.save_hook({'text':'x','url':'javascript:alert(1)'})

if __name__=='__main__':unittest.main()

class ReuseTests(unittest.TestCase):
    def test_reuse_cycles_through_the_pool_before_repeating(self):
        pool=[{'id':name,'duration':8} for name in 'abc']
        seq=assembly.sequence(pool,300,[0,2,4,6,8],reuse=True)
        self.assertEqual([cut['clip_id'] for cut in seq],['a','b','c','a','b'])

    def test_reuse_still_fills_when_only_one_clip_fits(self):
        pool=[{'id':'short','duration':1},{'id':'long','duration':8}]
        seq=assembly.sequence(pool,120,[0,2],reuse=True)
        self.assertEqual([cut['clip_id'] for cut in seq],['long','long'])


class RenderTests(unittest.TestCase):
    def test_caption_escape_and_line_grouping(self):
        import assembly_worker as worker
        content=worker.captions({'format':'portrait','frames':90,'hook':'hello {tag} \\ world','hook_size':52,'hook_position':'upper','hook_end':2,'lyrics':True,'audio':{'words':[{'text':'One','line':0,'start':0,'end':1},{'text':'two','line':0,'start':1,'end':2}]}},1080,1920)
        self.assertIn('One two',content)
        self.assertIn('hello \\{tag\\}',content)
    def test_replaced_asset_is_rejected(self):
        import assembly_worker as worker
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'clip.mp4';path.write_bytes(b'a')
            identity=__import__('clipper').signature(path);path.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'changed'):worker.verify(identity)

class TextStyleTests(unittest.TestCase):
    def test_style_validation_and_render_instructions(self):
        import assembly_worker
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(Path(tmp));d=store.create({'title':'Styled','audio':{'duration':1,'words':[]},'assets':[{'id':'a','duration':2}], 'sequence':[{'clip_id':'a','in':0,'frames':30}],'frames':30})
            style={**d['hook_style'],'color':'#00ff88','opacity':80,'case':'upper','font':'serif','italic':True}
            saved=store.update(d['id'],1,{'hook':'hello','hook_style':style})
            ass=assembly_worker.captions(saved,1080,1920);self.assertIn('HELLO',ass);self.assertIn('&H3388FF00',ass);self.assertIn('Georgia',ass)
            with self.assertRaises(ValueError):store.update(d['id'],2,{'hook_style':{**style,'color':'{bad}'}})


class StorageAndPlacementTests(unittest.TestCase):
    def test_clear_previews_preserves_active_jobs_and_saved_drafts(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(tmp)
            fixture={'title':'Draft','frames':30,'audio':{},'assets':[{'id':'a','duration':2}],
                     'sequence':[{'clip_id':'a','frames':30,'in':0}]}
            draft,active=[store.create(fixture) for _ in range(2)]
            for d in (draft,active):
                (store.folder(d['id'])/'preview.mp4').write_bytes(b'preview')
            export=Path(tmp)/'exports'/f"{draft['id']}-r1-123.mp4"
            export.parent.mkdir()
            export.write_bytes(b'export')
            with patch.object(store,'job',side_effect=lambda key:{'phase':'running'} if key==active['id'] else {}):
                self.assertEqual(store.storage()['preview_bytes'],7)
                self.assertEqual(store.clear_previews()['files'],1)
            self.assertEqual(store.detail(draft['id']),draft)
            self.assertTrue(export.exists())
            self.assertTrue((store.folder(active['id'])/'preview.mp4').exists())
            self.assertEqual(store.clear_previews()['files'],1)
            self.assertEqual(store.clear_previews()['files'],0)

    def test_hidden_positions_keep_text_and_exclude_it_from_render(self):
        import assembly_worker
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(tmp)
            d=store.create({'title':'Positions','frames':30,'hook':'my hook','lyrics':True,
                'audio':{'words':[{'text':'my lyric','start':0,'end':1,'line':0}]},
                'assets':[{'id':'a','duration':2}],'sequence':[{'clip_id':'a','frames':30,'in':0}]})
            hidden=store.update(d['id'],1,{'hook_position':'hidden','lyric_position':'hidden'})
            self.assertEqual(hidden['hook'],'my hook')
            self.assertNotIn('Dialogue:',assembly_worker.captions(hidden,1080,1920))
            visible=store.update(d['id'],2,{'hook_position':'middle','lyric_position':'lower'})
            self.assertIn('my hook',assembly_worker.captions(visible,1080,1920))
            self.assertIn('my lyric',assembly_worker.captions(visible,1080,1920))


class AestheticMoveTests(unittest.TestCase):
    def test_moves_legacy_draft_without_invalidating_render_or_autosave(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(tmp)
            draft=store.create({'title':'Legacy draft','audio':{},'frames':30,
                'assets':[{'id':'a','duration':2}],'sequence':[{'clip_id':'a','frames':30,'in':0}]})
            self.assertEqual(store.move(draft['id'],' Sports ')['aesthetic'],'Sports')
            moved=store.detail(draft['id'])
            self.assertEqual(moved['aesthetic'],'Sports')
            self.assertEqual(moved['revision'],draft['revision'])
            self.assertEqual(moved['sequence'],draft['sequence'])
            saved=store.update(draft['id'],draft['revision'],{'hook':'Edited in another window'})
            self.assertEqual(saved['aesthetic'],'Sports')
            with self.assertRaises(ValueError):
                store.move(draft['id'],'\n')


class SpeedTests(unittest.TestCase):
    def test_speed_changes_coverage_without_changing_timeline(self):
        pool=[{'id':'long','duration':7},{'id':'short','duration':3}]
        cut={'clip_id':'long','in':1,'frames':90,'speed':2}
        self.assertEqual(assembly.validate_sequence([cut],pool,90),[{**cut,'at':0}])
        with self.assertRaisesRegex(ValueError,'Only 5.'):
            assembly.validate_sequence([{**cut,'in':1.1}],pool,90)
        with self.assertRaises(ValueError):
            assembly.validate_sequence([{**cut,'speed':True}],pool,90)
        with self.assertRaisesRegex(ValueError,'No other take fits'):
            assembly.reroll({'sequence':[cut],'assets':pool,'frames':90},[0])


class HookDefaultsTests(unittest.TestCase):
    def test_new_hooks_use_four_point_outline_and_existing_styles_are_retained(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(tmp)
            values={'title':'Hook default','frames':30,'audio':{},'assets':[{'id':'a','duration':2}],
                    'sequence':[{'clip_id':'a','frames':30,'in':0}]}
            draft=store.create(values)
            self.assertEqual(draft['hook_style']['outline'],4)
            self.assertEqual(draft['hook_position'],'middle')
            self.assertEqual(draft['hook_size'],60)
            self.assertEqual(draft['hook_style']['wrap_width'],118)
            self.assertEqual(draft['lyric_style']['outline'],3)
            saved=store.create({**values,'hook_style':{**assembly.STYLE,'outline':2}})
            self.assertEqual(store.detail(saved['id'])['hook_style']['outline'],2)

class BalancedPoolTests(unittest.TestCase):
    def test_overflow_draft_keeps_small_banks_and_mixes_sources(self):
        from collections import Counter
        from types import SimpleNamespace

        bank = {
            f'{source}-{i}': {'id': f'{source}-{i}', 'source_id': source, 'duration': 3}
            for source, count in [('large', 2500), ('medium', 1200), ('small', 4)]
            for i in range(count)
        }
        with tempfile.TemporaryDirectory() as tmp:
            audio = SimpleNamespace(detail=lambda key: {'id': key}, media=lambda key: None,
                snapshot=lambda *args: {'duration': 12, 'song_title': 'Test', 'section': {'start': 0, 'end': 12}})
            studio = SimpleNamespace(audio_store=audio, bank=lambda: bank.values(), assembly_store=assembly.Store(tmp))
            with patch.object(assembly, 'asset_snapshot', side_effect=lambda _studio, key, rows: rows[key]):
                draft = assembly.create_draft(studio, {'clips': list(bank), 'song_id': 'song',
                    'section_id': 'section', 'interval': 2})
            self.assertEqual(Counter(a['source_id'] for a in draft['assets']),
                             {'large': 998, 'medium': 998, 'small': 4})
            self.assertEqual(Counter(bank[c['clip_id']]['source_id'] for c in draft['sequence']),
                             {'large': 2, 'medium': 2, 'small': 2})


class ExportLocationTests(unittest.TestCase):
    def test_storage_lists_garage_and_legacy_exports(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(Path,'home',return_value=Path(temp)):
            export_folder=Path(temp)/'Library'/'Frame Exports'
            with patch.object(assembly,'EXPORT_FOLDER',export_folder):
                self.check_export_folders(temp, export_folder)

    def check_export_folders(self, temp, export_folder):
        store=assembly.Store(Path(temp)/'storage')
        new=export_folder/('DJ set - '+'a'*32+'-r1-123.mp4')
        old=store.root/'exports'/('b'*32+'-r1-122.mp4')
        for path in (new,old):
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(b'finished export')
            self.assertEqual(store.export_path(path.name),path)
        self.assertEqual({file['name'] for file in store.storage()['exports']},{new.name,old.name})
        with self.assertRaises(ValueError):
            store.export_path('../unrelated.mp4')


class RecipeBuildingBlockTests(unittest.TestCase):
    def test_validate_look_fills_defaults_and_rejects_bad_values(self):
        look=assembly.validate_look({'reframe':'3:4','film_bars':23,'hook_style':{**assembly.HOOK_STYLE,'invert':True}})
        self.assertEqual(look['reframe'],'3:4')
        self.assertEqual(look['film_bars'],23)
        self.assertIs(look['hook_style']['invert'],True)
        self.assertEqual(look['lyric_size'],46)
        self.assertEqual(set(look),set(assembly.LOOK_KEYS))
        self.assertIs(look['mirror'],False)
        self.assertIs(assembly.validate_look({'mirror':True})['mirror'],True)
        with self.assertRaisesRegex(ValueError,'film bars'):assembly.validate_look({'film_bars':36})
        with self.assertRaisesRegex(ValueError,'mirror'):assembly.validate_look({'mirror':'on'})
        with self.assertRaisesRegex(ValueError,'crop'):assembly.validate_look({'reframe':'2:1'})
        with self.assertRaises(ValueError):assembly.validate_look({'hook_end':3})

    def test_build_variant_applies_look_and_shares_usage(self):
        from types import SimpleNamespace
        ids=[f'c{i}' for i in range(20)]
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(tmp)
            studio=SimpleNamespace(assembly_store=store,bank=lambda:[{'id':key} for key in ids],
                audio_store=SimpleNamespace(detail=lambda key:{'id':key,'title':'Song','revision':1,'duration':10,'source':{},'words':[]},media=lambda key:None))
            look={'reframe':'3:4','film_bars':23,'hook_style':{**assembly.HOOK_STYLE,'invert':True}}
            with patch.object(assembly,'asset_snapshot',side_effect=lambda _s,key,rows:{'id':key,'duration':3}):
                pool=assembly.run_pool(studio,ids,[])
            snapshot=assembly.song_snapshot(studio,'song',start=0,end=10)
            drafts=[assembly.build_variant(studio,pool,snapshot,hook=f'Hook {i}',title=f'T{i}',aesthetic='MONEY',use_beats=False,interval=2,reuse=False,look=look) for i in range(2)]
            for draft in drafts:
                saved=store.detail(draft['id'])
                self.assertEqual(saved['reframe'],'3:4')
                self.assertEqual(saved['film_bars'],23)
                self.assertIs(saved['hook_style']['invert'],True)
                self.assertEqual(saved['hook_end'],saved['frames']/30)
                self.assertEqual(saved['aesthetic'],'MONEY')
            first,second=({c['clip_id'] for c in d['sequence']} for d in drafts)
            self.assertFalse(first&second)
