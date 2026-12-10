"""Durable Eastern-time calendar for finished Frame exports."""
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
import fcntl
import json
import re
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit, urlunsplit

from assembly import EXPORT_NAME
from clipper import save

EASTERN = ZoneInfo('America/New_York')
HOURS = (10, 12, 14, 16, 18, 20)
CUTOFF = timedelta(hours=3)
# Send to phone on a timer: flagged exports go out this long before their slot, retried if a send fails.
PHONE_LEAD = timedelta(minutes=30)
PHONE_GRACE = timedelta(minutes=45)
PHONE_RETRY = timedelta(minutes=10)
PHONE_TRIES = 3
import frame_config

ACCOUNT = frame_config.TIKTOK_ACCOUNT
def now():
    return datetime.now(timezone.utc)


def slots(day):
    return [datetime.combine(day, time(hour), EASTERN).isoformat() for hour in HOURS]


def week(day):
    start = day - timedelta(days=day.weekday())
    return [start + timedelta(days=offset) for offset in range(7)]


def slot_key(value):
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            raise ValueError
        day = parsed.astimezone(EASTERN).date()
        key = parsed.astimezone(EASTERN).isoformat()
        if key not in slots(day):
            raise ValueError
        return key
    except (ValueError, TypeError):
        raise ValueError('Choose one of the six Eastern-time posting slots.') from None


def closed(slot, at):
    return datetime.fromisoformat(slot).astimezone(timezone.utc) - at <= CUTOFF


def text_field(value, label, limit):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f'{label} can be at most {limit} characters.')
    return value.strip()


