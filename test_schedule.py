import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from schedule import Calendar, closed, slots, week
from schedule_worker import ScheduleWorker
from schedule_studio import StudioError
from scheduler_test_account import use_test_account as setUpModule, restore_account as tearDownModule


class Exports:
    def __init__(self, root):
        self.root = Path(root)
        self.items = []
        for index in range(4):
            key = f'{index + 1:032x}'
            name = f'Test {index + 1} - {key}-r1-{index + 100}.mp4'
            self.items.append({'name': name, 'title': f'Test {index + 1}', 'created': index + 100})
            (self.root / name).touch()

    def export_index(self):
        return [dict(item) for item in self.items if (self.root / item['name']).is_file()]

    def export_path(self, name):
        path = self.root / name
        if not path.is_file() or name not in {item['name'] for item in self.items}:
            raise ValueError('Missing export')
        return path

    def detail(self, _):
        return {'hook': 'A niche house ID', 'audio': {'song_title': 'Track', 'genre': 'deep house'}}

    def job(self, _):
        return getattr(self, 'jobs', {}).get(_, {})


class Interruption(BaseException):
    pass


class StudioFixture:
    def __init__(self, occupied=(), interrupt=False):
        self.posts = list(occupied)
        self.uploads = []
        self.interrupt = interrupt

    def list_scheduled(self):
        return self.posts[:]

    def submit(self, path, caption, slot, dry_run=False):
        if dry_run:
            return {'state': 'dry_run', 'slot': slot}
        self.uploads.append(path.name)
        post = {'slot': slot, 'post_id': str(100 + len(self.uploads)), 'caption': caption}
        self.posts.append(post)
        if self.interrupt:
            self.interrupt = False
            raise Interruption()
        return post


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.exports = Exports(temp.name)
        self.at = datetime(2026, 11, 16, 11, tzinfo=timezone.utc)
        self.calendar = Calendar(self.exports, lambda: self.at)
        self.worker = ScheduleWorker(self.calendar, self.exports.root)
        self.day = date(2026, 11, 16)
        with self.calendar.locked(write=True) as data:
            data['studio']['2026-11-17T10:00:00-05:00']={'slot':'2026-11-17T10:00:00-05:00','post_id':'99','caption':'Fixture reservation'}

    def test_phone_payload_prefers_slot_caption_then_export_caption(self):
        first, second = self.exports.items[0]['name'], self.exports.items[1]['name']
        key = slots(self.day)[3]
        self.calendar.assign(first, key)
        self.calendar.caption(key, 'slot caption #fyp')
        self.calendar.context(second, {'hook': 'edited hook', 'caption': 'phone caption'})
        draft, payload = self.calendar.phone_payload(first)
        self.assertEqual(draft, f'{1:032x}')
        self.assertEqual((payload['caption'], payload['slot'], payload['hook']), ('slot caption #fyp', key, 'A niche house ID'))
        _, payload = self.calendar.phone_payload(second)
        self.assertEqual((payload['caption'], payload['slot'], payload['hook']), ('phone caption', None, 'edited hook'))

    def test_context_caption_on_jpg_export(self):
        key = f'{9:032x}'
        name = f'Kid - {key}-r1-500.jpg'
        (self.exports.root / name).touch()
        self.exports.items.append({'name': name, 'title': 'Kid', 'created': 500})
        self.exports.detail = lambda draft: {'hook': 'kid hook', 'mode': 'image'} if draft == key else {'hook': 'h', 'audio': {}}
        self.calendar.context(name, {'caption': 'c #fyp'})
        _, payload = self.calendar.phone_payload(name)
        self.assertEqual((payload['caption'], payload['kind'], payload['hook']), ('c #fyp', 'image', 'kid hook'))
        _, video = self.calendar.phone_payload(self.exports.items[0]['name'])
        self.assertEqual(video['kind'], 'video')

    def test_phone_status_shows_on_the_export(self):
        name = self.exports.items[0]['name']
        self.exports.jobs = {f'{1:032x}': {'kind': 'phone', 'phase': 'running', 'stage': 'Sending to phone', 'phone': {'export': name}}}
        self.calendar.phone_sent(name, '/tmp/x.mp4')
        item = next(row for row in self.calendar.view(self.day)['exports'] if row['name'] == name)
        self.assertEqual(item['phone_job']['stage'], 'Sending to phone')
        self.assertTrue(item['phone_sent_at'])

    def test_remove_waiting_upload_preserves_export_and_disables_auto_ready(self):
        key = slots(self.day)[0]
        name = self.exports.items[0]['name']
        self.calendar.assign(name, key)
        with self.calendar.locked(write=True) as data:
            data['entries'][key]['phase'] = 'queued'
            data['context'][name] = {'ready': True}
        self.calendar.unassign(key)
        with self.calendar.locked() as data:
            self.assertNotIn(key, data['entries'])
            self.assertFalse(data['context'][name]['ready'])
        self.assertTrue(self.exports.export_path(name).exists())

    def test_idle_browser_reuses_session_on_queue_wake(self):
        from unittest.mock import Mock
        studio = Mock()
        studio.page.is_closed.side_effect = [False, True]
        self.worker.signal.set()
        with self.calendar.locked(write=True) as data:
            data['action'] = 'sync'
        self.worker.process = Mock()
        self.worker.hold_session(studio)
        self.worker.process.assert_called_once_with(studio, sync_only=True)
        with self.calendar.locked() as data:
            self.assertNotIn('action', data)

    def test_original_audio_clears_sound_and_manual_block(self):
        from schedule_worker import export_sound
        name = self.exports.items[0]['name']
        self.calendar.context(name, {'original_audio': True, 'manual_sound': True,
                                     'sound_url': 'https://www.tiktok.com/music/test-123'})
        with self.calendar.locked() as data:
            context = data['context'][name]
            self.assertTrue(context['original_audio'])
            self.assertFalse(context['manual_sound'])
            self.assertEqual(context['sound_url'], '')
        self.assertIsNone(export_sound(self.exports.root, dict(context, sound_url='https://www.tiktok.com/music/test-123')))

    def test_closed_studio_window_ends_quietly_and_reopens_for_queued_work(self):
        from unittest.mock import MagicMock, Mock
        key = slots(self.day)[0]
        self.calendar.assign(self.exports.items[0]['name'], key)
        with self.calendar.locked(write=True) as data:
            data['entries'][key]['phase'] = 'queued'
        opened = []
        def studio_for(profile):
            studio = MagicMock()
            studio.__enter__.return_value = studio
            studio.page.is_closed.side_effect = [False, True]
            studio.page.wait_for_timeout.side_effect = Exception('Page.wait_for_timeout: Target page, context or browser has been closed')
            opened.append(studio)
            return studio
        self.worker.process = Mock()
        with patch('schedule_studio.Studio', side_effect=studio_for):
            self.worker.tick()
            with self.calendar.locked() as data:
                self.assertEqual(data['issue'], '')
            self.worker.tick()
        self.assertEqual(len(opened), 2)

    def test_studio_wait_failure_with_open_window_is_still_reported(self):
        from unittest.mock import Mock
        studio = Mock()
        studio.page.is_closed.return_value = False
        studio.page.wait_for_timeout.side_effect = RuntimeError('driver disconnected')
        with self.assertRaises(RuntimeError):
            self.worker.hold_session(studio)

    def test_deleted_imported_post_is_not_resurrected(self):
        with self.calendar.locked(write=True) as data: data['studio'].clear()
        with self.calendar.locked() as data: self.assertEqual(data['studio'],{})

    def test_idle_auto_mode_does_not_scan_remote_posts(self):
        from unittest.mock import Mock
        studio=Mock()
        with self.calendar.locked(write=True) as data: data['settings']['auto']=True
        self.worker.process(studio)
        studio.list_scheduled.assert_not_called()

    def test_confirmed_post_is_persisted_before_return_navigation(self):
        key=slots(self.day)[0];name=self.exports.items[0]['name']
        self.calendar.assign(name,key)
        post={'slot':key,'post_id':'123','caption':'caption'}
        self.worker.record_stage(key,name,'Scheduled post confirmed',{'post':post})
        with self.calendar.locked() as data:
            self.assertEqual(data['entries'][key]['phase'],'scheduled')
            self.assertEqual(data['entries'][key]['post']['post_id'],'123')

    def test_auto_ready_assignment_counts_as_work_but_empty_auto_does_not(self):
        with self.calendar.locked(write=True) as data:
            data['settings']['auto']=True
            self.assertFalse(self.worker.pending(data))
            name=self.exports.items[0]['name'];key=slots(self.day)[0]
            data['entries'][key]={'phase':'assigned','export':name,'automatic':True}
            self.assertTrue(self.worker.pending(data))
            data['context'][name]={'manual_sound':True}
            self.assertFalse(self.worker.pending(data))

    def test_slots_and_exact_cutoff(self):
        self.assertEqual(len(slots(self.day)), 6)
        self.assertEqual(week(date(2026, 11, 22))[0], self.day)
        self.assertTrue(slots(date(2026, 3, 8))[0].endswith('-04:00'))
        self.assertTrue(slots(date(2026, 11, 1))[0].endswith('-05:00'))
        target = slots(self.day)[0]
        cutoff = datetime.fromisoformat(target) - timedelta(hours=3)
        self.assertFalse(closed(target, cutoff - timedelta(microseconds=1)))
        self.assertTrue(closed(target, cutoff))

    def test_assignment_moves_conflicts_and_missing_files(self):
        first, second, third = slots(self.day)[:3]
        one, two = (item['name'] for item in self.exports.items[:2])
        self.calendar.assign(one, first)
        with self.assertRaisesRegex(ValueError, 'already assigned'):
            self.calendar.assign(two, first)
        self.calendar.assign(one, second)
        path = self.exports.export_path(one)
        path.unlink()
        self.assertFalse(self.calendar.view(self.day)['days'][0]['slots'][1]['available'])
        with self.assertRaisesRegex(ValueError, 'Missing export'):
            self.calendar.assign(one, third)
        with self.assertRaisesRegex(ValueError, 'already scheduled'):
            self.calendar.assign(two, '2026-11-17T10:00:00-05:00')

    def test_dry_gate_and_partial_batch(self):
        first, second = slots(self.day)[:2]
        for item, key in zip(self.exports.items, (first, second)):
            self.calendar.assign(item['name'], key)
            self.calendar.caption(key, 'deep house #deephouse')
        with self.assertRaisesRegex(ValueError, 'dry run'):
            self.calendar.queue([first], False)
        self.calendar.queue([first], True)
        studio = StudioFixture()
        self.worker.process(studio)
        self.assertFalse(studio.uploads)
        self.assertTrue(self.worker.review_requested)
        self.calendar.settings(True, False, '')
        self.calendar.queue([first, second], False)
        original = studio.submit
        def blocked(path, caption, slot, dry_run=False):
            if slot == second:
                raise StudioError('Upload blocked')
            return original(path, caption, slot, dry_run)
        studio.submit = blocked
        self.worker.process(studio)
        with self.calendar.locked() as data:
            self.assertEqual(data['entries'][first]['phase'], 'scheduled')
            self.assertEqual(data['entries'][second]['phase'], 'failed')
            self.assertEqual(data['issue'], 'Upload blocked')

    @patch('schedule_worker.suggest')
    def test_four_automatic_exports_reconcile_without_duplicates(self, suggest):
        suggest.side_effect = lambda calendar, root, name, slot: calendar.caption(slot, 'deep house #deephouse')
        with self.calendar.locked(write=True) as data:
            data['settings']['dry_verified'] = True
        self.calendar.settings(True, True, 'deep house')
        for item in self.exports.items:
            self.calendar.context(item['name'], {'ready': True})
        occupied = {'slot':slots(self.day)[0], 'post_id':'84', 'caption':'Existing Studio post'}
        studio = StudioFixture([occupied], interrupt=True)
        with self.assertRaises(Interruption):
            self.worker.process(studio)
        worker_after_restart = ScheduleWorker(Calendar(self.exports, lambda: self.at), self.exports.root)
        worker_after_restart.process(studio)
        self.assertEqual(studio.uploads, [item['name'] for item in self.exports.items])
        self.assertEqual(len(studio.posts), 5)
        times = [datetime.fromisoformat(post['slot']) for post in studio.posts]
        self.assertTrue(all(b-a >= timedelta(hours=2) for a,b in zip(times,times[1:])))
        with self.calendar.locked() as data:
            self.assertEqual(sum(row['phase'] == 'scheduled' for row in data['entries'].values()), 4)

    def test_calendar_endpoint_moves_to_requested_week(self):
        from http.server import ThreadingHTTPServer
        import json
        import threading
        from urllib.request import urlopen
        import clipping_app as app

        with patch.object(app, 'ROOT', self.exports.root):
            studio = app.Studio()
            studio.calendar = self.calendar
            with ThreadingHTTPServer(('127.0.0.1', 0), app.handler_for(studio)) as server:
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()
                try:
                    url = f'http://127.0.0.1:{server.server_port}/{studio.token}/api/schedule?week=2026-11-25'
                    with urlopen(url, timeout=4) as response:
                        payload = json.load(response)
                    self.assertEqual(payload['days'][0]['date'], '2026-11-23')
                    self.assertEqual(sum(len(day['slots']) for day in payload['days']), 42)
                finally:
                    server.shutdown()
                    worker.join()


