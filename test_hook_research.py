import json
from pathlib import Path
import tempfile
import unittest
import assembly
import hook_research

class HookResearchTests(unittest.TestCase):
    def test_daily_sync_preserves_evidence_deduplicates_and_survives_missing_feed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);monitor=root/'monitor';monitor.mkdir();store=assembly.Store(root/'assembly')
            post={'url':'https://www.tiktok.com/@example/video/123','observed_date':'2026-11-13','on_screen_text':'Source hook','views_profile':100,'shares':12,'visual':'Manager reaction'}
            state={'checked_date':'2026-11-14','coverage':'Screenshots only','new_posts':[post],'metric_observations':[{'url':post['url'],'date':'2026-11-14','views_display':'1.2K'}], 'hook_candidates':[{'text':'Adapted hook','source_url':post['url'],'tags':'house, IDs','reason':'Reaction setup'}]}
            (monitor/'state.json').write_text(json.dumps(state))
            result=hook_research.sync(store,[monitor]);self.assertEqual(result['source_count'],1)
            hooks=store.hooks();self.assertEqual(len(hooks),2);self.assertEqual(hooks[0]['source_text'],'Source hook')
            adapted=next(h for h in hooks if h['text']=='Adapted hook');self.assertEqual(adapted['status'],'untested adaptation');self.assertEqual(adapted['metrics']['shares'],12)
            self.assertEqual(adapted['metrics_date'],'2026-11-13');self.assertEqual(adapted['views_date'],'2026-11-14')
            hook_research.sync(store,[monitor]);self.assertEqual(len(store.hooks()),2)
            state['new_posts'][0]['views_profile']=300;(monitor/'state.json').write_text(json.dumps(state));hook_research.sync(store,[monitor]);self.assertEqual(store.hooks()[0]['metrics']['views'],300)
            (monitor/'state.json').unlink();result=hook_research.sync(store,[monitor]);self.assertFalse(result['available']);self.assertEqual(len(store.hooks()),2)
    def test_unknown_overlay_is_not_fabricated_and_candidate_requires_observed_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);store=assembly.Store(root/'assembly');monitor=root/'monitor';monitor.mkdir()
            (monitor/'state.json').write_text(json.dumps({'checked_date':'2026-11-14','new_posts':[{'url':'https://www.tiktok.com/@x/video/1','on_screen_text':None}],'hook_candidates':[{'text':'Untraceable','source_url':'https://www.tiktok.com/@x/video/unknown'}]}))
            hook_research.sync(store,[monitor]);self.assertEqual(store.hooks(),[])

    def test_caption_only_source_preserves_generation_notes_and_mirror_observations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = assembly.Store(root / 'assembly')
            url = 'https://www.tiktok.com/@label/video/1'
            (root / 'state.json').write_text('{}')
            (root / 'hook-examples.json').write_text(json.dumps([{
                'url': url, 'observed_date': '2026-11-15', 'niche': 'house-rave',
                'caption': 'A caption', 'on_screen_text': None, 'coverage': 'Public mirror',
                'views_display': '13.69K', 'likes': 711, 'comments': 34,
                'adaptations': [{'source_url': url, 'text': 'Original overlay',
                                 'niche': 'track-ids', 'premise': 'Set digging',
                                 'footage': 'DJ checking a crate'}],
            }]))
            hook_research.sync(store, [root])
            hook, = store.hooks()
            self.assertEqual(hook['status'], 'untested adaptation')
            self.assertEqual(hook['source_text'], '')
            self.assertEqual(hook['niche'], 'track-ids')
            self.assertEqual(hook['premise'], 'Set digging')
            self.assertEqual(hook['footage'], 'DJ checking a crate')
            self.assertEqual(hook['metrics'], {'views_display': '13.69K', 'likes': 711, 'comments': 34})
