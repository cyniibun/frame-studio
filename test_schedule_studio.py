from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import importlib.util
from unittest import TestCase, skipUnless
from unittest.mock import Mock, MagicMock, patch

from scheduler_test_account import ACCOUNT, use_test_account as setUpModule, restore_account as tearDownModule
from schedule_studio import (
    AmbiguousSubmission, CLOCK, EASTERN, ORIGIN, Studio, StudioError,
    content_eligible, enforce_cutoff, parse_post_date, parse_scheduled_rows,
)


# The Studio scheduler is optional; its browser library is installed with requirements-schedule.txt.
HAS_PLAYWRIGHT = importlib.util.find_spec('playwright') is not None
NEEDS_PLAYWRIGHT = skipUnless(HAS_PLAYWRIGHT, 'playwright is not installed (optional scheduler)')


class StudioFixtureTests(TestCase):
    def test_post_checks_leave_upload_page_untouched(self):
        studio = Studio('/unused')
        studio.page = Mock()
        studio.context = Mock()
        with patch.object(studio, '_read_posts', return_value=[]) as read:
            self.assertEqual(studio.list_scheduled(), [])
        read.assert_called_once_with(studio.context.new_page.return_value)
        studio.context.new_page.return_value.close.assert_not_called()
        studio.page.goto.assert_not_called()

    @NEEDS_PLAYWRIGHT
    def test_original_audio_removes_added_track_and_restores_video_gain(self):
        studio = Studio('/unused')
        page = studio.page = Mock()
        video, audio, volume = Mock(), Mock(), Mock()
        video.count.return_value = audio.count.return_value = 1
        page.locator.side_effect = lambda selector: video if selector == '.VideoClip__root' else audio
        page.get_by_role.return_value = volume
        with patch('playwright.sync_api.expect') as expect:
            studio._use_original_audio()
        page.keyboard.press.assert_called_once_with('Backspace')
        volume.fill.assert_called_once_with('0')
        self.assertEqual(expect(audio).to_have_count.call_count, 2)
        self.assertEqual(expect(volume).to_have_value.call_count, 2)

    def test_reads_only_verified_scheduled_rows_and_rolls_year(self):
        rows = [
            {'url': ORIGIN + f'/@{ACCOUNT}/video/7708877627532037389',
             'caption': 'in rotation? #housemusic', 'label': 'in rotation?\nNov 17, 6:00\u202fPM (GMT-5) New York'},
            {'url': ORIGIN + f'/@{ACCOUNT}/video/7708877119576689934',
             'caption': 'already published', 'label': 'already published\nNov 10, 2026'},
        ]
        observed = parse_scheduled_rows(rows, datetime(2026, 11, 16, tzinfo=EASTERN))
        self.assertEqual(observed, [{'slot': '2026-11-17T18:00:00-05:00',
                                    'post_id': '7708877627532037389',
                                    'caption': 'in rotation? #housemusic',
                                    'url': rows[0]['url']}])
        self.assertEqual(
            parse_post_date('Jan 1, 10:00 AM (GMT-5) New York',
                            datetime(2026, 12, 31, tzinfo=EASTERN)).year, 2027,
        )
        with self.assertRaises(StudioError):
            parse_post_date('Nov 17, 6:00 PM (GMT-4) New York', datetime(2026, 11, 16, tzinfo=EASTERN))

    def test_checks_remain_blocked_when_studio_offers_post_now(self):
        self.assertFalse(content_eligible('Checking in progress. Continue to post? Post now'))
        self.assertFalse(content_eligible('No issues found. Content checks in progress.'))
        self.assertTrue(content_eligible('No issues detected. Schedule'))

    def test_cutoff_counts_elapsed_hours_across_dst(self):
        now = datetime(2026, 11, 1, 4, tzinfo=timezone.utc)
        with self.assertRaises(StudioError):
            enforce_cutoff(datetime(2026, 11, 1, 2, tzinfo=EASTERN), now)
        enforce_cutoff(datetime(2026, 11, 1, 2, 1, tzinfo=EASTERN), now)

    def test_account_mismatch_stops_before_form(self):
        studio = Studio('/unused')
        page = Mock(url=ORIGIN + '/tiktokstudio/upload')
        page.get_by_role.return_value.get_attribute.return_value = ORIGIN + '/@wrongaccount'
        with self.assertRaisesRegex(StudioError, 'different account'):
            studio._verify_account(page)
        page.url = ORIGIN + '/login'
        with self.assertRaisesRegex(StudioError, 'Sign in'):
            studio._verify_account(page)

    def test_account_menu_is_closed_and_hidden_before_upload(self):
        studio = Studio('/unused')
        page = Mock(url=ORIGIN + '/tiktokstudio/upload')
        menu = page.locator.return_value
        menu.get_attribute.return_value = 'false'
        profile = page.get_by_role.return_value
        profile.get_attribute.return_value = ORIGIN + '/@' + ACCOUNT
        studio._verify_account(page)
        self.assertEqual(menu.click.call_count, 2)
        profile.wait_for.assert_any_call(state='hidden', timeout=6000)

    def test_fresh_upload_ignores_unfinished_banner_and_selects_new_file(self):
        studio = Studio('/unused')
        page = studio.page = MagicMock()
        studio._form_status = Mock(return_value='No issues found.')
        with patch.object(studio, '_verify_account'), patch.object(studio, '_dialog'), patch.object(studio, '_pick_slot'), patch.object(studio, '_write_caption') as write:
            studio._prepare(Path('/exports/new.mp4'), 'caption', datetime.now(EASTERN))
        page.expect_file_chooser.assert_called_once()
        page.expect_file_chooser.return_value.__enter__.return_value.value.set_files.assert_called_once_with('/exports/new.mp4')
        self.assertFalse(any('Continue' in str(call) for call in page.get_by_role.call_args_list))
        page.get_by_text.assert_any_call('new.mp4', exact=True)
        write.assert_called_once_with('caption')

    def test_wrong_uploaded_identity_blocks_caption_and_slot_changes(self):
        studio = Studio('/unused')
        page = studio.page = MagicMock()
        page.get_by_text.return_value.wait_for.side_effect = RuntimeError('wrong file')
        with patch.object(studio, '_verify_account'), patch.object(studio, '_dialog'), patch.object(studio, '_write_caption') as write, patch.object(studio, '_pick_slot') as pick:
            with self.assertRaisesRegex(RuntimeError, 'wrong file'):
                studio._prepare(Path('/exports/new.mp4'), 'caption', datetime.now(EASTERN))
        write.assert_not_called()
        pick.assert_not_called()

    def test_alarm_badge_without_gmt_is_scheduled_only_with_verified_timezone(self):
        rows=[{'url': ORIGIN+f'/@{ACCOUNT}/video/7708877627532037389',
               'caption':'caption','scheduled':True,'scheduled_time':'Nov 18, 10:00 AM',
               'label':'caption\nNov 18, 10:00 AM'}]
        now=datetime(2026,11,17,tzinfo=EASTERN)
        self.assertEqual(parse_scheduled_rows(rows,now,timezone_verified=True)[0]['slot'],'2026-11-18T10:00:00-05:00')
        with self.assertRaises(StudioError): parse_scheduled_rows(rows,now)
        rows[0]['scheduled_time']='Unrecognized scheduled date'
        with self.assertRaises(StudioError): parse_scheduled_rows(rows,now,timezone_verified=True)
        rows[0]['scheduled']=False
        self.assertEqual(parse_scheduled_rows(rows,now,timezone_verified=True),[])

    def test_tutorial_is_closed_through_its_dismiss_control(self):
        studio = Studio('/unused')
        page = Mock()
        studio._dismiss_tutorial(page)
        portal = page.locator.return_value
        portal.locator.return_value.first.click.assert_called_once()
        portal.locator.return_value.wait_for.assert_called_once_with(state='hidden', timeout=6000)

    def test_caption_is_replaced_once_and_must_match(self):
        studio = Studio('/unused')
        page = studio.page = Mock()
        field = page.locator.return_value
        field.inner_text.return_value = 'caption #housemusic'
        with patch.object(studio, '_dismiss_tutorial'):
            studio._write_caption('caption #housemusic')
            page.keyboard.insert_text.assert_called_once_with('caption #housemusic')
            field.press.assert_any_call('ControlOrMeta+A')
            field.press.assert_any_call('Tab')
            field.inner_text.return_value = 'caption #housemusiccaption #housemusic'
            with self.assertRaisesRegex(StudioError, 'changed the caption'):
                studio._write_caption('caption #housemusic')

    def test_failed_browser_remains_open_until_closed(self):
        studio = Studio('/unused')
        studio.page = Mock()
        studio.page.is_closed.side_effect = [False, True]
        stop = Mock()
        stop.is_set.return_value = False
        studio.wait_for_review(stop)
        studio.page.wait_for_timeout.assert_called_once_with(500)
        studio.page.close.assert_not_called()

    def test_time_picker_finishes_closing_before_dialog_check(self):
        studio = Studio('/unused')
        page = studio.page = Mock()
        with patch.object(studio, '_dismiss_tutorial'), patch.object(studio, '_dialog'):
            studio._pick_slot(datetime.now(EASTERN))
        page.get_by_role.assert_any_call('group', name='Time selection', exact=True)
        page.get_by_role.return_value.wait_for.assert_called_with(state='hidden', timeout=6000)

    def test_timezone_text_can_be_split_across_dom_nodes(self):
        self.assertEqual(CLOCK.findall('(GMT -5) Local Time'), ['-5'])
        self.assertEqual(CLOCK.findall('(GMT-5) New York'), ['-5'])
        self.assertEqual(CLOCK.findall('(GMT -4) Local Time'), ['-4'])

    def test_local_timezone_is_verified_when_studio_omits_offset_label(self):
        studio = Studio('/unused')
        page = studio.page = Mock()
        controls = {name: Mock() for name in ('Schedule', 'Select date', 'Select time')}
        controls['Select date'].evaluate.return_value = 'Nov 18, 2026'
        controls['Select time'].evaluate.return_value = '10:00'
        controls['Schedule'].get_attribute.return_value = None
        page.get_by_role.side_effect = lambda role, name, exact: controls[name]
        page.locator.return_value.inner_text.return_value = 'caption'
        when = datetime(2026, 11, 18, 10, tzinfo=EASTERN)
        with patch.object(studio, '_dialog'), patch.object(studio, '_form_status', return_value='No issues found.'):
            page.evaluate.return_value = {'zone': 'America/New_York', 'offset': -5}
            studio._verify_form(when, 'caption')
            page.evaluate.return_value = {'zone': 'America/Los_Angeles', 'offset': -8}
            with self.assertRaisesRegex(StudioError, 'timezone=False'):
                studio._verify_form(when, 'caption')

    @NEEDS_PLAYWRIGHT
    def test_sound_verification_requires_muted_original_and_full_coverage(self):
        studio = Studio('/unused')
        page = studio.page = Mock()
        video, audio, volume = Mock(), Mock(), Mock()
        video.count.return_value = audio.count.return_value = 1
        video.text_content.return_value = '00:12:00'
        audio.text_content.return_value = '00:12:00Need You Close Example Artist'
        audio.inner_text.return_value = 'Need You Close Example Artist'
        page.locator.side_effect = lambda selector: video if selector == '.VideoClip__root' else audio
        page.get_by_role.return_value = volume
        volume.input_value.side_effect = ['-∞', '-∞', '0', '0']
        with patch('playwright.sync_api.expect'):
            studio._verify_sound_tracks('Need You Close Example Artist', set_volumes=True)
        volume.fill.assert_any_call('-60')
        volume.fill.assert_any_call('0')
        volume.input_value.side_effect = ['0']
        with self.assertRaisesRegex(StudioError, 'still audible'):
            studio._verify_sound_tracks('Need You Close Example Artist')
        volume.input_value.side_effect = ['-∞', '0']
        audio.text_content.return_value = '00:08:00Need You Close Example Artist'
        with self.assertRaisesRegex(StudioError, 'full video duration'):
            studio._verify_sound_tracks('Need You Close Example Artist')

    def test_conflict_dry_run_and_ambiguous_submit(self):
        slot = (datetime.now(timezone.utc).astimezone(EASTERN) + timedelta(days=1)).replace(
            minute=0, second=0, microsecond=0
        ).isoformat()
        studio = Studio('/unused')
        studio.context = Mock()
        studio.page = Mock(url=ORIGIN + '/tiktokstudio/upload')
        with TemporaryDirectory() as directory, patch.object(studio, 'list_scheduled') as listed, \
             patch.object(studio, '_prepare') as prepare, patch.object(studio, '_read_posts') as read, \
             patch.object(studio, '_verify_account'), patch.object(studio, '_verify_form') as form, \
             patch.object(studio, '_dialog'), patch.object(studio, '_confirm_slot') as confirm:
            path = Path(directory) / 'export.mp4'
            path.touch()
            listed.return_value = [{'slot': slot, 'post_id': 'existing'}]
            with self.assertRaisesRegex(StudioError, 'already occupied'):
                studio.submit(path, 'caption', slot)
            prepare.assert_not_called()

            listed.return_value = []
            read.return_value = []
            result = studio.submit(path, 'caption', slot, dry_run=True)
            self.assertEqual(result['state'], 'dry_run')
            confirm.assert_called_with(datetime.fromisoformat(slot).astimezone(EASTERN))
            form.return_value.click.assert_not_called()

            form.return_value.click.side_effect = RuntimeError('lost connection')
            with self.assertRaises(AmbiguousSubmission):
                studio.submit(path, 'caption', slot)

            form.return_value.click.side_effect = None
            expected = {'slot': slot, 'caption': 'caption', 'post_id': 'new', 'url': ORIGIN}
            read.return_value = []
            listed.side_effect = [[], [], [expected]]
            with patch.object(studio, 'return_to_upload') as returned:
                self.assertEqual(studio.submit(path, 'caption', slot), expected)
                returned.assert_called_once()
                studio.page.wait_for_timeout.assert_any_call(10000)

    def test_confirmation_is_returned_even_if_upload_navigation_fails(self):
        slot=(datetime.now(EASTERN)+timedelta(days=1)).replace(minute=0,second=0,microsecond=0).isoformat()
        studio=Studio('/unused');studio.page=Mock(url=ORIGIN+'/tiktokstudio/content')
        expected={'slot':slot,'caption':'caption','post_id':'12345678901234567','url':ORIGIN}
        events=[];studio.on_event=lambda stage,**details:events.append(stage)
        with TemporaryDirectory() as tmp, patch.object(studio,'list_scheduled',side_effect=[[],[],[expected]]), patch.object(studio,'_prepare'), patch.object(studio,'_verify_account'), patch.object(studio,'_verify_form'), patch.object(studio,'_dialog'), patch.object(studio,'_confirm_slot'), patch.object(studio,'return_to_upload',side_effect=RuntimeError('navigation failed')):
            path=Path(tmp)/'new.mp4';path.touch()
            result=studio.submit(path,'caption',slot)
        self.assertEqual(result['post_id'],'12345678901234567')
        self.assertIn('navigation_warning',result)
        self.assertLess(events.index('Scheduled post confirmed'),events.index('Scheduled; Upload navigation needs attention'))


