"""Small, media-free collection records shared safely by local app processes."""
import fcntl
import json
from pathlib import Path
import uuid
from clipper import save


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.path = self.root / 'collections.json'

    def all(self):
        return json.loads(self.path.read_text())['collections'] if self.path.exists() else []

    def create(self, name):
        return self.edit(None, name=name)

    def delete(self, key):
        with (self.root / '.collections.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            items = self.all()
            remaining = [item for item in items if item['id'] != key]
            if len(remaining) == len(items):
                raise ValueError('Collection not found.')
            save(self.path, {'version': 1, 'collections': remaining})
        return {'ok': True}

    def edit(self, key, name=None, add=None, remove=None, allowed=None):
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / '.collections.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            items = self.all()
            item = next((c for c in items if c['id'] == key), None)
            if key is not None and item is None:
                raise ValueError('Collection not found.')
            if name is not None:
                if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
                    raise ValueError('Use a collection name between 1 and 80 characters.')
                name = name.strip()
                if any(c['id'] != key and c['name'].casefold() == name.casefold() for c in items):
                    raise ValueError('A collection already uses that name.')
            if item is None:
                if name is None:
                    raise ValueError('Name your collection.')
                item = {'id': uuid.uuid4().hex, 'name': name, 'clips': []}
                items.append(item)
            for values in (add, remove):
                if values is not None and (not isinstance(values, list) or any(not isinstance(v, str) for v in values)):
                    raise ValueError('Choose clips from the bank.')
            if add and not set(add).issubset(allowed or set()):
                raise ValueError('Some selected clips are unavailable. Refresh the clip bank.')
            if name is not None:
                item['name'] = name
            item['clips'] = [c for c in dict.fromkeys(item['clips'] + (add or [])) if c not in set(remove or [])]
            save(self.path, {'version': 1, 'collections': items})
            return item
