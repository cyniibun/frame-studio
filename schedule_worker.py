"""Process Frame's schedule queue one at a time, with durable confirmation."""
from datetime import datetime, timedelta
import fcntl
import json
from pathlib import Path
import threading
import time
import uuid

from schedule import EASTERN, closed, slot_key, slots

import frame_config

NO_ACCOUNT = 'Add your TikTok handle as "tiktok_account" in frame.json, then restart Frame, to use the Studio scheduler.'
TARGET = f'https://www.tiktok.com/@{frame_config.TIKTOK_ACCOUNT}/video/'


def monitor_path(root):
    configured = frame_config.RESEARCH_FOLDER / 'state.json'
    return configured if configured.is_file() else root / 'work' / 'tiktok-monitor' / 'state.json'


def suggest(calendar, root, name, slot):
    from schedule_captions import suggest_caption

    with calendar.locked() as data:
        row = data['entries'].get(slot)
        if not row or row['export'] != name:
            raise ValueError('Choose an assigned export.')
        genre = data['settings'].get('genre', '')
        context = data['context'].get(name, {}).copy()
    item = next((item for item in calendar.exports() if item['name'] == name), None)
    if not item:
        raise ValueError('This export is unavailable.')
    item.update(context)
    if not (item['track'] or item['hook']):
        raise ValueError('Add a track or hook before generating a caption.')
    result = suggest_caption(item['hook'], item['track'], item['genre'] or genre, monitor_path(root))
    caption = ' '.join([result['caption'], *result['hashtags']]).strip()
    return calendar.caption(slot, caption, result['hashtags'], result['sources'], expected=name, evidence=result.get('tag_evidence'))


def export_sound(root, context):
    if context.get('original_audio'):
        return None
    url = context.get('sound_url')
    if not url:
        return None
    sound_id = url.rstrip('/').rsplit('-', 1)[-1]
    for path in (root / 'output' / 'audio').glob('*/song.json'):
        song = json.loads(path.read_text())
        source = song.get('tiktok_sound_url', '')
        if source and source.rstrip('/').rsplit('-', 1)[-1] == sound_id:
            return {'url': url, 'title': song['title'], 'creator': song['artist'],
                    'duration': song['duration'], 'offset': context.get('sound_start', 0)}
    raise ValueError('Import the linked TikTok sound into Audio Library before scheduling it.')


