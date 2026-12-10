"""Review feed: newest-first list of drafts to keep or skip, with decisions that persist across restarts."""
import fcntl
import json
import time
from contextlib import contextmanager
from pathlib import Path

DECISIONS = ('kept', 'skipped')


class Decisions:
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
            yield state
            if write:
                tmp = self.path.with_suffix('.tmp');tmp.write_text(json.dumps(state));tmp.replace(self.path)

    def decide(self, draft_id, decision, draft=None):
        """Record keep/skip. `draft` (if given) supplies the look and sources as they were at decision time."""
        if decision not in DECISIONS:
            raise ValueError(f'Unknown decision: {decision!r}')
        draft = draft or {}
        style = draft.get('hook_style') or {}
        entry = {'decision': decision, 'decided_at': self.clock(), 'mode': draft.get('mode'),
                 'look': {'font': style.get('font'), 'reframe': draft.get('reframe'),
                          'stretch': draft.get('stretch'), 'solarize': draft.get('solarize')},
                 'source_ids': [a.get('id') for a in draft.get('assets') or []], 'hook': draft.get('hook')}
        with self._state() as state:
            state[str(draft_id)] = entry
        return entry

    def undo(self, draft_id):
        with self._state() as state:
            state.pop(str(draft_id), None)

    def all(self):
        with self._state(write=False) as state:
            return dict(state)


def _read(path):
    return json.loads(path.read_text())


def read_drafts(store):
    """Every readable draft, newest first. A draft deleted or half-written mid-scan is skipped, not fatal."""
    drafts = []
    for path in Path(store.root).glob('*/draft.json'):
        try:
            d = _read(path)
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get('id'):drafts.append(d)
    return sorted(drafts, key=lambda d: d.get('updated') or 0, reverse=True)


def feed(store, decisions, *, recipe_id=None, include_reviewed=False):
    """Items and counts from one scan of the drafts and one read of the decisions."""
    decided = decisions.all()
    items, total = [], {'unreviewed': 0, 'kept': 0, 'skipped': 0}
    for d in read_drafts(store):
        if d.get('mode') == 'image':continue
        if recipe_id and d.get('recipe_id') != recipe_id:continue
        decision = (decided.get(d['id']) or {}).get('decision')
        total[decision or 'unreviewed'] += 1
        if decision and not include_reviewed:continue
        items.append({'id': d['id'], 'title': d.get('title'), 'mode': d.get('mode'), 'hook': d.get('hook'),
                      'song': (d.get('audio') or {}).get('song_title'), 'revision': d.get('revision'),
                      'updated': d.get('updated'), 'recipe_id': d.get('recipe_id'), 'decision': decision})
    return items, total


def listing(store, decisions, *, recipe_id=None, include_reviewed=False):
    return feed(store, decisions, recipe_id=recipe_id, include_reviewed=include_reviewed)[0]


def counts(store, decisions, *, recipe_id=None):
    return feed(store, decisions, recipe_id=recipe_id)[1]