class Calendar:
    def __init__(self, assembly, clock=now):
        self.assembly = assembly
        self.root = Path(assembly.root) / 'schedule'
        self.path = self.root / 'calendar.json'
        self.profile = Path.home() / 'Library' / 'Application Support' / 'Frame' / 'TikTok Studio'
        self.clock = clock

    @contextmanager
    def locked(self, write=False):
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / '.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            state = (json.loads(self.path.read_text()) if self.path.exists() else
                     {'entries': {}, 'studio': {}, 'settings': {'auto': False, 'live': False, 'dry_verified': False},
                      'context': {}, 'sync_at': None, 'issue': ''})
            state.setdefault('studio', {})
            state.setdefault('history', {})
            yield state
            if write:
                save(self.path, state)

    def exports(self):
        items = self.assembly.export_index()
        for item in items:
            draft_id = EXPORT_NAME.fullmatch(item['name'])[1]
            item['draft'] = draft_id
            try:
                draft = self.assembly.detail(draft_id)
            except ValueError:
                draft = {}
            audio = draft.get('audio', {})
            job = self.assembly.job(draft_id) if draft else {}
            if job.get('kind') == 'phone' and job.get('phone', {}).get('export') == item['name']:
                item['phone_job'] = {key: job.get(key, '') for key in ('phase', 'stage', 'message')}
            item.update(hook=draft.get('hook', ''), track=audio.get('song_title', ''),
                        genre=audio.get('genre', ''), aesthetic=draft.get('aesthetic', ''))
            if item.get('title') == 'Unlinked export' and ' - ' in item['name']:
                item['title'] = item['name'].rsplit(' - ', 1)[0]
        return items

    def view(self, day):
        days = week(day)
        at = self.clock()
        exports = self.exports()
        names = {item['name'] for item in exports}
        with self.locked() as data:
            entries, studio, contexts = data['entries'], {**data['history'], **data['studio']}, data['context']
            assigned = {entry['export']: (slot, entry['phase']) for slot, entry in entries.items()}
            studio_exports = {item.get('export') for item in studio.values()}
            available = []
            for item in exports[:100]:
                item.update(contexts.get(item['name'], {}))
                slot, phase = assigned.get(item['name'], (None, None))
                item.update(assigned=slot, confirmed=phase == 'scheduled' or item['name'] in studio_exports)
                available.append(item)
            timeline = []
            for day in days:
                rows = []
                for key in slots(day):
                    entry = entries.get(key)
                    remote = studio.get(key)
                    is_closed = closed(key, at)
                    phase = entry['phase'] if entry else 'open'
                    if remote or phase == 'scheduled':
                        phase = 'history' if remote and remote.get('historical') else 'scheduled'
                    elif is_closed and phase not in ('sending', 'unverified'):
                        phase = 'closed'
                    rows.append({'slot': key, 'phase': phase, 'closed': is_closed,
                        'assignment': entry, 'studio': remote, 'available': not entry or entry['export'] in names})
                timeline.append({'date': day.isoformat(), 'slots': rows})
            return {'days': timeline, 'exports': available, 'settings': data['settings'],
                    'sync_at': data['sync_at'], 'issue': data['issue'], 'action': data.get('action'), 'today': at.astimezone(EASTERN).date().isoformat()}

    def assign(self, name, slot):
        key = slot_key(slot)
        self.assembly.export_path(name)
        with self.locked(write=True) as data:
            self.assign_locked(data, name, key)

    def assign_locked(self, data, name, key):
        if closed(key, self.clock()):
            raise ValueError('This slot closes three hours before posting. Choose a later slot.')
        if key in data['studio'] or any(name == post.get('export') for post in data['studio'].values()):
            raise ValueError('This slot or export is already scheduled in Studio.')
        entries = data['entries']
        previous = next((slot for slot, row in entries.items() if row['export'] == name), None)
        if previous == key:
            return
        if key in entries:
            raise ValueError('This slot is already assigned.')
        if previous and entries[previous]['phase'] not in ('assigned', 'failed'):
            raise ValueError('Only unsent assignments can be moved.')
        row = entries.pop(previous) if previous else {'export': name, 'caption': '', 'hashtags': [], 'sources': []}
        row.update(phase='assigned', error='')
        entries[key] = row

    def unassign(self, slot):
        key = slot_key(slot)
        with self.locked(write=True) as data:
            row = data['entries'].get(key)
            if not row or row['phase'] not in ('assigned', 'failed', 'queued'):
                raise ValueError('Only unsent assignments can be unassigned.')
            data['context'].setdefault(row['export'], {})['ready'] = False
            del data['entries'][key]

    def remember(self, name, draft):
        audio = draft.get('audio', {})
        with self.locked(write=True) as data:
            context = data['context'].setdefault(name, {})
            if data['settings']['auto']:
                context.setdefault('ready', True)
            if audio.get('tiktok_sound_url'):
                context.update(sound_url=audio['tiktok_sound_url'], manual_sound=True,
                               sound_start=audio['section']['start'], sound_end=audio['section']['end'])
            context.update(
                hook=draft.get('hook', ''), track=audio.get('song_title', ''),
                genre=audio.get('genre', ''), aesthetic=draft.get('aesthetic', ''),
            )

    def context(self, name, changes):
        self.assembly.export_path(name)
        fields = {key: text_field(changes[key], key.title(), limit) for key, limit in
                  [('hook', 500), ('track', 240), ('genre', 100), ('caption', 1800)] if key in changes}
        if 'sound_url' in changes:
            value = text_field(changes['sound_url'], 'TikTok sound link', 500)
            if value:
                url = urlsplit(value)
                if url.scheme != 'https' or url.netloc not in ('www.tiktok.com', 'tiktok.com') or not re.fullmatch(r'/music/[^/]+-\d+/?', url.path):
                    raise ValueError('Paste a canonical TikTok sound link from its music page.')
                value = urlunsplit(('https', 'www.tiktok.com', url.path.rstrip('/'), '', ''))
            fields['sound_url'] = value
        for name_field in ('ready', 'manual_sound', 'original_audio', 'phone_auto'):
            if name_field in changes:
                if not isinstance(changes[name_field], bool):
                    raise ValueError('Choose how this export should be scheduled.')
                fields[name_field] = changes[name_field]
        if fields.get('original_audio'):
            fields.update(sound_url='', manual_sound=False)
        with self.locked(write=True) as data:
            data['context'].setdefault(name, {}).update(fields)

    def phone_sent(self, name, file):
        with self.locked(write=True) as data:
            data['context'].setdefault(name, {}).update(phone_sent_at=self.clock().isoformat(), phone_file=file)

    def claim_phone(self):
        """Exports flagged for phone delivery whose slot is close. Claims are recorded under the
        calendar lock, so several Frame windows never send the same post twice."""
        at = self.clock()
        claimed = []
        with self.locked(write=True) as data:
            for slot, row in sorted(data['entries'].items()):
                name = row['export']
                context = data['context'].get(name, {})
                due = datetime.fromisoformat(slot).astimezone(timezone.utc)
                if (not context.get('phone_auto') or context.get('phone_sent_at') or row['phase'] not in ('assigned', 'failed')
                        or not due - PHONE_LEAD <= at < due + PHONE_GRACE or context.get('phone_tries', 0) >= PHONE_TRIES):
                    continue
                last = context.get('phone_claimed_at')
                if last and at - datetime.fromisoformat(last) < PHONE_RETRY:
                    continue
                match = EXPORT_NAME.fullmatch(name)
                if match and self.assembly.job(match[1]).get('phase') in ('queued', 'running'):
                    continue
                context.update(phone_claimed_at=at.isoformat(), phone_tries=context.get('phone_tries', 0) + 1)
                data['context'][name] = context
                claimed.append(name)
        return claimed

    def phone_payload(self, name):
        """What the phone handoff needs: the post's hook, caption, slot and sound, from saved Schedule details."""
        self.assembly.export_path(name)
        draft_id = EXPORT_NAME.fullmatch(name)[1]
        try:
            draft = self.assembly.detail(draft_id)
        except ValueError as error:
            raise ValueError('This export has no draft to render a phone copy from.') from error
        with self.locked() as data:
            context = data['context'].get(name, {})
            slot, entry = next(((key, row) for key, row in data['entries'].items() if row['export'] == name), (None, {}))
        hook = context.get('hook') if context.get('hook') is not None else draft.get('hook', '')
        return draft_id, {'export': name, 'title': draft.get('title', ''), 'hook': hook,
                          'kind': 'image' if draft.get('mode') == 'image' else 'video',
                          'caption': entry.get('caption') or context.get('caption', ''), 'slot': slot,
                          'sound_url': context.get('sound_url', ''), 'sound_start': context.get('sound_start'),
                          'original_audio': bool(context.get('original_audio'))}

    def caption(self, slot, caption, hashtags=None, sources=None, expected=None, evidence=None):
        key = slot_key(slot)
        caption = text_field(caption, 'Caption', 1800)
        with self.locked(write=True) as data:
            row = data['entries'].get(key)
            if not row or (expected and row['export'] != expected) or row['phase'] not in ('assigned', 'failed'):
                raise ValueError('Only unsent captions can be edited.')
            row['caption'] = caption
            if hashtags is not None:
                row.update(hashtags=hashtags, sources=sources or [], tag_evidence=evidence or {})
            else:
                row['hashtags'] = list(dict.fromkeys(tag for tag in caption.split() if tag.startswith('#')))
            return dict(row)

    def queue(self, values, dry_run):
        if not isinstance(values, list) or not values or len(values) > 42 or not isinstance(dry_run, bool):
            raise ValueError('Choose one or more assigned exports.')
        if not ACCOUNT:
            raise ValueError('Add your TikTok handle as "tiktok_account" in frame.json, then restart Frame, to use the Studio scheduler.')
        keys = list(dict.fromkeys(slot_key(value) for value in values))
        if dry_run and len(keys) != 1:
            raise ValueError('Choose one export for the dry run.')
        with self.locked(write=True) as data:
            if not dry_run and not data['settings']['live']:
                raise ValueError('Verify a dry run and enable live scheduling first.')
            rows = data['entries']
            for key in keys:
                row = rows.get(key, {})
                if key in data['studio'] or closed(key, self.clock()) or row.get('phase') not in ('assigned', 'failed') or not row.get('caption'):
                    raise ValueError('Each selected export needs an open assignment and a saved caption.')
                if data['context'].get(row['export'], {}).get('manual_sound'):
                    raise ValueError('This export is marked for manual TikTok sound selection.')
                self.assembly.export_path(row['export'])
            for key in keys:
                rows[key].update(phase='queued', dry_run=dry_run, dry_verified=False, sound=None, error='', queued_at=self.clock().isoformat())
            data['issue'] = ''

    def resolve_unsent(self, slot):
        key = slot_key(slot)
        with self.locked(write=True) as data:
            row = data['entries'].get(key, {})
            if row.get('phase') != 'unverified' or not data['sync_at'] or key in data['studio']:
                raise ValueError('Sync Studio first. This slot must be confirmed empty before you can reset it.')
            if datetime.fromisoformat(data['sync_at']) <= datetime.fromisoformat(row['attempt_at']):
                raise ValueError('Sync Studio again to recheck this submission.')
            row.update(phase='assigned', error='', automatic=False)
            data['context'].setdefault(row['export'], {})['ready'] = False
            if not any(entry['phase'] == 'unverified' for entry in data['entries'].values()):
                data['issue'] = ''

    def settings(self, live, auto, genre):
        if not isinstance(live, bool) or not isinstance(auto, bool) or (auto and not live):
            raise ValueError('Enable live scheduling before enabling automatic sending.')
        genre = text_field(genre, 'Default track genre', 100)
        with self.locked(write=True) as data:
            settings = data['settings']
            if live and not settings['dry_verified']:
                raise ValueError('Complete a Studio dry run before enabling live scheduling.')
            if auto and not settings['auto']:
                settings['auto_since'] = self.clock().timestamp()
            settings.update(live=live, auto=auto, genre=genre)
            data['issue'] = ''

    def mark(self, key, **changes):
        with self.locked(write=True) as data:
            data['entries'][key].update(changes)