class ScheduleWorker:
    def __init__(self, calendar, root):
        self.calendar = calendar
        self.root = root
        self.signal = threading.Event()
        self.stop = threading.Event()
        self.review_requested = False
        self.phone = None  # Frame's Send to phone, wired up by the app

    @staticmethod
    def pending(data):
        return any(row['phase'] in ('queued','sending','unverified') or
                   (data['settings']['auto'] and row['phase']=='assigned' and
                    (row.get('automatic') or data['context'].get(row['export'],{}).get('ready')) and
                    not data['context'].get(row['export'],{}).get('manual_sound'))
                   for row in data['entries'].values())

    def wake(self):
        self.signal.set()

    def request(self, action):
        if action not in ('sign-in', 'sync', 'resume'):
            raise ValueError('Choose a Studio action.')
        if not frame_config.TIKTOK_ACCOUNT:
            raise ValueError(NO_ACCOUNT)
        with self.calendar.locked(write=True) as data:
            if data.get('action'):
                raise ValueError('Wait for the current Studio operation.')
            if action == 'resume':
                for row in data['entries'].values():
                    if row['phase'] == 'failed':
                        row.update(phase='queued', error='')
                data['action'] = 'resume'
                data['issue'] = ''
            else:
                data['action'] = action
        self.wake()

    def loop(self):
        while not self.stop.is_set():
            self.signal.wait(8)
            self.signal.clear()
            try:
                self.phone_tick()
            except Exception as error:
                self.issue('Timed phone send: ' + str(error))
            try:
                self.tick()
            except Exception as error:
                self.issue(str(error))

    def phone_tick(self):
        if self.phone is None:
            return
        names = self.calendar.claim_phone()
        if names:
            self.phone(names)

    def issue(self, message):
        with self.calendar.locked(write=True) as data:
            data['issue'] = message[:250]

    def tick(self):
        calendar = self.calendar
        with calendar.locked() as data:
            action = data.get('action')
            queued = self.pending(data)
            settings = data['settings'].copy()
            issue = data['issue']
        if not frame_config.TIKTOK_ACCOUNT or (not action and (issue or not (queued or settings['auto']))):
            return
        # The lock also covers the dedicated browser profile across open Frame windows.
        with (calendar.root / '.worker.lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            with calendar.locked() as data:
                action = data.get('action')
                settings = data['settings'].copy()
                queued = self.pending(data)
                if not action and (data['issue'] or not (queued or settings['auto'])):
                    return
            from schedule_studio import Studio, UPLOAD
            try:
                if not action and not queued and not self.ready_exports(settings):
                    return
                with Studio(calendar.profile) as studio:
                    studio.page.goto(UPLOAD, wait_until='domcontentloaded')
                    if action != 'sign-in':
                        self.process(studio, sync_only=action == 'sync')
                    with calendar.locked(write=True) as data:
                        data.pop('action', None)
                    self.hold_session(studio)

            finally:
                if action:
                    with calendar.locked(write=True) as data:
                        data.pop('action', None)

    def hold_session(self, studio):
        """Keep the same browser available; queue wake-ups reuse its signed-in session."""
        next_check = time.monotonic() + 8
        while not self.stop.is_set() and not studio.page.is_closed():
            try:
                studio.page.wait_for_timeout(500)
            except Exception:
                # Closing the Studio window is a normal end of the session, not a fault.
                # Queued work reopens Studio on the next tick.
                if studio.page.is_closed():
                    return
                raise
            if not self.signal.is_set() and time.monotonic() < next_check:
                continue
            self.signal.clear()
            next_check = time.monotonic() + 8
            with self.calendar.locked() as data:
                action = data.get('action')
                blocked = bool(data['issue'])
                queued = self.pending(data)
                settings = data['settings'].copy()
                automatic = settings['auto']
            if action == 'sign-in':
                studio.page.bring_to_front()
            elif action or (not blocked and (queued or (automatic and self.ready_exports(settings)))):
                self.process(studio, sync_only=action == 'sync')
            if action:
                with self.calendar.locked(write=True) as data:
                    data.pop('action', None)

    def ready_exports(self, settings):
        if not settings.get('auto'):
            return []
        with self.calendar.locked() as data:
            used = {row['export'] for row in data['entries'].values()}
            seeded = {post.get('export') for post in [*data['studio'].values(), *data.get('history', {}).values()]}
            override = data['context'].copy()
        return sorted((item for item in self.calendar.exports()
                       if item['name'] not in used and item['name'] not in seeded
                       and not override.get(item['name'], {}).get('manual_sound')
                       and override.get(item['name'], {}).get('ready', item['created'] >= settings.get('auto_since', float('inf')))),
                      key=lambda item: (item['created'], item['name']))

    def sync(self, studio):
        calendar = self.calendar
        try:
            observed = studio.list_scheduled()
        except Exception:
            with calendar.locked(write=True) as data:
                data['sync_at'] = None
                for row in data['entries'].values():
                    if row['phase'] == 'sending' and not row.get('dry_run'):
                        row.update(phase='unverified', error='Studio verification is unavailable.')
            raise
        supported = {}
        all_posts = {}
        for remote in observed:
            if not str(remote.get('post_id', '')).isdigit():
                raise ValueError('Studio returned a post without a verifiable ID.')
            try:
                key = slot_key(remote['slot'])
            except (KeyError, ValueError):
                continue
            row = {**remote, 'slot': key, 'url': TARGET + str(remote['post_id'])}
            supported[key] = row
            all_posts.setdefault(key, []).append(row)
        with calendar.locked(write=True) as data:
            previous = data['studio']
            for key, remote in supported.items():
                known = previous.get(key)
                if known and str(known['post_id']) == str(remote['post_id']) and known.get('export'):
                    remote['export'] = known['export']
            history = data.setdefault('history', {})
            for key, old in previous.items():
                if key not in supported and datetime.fromisoformat(key) < calendar.clock():
                    history[key] = dict(old, historical=True)
            data['studio'] = supported
            for key, row in data['entries'].items():
                if row['phase'] not in ('sending','unverified'):
                    continue
                if row.get('dry_run'):
                    row.update(phase='assigned', dry_run=False, error='')
                    continue
                matches = [post for post in all_posts.get(key, [])
                           if ' '.join(post.get('caption','').split()) == ' '.join(row['caption'].split())
                           ]
                if len(matches) == 1:
                    row.update(phase='scheduled', post=matches[0], error='')
                else:
                    row.update(phase='unverified', error='Studio has not confirmed this submission. Check Studio and sync before attempting another send.')
            data['sync_at'] = calendar.clock().isoformat()
            unresolved = any(row['phase'] == 'unverified' for row in data['entries'].values())
            data['issue'] = 'A submission needs verification in Studio.' if unresolved else ''
        return not unresolved

    def process(self, studio, *, sync_only=False):
        self.review_requested = False
        from schedule_studio import AmbiguousSubmission, StudioError

        calendar = self.calendar
        with calendar.locked() as data:
            pending = self.pending(data)
            settings = data['settings'].copy()
        if not sync_only and not pending and not self.ready_exports(settings):
            return
        if not self.sync(studio) or sync_only:
            return
        with calendar.locked() as data:
            settings = data['settings'].copy()
        for item in self.ready_exports(settings):
            name = item['name']
            with calendar.locked(write=True) as data:
                if not data['settings']['auto']:
                    break
                first_day = calendar.clock().astimezone(EASTERN).date()
                key = next((key for offset in range(10) for key in slots(first_day + timedelta(days=offset))
                            if key not in data['entries'] and key not in data['studio'] and not closed(key, calendar.clock())), None)
                if key is None:
                    break
                calendar.assign_locked(data, name, key)
                data['entries'][key]['automatic'] = True
        with calendar.locked() as data:
            candidates = [(key, dict(row)) for key,row in sorted(data['entries'].items())
                          if row['phase'] == 'queued' or (settings['auto'] and
                          (row.get('automatic') or data['context'].get(row['export'], {}).get('ready') is True)
                          and row['phase'] == 'assigned' and not data['context'].get(row['export'], {}).get('manual_sound'))]
        for key, row in candidates:
            if self.stop.is_set():
                return
            dry = row.get('dry_run', False)
            attempted = False
            try:
                with calendar.locked() as data:
                    occupied = key in data['studio']
                    live = data['settings']['live']
                    auto = data['settings']['auto']
                if not dry and (not live or (row['phase'] == 'assigned' and not auto)):
                    return
                if occupied or closed(key, calendar.clock()):
                    raise ValueError('The slot is occupied or closed. Choose another time.')
                path = calendar.assembly.export_path(row['export'])
                if not row.get('caption'):
                    row.update(suggest(calendar, self.root, row['export'], key))
                # Save uncertainty before any action that could submit. A restart must reconcile first.
                with calendar.locked(write=True) as data:
                    existing = data['entries'].get(key, {})
                    if existing.get('export') != row['export'] or existing.get('phase') != row['phase']:
                        continue
                    if not dry and (not data['settings']['live'] or (row['phase'] == 'assigned' and not data['settings']['auto'])):
                        return
                    if data['context'].get(row['export'], {}).get('manual_sound'):
                        raise ValueError('This export needs manual TikTok sound selection.')
                    if closed(key, calendar.clock()):
                        raise ValueError('The posting window closed before submission.')
                    stat = path.stat()
                    existing.update(phase='sending', stage='Preparing fresh upload', dry_run=dry, error='',
                                    intent='fresh', attempt_id=uuid.uuid4().hex, events=[],
                                    media={'name':path.name,'size':stat.st_size,'mtime_ns':stat.st_mtime_ns},
                                    attempt_at=calendar.clock().isoformat())
                    caption = existing['caption']
                    context = dict(data['context'].get(row['export'], {}))
                studio.on_event = lambda stage, **details: self.record_stage(key, row['export'], stage, details)
                sound = export_sound(self.root, context)
                attempted = True
                result = studio.submit(path, caption, key, dry_run=dry, **({'sound': sound} if sound else {'original_audio': True} if context.get('original_audio') else {}))
                if sound and not (result.get('sound') or {}).get('verified'):
                    raise StudioError('Studio did not verify the requested sound and muted original video.')
                if dry:
                    if result.get('state') != 'dry_run' or slot_key(result.get('slot')) != key:
                        raise StudioError('Studio did not verify the dry-run review screen.')
                    with calendar.locked(write=True) as data:
                        data['settings']['dry_verified'] = True
                        data['entries'][key].update(phase='assigned', dry_run=False, dry_verified=True, sound=result.get('sound'))
                    self.review_requested = True
                elif str(result.get('post_id', '')).isdigit() and result.get('slot') == key:
                    calendar.mark(key, phase='scheduled', stage='Scheduled; ready for next export' if not result.get('navigation_warning') else result['navigation_warning'], post={**result, 'url': TARGET + str(result['post_id'])})
                    if result.get('navigation_warning'):
                        self.issue(result['navigation_warning'])
                        return
                else:
                    raise AmbiguousSubmission('Studio did not confirm the exact slot and post ID.')
            except AmbiguousSubmission as error:
                calendar.mark(key, phase='unverified', error=str(error)[:250])
                self.issue('A submission needs verification in Studio.')
                return
            except Exception as error:
                if not attempted or dry or isinstance(error, StudioError):
                    calendar.mark(key, phase='failed', error=str(error)[:250])
                else:
                    calendar.mark(key, phase='unverified', error='Studio stopped after submission began. Sync before trying again.')
                self.issue(str(error))
                return
            finally:
                studio.on_event = lambda stage, **details: None

    def record_stage(self, key, export, stage, details):
        with self.calendar.locked(write=True) as data:
            row = data['entries'].get(key)
            if not row or row['export'] != export:
                return
            row['stage'] = stage
            events = row.setdefault('events', [])
            events.append({'stage':stage, 'at':self.calendar.clock().isoformat(), **details})
            row['events'] = events[-20:]
            if stage == 'Submitting to TikTok':
                row['submission_started'] = True
            if stage == 'Scheduled post confirmed':
                row.update(phase='scheduled', post=details['post'], error='')

    def start(self):
        threading.Thread(target=self.loop, name='Frame schedule', daemon=True).start()
        self.wake()