class ScheduledTimeTests(TestCase):
    def test_reselects_time_that_studio_moved_after_editor_save(self):
        studio = Studio('/unused')
        studio.page = Mock()
        events = []
        studio.on_event = lambda stage, **details: events.append((stage, details))
        when = datetime(2026, 11, 20, 10, tzinfo=EASTERN)
        shown = [{'date': 'Nov 20, 2026', 'time': '10:15'}, {'date': 'Nov 20, 2026', 'time': '10:00'}]
        with patch.object(studio, '_slot_values', side_effect=shown), patch.object(studio, '_pick_slot') as pick:
            studio._confirm_slot(when)
        pick.assert_called_once_with(when)
        self.assertEqual([stage for stage, _ in events],
                         ['Checking scheduled time', 'Re-selecting scheduled time', 'Scheduled time re-selected'])
        self.assertEqual(events[-1][1]['shown']['time'], '10:00')

    def test_leaves_matching_time_alone(self):
        studio = Studio('/unused')
        studio.page = Mock()
        when = datetime(2026, 11, 20, 10, tzinfo=EASTERN)
        with patch.object(studio, '_slot_values', return_value={'date': 'Nov 20, 2026', 'time': '10:00'}), \
             patch.object(studio, '_pick_slot') as pick:
            studio._confirm_slot(when)
        pick.assert_not_called()

    def test_slot_match_rejects_wrong_minutes(self):
        when = datetime(2026, 11, 20, 10, tzinfo=EASTERN)
        self.assertEqual(Studio._slot_matches(when, {'date': 'Nov 20, 2026', 'time': '10:15'}), (True, False))
        self.assertEqual(Studio._slot_matches(when, {'date': '2026-11-20', 'time': '10:00'}), (True, True))


