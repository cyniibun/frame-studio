"""Batch recipes: saved, reusable Create videos setups that make styled drafts in one run."""
import copy
import json
from pathlib import Path
import re
import threading
import time
import uuid

import assembly
import clipper

COUNT_LIMIT = 50
HISTORY = ('used_hooks', 'song_cursor', 'next_n')
BANK_KEY = re.compile(r'(?:bank|collection):[^\s]{1,128}')


def hook_key(text):
    return text.strip().casefold()


def _text(value, label, low, high):
    value = value.strip() if isinstance(value, str) else ''
    if not low <= len(value) <= high or not value.isprintable():
        raise ValueError(f'{label} must be {low}–{high} characters.')
    return value


def _ids(value, message, limit, pattern=None):
    if not isinstance(value, list) or len(value) > limit or len(set(map(str, value))) != len(value) or any(
            not isinstance(key, str) or not 1 <= len(key) <= 140 or (pattern and not pattern.fullmatch(key)) for key in value):
        raise ValueError(message)
    return list(value)


def _hooks(value):
    lines = value.splitlines() if isinstance(value, str) else value
    if not isinstance(lines, list) or any(not isinstance(line, str) for line in lines):
        raise ValueError('Paste hooks one per line.')
    hooks = [line.strip() for line in lines if line.strip()]
    if any(len(hook) > 500 for hook in hooks):
        raise ValueError('Each hook must be at most 500 characters.')
    if len(hooks) > 2000:
        raise ValueError('A recipe can hold at most 2,000 hooks.')
    if len({hook_key(hook) for hook in hooks}) != len(hooks):
        raise ValueError('Each hook must be different.')
    return hooks


def validate_recipe(data):
    """The recipe fields a client may set, validated. History fields are never taken from the client."""
    if not isinstance(data, dict):
        raise ValueError('Invalid recipe.')
    count = data.get('count', 1)
    if type(count) is not int or not 1 <= count <= COUNT_LIMIT:
        raise ValueError(f'Choose 1–{COUNT_LIMIT} drafts.')
    banks = _ids(data.get('banks'), 'Choose at least one clip bank.', 500, BANK_KEY)
    if not banks:
        raise ValueError('Choose at least one clip bank.')
    songs = _ids(data.get('songs'), 'Add at least one song.', 200)
    if not songs:
        raise ValueError('Add at least one song.')
    timing = data.get('timing') or {}
    if not isinstance(timing, dict) or not isinstance(timing.get('use_beats', True), bool):
        raise ValueError('Invalid cut timing.')
    copied = data.get('copied_from')
    if copied is not None and (not isinstance(copied, dict) or not isinstance(copied.get('id'), str)):
        raise ValueError('Invalid copied look.')
    aesthetic = data.get('aesthetic') if isinstance(data.get('aesthetic'), str) and data['aesthetic'].strip() else 'Uncategorized'
    pattern = data.get('title_pattern') if isinstance(data.get('title_pattern'), str) else ''
    if len(pattern) > 150:
        raise ValueError('Title pattern must be at most 150 characters.')
    mode = data.get('mode', 'montage')
    if mode not in ('montage', 'stretchtok') or data.get('short_clip', 'trim') not in assembly.SHORT_CLIP:
        raise ValueError('Choose montage or StretchTok, and how StretchTok handles short clips.')
    for key in ('research_fallback', 'reuse'):
        if not isinstance(data.get(key, False), bool):
            raise ValueError('Invalid recipe option.')
    return {
        'name': _text(data.get('name'), 'Recipe name', 1, 80),
        'aesthetic': _text(aesthetic, 'Aesthetic', 1, 80),
        'banks': banks,
        'photo_banks': _ids(data.get('photo_banks') or [], 'Choose unique photo banks.', 500),
        'songs': songs,
        'hooks': _hooks(data.get('hooks', [])),
        'research_fallback': data.get('research_fallback', False),
        'look': assembly.validate_look(data.get('look') or {}),
        'timing': {'use_beats': timing.get('use_beats', True),
                   'interval': assembly.numeric(timing.get('interval', 2), .1, 120, 'cut interval')},
        'reuse': data.get('reuse', False),
        'mode': mode,
        'short_clip': data.get('short_clip', 'trim'),
        'count': count,
        'title_pattern': pattern.strip() or '{aesthetic} · {song} · {n}',
        'copied_from': None if copied is None else {'id': copied['id'][:64], 'title': str(copied.get('title', ''))[:160]},
    }


