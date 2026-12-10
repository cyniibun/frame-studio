"""Frame: a local desktop media library, backed by the existing clipping engine."""
from __future__ import annotations
import bisect
from datetime import date
import fcntl
from functools import lru_cache
import gzip
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import secrets
import re
import shutil
import tempfile
import signal
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
import time
import unicodedata
import assembly
import single_shot
import frame_config
import hook_research
import recipes
import tiktok_audio
import frame_secrets
import giphy
import gif_inbox
import review_feed
import hook_gifs
import urllib.request
from schedule import Calendar, EASTERN, slot_key
from schedule_worker import ScheduleWorker, suggest as suggest_schedule_caption
from urllib.parse import parse_qs, unquote, urlsplit

import clipping_queue as engine
import clipping_modes as modes
import clip_storage
from photo_library import PhotoStore
from clip_collections import Store
from clip_tags import TagStore
from audio_library import AudioLibrary, PREVIEW_EXTENSIONS, interval, music_options

ROOT = engine.clipper.ROOT
# Small per-machine UI state (the first-launch tour flag). The page origin changes every launch, so
# browser storage cannot hold it.
APP_STATE = ROOT / 'output' / 'app-state.json'


GROUPING_MODEL = 'qwen3.5:latest'


def ollama_show(model):
    """The model's details from the local Ollama server, or None if it is not installed.
    Raises OSError when Ollama is not running."""
    import urllib.error
    import urllib.request
    request = urllib.request.Request('http://127.0.0.1:11434/api/show', json.dumps({'model': model}).encode(),
                                     {'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def setup_checks():
    """What this Mac still needs, shown in the first-launch tour. Shot grouping sends each shot as an
    image, so the model must report the vision capability, not just be installed."""
    model = GROUPING_MODEL
    try:
        details = ollama_show(model)
        ollama = True
    except (OSError, ValueError):
        details, ollama = None, False
    installed = details is not None
    vision = installed and 'vision' in (details.get('capabilities') or [])
    return [
        {'name': 'FFmpeg', 'ok': bool(shutil.which('ffmpeg') and shutil.which('ffprobe')), 'required': True,
         'fix': 'brew install ffmpeg'},
        {'name': 'Ollama running', 'ok': ollama, 'required': True, 'fix': 'Install Ollama from ollama.com and open it'},
        {'name': f'Ollama model {model}', 'ok': installed, 'required': True, 'fix': f'ollama pull {model}'},
        {'name': 'Model can see images (vision)', 'ok': vision, 'required': True,
         'fix': f'ollama rm {model} && ollama pull {model}   (update Ollama first if it still lacks vision)'},
        {'name': 'yt-dlp (YouTube import, optional)', 'ok': bool(shutil.which('yt-dlp')), 'required': False,
         'fix': 'brew install yt-dlp'},
    ]


def save_tour_state(completed):
    state = read_json(APP_STATE, {})
    state = state if isinstance(state, dict) else {}
    state['tour_completed'] = completed
    APP_STATE.parent.mkdir(parents=True, exist_ok=True)
    engine.clipper.save(APP_STATE, state)
    return {'tour_completed': completed}


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


_json_cache = {}


def read_json_cached(path, default=None):
    """read_json for the library listing: parsed once per file version (time, size, inode). Callers must not mutate it."""
    try:
        info = os.stat(path)
    except OSError:
        return default
    version = (info.st_mtime_ns, info.st_size, info.st_ino, info.st_ctime_ns)
    hit = _json_cache.get(str(path))
    if hit and hit[0] == version:
        return hit[1]
    marker = object()
    data = read_json(path, marker)
    if data is marker:
        return default
    _json_cache[str(path)] = (version, data)
    return data


def cached_json_time(path):
    """Modified time (Unix seconds) of a file read_json_cached last parsed, without touching the drive again."""
    hit = _json_cache.get(str(path))
    return hit[0][0] / 1e9 if hit else None


def move_to_trash(path):
    if path.is_symlink():
        raise ValueError('This item is a symbolic link. Manage it in Finder.')
    result = subprocess.run([str(native_host()), '--trash', str(path)], capture_output=True, text=True)
    if result.returncode:
        raise ValueError(result.stderr.strip() or 'macOS could not move this item to Trash.')


def youtube_formats(audio, quality):
    """yt-dlp format selector. Standard: H.264 up to 1080p. Best: any MP4 codec (AV1/H.264) up to 4K."""
    if quality == 'standard':
        video, fallback = 'bv[ext=mp4][vcodec^=avc1][height<=1080]', 'b[ext=mp4][height<=1080]'
    elif quality == 'best':
        video, fallback = 'bv[ext=mp4][height<=2160]', 'b[ext=mp4][height<=2160]'
    else:
        raise ValueError('Choose standard or best quality.')
    return f'{video}+ba[ext=m4a]/{fallback}' if audio else video


def youtube_download_dir(output, aesthetic):
    """Where yt-dlp downloads and merges. When the aesthetic's clips live on another drive,
    work there, so a 4K download doesn't need twice its size free on the Frame disk."""
    sources = (output / 'youtube-sources').resolve()
    try:
        source_root = (sources / aesthetic).resolve()
        clips = (source_root / 'clips').resolve(strict=True)
        if (source_root.is_relative_to(sources) and clips.is_dir()
                and clips.stat().st_dev != output.stat().st_dev):
            return clips.parent
    except (OSError, ValueError):
        pass
    return output


class Studio:
    def __init__(self):
        self.token = secrets.token_urlsafe(24)
        self.process = None
        self.tag_store = TagStore(ROOT / 'output' / 'clip-tags')
        self.audio_store = AudioLibrary(ROOT / 'output' / 'audio')
        self.assembly_store = assembly.Store(ROOT / 'output' / 'assembly')
        self.calendar = Calendar(self.assembly_store)
        self.schedule_worker = ScheduleWorker(self.calendar, ROOT)
        self.schedule_worker.phone = self.send_to_phone
        self.lock = threading.RLock()
        self.logs = []
        self.phase = 'idle'
        self.tiktok_audio_job = {'phase': 'idle'}
        # GIF search: the API key is read server-side per call and never sent to the page.
        self.secrets = frame_secrets.Secrets(ROOT)
        self.giphy_limit = giphy.HourlyLimit(ROOT / 'output' / 'giphy' / 'api-calls.json')
        self.giphy_fetch = urllib.request.urlopen
        self.gif_inbox = gif_inbox.Inbox(ROOT / 'output' / 'giphy' / 'inbox.json')
        self.gif_auto_budget = giphy.HourlyLimit(ROOT / 'output' / 'giphy' / 'auto-calls.json', gif_inbox.AUTO_HOURLY)
        self.gif_cycle_lock = threading.Lock()
        self.review = review_feed.Decisions(ROOT / 'output' / 'assembly' / 'review.json')
        self.youtube_job = {'phase': 'idle'}
        self.gif_job = {'phase': 'idle'}
        self.youtube_process = self.youtube_thread = None
        self.photo_store = PhotoStore(ROOT / 'output' / 'photos')
        self.recipe_store = recipes.RecipeStore(ROOT / 'output' / 'assembly')
        self.recipe_runner = recipes.RecipeRunner(self, self.recipe_store, lambda: Store(ROOT / 'output').all())
        self.photo_job = {'phase': 'idle'}
        self.photo_thread = None
        self.root = str(frame_config.LIBRARY_ROOT)
        self.scanned = []
        self.items = {}
        self.assets = {}
        requests = list((ROOT / 'output').rglob('desktop_request.json'))
        latest = max(requests, key=lambda p: p.stat().st_mtime) if requests else None
        self.active_output = latest.parent if latest else None
        self.reload()

    def asset(self, path):
        path = Path(path).resolve()
        # Only generated media under this project's output can be served.
        if not path.is_relative_to((ROOT / 'output').resolve()) or not path.is_file():
            return None
        key = hashlib.sha256(str(path).encode()).hexdigest()[:24]
        self.assets[key] = path
        return f'/{self.token}/asset/{key}'

    def reload(self):
        items = {}
        batches = sorted((ROOT / 'output' / 'batches').glob('*/batch.json'))
        for batch_path in batches:
            batch = read_json_cached(batch_path, {})
            for record in batch.get('records', []):
                folders = [Path(record[k]).parent for k in ('review', 'review_snapshot') if record.get(k)]
                # Prefer the live analysis when available; archived reviews remain usable after pruning.
                folder = next((f for f in folders if (f / 'scenes.json').is_file()), None)
                if folder is None:
                    continue
                plan = read_json_cached(folder / 'scenes.json', {})
                source = plan.get('source', {}).get('path')
                if not source:
                    continue
                profile = plan.get('profile', 'narrative')
                identity = source if profile in modes.LEGACY else source + '\0' + modes.identity(profile)
                key = hashlib.sha256(identity.encode()).hexdigest()[:20]
                boards = sorted(folder.glob('board_*.jpg'))
                if not boards:
                    alternate = next((f for f in folders if list(f.glob('board_*.jpg'))), None)
                    if alternate:
                        folder = alternate
                        boards = sorted(folder.glob('board_*.jpg'))
                scenes = plan.get('scenes', [])
                exported = read_json_cached(Path(record.get('clips', '')) / 'export.json', {})
                shots = read_json_cached(folder / 'shots.json') or read_json_cached(folder / 'analysis' / 'shots.json', [])
                item = {'id': key, 'name': Path(source).stem, 'source': source,
                        'category': Path(source).parent.name.replace('_', ' '),
                        'batch': batch.get('label', ''), 'batch_key': batch_path.parent.name, 'duration': plan.get('duration', 0),
                        'scene_count': len(scenes), 'excluded': sum(engine.clipper.excluded_scene(s) for s in scenes),
                        'clip_count': len(exported.get('files', [])),
                        'status': record.get('export_status', record.get('status', 'ready')),
                        'folder': folder, 'clips': record.get('clips'), 'plan': plan,
                        'shots': shots, 'boards': boards, 'profile': profile, 'folders': set(folders)}
                if key in items:
                    item['folders'].update(items[key]['folders'])
                items[key] = item
        self.items = items

    def summary(self, item):
        fields = ('id', 'name', 'source', 'category', 'batch', 'duration', 'scene_count', 'excluded', 'clip_count', 'status', 'profile')
        result = {k: item[k] for k in fields}
        first = next((i for i, s in enumerate(item['plan']['scenes']) if not engine.clipper.excluded_scene(s)), None)
        # Sources without storyboards (GIF imports) take their cover from the exported clip itself.
        has_picture = bool(item['boards']) or (item['plan'].get('kind') == 'gif' and bool(item.get('clips')))
        result['cover'] = f'/{self.token}/thumb/{item["id"]}/{first}' if has_picture and first is not None else None
        return result

    def library(self):
        with self.lock:
            self.reload()
            removed = read_json(ROOT / 'output' / 'removed_reviews.json', {})
            return [self.summary(i) for i in self.items.values() if removed.get(i['id']) != i['batch_key']]

    def remove_review(self, key):
        with self.lock, (ROOT / 'output' / '.library.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.reload()
            if key not in self.items:
                raise ValueError('Video review is unavailable.')
            path = ROOT / 'output' / 'removed_reviews.json'
            removed = read_json(path, {})
            removed[key] = self.items[key]['batch_key']
            engine.clipper.save(path, removed)
        return {'ok': True}

    def delete_clip(self, key):
        result = self.delete_selected_clips({'clips': [key]})
        if result['failed']:
            raise ValueError(result['failed'][0]['error'])
        return {'ok': True}

    def delete_selected_clips(self, data):
        keys = data.get('clips')
        if not isinstance(keys, list) or not keys:
            raise ValueError('Choose at least one saved clip.')
        for key in keys:
            self.tag_store.clip_key(key)
        store = self.assembly_store
        deleted, failed = [], []
        with self.lock, (ROOT / 'output' / '.clipping-worker.lock').open('a') as lock, store.locked():
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('Wait for processing to finish before deleting clips.')
            rows = {row['id']: row for row in self.bank(include_paths=True, include_tags=False)}
            draft_titles = {cut['clip_id']: draft['title'] for draft in store.all() for cut in draft['sequence'] if 'clip_id' in cut}
            for key in dict.fromkeys(keys):
                clip = rows.get(key)
                try:
                    if not clip:
                        raise ValueError('Clip is unavailable. Refresh the clip bank.')
                    path = clip['_path']
                    if path == Path(clip['source']).resolve():
                        raise ValueError('This path points to original footage.')
                    if key in draft_titles:
                        raise ValueError(f'Swap this clip out of “{draft_titles[key]}” before deleting it.')
                    move_to_trash(path)
                except (ValueError, OSError) as error:
                    failed.append({'id': key, 'error': str(error)})
                else:
                    deleted.append(key)
        return {'deleted': deleted, 'failed': failed}

    def delete_song(self, key):
        store = self.audio_store
        with store.locked():
            song = store.detail(key)
            if song['job']['phase'] in ('waiting', 'running'):
                raise ValueError('Finish or cancel this song’s audio task first.')
            if Path(song['source']['path']).suffix.lower() in PREVIEW_EXTENSIONS:
                if any(draft['audio'].get('song_id') == key for draft in self.assembly_store.all()):
                    raise ValueError('A saved draft needs this song’s playback preview. Remove the draft first.')
            move_to_trash(store.folder(key))
        return {'ok': True}

    def delete_draft(self, key):
        store = self.assembly_store
        with store.locked():
            store.detail(key)
            if store.job(key).get('phase') in ('queued', 'running'):
                raise ValueError('Finish or cancel this draft’s render first.')
            move_to_trash(store.folder(key))
        return {'ok': True}

    def delete_export(self, key):
        with self.assembly_store.locked():
            if self.assembly_store.job(key).get('phase') in ('queued', 'running'):
                raise ValueError('Finish or cancel this draft’s render first.')
            path = self.assembly_media(key, 'export')
            if assembly.EXPORT_NAME.fullmatch(path.name).group(1) != key:
                raise ValueError('This file does not belong to this draft.')
            move_to_trash(path)
        return {'ok': True}

    def trash_assembly_export(self, name):
        match=assembly.EXPORT_NAME.fullmatch(name) if isinstance(name,str) else None
        if not match:
            raise ValueError('Choose a listed Frame export.')
        store=self.assembly_store
        with store.locked():
            path=store.export_path(name)
            key=match[1]
            if len(key)==32 and store.job(key).get('phase') in ('queued','running'):
                raise ValueError('Finish or cancel this draft’s render first.')
            move_to_trash(path)
        return {'ok':True}

    def exported_clips(self, item, resolved=None):
        """Exported clip paths by scene index. resolved caches folder resolution for one listing pass."""
        if not item.get('clips'):
            return {}
        resolved = {} if resolved is None else resolved
        def folder(value):
            key = str(value)
            if key not in resolved:
                resolved[key] = Path(value).resolve()
            return resolved[key]
        destination = folder(item['clips'])
        exported = read_json_cached(destination / 'export.json', {})
        indices = [i for i, scene in enumerate(item['plan']['scenes']) if not engine.clipper.excluded_scene(scene)]
        files = exported.get('files', [])
        if exported.get('source') != item['plan']['source'] or len(files) != len(indices) or len(set(files)) != len(files):
            return {}
        try:
            with os.scandir(destination) as entries:
                regular_files = {entry.name for entry in entries if entry.is_file(follow_symlinks=False)}
        except OSError:
            return {}
        paths = {}
        listed = None
        for index, filename in zip(indices, files):
            path = Path(filename)
            if path.parent == destination and path.name in regular_files:
                if path.suffix.lower() == '.mp4':
                    paths[index] = path
            elif path.suffix.lower() == '.mp4' and path.name in regular_files and folder(path.parent) == destination:
                # Recorded through another route to the same folder (e.g. a symlinked mount): one listing answers it.
                paths[index] = destination / path.name
            else:
                # A name no listed file matches, even ignoring Unicode form and case, was deleted:
                # skip the slow per-file lookup (thousands of these on an external drive made Clip banks slow).
                if listed is None:
                    listed = {unicodedata.normalize('NFC', name).casefold() for name in regular_files}
                if unicodedata.normalize('NFC', path.name).casefold() not in listed:
                    continue
                # Exact lookup, e.g. names whose Unicode form differs from the drive's folder listing (café).
                path = path.resolve()
                if path.parent == destination and path.suffix.lower() == '.mp4' and path.is_file():
                    paths[index] = path
        return paths

    def assembly_banks(self):
        with self.lock:
            self.reload()
            banks = []
            index = {}
            items = list(self.items.values())
            resolved = {}
            with ThreadPoolExecutor(max_workers=8) as pool:
                listings = list(pool.map(lambda item: self.exported_clips(item, resolved), items))
            for item, clips in zip(items, listings):
                cover = None
                for scene_index, path in clips.items():
                    key = hashlib.sha256(str(path).encode()).hexdigest()
                    index[key] = (item['id'], scene_index)
                    if cover is None:
                        cover = key
                if cover:
                    banks.append({'source': item['source'], 'category': item['category'],
                                  'clip_count': len(clips), 'cover_clip': cover})
            self.bank_index = index
            return banks

    def bank(self, include_paths=False, include_tags=True):
        with self.lock:
            self.reload()
            clips = []
            tags = self.tag_store.all_tags() if include_tags else {}
            items = list(self.items.values())
            # Listing clip folders on an external drive is I/O bound; a few threads overlap the waits.
            resolved = {}
            with ThreadPoolExecutor(max_workers=8) as pool:
                listings = list(pool.map(lambda item: self.exported_clips(item, resolved), items))
            for item, exported in zip(items, listings):
                # When the source's clips were exported: the time its bank's export list was written.
                created = cached_json_time(resolved[str(item['clips'])] / 'export.json') if exported else None
                for index, path in exported.items():
                    scene = item['plan']['scenes'][index]
                    clip_id = hashlib.sha256(str(path).encode()).hexdigest()
                    clips.append({'id': clip_id,
                                  'source_id': item['id'], 'source': item['source'],
                                  'source_name': item['name'], 'category': item['category'],
                                  'title': scene['title'], 'scene_index': index, 'tags': tags.get(clip_id, []),
                                  'kind': item['plan'].get('kind', 'clip'),
                                  'created': created,
                                  'duration': scene['end'] - scene.get('export_start', scene['start']),
                                  'start': scene.get('export_start', scene['start']),
                                  'clip': f'/{self.token}/bank-clip/{clip_id}',
                                  'cover': f'/{self.token}/thumb/{item["id"]}/{index}' if item['boards'] else f'/{self.token}/bank-thumb/{clip_id}'})
                    if include_paths:
                        clips[-1].update(_path=path, _description=scene.get('description') or scene.get('reason', ''))
            self.bank_index = {c['id']: (c['source_id'], c['scene_index']) for c in clips}
            return clips

    def warm_bank(self):
        """Read export lists and clip folders ahead of the first Clip banks visit, without holding the app lock."""
        with self.lock:
            items = list(self.items.values())
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(self.exported_clips, items))

    def save_clip_tags(self, data):
        key = data.get('id')
        if not isinstance(key, str):
            raise ValueError('Choose a saved clip.')
        with self.lock:
            self.bank_clip(key)
            return {'id': key, 'tags': self.tag_store.set_tags(key, data.get('tags'))}

    def clip_tag_job(self):
        job = self.tag_store.job()
        if job.get('phase') in ('queued', 'running'):
            try:
                os.kill(job['pid'], 0)
            except (ProcessLookupError, KeyError):
                return job | {'phase': 'error', 'stage': 'Clip processing stopped unexpectedly. Select the clips again to retry.'}
        return job

    def clip_transcript(self, key):
        self.tag_store.clip_key(key)
        data = read_json(self.tag_store.root / 'transcripts' / (key + '.json'), {})
        if not data:
            return {}
        if data.get('source') != engine.clipper.signature(self.bank_clip(key)):
            return {}
        return data

    def start_clip_tag_job(self, data, *, transcribe=False):
        source, collection = data.get('source'), data.get('collection')
        if any(value is not None and (not isinstance(value, str) or len(value) > 64) for value in (source, collection)):
            raise ValueError('Choose a source bank or collection.')
        clips = data.get('clips')
        if (transcribe or 'clips' in data) and (
            not isinstance(clips, list) or not clips or
            any(not isinstance(key, str) or len(key) != 64 or
                any(char not in '0123456789abcdef' for char in key) for key in clips)
        ):
            raise ValueError('Choose at least one saved clip.')
        store = self.tag_store
        with store.locked():
            if self.clip_tag_job()['phase'] in ('queued', 'running'):
                raise ValueError('Clip tagging or transcription is already running.')
            with (store.root / 'worker.log').open('w') as log:
                process = subprocess.Popen([sys.executable, '-u', str(ROOT / 'clip_tag_worker.py')], cwd=ROOT,
                                           stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            job = {'phase': 'queued', 'stage': 'Waiting for processing slot', 'pid': process.pid,
                   'started_at': time.time(), 'done': 0, 'total': 0, 'source': source, 'collection': collection}
            if transcribe:
                job['kind'] = 'transcribe'
            if clips is not None:
                job['clips'] = list(dict.fromkeys(clips))
            engine.clipper.save(store.job_path, job)
        threading.Thread(target=process.wait, daemon=True).start()
        return job

    def cancel_clip_tag_job(self):
        with self.tag_store.locked():
            job = self.clip_tag_job()
            if job['phase'] in ('queued', 'running'):
                job['cancel_requested'] = True
                engine.clipper.save(self.tag_store.job_path, job)
            return job

    def gif_status(self):
        return {'key': self.secrets.source('giphy'), 'remaining': self.giphy_limit.remaining(), 'limit': self.giphy_limit.limit}

    def gif_search(self, data):
        results = giphy.search(data.get('q'), keys=self.secrets, limit=self.giphy_limit, fetch=self.giphy_fetch,
                               offset=int(data.get('offset') or 0))
        return {'results': results, 'remaining': self.giphy_limit.remaining()}

    def gif_suggest(self, data):
        return hook_gifs.suggest(data.get('hook'), refs=self.gif_inbox.teaching() + self.assembly_store.hooks(),
                                 avoid=self.gif_inbox.blocked_faces())

    def gif_hooks(self):
        """Hooks written in drafts, newest first: the auto-pull reads each one once."""
        drafts = sorted(self.assembly_store.all(), key=lambda d: d.get('updated', d.get('created', 0)) or 0, reverse=True)
        return list(dict.fromkeys(str(d.get('hook') or '').strip() for d in drafts if str(d.get('hook') or '').strip()))

    def gif_library(self):
        """Faces to keep restocking: kept picks first, then the tagged refs."""
        faces = [p['gif_face'] for p in self.gif_inbox.teaching()]
        faces += [h.get('gif_face') for h in self.assembly_store.hooks() if h.get('origin') == '!!ref research' and h.get('gif_face')]
        return list(dict.fromkeys(f for f in faces if f))

    def gif_autopull_cycle(self):
        if not self.gif_inbox.enabled():return {'skipped': 'off'}
        if not self.secrets.get('giphy'):return {'skipped': 'no key'}
        if not self.gif_cycle_lock.acquire(blocking=False):return {'skipped': 'running'}
        try:
            refs = self.gif_inbox.teaching() + self.assembly_store.hooks()
            avoid = self.gif_inbox.blocked_faces()
            search = lambda q, offset=0: giphy.search(q, keys=self.secrets, limit=self.giphy_limit, fetch=self.giphy_fetch,
                                                      offset=offset, count=gif_inbox.PAGE)
            return gif_inbox.run_cycle(self.gif_inbox, hooks=self.gif_hooks(), library=self.gif_library(),
                                       suggest=lambda hook: hook_gifs.suggest(hook, refs=refs, avoid=avoid), search=search,
                                       trending=lambda: giphy.trending(keys=self.secrets, limit=self.giphy_limit, fetch=self.giphy_fetch),
                                       budget=self.gif_auto_budget)
        finally:
            self.gif_cycle_lock.release()

    def review_feed(self, query):
        recipe = query.get('recipe') or None
        items, counts = review_feed.feed(self.assembly_store, self.review, recipe_id=recipe, include_reviewed=bool(query.get('all')))
        return {'items': items, 'counts': counts}

    def review_decide(self, data):
        key = str(data.get('id') or '')
        try:draft = self.assembly_store.detail(key)
        except (ValueError, OSError):raise ValueError('Draft not found') from None
        self.review.decide(key, data.get('decision'), draft=draft)
        return {'id': key, 'decision': data.get('decision')}

    def review_undo(self, data):
        self.review.undo(str(data.get('id') or ''))
        return {'id': str(data.get('id') or '')}

    def gif_inbox_view(self):
        return {'items': self.gif_inbox.pending()[:200], **self.gif_inbox.summary(), 'enabled': self.gif_inbox.enabled(),
                'auto_remaining': self.gif_auto_budget.remaining(), 'auto_limit': self.gif_auto_budget.limit}

    def gif_inbox_keep(self, data):
        ids = [str(i) for i in data.get('ids') or []]
        items = {i['id']: i for i in self.gif_inbox.pending()}
        urls = [items[i]['url'] for i in ids if i in items and items[i].get('url')]
        if not urls:raise ValueError('Tick the GIFs to keep first.')
        # Import first: if Frame can't start it, the GIFs stay in the inbox.
        job = self.start_gif_import({'urls': urls, 'aesthetic': data.get('aesthetic')})
        self.gif_inbox.keep(ids)
        return job

    def gif_inbox_dismiss(self, data):
        self.gif_inbox.dismiss([str(i) for i in data.get('ids') or []])
        return self.gif_inbox.summary()

    def gif_autopull_set(self, data):
        self.gif_inbox.set_enabled(data.get('enabled') is True)
        return {'enabled': self.gif_inbox.enabled()}

    def gif_autopull_loop(self, stop, every=600, first=60):
        """Runs while Frame is open. Limits, a missing key or a closed model just skip a cycle."""
        if stop.wait(first):return
        while True:
            try:self.gif_autopull_cycle()
            except Exception as error:print('GIF auto-pull skipped:', self.secrets.redact(error), flush=True)
            if stop.wait(every):return

    def start_gif_import(self, data):
        urls, paths = data.get('urls') or [], data.get('paths') or []
        if not isinstance(urls, list) or not isinstance(paths, list) or not (urls or paths) or len(urls) + len(paths) > 30 \
                or any(not isinstance(v, str) for v in urls + paths):
            raise ValueError(single_shot.LINK_ERROR)
        aesthetic = data.get('aesthetic')
        if not isinstance(aesthetic, str) or not aesthetic.strip():
            raise ValueError('Choose or name an aesthetic.')
        with self.lock:
            if self.gif_job.get('phase') == 'running':
                raise ValueError('A GIF import is already running.')
            self.gif_job = {'phase': 'running', 'stage': 'Getting GIFs', 'done': 0, 'total': len(urls) + len(paths), 'started_at': time.time()}

        def progress(done, total, name):
            self.gif_job.update(stage=f'Converting {name}', done=done, total=total)

        def work():
            try:
                ids = single_shot.import_gifs(self, paths=paths, urls=urls, aesthetic=aesthetic.strip(), progress=progress)
            except (OSError, ValueError) as error:
                self.gif_job.update(phase='error', stage='Could not import', error=str(error), finished_at=time.time())
            else:
                self.gif_job.update(phase='complete', stage='GIFs added', clip_ids=ids, done=len(ids), total=len(ids), finished_at=time.time())
        threading.Thread(target=work, daemon=True).start()
        return dict(self.gif_job)

    def gif_import_status(self):
        return dict(self.gif_job)

    def start_youtube_import(self, data):
        raw_url = data.get('url')
        if not isinstance(raw_url, str):
            raise ValueError('Paste a link to a single YouTube video.')
        parsed = urlsplit(raw_url.strip())
        video_id = ''
        if parsed.scheme == 'https':
            if parsed.netloc == 'youtu.be':
                video_id = parsed.path[1:]
            elif parsed.netloc in ('youtube.com', 'www.youtube.com', 'm.youtube.com'):
                if parsed.path == '/watch':
                    video_id = parse_qs(parsed.query).get('v', [''])[0]
                elif parsed.path.startswith(('/shorts/', '/live/')):
                    video_id = parsed.path.split('/')[-1]
        if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
            raise ValueError('Paste a link to a single YouTube video.')
        aesthetic = data.get('aesthetic')
        if not isinstance(aesthetic, str):
            raise ValueError('Choose or name an aesthetic.')
        aesthetic = aesthetic.strip()
        if (not 1 <= len(aesthetic) <= 80 or aesthetic.startswith(('.', '!')) or
            aesthetic.lower() in ('clips', '_clips', 'output', 'work') or
            any(char in '/\\:' or ord(char) < 32 for char in aesthetic)):
            raise ValueError('Use an aesthetic name without slashes, colons, or leading punctuation.')
        quality = data.get('quality') or 'standard'
        youtube_formats(False, quality)
        profile = data.get('profile') or 'auto'
        if not isinstance(profile, str):
            raise ValueError('Choose a supported clipping mode.')
        if profile != 'auto':
            modes.validate(profile)
        yt_dlp = shutil.which('yt-dlp') or next(
            (str(p) for p in sorted(Path('/Library/Frameworks/Python.framework/Versions').glob('*/bin/yt-dlp'), reverse=True)
             if os.access(p, os.X_OK)), None)
        if not yt_dlp:
            raise ValueError('Install yt-dlp to import YouTube videos.')
        with self.lock:
            if self.youtube_thread and self.youtube_thread.is_alive():
                raise ValueError('A YouTube import is already running.')
            self.youtube_job = {'phase': 'running', 'stage': 'Connecting to YouTube', 'started_at': time.time()}
            self.youtube_thread = threading.Thread(target=self.import_youtube,
                args=(yt_dlp, video_id, aesthetic, profile, data.get('audio') is True, data.get('trash_source') is True, quality), daemon=True)
            self.youtube_thread.start()
            return dict(self.youtube_job)

    def cancel_youtube_import(self):
        with self.lock:
            if self.youtube_job['phase'] == 'running' and self.youtube_job.get('cancellable', True):
                self.youtube_job.update(cancel_requested=True, stage='Cancelling…')
                if self.youtube_process is self.process and self.running():
                    self.stop()
                elif self.youtube_process and self.youtube_process.poll() is None:
                    try:
                        os.killpg(self.youtube_process.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
            return dict(self.youtube_job)

    def import_youtube(self, yt_dlp, video_id, aesthetic, profile, audio, trash_source, quality='standard'):
        output = ROOT / 'output'
        media = None
        try:
            output.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=youtube_download_dir(output, aesthetic), prefix='.frame-youtube-') as temp:
                work = Path(temp)
                formats = youtube_formats(audio, quality)
                url = 'https://www.youtube.com/watch?v=' + video_id
                with self.lock:
                    if self.youtube_job.get('cancel_requested'):
                        return
                    self.youtube_process = subprocess.Popen(
                        [yt_dlp, '--ignore-config', '--no-playlist', '--no-colors', '--newline', '--progress',
                         '--progress-template', 'download:FRAME:%(progress._percent_str)s',
                         '--match-filter', '!is_live', '--write-info-json', '-f', formats, '--merge-output-format', 'mp4',
                         '-o', str(work / 'media.%(ext)s'), '--', url],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
                error_detail = ''
                with self.youtube_process as process:
                    for line in process.stdout:
                        if match := re.match(r'FRAME:\s*([\d.]+)%', line):
                            with self.lock:
                                self.youtube_job.update(stage='Downloading video', percent=float(match[1]))
                        elif line.startswith('ERROR:'):
                            error_detail = line.strip()[6:].strip()
                    code = process.wait()
                with self.lock:
                    if self.youtube_job.get('cancel_requested'):
                        return
                    if code or not (work / 'media.mp4').is_file():
                        raise ValueError(error_detail or 'YouTube did not return the requested MP4 format.')
                    self.youtube_job.update(stage='Checking downloaded video', percent=None)
                info = engine.clipper.probe(work / 'media.mp4')
                if not any(stream['codec_type'] == 'video' for stream in info['streams']):
                    raise ValueError('The download has no video stream.')
                metadata = read_json(work / 'media.info.json', {})
                title = metadata.get('title') or video_id
                with self.lock:
                    if self.youtube_job.get('cancel_requested'):
                        return
                    source_root = output / 'youtube-sources' / aesthetic
                    source_root.mkdir(parents=True, exist_ok=True)
                    source_root = source_root.resolve()
                    if not source_root.is_relative_to(output.resolve() / 'youtube-sources'):
                        raise ValueError('The aesthetic folder points outside the YouTube source library.')
                    target = source_root / f'{engine.clipper.slug(title)} [{video_id}-{secrets.token_hex(4)}].mp4'
                    self.youtube_job.update(stage='Copying download')
                # The download may be on another drive, so copying can take minutes: keep the lock free.
                partial = target.with_name(f'.{target.name}.part')
                try:
                    shutil.move(work / 'media.mp4', partial)
                    partial.replace(target)
                except OSError:
                    partial.unlink(missing_ok=True)
                    raise
                with self.lock:
                    media = target
                    if self.youtube_job.get('cancel_requested'):
                        return
                    original = engine.clipper.signature(media)
                    self.youtube_job.update(stage='Waiting for clipping queue', source=str(media))

            assignments = modes.resolve([str(media)], profile)
            while True:
                with self.lock:
                    if self.youtube_job.get('cancel_requested'):
                        return
                    if not self.running():
                        self.youtube_process = self.launch_queue(source_root, [str(media)], profile, 'cpu', assignments)
                        queue_output = self.active_output
                        self.youtube_job.update(stage='Clipping video', clipping=True)
                        break
                time.sleep(.5)
            code = self.youtube_process.wait()
            with self.lock:
                if self.youtube_job.get('cancel_requested'):
                    return
                records = read_json(queue_output / 'run.json', {}).get('records', [])
                record = next((r for r in records if r['source'] == str(media) and
                               r.get('profile') == assignments[str(media)]), {})
                if code or record.get('export_status') != 'complete':
                    raise ValueError(record.get('error') or 'Clipping did not finish. Open Clipping queue to retry.')
                self.youtube_job.update(stage='Checking exported clips', clipping=False, cancellable=False)
            plan = read_json(Path(record['review']).with_name('scenes.json'), {})
            clip_storage.verify({'status': 'complete', 'clips': record['clips'], 'plan': plan})
            message = 'Clips ready · ' + aesthetic
            if trash_source:
                try:
                    if engine.clipper.signature(media) != original:
                        raise ValueError('The original changed during clipping.')
                    move_to_trash(media)
                except (ValueError, OSError):
                    message += ' · Original kept because it could not be moved to Trash'
                else:
                    message += ' · Original moved to Trash'
            with self.lock:
                self.youtube_job.update(phase='complete', stage=message)
        except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
            with self.lock:
                message = str(error)
                if media and media.is_file():
                    message += ' · Download kept for retry'
                self.youtube_job.update(phase='error', stage=message, clipping=False)
        finally:
            with self.lock:
                self.youtube_process = None
                if self.youtube_job.get('cancel_requested'):
                    self.youtube_job.update(phase='cancelled', clipping=False, stage='Import cancelled · Download kept' if media else 'Import cancelled')
                self.youtube_job['finished_at'] = time.time()

    def youtube_status(self):
        with self.lock:
            job = dict(self.youtube_job)
            if job.get('clipping') and self.youtube_process is self.process:
                job['queue'] = self.status()
            return job

    def choose_images(self):
        result = subprocess.run([str(native_host()), '--choose-images'], capture_output=True, text=True)
        if result.returncode:
            raise ValueError('The photo picker could not open. Please try again.')
        paths = json.loads(result.stdout)
        if not isinstance(paths, list) or any(not isinstance(p, str) for p in paths) or len(paths) > 2000:
            raise ValueError('Choose up to 2000 photos or folders.')
        return {'paths': paths}

    def plan_photos(self, data):
        paths = data.get('paths')
        if not isinstance(paths, list) or not paths or any(not isinstance(p, str) for p in paths):
            raise ValueError('Choose photos or a folder first.')
        plan = self.photo_store.plan_import(paths)
        first = Path(paths[0])
        return {'in_place': len(plan['in_place']), 'copy': len(plan['copy']), 'skipped': len(plan['skipped']),
                'aesthetics': self.photo_store.aesthetics(), 'suggested_name': first.name if first.is_dir() else first.parent.name}

    def start_photo_import(self, data):
        paths, aesthetic, name = data.get('paths'), data.get('aesthetic', ''), data.get('name')
        if not isinstance(paths, list) or not paths or any(not isinstance(p, str) for p in paths):
            raise ValueError('Choose photos or a folder first.')
        if not isinstance(aesthetic, str) or not isinstance(name, str):
            raise ValueError('Choose an aesthetic and a bank name.')
        with self.lock:
            if self.photo_thread and self.photo_thread.is_alive():
                raise ValueError('An import is already running.')
            self.photo_job = {'phase': 'running', 'stage': 'Finding photos', 'done': 0, 'total': 0, 'started_at': time.time()}
            self.photo_thread = threading.Thread(target=self.import_photos,
                args=(paths, aesthetic, name, data.get('trash_source') is True), daemon=True)
            self.photo_thread.start()
            return dict(self.photo_job)

    def import_photos(self, paths, aesthetic, name, trash_source):
        def progress(stage, done, total):
            with self.lock:
                self.photo_job.update(stage=stage, done=done, total=total)
        def cancelled():
            return bool(self.photo_job.get('cancel_requested'))
        try:
            result = self.photo_store.import_paths(paths, aesthetic, name, progress, cancelled)
            errors = []
            if trash_source:
                for source in result['copied_sources']:
                    try:
                        move_to_trash(Path(source))
                    except (ValueError, OSError) as error:
                        errors.append(f'{Path(source).name}: {error}')
            summary = {k: result[k] for k in ('imported', 'duplicates')} | {
                'skipped': result['skipped'], 'bank_id': result['bank']['id'], 'trash_errors': errors}
            with self.lock:
                self.photo_job.update(phase='complete', stage='Photos imported', result=summary)
        except InterruptedError as error:
            with self.lock:
                self.photo_job.update(phase='cancelled', stage='Import cancelled', message=str(error))
        except Exception as error:
            with self.lock:
                self.photo_job.update(phase='error', stage='Could not import photos', message=str(error))
        finally:
            with self.lock:
                self.photo_job['finished_at'] = time.time()

    def photo_import_status(self):
        with self.lock:
            return dict(self.photo_job)

    def cancel_photo_import(self):
        with self.lock:
            if self.photo_job.get('phase') == 'running':
                self.photo_job.update(cancel_requested=True, stage='Cancelling…')
            return dict(self.photo_job)

    def photos_summary(self):
        records = self.photo_store._records()
        return {'banks': self.photo_store.banks(),
                'photos': [{'id': key, 'bank_id': r['bank_id'], 'name': Path(r['path']).name,
                            'width': r['width'], 'height': r['height']} for key, r in records.items()]}

    def bank_clip(self, key):
        with self.lock:
            if key not in getattr(self, 'bank_index', {}):
                self.assembly_banks()
            reference = self.bank_index.get(key)
            if reference:
                item = self.items.get(reference[0])
                if item and item.get('clips'):
                    destination = Path(item['clips']).resolve()
                    exported = read_json(destination / 'export.json', {})
                    indices = [i for i, scene in enumerate(item['plan']['scenes']) if not engine.clipper.excluded_scene(scene)]
                    files = exported.get('files', [])
                    if exported.get('source') == item['plan']['source'] and len(files) == len(indices) and len(set(files)) == len(files):
                        try:
                            filename = files[indices.index(reference[1])]
                        except ValueError:
                            filename = None
                        if filename:
                            path = Path(filename).resolve()
                            if hashlib.sha256(str(path).encode()).hexdigest() == key and path.parent == destination and path.suffix.lower() == '.mp4' and path.is_file():
                                return path
            raise ValueError('Clip unavailable or replaced. Refresh the clip bank.')

    def schedule_view(self, value=None):
        day = date.fromisoformat(value) if value else self.calendar.clock().astimezone(EASTERN).date()
        return self.calendar.view(day)

    def send_to_phone(self, names):
        if not isinstance(names, list) or not names or len(names) > 30:
            raise ValueError('Select up to 30 exports to send to your phone.')
        started, failed = [], []
        for name in dict.fromkeys(names):
            try:
                key, payload = self.calendar.phone_payload(name)
                self.assembly_job({'id': key, 'kind': 'phone'}, saved_revision=True, extra={'phone': payload})
                started.append(name)
            except (OSError, ValueError, KeyError) as error:
                failed.append({'export': name, 'error': str(error)})
        return {'started': started, 'failed': failed}

    def schedule_edit(self, action, data):
        calendar = self.calendar
        if action == 'assign':
            calendar.assign(data['export'], data['slot'])
        elif action == 'unassign':
            calendar.unassign(data['slot'])
        elif action == 'resolve-unsent':
            calendar.resolve_unsent(data['slot'])
        elif action == 'context':
            calendar.context(data['export'], data)
        elif action == 'caption':
            calendar.caption(data['slot'], data['caption'], expected=data.get('export'))
        elif action == 'suggest':
            return suggest_schedule_caption(calendar, ROOT, data['export'], slot_key(data['slot']))
        elif action == 'queue':
            calendar.queue(data['slots'], data.get('dry_run', False))
        elif action == 'phone':
            return self.send_to_phone(data.get('exports'))
        elif action == 'settings':
            calendar.settings(data['live'], data['auto'], data.get('genre', ''))
        elif action in ('sign-in', 'sync', 'resume'):
            self.schedule_worker.request(action)
        else:
            raise ValueError('Unknown schedule operation.')
        self.schedule_worker.wake()
        return {'ok': True}

    def assembly_list(self):
        return [{k: d[k] for k in ('id', 'title', 'updated', 'frames')} | {'created': self.assembly_store.created(d), 'cut_count': len(d['sequence']), 'aesthetic': d.get('aesthetic', 'Uncategorized'), 'cover_clip': next((c['clip_id'] for c in d['sequence'] if 'clip_id' in c), ''), 'audio': {'song_title': d.get('audio', {}).get('song_title', '')}, 'mode': d.get('mode', 'montage'), 'job': self.assembly_store.job(d['id'])} for d in self.assembly_store.all()]

    def assembly_detail(self, key):
        draft = self.assembly_store.detail(key)
        folder = self.assembly_store.folder(key)
        draft['job'] = self.assembly_store.job(key)
        for kind in ('preview', 'review', 'export'):
            result = read_json(folder / (kind + '.json'))
            if result:
                try:
                    self.assembly_media(key, kind)
                except ValueError:
                    continue
                draft[kind] = dict(result, url=f'/{self.token}/api/assembly/media/{key}/{kind}')
        return draft

    def assembly_job(self, data, *, saved_revision=False, extra=None):
        store = self.assembly_store
        key = data['id']
        with store.locked():
            draft = store.detail(key)
            if not saved_revision and data.get('revision') != draft['revision']:
                raise ValueError('Save the latest edits before rendering.')
            if store.job(key).get('phase') in ('queued', 'running'):
                raise ValueError('This draft already has a render in progress.')
            kind = data.get('kind')
            if kind not in ('preview', 'review', 'export') and not (kind == 'phone' and extra):
                raise ValueError('Choose preview, review or export.')
            folder = store.folder(key)
            engine.clipper.save(folder / 'render.json', draft)
            engine.clipper.save(folder / 'job.json', {'phase': 'queued', 'stage': 'Waiting for processing slot', 'kind': kind, 'revision': draft['revision'], 'started_at': time.time(), 'done': 0, 'total': 0, **(extra or {})})
            with (folder / 'worker.log').open('w') as log:
                process = subprocess.Popen([sys.executable, '-u', str(ROOT / 'assembly_worker.py'), str(store.root), key], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            job = read_json(folder / 'job.json', {})
            job['pid'] = process.pid
            engine.clipper.save(folder / 'job.json', job)
            threading.Thread(target=process.wait, daemon=True).start()
        return self.assembly_detail(key)

    def bulk_drafts(self, data):
        ids, action = data.get('ids'), data.get('action')
        if not isinstance(ids, list) or not ids or action not in ('delete', 'export'):
            raise ValueError('Select drafts and choose Delete or Export.')
        for key in ids:
            self.assembly_store.folder(key)
        succeeded, failed = [], []
        for key in dict.fromkeys(ids):
            try:
                if action == 'delete':
                    self.delete_draft(key)
                else:
                    self.assembly_job({'id': key, 'kind': 'export'}, saved_revision=True)
            except (OSError, ValueError, KeyError) as error:
                failed.append({'id': key, 'error': str(error)})
            else:
                succeeded.append(key)
        return {'succeeded': succeeded, 'failed': failed}

    def cancel_assembly(self, key):
        store = self.assembly_store
        with store.locked():
            job = store.job(key)
            if job.get('phase') in ('running', 'queued'):
                job['cancel_requested'] = True
                engine.clipper.save(store.folder(key) / 'job.json', job)
        return self.assembly_detail(key)

    def assembly_source(self, key, asset):
        draft = self.assembly_store.detail(key)
        if asset == 'photo' and draft.get('mode') == 'image':
            return self.photo_store.image(draft['photo_assets'][0]['id'], 'preview')
        record = draft.get('audio') if asset == 'song' else next((item for item in draft['assets'] if item['id'] == asset), None)
        if not record:
            raise ValueError('Source unavailable in this draft.')
        identity = record['source']
        path = Path(identity['path'])
        if not path.is_file() or engine.clipper.signature(path) != identity:
            raise ValueError('Source missing or changed. Restore it to preview this draft.')
        if asset == 'song' and path.suffix.lower() in PREVIEW_EXTENSIONS:
            return self.audio_store.playback(record['song_id'])
        return path

    def assembly_media(self, key, kind):
        if kind not in ('preview', 'review', 'export'):
            raise ValueError('Unknown render.')
        folder = self.assembly_store.folder(key)
        manifest = read_json(folder / (kind + '.json'), {})
        raw = Path(manifest.get('file', ''))
        if kind == 'export':
            match = assembly.EXPORT_NAME.fullmatch(raw.name)
            if not match or match[1] != key:
                raise ValueError('Render unavailable. Create it again.')
            return self.assembly_store.export_path(raw.name)
        path = raw.resolve()
        expected = folder.resolve()
        if path.parent != expected or path.suffix not in ('.mp4', '.jpg') or not path.is_file():
            raise ValueError('Render unavailable. Create it again.')
        return path

    def collections(self):
        return Store(ROOT / 'output').all()

    def save_collection(self, data):
        with self.lock:
            store = Store(ROOT / 'output')
            if data.get('id') is None:
                if data.get('add') or data.get('remove'):
                    raise ValueError('Create the collection before adding clips.')
                return store.create(data.get('name'))
            allowed = {c['id'] for c in self.bank()} if data.get('add') else set()
            return store.edit(data['id'], name=data.get('name'), add=data.get('add'),
                              remove=data.get('remove'), allowed=allowed)

    def detail(self, key):
        with self.lock:
            item = self.items[key]
            result = self.summary(item)
            exported = self.exported_clips(item)
            result.update(source=item['source'], scenes=[dict(s, excluded=engine.clipper.excluded_scene(s), clip=f'/{self.token}/clip/{key}/{index}' if index in exported else None) for index, s in enumerate(item['plan']['scenes'])],
                          boards=[self.asset(p) for p in item['boards']],
                          preview=self.asset(item['folder'] / 'preview.mp4'), has_clips=bool(exported))
            return result

    def thumbnail(self, key, index):
        item = self.items[key]
        scenes = item['plan']['scenes']
        if index < 0 or index >= len(scenes):
            raise ValueError('Unknown scene')
        if not item['boards']:
            clip = self.exported_clips(item).get(index) if item['plan'].get('kind') == 'gif' else None
            if clip is None:
                raise ValueError('Preview images have been cleared.')
            stat = Path(clip).stat()
            return cached_video_thumbnail(Path(clip), stat.st_mtime_ns, stat.st_size)
        shots = item['shots']
        if shots:
            shot_index = max(0, bisect.bisect_right([s['start'] for s in shots], scenes[index]['start']) - 1)
            group = shot_index // 12
            first = max(0, group * 12 - 2)
            board = item['folder'] / f'board_{group:03}.jpg'
            tile = shot_index - first
        else:
            board = item['boards'][0]
            tile = 0
        if not board.is_file():
            board = item['boards'][0]
            tile = 0
        return crop_thumbnail(str(board), board.stat().st_mtime_ns, tile)

    def audio_detail(self, key):
        song = self.audio_store.detail(key)
        song['media'] = f'/{self.token}/audio-media/{key}' if song['availability'] == 'available' and song['playback_ready'] else None
        return song

    def tiktok_audio_status(self):
        with self.lock:
            return dict(self.tiktok_audio_job)

    def start_tiktok_audio(self, data):
        url = tiktok_audio.validate_url(data.get('url'))
        with self.lock:
            if self.tiktok_audio_job['phase'] == 'running':
                raise ValueError('A TikTok sound import is already running.')
            self.tiktok_audio_job = {'phase': 'running', 'stage': 'Opening TikTok sound', 'started_at': time.time()}
            threading.Thread(target=self.import_tiktok_audio, args=(url,), daemon=True).start()
            return dict(self.tiktok_audio_job)

    def cancel_tiktok_audio(self):
        with self.lock:
            if self.tiktok_audio_job['phase'] == 'running':
                self.tiktok_audio_job.update(cancel_requested=True, stage='Cancelling…', percent=None)
            return dict(self.tiktok_audio_job)

    def import_tiktok_audio(self, url):
        def check():
            with self.lock:
                if self.tiktok_audio_job.get('cancel_requested'):
                    raise InterruptedError

        def report(**changes):
            with self.lock:
                if not self.tiktok_audio_job.get('cancel_requested'):
                    self.tiktok_audio_job.update(changes)

        phase = 'error'
        try:
            song = tiktok_audio.import_sound(self.audio_store, url, ROOT / 'output' / '.clipping-worker.lock', check, report)
            phase, stage = 'complete', 'Added to Audio Library'
            with self.lock:
                self.tiktok_audio_job['song_id'] = song['id']
        except InterruptedError:
            phase, stage = 'cancelled', 'Import cancelled'
        except (ValueError, OSError, RuntimeError) as error:
            stage = str(error)
        except Exception as error:
            print(f'TikTok audio import: {error}', file=sys.stderr)
            stage = 'TikTok audio import failed. Try the sound page or a local audio file.'
        with self.lock:
            self.tiktok_audio_job.update(phase=phase, stage=stage, percent=None, finished_at=time.time())

    def choose_audio(self):
        result = subprocess.run([str(native_host()), '--choose-audio'], capture_output=True, text=True)
        if result.returncode:
            raise ValueError('The audio picker could not open. Please try again.')
        paths = json.loads(result.stdout)
        if not isinstance(paths, list) or len(paths) > 50:
            raise ValueError('Choose up to 50 audio files.')
        songs, errors = [], []
        for path in paths:
            try:
                song = self.audio_store.add(path)
                songs.append(song)
                if not song['peaks'] and song['job'].get('phase') not in ('waiting','running'):
                    self.start_audio_job({'id': song['id'], 'kind': 'waveform'})
            except (ValueError, OSError) as error:
                errors.append(f'{Path(path).name}: {error}')
        return {'songs': songs, 'errors': errors}

    def start_audio_job(self, data):
        import re
        import uuid
        key = data['id']
        with self.audio_store.locked():
            song = self.audio_store.detail(key)
            self.audio_store.media(key)
            if song['job'].get('phase') in ('waiting', 'running'):
                raise ValueError('This song already has an audio task. Finish or cancel it first.')
            kind = data.get('kind')
            if kind not in ('waveform', 'transcribe', 'beats'):
                raise ValueError('Choose waveform, transcription or BPM detection.')
            language = data.get('language', 'auto')
            if not isinstance(language, str) or not re.fullmatch(r'auto|[a-z]{2,3}', language):
                raise ValueError('Use auto or a language code such as en, es or fr.')
            start, end = interval(data.get('start', 0), data.get('end', song['duration']), song['duration'])
            if kind == 'transcribe' and end-start > 1800:
                raise ValueError('Choose a section of up to 30 minutes to transcribe.')
            options = music_options(data)
            if options['isolate_vocals'] and end-start > 300:
                raise ValueError('Choose a section of up to 5 minutes for vocal isolation.')
            import time
            folder = self.audio_store.folder(key)
            job = {'queued_at': time.time(), **options, 'phase': 'waiting', 'kind': kind, 'language': language, 'start': start, 'end': end,
                   'cancel_requested': False, 'message': 'Waiting for clipping or another audio task to finish.'}
            engine.clipper.save(folder / 'job.json', job)
            try:
                with (folder / 'worker.log').open('w') as logfile:
                    process = subprocess.Popen([sys.executable, '-u', str(ROOT / 'audio_worker.py'), str(self.audio_store.root), key], stdout=logfile, stderr=subprocess.STDOUT, cwd=ROOT, start_new_session=True)
                job['pid'] = process.pid
                engine.clipper.save(folder / 'job.json', job)
                threading.Thread(target=process.wait, daemon=True).start()
            except OSError:
                engine.clipper.save(folder / 'job.json', dict(job, phase='error', message='Audio worker could not start.'))
                raise
        return self.audio_detail(key)

    def cancel_audio_job(self, key):
        with self.audio_store.locked():
            folder = self.audio_store.folder(key)
            job = self.audio_store.detail(key)['job']
            if job.get('phase') in ('waiting', 'running'):
                engine.clipper.save(folder / 'job.json', dict(job, cancel_requested=True, message='Cancelling after the current decoding chunk…'))
        return self.audio_detail(key)

    def audio_snapshot(self, key, section):
        import uuid
        result = self.audio_store.snapshot(key, section)
        identity = uuid.uuid4().hex
        destination = ROOT / 'output' / 'drafts'
        destination.mkdir(parents=True, exist_ok=True)
        engine.clipper.save(destination / f'audio_{identity}.json', result)
        return {'id': identity, 'snapshot': result}

    def choose_folder(self):
        with self.lock:
            if self.running():
                raise ValueError('Stop the current queue before choosing another folder.')
            initial = self.root
        result = subprocess.run([str(native_host()), '--choose-folder', initial], capture_output=True, text=True)
        if result.returncode:
            raise ValueError('The folder picker could not open. Please try again.')
        chosen = json.loads(result.stdout)
        if chosen is not None and (not isinstance(chosen, str) or not Path(chosen).is_dir()):
            raise ValueError('Choose an existing source folder.')
        return {'root': chosen}

    def scan(self, root):
        with self.lock:
            if self.running():
                raise ValueError('Stop the current queue before changing its source folder.')
            root = Path(root).expanduser().resolve(strict=True)
            videos = engine.scan(root)
            self.root = str(root)
            self.scanned = [str(p) for p in videos]
            return [{'path': str(p), 'name': p.stem, 'relative': str(p.relative_to(root)),
                     'category': str(p.parent.relative_to(root)) if p.parent != root else root.name,
                     'bytes': p.stat().st_size, 'mode': modes.suggest(p)} for p in videos]

    def running(self):
        return self.process is not None and self.process.poll() is None

    def start(self, selected, profile, device='cpu', overrides=None):
        with self.lock:
            if self.running():
                raise ValueError('A queue is already running.')
            if not selected or not set(selected).issubset(self.scanned):
                raise ValueError('Scan a folder and select videos from its results.')
            assignments = modes.resolve(selected, profile, overrides)
            if device not in ('cpu', 'mps'):
                raise ValueError('Choose CPU or Apple GPU transcription.')
            return self.launch_queue(self.root, selected, profile, device, assignments)

    def launch_queue(self, queue_root, selected, profile, device, assignments):
        if self.running():
            raise ValueError('A queue is already running.')
        output = engine.location(queue_root, profile)
        output.mkdir(parents=True, exist_ok=True)
        request = output / 'desktop_request.json'
        request.write_text(json.dumps({'root': str(queue_root), 'videos': selected, 'profile': profile, 'device': device, 'modes': assignments}))
        self.logs = []
        self.phase = 'running'
        self.active_output = output
        self.process = subprocess.Popen([sys.executable, '-u', str(ROOT / 'clipping_queue.py'), str(request)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=ROOT, start_new_session=True)
        process = self.process
        def consume():
            with (output / 'latest.log').open('w') as logfile:
                for line in process.stdout:
                    logfile.write(line)
                    logfile.flush()
                    with self.lock:
                        if self.process is process:
                            self.logs.append(line.rstrip())
                            self.logs = self.logs[-300:]
            code = process.wait()
            with self.lock:
                if self.process is process and self.phase != 'stopped':
                    self.phase = 'complete' if code == 0 else 'error'
        threading.Thread(target=consume, daemon=True).start()
        return process

    def stop(self):
        with self.lock:
            if self.running():
                os.killpg(self.process.pid, signal.SIGTERM)
                self.phase = 'stopped'
                self.logs.append('Queue stopped. Completed clips and cached analysis are saved.')

    def resume(self):
        with self.lock:
            snapshot = self.status()
            request = snapshot['resume']
            if self.running() or not request:
                raise ValueError('No stopped queue to resume.')
            remaining = [source for source in request['videos'] if not any(
                r.get('source') == source and r.get('profile', request['profile']) == request.get('modes', {}).get(source, request['profile'])
                and r.get('export_status') == 'complete' for r in snapshot['records'])]
            self.scan(request['root'])
            for source in remaining:
                if source not in self.scanned:
                    raise ValueError(f'Unfinished source is missing from the scanned folder: {source}. Restore it, then resume.')
            self.start(remaining, request['profile'], request.get('device', 'cpu'),
                       {p: mode for p, mode in request.get('modes', {}).items() if p in remaining})

    def status(self):
        with self.lock:
            state = read_json(self.active_output / 'run.json', {}) if self.active_output else {}
            request = read_json(self.active_output / 'desktop_request.json', {}) if self.active_output else {}
            records = state.get('records', [])
            complete = bool(request.get('videos')) and all(any(
                r.get('source') == source and r.get('profile', request.get('profile')) == request.get('modes', {}).get(source, request.get('profile'))
                and r.get('export_status') == 'complete' for r in records) for source in request.get('videos', []))
            if self.phase == 'idle' and request:
                self.phase = 'complete' if complete else 'stopped'
                self.logs = (self.active_output / 'latest.log').read_text().splitlines()[-300:] if (self.active_output / 'latest.log').exists() else []
            resumable = bool(request.get('videos')) and not self.running() and not complete
            return {'running': self.running(), 'phase': self.phase, 'logs': self.logs,
                    'records': records, 'resume': request if resumable else None}

    def storage(self, key, images=False):
        with self.lock:
            self.reload()
            item = self.items[key]
            clip_storage.verify(item)
            return clip_storage.estimate(ROOT, item, images)

    def cleanup(self, key, images, token):
        with self.lock:
            self.reload()
            report = clip_storage.clear(ROOT, self.items[key], images, token)
            crop_thumbnail.cache_clear()
            self.assets.clear()
            self.reload()
            return report

    def open_clips(self, key):
        folder = Path(self.items[key].get('clips') or '')
        if not folder.is_dir() or not self.items[key].get('clips'):
            raise ValueError('Clips are not available on this drive yet.')
        subprocess.Popen(['open', str(folder)])


@lru_cache(maxsize=128)
def video_thumbnail(path, modified, size):
    import cv2
    import numpy as np
    capture = cv2.VideoCapture(str(path))
    try:
        ok, frame = capture.read()
    finally:
        capture.release()
    if not ok:
        raise ValueError('Could not read this clip preview.')
    height, width = frame.shape[:2]
    scale = min(320 / width, 180 / height)
    frame = cv2.resize(frame, (max(1, round(width * scale)), max(1, round(height * scale))))
    canvas = np.zeros((180, 320, 3), dtype=np.uint8)
    y, x = (180 - frame.shape[0]) // 2, (320 - frame.shape[1]) // 2
    canvas[y:y + frame.shape[0], x:x + frame.shape[1]] = frame
    ok, encoded = cv2.imencode('.jpg', canvas, [cv2.IMWRITE_JPEG_QUALITY, 70])
    if not ok:
        raise ValueError('Could not encode this clip preview.')
    return encoded.tobytes()


def cached_video_thumbnail(path, modified, size):
    """Clip bank covers, saved on the Frame disk so each clip is decoded from the library drive once, not on every visit."""
    key = hashlib.sha256(f'{path}\0{modified}\0{size}'.encode()).hexdigest()
    cached = ROOT / 'output' / 'thumb-cache' / key[:2] / (key + '.jpg')
    try:
        return cached.read_bytes()
    except OSError:
        pass
    data = video_thumbnail(path, modified, size)
    try:
        cached.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=cached.parent, suffix='.tmp', delete=False) as handle:
            handle.write(data)
        os.replace(handle.name, cached)
    except OSError:
        pass
    return data


@lru_cache(maxsize=128)
def crop_thumbnail(path, modified, tile):
    import cv2
    image = cv2.imread(path)
    if image is None:
        raise ValueError('Preview image is unavailable.')
    y, x = tile // 4 * 204, tile % 4 * 320
    frame = image[y:y + 180, x:x + 320]
    if not frame.size:
        frame = image[:180, :320]
    ok, encoded = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
    if not ok:
        raise ValueError('Could not load preview image.')
    return encoded.tobytes()


def handler_for(studio):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send_image(self, etag, produce, max_age=86400):
            """Thumbnails are versioned by their source file, so the browser may reuse them until it changes."""
            etag = '"' + etag + '"'
            if self.headers.get('If-None-Match') == etag:
                self.send_response(304)
                self.send_header('ETag', etag)
                self.send_header('Cache-Control', f'private, max-age={max_age}')
                self.end_headers()
                return
            self.send(produce(), 'image/jpeg', cache=f'private, max-age={max_age}', etag=etag)

        def send(self, payload, content_type='application/json', status=200, compress=False, cache='no-store', etag=None):
            body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
            encoding = self.headers.get('Accept-Encoding', '')
            if compress and any(value.strip().lower() == 'gzip' for value in encoding.split(',')):
                body = gzip.compress(body, compresslevel=1)
                compressed = True
            else:
                compressed = False
            self.send_response(status)
            if compress:
                self.send_header('Vary', 'Accept-Encoding')
            if compressed:
                self.send_header('Content-Encoding', 'gzip')
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', cache)
            if etag:
                self.send_header('ETag', etag)
            self.send_header('X-Content-Type-Options', 'nosniff')
            try:
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

        def route(self):
            path = urlsplit(self.path).path
            prefix = '/' + studio.token + '/'
            if not path.startswith(prefix):
                self.send({'error': 'Not found'}, status=404)
                return None
            return path[len(prefix):]

        def do_GET(self):
            route = self.route()
            if route is None:
                return
            try:
                if route in ('fonts/TikTokSans-Regular.ttf', 'fonts/TikTokSans-Bold.ttf', 'fonts/TikTokSans-Oblique.ttf', 'fonts/Frame-CormorantGaramond-Regular.ttf', 'fonts/Frame-CormorantGaramond-Bold.ttf', 'fonts/EBGaramond-Regular.ttf', 'fonts/EBGaramond-Bold.ttf',
                             'fonts/EBGaramond-Italic.ttf', 'fonts/SourceCodePro-Bold.ttf',
                             'fonts/Yesteryear-Regular.ttf', 'fonts/Abel-Regular.ttf'):
                    self.send((ROOT / 'ui' / route).read_bytes(), 'font/ttf')
                elif route in ('assembly.js', 'assembly.css', 'recipes.js', 'frame-controls.js', 'schedule.js', 'schedule.css', 'photos.js', 'photo-blocks.js', 'single-shot.js', 'platform-chrome.js', 'review-feed.js', 'tour.js', 'tour.css'):
                    self.send((ROOT / 'ui' / route).read_bytes(), 'text/javascript; charset=utf-8' if route.endswith('.js') else 'text/css; charset=utf-8')
                elif route in ('', 'app.js', 'app.css', 'audio.js', 'audio.css'):
                    filename = {'': 'index.html', 'app.js': 'app.js', 'app.css': 'app.css', 'audio.js': 'audio.js', 'audio.css': 'audio.css'}[route]
                    kind = {'': 'text/html; charset=utf-8', 'app.js': 'text/javascript; charset=utf-8', 'app.css': 'text/css; charset=utf-8', 'audio.js': 'text/javascript; charset=utf-8', 'audio.css': 'text/css; charset=utf-8'}[route]
                    self.send((ROOT / 'ui' / filename).read_bytes(), kind)
                elif route == 'api/schedule':
                    self.send(studio.schedule_view(parse_qs(urlsplit(self.path).query).get('week', [None])[0]))
                elif route == 'api/assembly':
                    self.send(studio.assembly_list())
                elif route == 'api/assembly/banks':
                    self.send(studio.assembly_banks())
                elif route == 'api/assembly/catalog':
                    self.send(studio.bank(include_tags=False), compress=True)
                elif route == 'api/assembly/storage':
                    self.send({**studio.assembly_store.storage(), 'photo_cache_bytes': studio.photo_store.cache_bytes()})
                elif route == 'api/bank-aesthetics':
                    self.send(read_json(ROOT / 'output' / 'bank-aesthetics.json', {}).get('folders', {}))
                elif route == 'api/photos':
                    self.send(studio.photos_summary(), compress=True)
                elif route == 'api/photos/import':
                    self.send(studio.photo_import_status())
                elif route == 'api/hooks':
                    hook_research.sync(studio.assembly_store)
                    self.send(studio.assembly_store.hooks())
                elif route == 'api/config':
                    self.send({**frame_config.public(), 'tour_completed': bool(read_json(APP_STATE, {}).get('tour_completed')),
                               'checks': setup_checks()})
                elif route == 'api/hook-research':
                    self.send(hook_research.sync(studio.assembly_store))
                elif route.startswith('api/assembly/source/'):
                    _, _, _, key, asset = route.split('/')
                    self.serve_asset(studio.assembly_source(key, asset))
                elif route.startswith('api/assembly/media/'):
                    _, _, _, key, kind = route.split('/')
                    self.serve_asset(studio.assembly_media(key, kind))
                elif route.startswith('api/assembly/'):
                    self.send(studio.assembly_detail(route.split('/')[-1]))
                elif route == 'api/audio':
                    self.send(studio.audio_store.all())
                elif route == 'api/audio/tiktok-import':
                    self.send(studio.tiktok_audio_status())
                elif route.startswith('api/audio/'):
                    self.send(studio.audio_detail(route.split('/')[-1]))
                elif route.startswith('audio-media/'):
                    self.serve_asset(studio.audio_store.playback(route.split('/')[-1]))
                elif route == 'api/library':
                    self.send(studio.library())
                elif route.startswith('api/detail/'):
                    self.send(studio.detail(route.split('/')[-1]))
                elif route == 'api/bank':
                    self.send(studio.bank(), compress=True)
                elif route.startswith('api/bank/transcript/'):
                    self.send(studio.clip_transcript(route.rsplit('/', 1)[1]))
                elif route == 'api/bank/tag-job':
                    self.send(studio.clip_tag_job())
                elif route == 'api/bank/gif':
                    self.send(studio.gif_import_status())
                elif route == 'api/gifs/status':
                    self.send(studio.gif_status())
                elif route == 'api/gifs/inbox':
                    self.send(studio.gif_inbox_view())
                elif route == 'api/review/feed':
                    query = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
                    self.send(studio.review_feed(query))
                elif route == 'api/bank/youtube':
                    self.send(studio.youtube_status())
                elif route == 'api/collections':
                    self.send(studio.collections())
                elif route == 'api/recipes':
                    self.send({'recipes': [{**r, 'hooks_left': len(recipes.hooks_left(r))} for r in studio.recipe_store.all()],
                               'job': studio.recipe_runner.job()})
                elif route == 'api/recipes/job':
                    self.send(studio.recipe_runner.job())
                elif route == 'api/modes':
                    self.send(modes.options())
                elif route == 'api/status':
                    self.send(studio.status())
                elif route.startswith('thumb/'):
                    _, key, index = route.split('/')
                    self.send(studio.thumbnail(key, int(index)), 'image/jpeg')
                elif route.startswith('bank-thumb/'):
                    path = studio.bank_clip(route.split('/')[-1])
                    stat = path.stat()
                    self.send_image(f'{stat.st_mtime_ns}-{stat.st_size}', lambda: cached_video_thumbnail(path, stat.st_mtime_ns, stat.st_size))
                elif route.startswith('photo/'):
                    _, key, size = route.split('/')
                    image = studio.photo_store.image(key, size)
                    self.send_image(image.stem, image.read_bytes)
                elif route.startswith('bank-clip/'):
                    self.serve_asset(studio.bank_clip(route.split('/')[-1]))
                elif route.startswith('clip/'):
                    _, key, index = route.split('/')
                    self.serve_asset(studio.exported_clips(studio.items[key])[int(index)])
                elif route.startswith('asset/'):
                    self.serve_asset(studio.assets[route.split('/')[-1]])
                else:
                    self.send({'error': 'Not found'}, status=404)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True
            except (KeyError, ValueError, OSError) as error:
                self.send({'error': str(error)}, status=404)

        def serve_asset(self, path):
            size = path.stat().st_size
            start, end = 0, size - 1
            range_header = self.headers.get('Range')
            if range_header:
                import re
                match = re.fullmatch(r'bytes=(\d*)-(\d*)', range_header)
                if not match or not any(match.groups()):
                    self.send({'error': 'Invalid range'}, status=416)
                    return
                a, b = match.groups()
                if a:
                    start, end = int(a), min(int(b), end) if b else end
                else:
                    start = max(0, size - int(b))
                if start > end or start >= size:
                    self.send({'error': 'Invalid range'}, status=416)
                    return
            self.send_response(206 if range_header else 200)
            self.send_header('Content-Type', mimetypes.guess_type(path)[0] or 'application/octet-stream')
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Content-Length', str(end - start + 1))
            if range_header:
                self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            self.end_headers()
            with path.open('rb') as stream:
                stream.seek(start)
                remaining = end - start + 1
                while remaining:
                    chunk = stream.read(min(256 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

        def do_POST(self):
            route = self.route()
            if route is None:
                return
            # Reject requests from other websites even if a token leaks into a URL.
            origin = self.headers.get('Origin')
            if origin and origin != f'http://{self.headers.get("Host")}':
                self.send({'error': 'Invalid origin'}, status=403)
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                max_body = 8 if route in ('api/assembly/create', 'api/assembly/batch',
                    'api/bank/delete-selected', 'api/bank/transcribe-selected') else 1
                if length > max_body * 1024 * 1024:
                    raise ValueError('Request too large')
                data = json.loads(self.rfile.read(length) or b'{}')
                removals = {
                    'api/assembly/delete': 'delete_draft',
                    'api/assembly/delete-export': 'delete_export',
                    'api/audio/delete': 'delete_song',
                    'api/library/remove': 'remove_review',
                    'api/bank/delete': 'delete_clip',
                }
                if route in removals:
                    self.send(getattr(studio, removals[route])(data['id']))
                elif route == 'api/tour':
                    self.send(save_tour_state(data.get('completed') is True))
                elif route == 'api/bank/tags':
                    self.send(studio.save_clip_tags(data))
                elif route == 'api/bank/delete-selected':
                    self.send(studio.delete_selected_clips(data))
                elif route == 'api/bank/transcribe-selected':
                    self.send(studio.start_clip_tag_job(data, transcribe=True))
                elif route == 'api/bank/tag-job':
                    self.send(studio.start_clip_tag_job(data))
                elif route == 'api/bank/tag-cancel':
                    self.send(studio.cancel_clip_tag_job())
                elif route == 'api/bank/gif':
                    self.send(studio.start_gif_import(data))
                elif route == 'api/gifs/search':
                    self.send(studio.gif_search(data))
                elif route == 'api/gifs/suggest':
                    self.send(studio.gif_suggest(data))
                elif route == 'api/review/decide':
                    self.send(studio.review_decide(data))
                elif route == 'api/review/undo':
                    self.send(studio.review_undo(data))
                elif route == 'api/gifs/inbox/keep':
                    self.send(studio.gif_inbox_keep(data))
                elif route == 'api/gifs/inbox/dismiss':
                    self.send(studio.gif_inbox_dismiss(data))
                elif route == 'api/gifs/autopull':
                    self.send(studio.gif_autopull_set(data))
                elif route == 'api/gifs/autopull/run':
                    threading.Thread(target=studio.gif_autopull_cycle, daemon=True).start()
                    self.send({'started': True})
                elif route == 'api/bank/youtube':
                    self.send(studio.start_youtube_import(data))
                elif route == 'api/bank/youtube-cancel':
                    self.send(studio.cancel_youtube_import())
                elif route == 'api/collections/delete':
                    self.send(Store(ROOT / 'output').delete(data['id']))
                elif route.startswith('api/schedule/'):
                    self.send(studio.schedule_edit(route.rsplit('/', 1)[-1], data))
                elif route == 'api/assembly/create':
                    self.send(assembly.create_draft(studio, data))
                elif route == 'api/assembly/batch':
                    self.send(assembly.create_draft(studio, data, batch=True))
                elif route == 'api/recipes/save':
                    self.send(studio.recipe_store.save(data['recipe']))
                elif route == 'api/recipes/delete':
                    self.send(studio.recipe_store.delete(data['id']))
                elif route == 'api/recipes/duplicate':
                    self.send(studio.recipe_store.duplicate(data['id']))
                elif route == 'api/recipes/reset-hooks':
                    self.send(studio.recipe_store.reset_hooks(data['id'], data['revision']))
                elif route == 'api/recipes/run':
                    self.send(studio.recipe_runner.start(data['id'], data.get('count')))
                elif route == 'api/recipes/cancel':
                    self.send(studio.recipe_runner.cancel())
                elif route == 'api/assembly/move':
                    self.send(studio.assembly_store.move(data['id'],data['aesthetic']))
                elif route == 'api/assembly/save':
                    self.send(studio.assembly_store.update(data['id'], data['revision'], data['changes']))
                elif route == 'api/assembly/replace-photo':
                    self.send(single_shot.replace_photo(studio, data))
                elif route == 'api/assembly/replace':
                    self.send(assembly.replace_clip(studio, data))
                elif route == 'api/assembly/reroll':
                    self.send(assembly.reroll_draft(studio, data))
                elif route == 'api/assembly/regenerate':
                    draft = studio.assembly_store.detail(data['id'])
                    self.send(studio.assembly_store.update(data['id'], data['revision'], {'sequence': assembly.regenerate(draft)}))
                elif route == 'api/assembly/convert':
                    draft = studio.assembly_store.detail(data['id'])
                    self.send(studio.assembly_store.update(data['id'], data['revision'], {'sequence': assembly.convert(draft, data.get('index'), data.get('to'))}))
                elif route == 'api/assembly/bulk':
                    self.send(studio.bulk_drafts(data))
                elif route == 'api/assembly/job':
                    self.send(studio.assembly_job(data))
                elif route == 'api/assembly/cancel':
                    self.send(studio.cancel_assembly(data['id']))
                elif route == 'api/assembly/reveal':
                    subprocess.Popen(['open', '-R', str(studio.assembly_media(data['id'], 'export'))])
                    self.send({'ok': True})
                elif route == 'api/photos/choose':
                    self.send(studio.choose_images())
                elif route == 'api/photos/plan':
                    self.send(studio.plan_photos(data))
                elif route == 'api/photos/import':
                    self.send(studio.start_photo_import(data))
                elif route == 'api/photos/import/cancel':
                    self.send(studio.cancel_photo_import())
                elif route == 'api/photos/clear-cache':
                    self.send(studio.photo_store.clear_cache())
                elif route == 'api/assembly/clear-previews':
                    self.send(studio.assembly_store.clear_previews())
                elif route == 'api/assembly/trash-export':
                    self.send(studio.trash_assembly_export(data['name']))
                elif route == 'api/assembly/cache':
                    self.send(studio.assembly_store.cache(data['id']))
                elif route == 'api/hooks/open':
                    hook = next((h for h in studio.assembly_store.hooks() if h['id'] == data.get('id')), None)
                    if not hook or not hook_research.post_url(hook.get('url')):
                        raise ValueError('Source post unavailable.')
                    subprocess.Popen(['open', hook['url']])
                    self.send({'ok': True})
                elif route == 'api/hooks':
                    self.send(studio.assembly_store.save_hook(data))
                elif route == 'api/audio/tiktok-import':
                    self.send(studio.start_tiktok_audio(data))
                elif route == 'api/audio/tiktok-cancel':
                    self.send(studio.cancel_tiktok_audio())
                elif route == 'api/audio/choose':
                    self.send(studio.choose_audio())
                elif route == 'api/audio/save':
                    self.send(studio.audio_store.update(data['id'], data['revision'], data['changes']))
                elif route == 'api/audio/srt':
                    self.send(studio.audio_store.import_srt(data['id'], data['revision'], data['content']))
                elif route == 'api/audio/job':
                    self.send(studio.start_audio_job(data))
                elif route == 'api/audio/cancel':
                    self.send(studio.cancel_audio_job(data['id']))
                elif route == 'api/audio/cache':
                    self.send(studio.audio_store.clear_cache(data['id']))
                elif route == 'api/audio/snapshot':
                    self.send(studio.audio_snapshot(data['id'], data['section']))
                elif route == 'api/choose-folder':
                    self.send(studio.choose_folder())
                elif route == 'api/scan':
                    self.send(studio.scan(data['root']))
                elif route == 'api/start':
                    studio.start(data['videos'], data['profile'], data.get('device', 'cpu'), data.get('modes'))
                    self.send({'ok': True})
                elif route == 'api/resume':
                    studio.resume()
                    self.send({'ok': True})
                elif route == 'api/collections':
                    self.send(studio.save_collection(data))
                elif route == 'api/storage':
                    self.send(studio.storage(data['id'], data.get('images') is True))
                elif route == 'api/cleanup':
                    self.send(studio.cleanup(data['id'], data.get('images') is True, data.get('token')))
                elif route == 'api/stop':
                    studio.stop()
                    self.send({'ok': True})
                elif route == 'api/open-clips':
                    studio.open_clips(data['id'])
                    self.send({'ok': True})
                else:
                    self.send({'error': 'Not found'}, status=404)
            except (KeyError, ValueError, OSError) as error:
                self.send({'error': str(error)}, status=400)
    return Handler


INFO_PLIST = '''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>CFBundleIdentifier</key><string>local.frame.clipper</string>
	<key>CFBundleName</key><string>Frame</string>
	<key>CFBundleExecutable</key><string>Frame</string>
	<key>CFBundlePackageType</key><string>APPL</string>
	<key>CFBundleVersion</key><string>1</string>
	<key>NSHighResolutionCapable</key><true/>
	<key>CFBundleIconFile</key><string>Frame.icns</string>
</dict>
</plist>
'''


def native_host():
    host = ROOT / 'desktop' / 'Frame.app' / 'Contents' / 'MacOS' / 'Frame'
    source = ROOT / 'desktop' / 'Clipper.m'
    if not host.exists() or source.stat().st_mtime > host.stat().st_mtime:
        # desktop/Frame.app is not tracked by git, so a fresh copy builds the bundle here.
        host.parent.mkdir(parents=True, exist_ok=True)
        plist = host.parent.parent / 'Info.plist'
        if not plist.exists():
            plist.write_text(INFO_PLIST)
            icon = ROOT / 'desktop' / 'Frame.icns'
            if icon.exists():
                (plist.parent / 'Resources').mkdir(exist_ok=True)
                shutil.copyfile(icon, plist.parent / 'Resources' / 'Frame.icns')
        subprocess.run(['clang', '-fobjc-arc', str(source), '-o', str(host),
                        '-framework', 'Cocoa', '-framework', 'WebKit', '-framework', 'UniformTypeIdentifiers'], check=True)
    return host


def main():
    library = frame_config.LIBRARY_ROOT
    # The default library lives in the home folder; create it so a first launch has somewhere to save.
    # A library on an external drive is never created here (an unmounted drive would get a stray folder).
    if not library.exists() and library.is_relative_to(Path.home()):
        (library / 'Frame Exports').mkdir(parents=True, exist_ok=True)
    (ROOT / 'output').mkdir(exist_ok=True)
    studio = Studio()
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(studio))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    studio.schedule_worker.start()
    # Warm the clip bank listing so the first visit to Clip banks is quick.
    threading.Thread(target=studio.warm_bank, daemon=True).start()
    gif_stop = threading.Event()
    threading.Thread(target=studio.gif_autopull_loop, args=(gif_stop,), daemon=True).start()
    url = f'http://127.0.0.1:{server.server_port}/{studio.token}/'
    if '--browser' in sys.argv:
        print(url, flush=True)
        try:
            thread.join()
        except KeyboardInterrupt:
            pass
    else:
        subprocess.run([str(native_host()), url], check=True)
        # Saved work survives an unexpected native window exit.
        if studio.running():
            studio.process.wait()
    gif_stop.set()
    studio.schedule_worker.stop.set()
    studio.schedule_worker.wake()
    server.shutdown()


if __name__ == '__main__':
    main()