class SoundAlignmentTests(TestCase):
    def test_clip_labels_are_minutes_seconds_frames(self):
        from schedule_studio import clip_seconds
        self.assertAlmostEqual(clip_seconds('00:12:27'), 12.9)
        self.assertAlmostEqual(clip_seconds('01:02:15'), 62.5)
        self.assertIsNone(clip_seconds('12.9s'))

    def test_offset_sound_is_aligned_before_volumes_are_set(self):
        studio = Studio('/unused')
        studio.page = MagicMock()
        order = []
        with patch.object(studio, '_find_favorite'), patch.object(studio, '_dismiss_tutorial'), \
             patch.object(studio, '_align_sound', side_effect=lambda *a: order.append(('align',) + a) or {'offset': 17.85, 'length': 12.9}), \
             patch.object(studio, '_fit_video_to_sound', return_value=None), \
             patch.object(studio, '_verify_sound_tracks', side_effect=lambda *a, **k: order.append('verify')):
            match = studio.page.locator.return_value.filter.return_value.filter.return_value
            match.count.return_value = 1
            match.inner_text.return_value = 'original sound 00:46 · jesserufmusic'
            result = studio._apply_sound({'title': 'original sound', 'creator': 'jesserufmusic', 'url': 'https://x',
                                          'duration': 46.9, 'offset': 17.85})
        self.assertEqual(order[0], ('align', 17.85, 46.9))
        self.assertEqual(result['aligned'], {'offset': 17.85, 'length': 12.9})

    def test_too_short_sound_is_refused_before_editing(self):
        studio = Studio('/unused')
        studio.page = MagicMock()
        with patch.object(studio, '_clip', return_value=(MagicMock(), {'x': 0, 'w': 388, 'label': '00:12:27'})):
            with self.assertRaisesRegex(StudioError, 'too short'):
                studio._align_sound(40, 46.9)

    def test_short_sound_trims_video_end_up_to_a_second(self):
        studio = Studio('/unused')
        studio.page = MagicMock()
        clips = iter([(MagicMock(), {'x': 0, 'w': 1877, 'label': '00:18:23'}), (MagicMock(), {'x': 0, 'w': 1800, 'label': '00:18:00'}),
                      (MagicMock(), {'x': 0, 'w': 1800, 'label': '00:18:00'}), (MagicMock(), {'x': 0, 'w': 1800, 'label': '00:18:00'})])
        with patch.object(studio, '_clip', side_effect=lambda kind: next(clips)), patch.object(studio, '_drag') as drag:
            self.assertAlmostEqual(studio._fit_video_to_sound(), 0.767, places=2)
        self.assertAlmostEqual(drag.call_args[0][1], -77, places=0)

    def test_sound_more_than_a_second_short_is_refused(self):
        studio = Studio('/unused')
        studio.page = MagicMock()
        clips = iter([(MagicMock(), {'x': 0, 'w': 2000, 'label': '00:20:00'}), (MagicMock(), {'x': 0, 'w': 1800, 'label': '00:18:00'})])
        with patch.object(studio, '_clip', side_effect=lambda kind: next(clips)):
            with self.assertRaisesRegex(StudioError, 'shorter than the video'):
                studio._fit_video_to_sound()


