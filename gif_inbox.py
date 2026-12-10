"""Auto-pull for GIFs: background searches fill a review inbox; nothing reaches a bank until the user keeps it.

Each cycle reads new hooks once (faces + a mood), pages forward through the ref face library, and checks Giphy
trending at most every six hours. Searches spend their own hourly budget (inside Giphy's cap) and stop quietly
when either runs out. Keeps become teaching pairs for the hook->GIF suggester; a face dismissed three times and
never kept is blocked from future searches and suggestions.
"""
import fcntl
import hashlib
import json
import time
from contextlib import contextmanager
from pathlib import Path

import giphy

AUTO_HOURLY = 40
TRENDING_EVERY = 6 * 3600
PAGE = 12
PENDING_CAP = 300


def _key(text):
    return hashlib.sha256(str(text).strip().lower().encode()).hexdigest()[:16]


class Inbox:
    def __init__(self, path, clock=time.time):
        self.path, self.clock = Path(path), clock

    @contextmanager
    def _state(self, write=True):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path.with_suffix('.lock'), 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                state = json.loads(self.path.read_text())
                if not isinstance(state, dict):raise ValueError
            except (OSError, ValueError):
                state = {}
            for key, empty in (('items', {}), ('seen', []), ('hooks_done', []), ('faces', {}), ('votes', {}), ('taught', [])):
                state.setdefault(key, empty)
            yield state
            if write:
                tmp = self.path.with_suffix('.tmp');tmp.write_text(json.dumps(state));tmp.replace(self.path)

    def add(self, results, found_by):
        """Add unseen GIFs to the inbox. Returns how many were new."""
        added = 0
        with self._state() as state:
            seen = set(state['seen'])
            for result in results:
                gid = result.get('id')
                if not gid or gid in seen:continue
                seen.add(gid);state['seen'].append(gid)
                state['items'][gid] = {**result, 'found_by': dict(found_by), 'status': 'new', 'found_at': self.clock()}
                added += 1
        return added

    def pending(self):
        with self._state(write=False) as state:
            return sorted((i for i in state['items'].values() if i['status'] == 'new'), key=lambda i: i['found_at'])

    def _decide(self, ids, status):
        changed, voted = [], set()
        with self._state() as state:
            for gid in ids:
                item = state['items'].get(gid)
                if not item or item['status'] != 'new':continue
                item['status'] = status;changed.append(item)
                face = item['found_by'].get('face')
                if face and face not in voted:
                    # One review pass counts once per face, however many of its GIFs were in the group.
                    voted.add(face)
                    vote = state['votes'].setdefault(face, {'kept': 0, 'dismissed': 0})
                    vote['kept' if status == 'kept' else 'dismissed'] += 1
                if status == 'kept' and item['found_by'].get('kind') == 'hook' and face:
                    pair = {'text': item['found_by']['label'], 'gif_face': face, 'gif_moods': item['found_by'].get('moods', [])[:3],
                            'origin': 'gif pick'}
                    if all((p['text'], p['gif_face']) != (pair['text'], face) for p in state['taught']):
                        state['taught'].insert(0, pair)
        return changed

    def keep(self, ids):
        """Mark GIFs kept; returns them so the caller can import their links."""
        return self._decide(ids, 'kept')

    def dismiss(self, ids):
        return self._decide(ids, 'dismissed')

    def votes(self, face):
        with self._state(write=False) as state:
            return dict(state['votes'].get(face, {'kept': 0, 'dismissed': 0}))

    def blocked_faces(self):
        with self._state(write=False) as state:
            return {f for f, v in state['votes'].items() if v.get('dismissed', 0) >= 3 and not v.get('kept')}

    def teaching(self):
        """Hook->face pairs the user kept, newest first, in the shape hook_gifs.examples reads."""
        with self._state(write=False) as state:
            return list(state['taught'])

    def enabled(self):
        with self._state(write=False) as state:
            return state.get('enabled', True)

    def set_enabled(self, on):
        with self._state() as state:
            state['enabled'] = bool(on)

    def summary(self):
        with self._state(write=False) as state:
            return {'pending': sum(i['status'] == 'new' for i in state['items'].values()),
                    'kept': sum(i['status'] == 'kept' for i in state['items'].values()),
                    'last_run': state.get('last_run'), 'last_report': state.get('last_report')}


def run_cycle(inbox, *, hooks, library, suggest, search, trending, budget, searches=4):
    """One pull: new hooks first, then each library face's next page, then trending if due. Never raises for limits."""
    report = {'searches': 0, 'added': 0, 'budget_reached': False, 'full': False}
    if len(inbox.pending()) >= PENDING_CAP:
        report['full'] = True
        return _finish(inbox, report)
    blocked = inbox.blocked_faces()

    def spend(run, found_by):
        if report['searches'] >= searches:return False
        try:
            budget.take()
            results = run()
        except giphy.RateLimited:
            report['budget_reached'] = True
            return False
        report['searches'] += 1
        report['added'] += inbox.add(results, found_by)
        return True

    with inbox._state() as state:
        done = set(state['hooks_done'])
    for hook in hooks:
        if report['searches'] >= searches or report['budget_reached']:break
        if _key(hook) in done:continue
        with inbox._state() as state:state['hooks_done'].append(_key(hook))
        idea = suggest(hook)
        faces = [f for f in idea.get('faces', []) if f not in blocked][:2]
        for query in faces + idea.get('scenes', [])[:1] + idea.get('moods', [])[:1]:
            found_by = {'kind': 'hook', 'label': hook, 'query': query, 'face': query if query in faces else None,
                        'moods': idea.get('moods', [])}
            if not spend(lambda q=query: search(q, 0), found_by):break

    with inbox._state(write=False) as state:
        pages = dict(state['faces'])
    order = sorted((f for f in dict.fromkeys(library) if f not in blocked), key=lambda f: pages.get(f, {}).get('turn', -1))
    for face in order:
        if report['searches'] >= searches or report['budget_reached']:break
        offset = pages.get(face, {}).get('offset', 0)
        if spend(lambda f=face, o=offset: search(f, o), {'kind': 'face', 'label': face, 'query': face, 'face': face}):
            with inbox._state() as state:
                turn = max([v.get('turn', 0) for v in state['faces'].values()] + [0]) + 1
                state['faces'][face] = {'offset': offset + PAGE, 'turn': turn}

    with inbox._state(write=False) as state:
        due = state.get('last_trending') is None or inbox.clock() - state['last_trending'] >= TRENDING_EVERY
    if due and not report['budget_reached'] and report['searches'] < searches:
        if spend(trending, {'kind': 'trending', 'label': 'Giphy trending', 'query': ''}):
            with inbox._state() as state:state['last_trending'] = inbox.clock()
    return _finish(inbox, report)


def _finish(inbox, report):
    with inbox._state() as state:
        state['last_run'] = inbox.clock();state['last_report'] = report
    return report