def format_title(pattern, n, song, aesthetic):
    title = pattern.replace('{n}', f'{n:02}').replace('{song}', song).replace('{aesthetic}', aesthetic).strip()
    return (title or f'{aesthetic} · {song}')[:150]


def hooks_left(recipe):
    used = set(recipe.get('used_hooks', []))
    return [hook for hook in recipe['hooks'] if hook_key(hook) not in used]


def rank_research(hooks, context):
    """Research hooks ranked as the Create videos form ranks them: tag matches first, then newest observed."""
    context = context.lower()
    score = lambda hook: sum(str(tag).lower() in context for tag in hook.get('visual_tags') or [])
    fresh = [hook for hook in hooks if hook.get('status') == 'untested adaptation' and isinstance(hook.get('text'), str)]
    fresh.sort(key=lambda hook: str(hook.get('observed') or ''), reverse=True)
    return sorted(fresh, key=score, reverse=True)


def pick_hooks(recipe, count, research, context):
    left = hooks_left(recipe)
    picked = left[:count]
    if len(picked) < count and recipe.get('research_fallback'):
        taken = set(recipe.get('used_hooks', [])) | {hook_key(hook) for hook in recipe['hooks']}
        for hook in rank_research(research, context):
            text = hook['text'].strip()
            if len(picked) == count:
                break
            if text and len(text) <= 500 and hook_key(text) not in taken:
                picked.append(text)
                taken.add(hook_key(text))
    if len(picked) < count:
        raise ValueError(f'Only {len(left)} hooks left for {count} drafts. Add {count - len(left)} more hooks or lower the count.')
    return picked


def resolve_clip_ids(recipe, bank_rows, collections):
    """Current clip IDs for the recipe's banks and collections, plus the keys that no longer exist."""
    rows = list(bank_rows)
    present = {row['id'] for row in rows}
    sources = {row.get('source_id') for row in rows}
    by_collection = {item['id']: item for item in collections}
    chosen, ids, missing = set(recipe['banks']), {}, []
    for row in rows:
        if 'bank:' + str(row.get('source_id')) in chosen:
            ids[row['id']] = True
    for key in recipe['banks']:
        kind, _, name = key.partition(':')
        if kind == 'bank' and name not in sources or kind == 'collection' and name not in by_collection:
            missing.append(key)
        elif kind == 'collection':
            for clip in by_collection[name].get('clips', []):
                if clip in present:
                    ids[clip] = True
    return list(ids), missing


