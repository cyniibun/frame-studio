"""Giphy search for Frame. Server-side only: the API key comes from frame_secrets and never reaches the UI.

Every api.giphy.com call passes HourlyLimit, a sliding one-hour cap saved on disk so restarts don't reset it.
Downloading the GIF media itself (media*.giphy.com) is not an API call and isn't counted.
"""
import fcntl
import json
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from pathlib import Path

HOURLY_LIMIT = int(os.environ.get('FRAME_GIPHY_HOURLY_LIMIT', 95))  # Giphy beta keys allow 100/hour
WINDOW = 3600
API = 'https://api.giphy.com/v1/gifs/'


class RateLimited(ValueError):
    def __init__(self, wait):
        self.wait = max(0, wait)
        minutes = max(1, math.ceil(self.wait / 60))
        super().__init__(f'Giphy limit reached. Next search in {minutes} min.')


class HourlyLimit:
    def __init__(self, path, limit=HOURLY_LIMIT, clock=time.time):
        self.path, self.limit, self.clock = Path(path), limit, clock

    @contextmanager
    def _state(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path.with_suffix('.lock'), 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                state = json.loads(self.path.read_text())
                if not isinstance(state, dict):raise ValueError
            except (OSError, ValueError):
                state = {}
            now = self.clock()
            state['calls'] = [t for t in state.get('calls', []) if isinstance(t, (int, float)) and now - t < WINDOW]
            if state.get('blocked_until', 0) <= now:state.pop('blocked_until', None)
            yield state, now
            tmp = self.path.with_suffix('.tmp');tmp.write_text(json.dumps(state));tmp.replace(self.path)

    def take(self):
        """Count one API call, or raise RateLimited without counting it."""
        with self._state() as (state, now):
            if 'blocked_until' in state:raise RateLimited(state['blocked_until'] - now)
            if len(state['calls']) >= self.limit:raise RateLimited(min(state['calls']) + WINDOW - now)
            state['calls'].append(now)

    def block(self):
        """Giphy itself said 429: stop calling for a full hour."""
        with self._state() as (state, now):
            state['blocked_until'] = now + WINDOW

    def remaining(self):
        with self._state() as (state, _):
            return 0 if 'blocked_until' in state else max(0, self.limit - len(state['calls']))


def _call(endpoint, params, *, keys, limit, fetch):
    key = keys.get('giphy')
    if not key:raise ValueError('No Giphy key found. Add it to the Keychain: security add-generic-password -U -s Frame -a giphy -w')
    limit.take()
    url = API + endpoint + '?' + urllib.parse.urlencode({'api_key': key, **params})
    try:
        with fetch(url, timeout=20) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as error:
        if error.code == 429:
            limit.block()
            raise RateLimited(WINDOW) from None
        raise ValueError(keys.redact(f'Giphy returned {error.code}.')) from None
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise ValueError(keys.redact(f'Could not reach Giphy: {error}')) from None


def _clip(item):
    images = item.get('images') or {}
    original = images.get('original') or {}
    small = images.get('fixed_width_small') or images.get('fixed_width') or {}
    return {'id': item.get('id', ''), 'title': item.get('title') or 'GIF', 'mp4': original.get('mp4', ''),
            'preview': small.get('webp') or small.get('url') or '',
            'width': int(original.get('width') or 0), 'height': int(original.get('height') or 0),
            'url': item.get('url') or f"https://giphy.com/gifs/{item.get('id', '')}"}


def search(query, *, keys, limit, fetch=urllib.request.urlopen, count=24, offset=0, rating='r'):
    """Search Giphy; one counted API call. Returns clips with an MP4 to import."""
    query = str(query or '').strip()[:100]
    if not query:raise ValueError('Type something to search for.')
    data = _call('search', {'q': query, 'limit': max(1, min(50, count)), 'offset': max(0, offset), 'rating': rating},
                 keys=keys, limit=limit, fetch=fetch)
    return [c for c in map(_clip, data.get('data') or []) if c['mp4']]


def trending(*, keys, limit, fetch=urllib.request.urlopen, count=25, rating='r'):
    """Giphy's trending GIFs; one counted API call."""
    data = _call('trending', {'limit': max(1, min(50, count)), 'rating': rating}, keys=keys, limit=limit, fetch=fetch)
    return [c for c in map(_clip, data.get('data') or []) if c['mp4']]