class RetryFailedPublishTests(TestCase):
    def test_only_new_failed_rows_with_the_exact_caption_are_retried(self):
        studio = Studio('/unused')
        studio.last_raw = [
            {'url': ORIGIN + f'/@{ACCOUNT}/video/7710025673473002766', 'caption': 'wheels up ✈️ #fyp', 'label': 'wheels up ✈️ #fyp\nRe-upload your video and try publishing again\nRetry'},
            {'url': ORIGIN + f'/@{ACCOUNT}/video/7710099999999999999', 'caption': 'wheels up ✈️ #fyp', 'label': 'wheels up ✈️ #fyp\nFailed to publish\nRetry'},
            {'url': ORIGIN + f'/@{ACCOUNT}/video/7710099999999999998', 'caption': 'other', 'label': 'other\nFailed to publish\nRetry'},
            {'url': ORIGIN + f'/@{ACCOUNT}/video/7710099999999999997', 'caption': 'wheels up ✈️ #fyp', 'label': 'wheels up ✈️ #fyp\nNov 21, 4:00 PM (GMT-5) New York'},
        ]
        self.assertEqual(studio.failed_rows('wheels up ✈️ #fyp', {'7710025673473002766'}), ['7710099999999999999'])

    def test_failed_publish_is_retried_once_then_confirmed(self):
        slot = (datetime.now(EASTERN) + timedelta(days=1)).replace(minute=0, second=0, microsecond=0).isoformat()
        studio = Studio('/unused')
        studio.page = Mock(url=ORIGIN + '/tiktokstudio/content')
        expected = {'slot': slot, 'caption': 'caption', 'post_id': '7710099999999999999', 'url': ORIGIN}
        failed_row = {'url': ORIGIN + f'/@{ACCOUNT}/video/7710099999999999999', 'caption': 'caption', 'label': 'caption\nFailed to publish\nRetry'}
        reads = iter([[], [], [], [expected]])
        raws = iter([[], [], [failed_row], []])
        def listed():
            studio.last_raw = next(raws)
            return next(reads)
        with TemporaryDirectory() as tmp, patch.object(studio, 'list_scheduled', side_effect=listed), \
             patch.object(studio, '_prepare'), patch.object(studio, '_verify_account'), patch.object(studio, '_verify_form'), \
             patch.object(studio, '_dialog'), patch.object(studio, '_confirm_slot'), patch.object(studio, 'return_to_upload'), \
             patch.object(studio, 'retry_failed') as retry:
            path = Path(tmp) / 'new.mp4'; path.touch()
            self.assertEqual(studio.submit(path, 'caption', slot)['post_id'], '7710099999999999999')
        retry.assert_called_once_with('7710099999999999999')