class RecipeStore:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / 'recipes.json'
        self.locked = assembly.Store(self.root).locked

    def _read(self):
        return json.loads(self.path.read_text())['recipes'] if self.path.exists() else []

    def _write(self, items):
        clipper.save(self.path, {'version': 1, 'recipes': items})

    def all(self):
        return self._read()

    def get(self, key):
        recipe = next((item for item in self._read() if item['id'] == key), None)
        if recipe is None:
            raise ValueError('Recipe not found. Refresh recipes.')
        return recipe

    def _change(self, key, change):
        with self.locked():
            items = self._read()
            index = next((i for i, item in enumerate(items) if item['id'] == key), None)
            if index is None:
                raise ValueError('Recipe not found. Refresh recipes.')
            items[index] = change(copy.deepcopy(items[index]))
            self._write(items)
            return items[index]

    def save(self, data):
        fields = validate_recipe(data)
        key = data.get('id')
        if key is None:
            recipe = {**fields, 'id': uuid.uuid4().hex, 'revision': 1, 'created': time.time(), 'updated': time.time(),
                      'used_hooks': [], 'song_cursor': 0, 'next_n': 1}
            with self.locked():
                self._write(self._read() + [recipe])
            return recipe

        def update(recipe):
            if recipe['revision'] != data.get('revision'):
                raise ValueError('Recipe changed in another window. Reopen it before saving.')
            return {**recipe, **fields, 'revision': recipe['revision'] + 1, 'updated': time.time()}
        return self._change(key, update)

    def delete(self, key):
        with self.locked():
            items = self._read()
            remaining = [item for item in items if item['id'] != key]
            if len(remaining) == len(items):
                raise ValueError('Recipe not found. Refresh recipes.')
            self._write(remaining)
        return {'ok': True}

    def duplicate(self, key):
        with self.locked():
            items = self._read()
            source = next((item for item in items if item['id'] == key), None)
            if source is None:
                raise ValueError('Recipe not found. Refresh recipes.')
            recipe = {**copy.deepcopy(source), 'id': uuid.uuid4().hex, 'name': (source['name'] + ' copy')[:80], 'revision': 1,
                      'created': time.time(), 'updated': time.time(), 'song_cursor': 0, 'next_n': 1}
            self._write(items + [recipe])
            return recipe

    def reset_hooks(self, key, revision):
        def reset(recipe):
            if recipe['revision'] != revision:
                raise ValueError('Recipe changed in another window. Reopen it before resetting.')
            return {**recipe, 'used_hooks': [], 'revision': recipe['revision'] + 1, 'updated': time.time()}
        return self._change(key, reset)

    def advance(self, key, hook, song_index):
        """Record one saved draft: its hook is used, the rotation moves past its song, and {n} counts on."""
        def step(recipe):
            used = recipe['used_hooks'] + ([hook_key(hook)] if hook_key(hook) not in recipe['used_hooks'] else [])
            return {**recipe, 'used_hooks': used, 'song_cursor': song_index + 1, 'next_n': recipe['next_n'] + 1}
        return self._change(key, step)