class PhoneAutoTests(unittest.TestCase):
    """Send to phone on a timer: each flagged export goes to the phone shortly before its slot."""
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.exports = Exports(temp.name)
        self.at = datetime(2026, 11, 16, 11, tzinfo=timezone.utc)
        self.calendar = Calendar(self.exports, lambda: self.at)
        self.slot = slots(date(2026, 11, 17))[2]  # 14:00 ET
        self.name = self.exports.items[0]['name']
        self.calendar.assign(self.name, self.slot)
        self.calendar.context(self.name, {'phone_auto': True})
        self.due = datetime.fromisoformat(self.slot).astimezone(timezone.utc)

    def test_claims_flagged_export_30_minutes_before_its_slot(self):
        self.at = self.due - timedelta(minutes=31)
        self.assertEqual(self.calendar.claim_phone(), [])
        self.at = self.due - timedelta(minutes=30)
        self.assertEqual(self.calendar.claim_phone(), [self.name])
        self.assertEqual(self.calendar.claim_phone(), [])

    def test_unflagged_sent_and_stale_slots_are_not_claimed(self):
        later = slots(date(2026, 11, 17))[3]
        self.calendar.assign(self.exports.items[1]['name'], later)
        self.at = self.due - timedelta(minutes=10)
        self.calendar.context(self.name, {'phone_auto': False})
        self.assertEqual(self.calendar.claim_phone(), [])
        self.calendar.context(self.name, {'phone_auto': True})
        self.calendar.phone_sent(self.name, '/tmp/x.mp4')
        self.assertEqual(self.calendar.claim_phone(), [])
        self.calendar.context(self.exports.items[1]['name'], {'phone_auto': True})
        self.at = datetime.fromisoformat(later).astimezone(timezone.utc) + timedelta(minutes=46)
        self.assertEqual(self.calendar.claim_phone(), [])

    def test_failed_send_retries_every_10_minutes_up_to_three_times(self):
        claims = []
        for minutes in (30, 25, 20, 10, 0, -10, -20):
            self.at = self.due - timedelta(minutes=minutes)
            claims.append(bool(self.calendar.claim_phone()))
        self.assertEqual(claims, [True, False, True, True, False, False, False])

    def test_worker_sends_claims_and_waits_for_a_running_phone_job(self):
        worker = ScheduleWorker(self.calendar, self.exports.root)
        sent = []
        worker.phone = lambda names: sent.append(names) or {'started': names, 'failed': []}
        self.at = self.due - timedelta(minutes=20)
        self.exports.jobs = {f'{1:032x}': {'kind': 'export', 'phase': 'running'}}
        worker.phone_tick()
        self.assertEqual(sent, [])
        self.exports.jobs = {}
        worker.phone_tick()
        self.assertEqual(sent, [[self.name]])
        worker.phone_tick()
        self.assertEqual(sent, [[self.name]])

    def test_phone_auto_shows_on_the_export(self):
        item = next(row for row in self.calendar.view(date(2026, 11, 17))['exports'] if row['name'] == self.name)
        self.assertTrue(item['phone_auto'])
