"""Editable tags for saved clip IDs, with a resumable local tagging job."""
from contextlib import contextmanager, nullcontext
import fcntl
import json
from pathlib import Path
import re
import sqlite3

from clipper import save


class TagStore:
    def __init__(self, root):
        self.root = Path(root)
        self.db_path = self.root / 'tags.sqlite3'
        self.job_path = self.root / 'job.json'

    @contextmanager
    def locked(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / '.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.db_path)
        try:
            with db:
                db.execute('CREATE TABLE IF NOT EXISTS tags (clip BLOB PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID')
                yield db
        finally:
            db.close()

    def tags(self, key):
        clip = self.clip_key(key)
        try:
            return json.loads((self.root / (key + '.json')).read_text())['tags']
        except FileNotFoundError:
            if not self.db_path.is_file():
                return None
        with self.connect() as db:
            row = db.execute('SELECT value FROM tags WHERE clip = ?', (clip,)).fetchone()
        return json.loads(row[0]) if row else None

    @staticmethod
    def clip_key(key):
        if not isinstance(key, str) or not re.fullmatch(r'[a-f0-9]{64}', key):
            raise ValueError('Choose a saved clip.')
        return bytes.fromhex(key)

    def all_tags(self):
        if not self.root.is_dir():
            return {}
        lock_file = self.root / '.lock'
        lock_context = lock_file.open('rb') if lock_file.is_file() else nullcontext()
        with lock_context as lock:
            if lock is not None:
                fcntl.flock(lock, fcntl.LOCK_SH)
            tags = {}
            if self.db_path.is_file():
                with self.connect() as db:
                    tags = {key.hex(): json.loads(value) for key, value in db.execute('SELECT clip, value FROM tags')}
            for path in self.root.glob('*.json'):
                if re.fullmatch(r'[a-f0-9]{64}', path.stem):
                    try:
                        tags[path.stem] = json.loads(path.read_text())['tags']
                    except FileNotFoundError:
                        continue
        return tags

    @staticmethod
    def write_tags(db, key, tags):
        db.execute('INSERT OR REPLACE INTO tags VALUES (?, ?)',
                   (key, json.dumps(tags, ensure_ascii=False, separators=(',', ':'))))

    def compact(self):
        with self.locked():
            legacy = [path for path in self.root.glob('*.json') if re.fullmatch(r'[a-f0-9]{64}', path.stem)]
            if not legacy:
                return 0
            with self.connect() as db:
                for path in legacy:
                    self.write_tags(db, self.clip_key(path.stem), json.loads(path.read_text())['tags'])
            for path in legacy:
                path.unlink(missing_ok=True)
            return len(legacy)

    def set_tags(self, key, tags, *, automatic=False):
        if not isinstance(tags, list) or len(tags) > 12 or any(
            not isinstance(tag, str) or not 1 <= len(tag.strip()) <= 48 or ',' in tag or
            any(ord(char) < 32 for char in tag.strip()) for tag in tags
        ):
            raise ValueError('Use up to 12 tags of 1–48 characters each.')
        tags = list(dict.fromkeys(' '.join(tag.casefold().split()) for tag in tags))
        with self.locked():
            previous = self.tags(key)
            if automatic and previous is not None:
                return False
            with self.connect() as db:
                self.write_tags(db, self.clip_key(key), tags)
            (self.root / (key + '.json')).unlink(missing_ok=True)
        return True if automatic else tags

    def job(self):
        try:
            return json.loads(self.job_path.read_text())
        except FileNotFoundError:
            return {'phase': 'idle'}

    def update_job(self, **changes):
        with self.locked():
            save(self.job_path, self.job() | changes)