class RecipeRunner:
    """Runs one recipe at a time in a thread inside the Frame backend. Building drafts renders nothing."""

    def __init__(self, studio, store, collections):
        self.studio, self.store, self.collections = studio, store, collections
        self.lock = threading.Lock()
        self.thread = None
        self._cancel = threading.Event()
        self._job = {'phase': 'idle'}

    def job(self):
        with self.lock:
            return copy.deepcopy(self._job)

    def _update(self, **changes):
        with self.lock:
            self._job.update(changes)

    def _begin(self, key, count=None):
        recipe = self.store.get(key)
        if count is None:
            count = recipe['count']
        elif type(count) is not int or not 1 <= count <= COUNT_LIMIT:
            raise ValueError(f'Choose a count from 1 to {COUNT_LIMIT}.')
        with self.lock:
            if self._job.get('phase') == 'running':
                raise ValueError('A recipe is already running.')
            self._cancel.clear()
            self._job = {'recipe_id': key, 'recipe_name': recipe['name'], 'aesthetic': recipe['aesthetic'], 'phase': 'running',
                         'stage': 'Starting', 'made': 0, 'total': count, 'started': time.time(), 'message': '',
                         'draft_ids': [], 'skipped_songs': [], 'missing_banks': []}
            return copy.deepcopy(self._job)

    def start(self, key, count=None):
        job = self._begin(key, count)
        self.thread = threading.Thread(target=self._run, args=(key, job['total']), daemon=True)
        self.thread.start()
        return job

    def run_now(self, key, count=None):
        job = self._begin(key, count)
        self._run(key, job['total'])
        return self.job()

    def cancel(self):
        self._cancel.set()
        return self.job()

    def _songs(self, recipe, count):
        """The song for each draft slot, starting at the rotation cursor and skipping songs that can't be used."""
        songs, cache, skipped, slots = recipe['songs'], {}, [], []
        index = recipe['song_cursor']
        for _ in range(count):
            for _attempt in range(len(songs)):
                key = songs[index % len(songs)]
                if key not in cache:
                    try:
                        song = self.studio.audio_store.detail(key)
                        if song.get('availability', 'available') != 'available':
                            raise ValueError('unavailable')
                        sections = song.get('sections') or []
                        cache[key] = assembly.song_snapshot(self.studio, key, sections[0]['id']) if sections else \
                            assembly.song_snapshot(self.studio, key, start=0, end=song['duration'])
                    except (ValueError, OSError, KeyError):
                        cache[key] = None
                        try:
                            skipped.append(self.studio.audio_store.detail(key)['title'])
                        except (ValueError, OSError, KeyError):
                            skipped.append('A deleted song')
                index += 1
                if cache[key] is not None:
                    slots.append((index - 1, cache[key]))
                    break
            else:
                raise ValueError("None of this recipe's songs are available. Reconnect the drive or add songs to the recipe.")
        return slots, skipped

    def _run(self, key, count):
        try:
            recipe = self.store.get(key)
            self._update(stage='Finding clips, photos and songs')
            rows = list(self.studio.bank())
            ids, missing = resolve_clip_ids(recipe, rows, self.collections())
            self._update(missing_banks=missing)
            if not ids:
                raise ValueError("None of this recipe's clip banks have clips. Edit the recipe's clip banks.")
            photo_ids = self.studio.photo_store.ids_in_banks(recipe['photo_banks']) if recipe['photo_banks'] else []
            pooled = set(ids)
            context = ' '.join(f"{row.get('source_name', '')} {row.get('title', '')}" for row in rows if row['id'] in pooled).replace('_', ' ')
            research = self.studio.assembly_store.hooks() if recipe['research_fallback'] else []
            hooks = pick_hooks(recipe, count, research, context)
            slots, skipped = self._songs(recipe, count)
            self._update(skipped_songs=skipped, stage=f'Checking {len(ids)} source clips')
            stretchtok = recipe.get('mode') == 'stretchtok'
            # StretchTok drafts are one clip and one song: photo banks don't apply.
            pool = assembly.run_pool(self.studio, ids, [] if stretchtok else photo_ids)
            for number, (hook, (song_index, snapshot)) in enumerate(zip(hooks, slots), 1):
                if self._cancel.is_set():
                    self._update(phase='cancelled', stage='Cancelled', message=f"Cancelled after {number - 1} drafts.")
                    return
                self._update(stage=f'Building draft {number} of {count}')
                title = format_title(recipe['title_pattern'], recipe['next_n'], snapshot['song_title'], recipe['aesthetic'])
                if stretchtok:
                    draft = assembly.build_stretchtok(
                        self.studio, pool, snapshot, hook=hook, title=title, aesthetic=recipe['aesthetic'],
                        short_clip=recipe.get('short_clip', 'trim'), look=recipe['look'], recipe_id=key)
                else:
                    draft = assembly.build_variant(
                        self.studio, pool, snapshot, hook=hook, title=title,
                        aesthetic=recipe['aesthetic'], use_beats=recipe['timing']['use_beats'], interval=recipe['timing']['interval'],
                        reuse=recipe['reuse'], look=recipe['look'], recipe_id=key)
                recipe = self.store.advance(key, hook, song_index)
                with self.lock:
                    self._job['made'] += 1
                    self._job['draft_ids'].append(draft['id'])
            if self._cancel.is_set() and self.job()['made'] < count:
                self._update(phase='cancelled', stage='Cancelled')
                return
            made = self.job()['made']
            self._update(phase='done', stage='Done', message=f"{made} {'draft' if made == 1 else 'drafts'} created.")
        except Exception as error:  # Any failure ends the job with a message; drafts already made stay.
            self._update(phase='error', stage='Stopped', message=str(error) or error.__class__.__name__)
