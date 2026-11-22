"""Photo banks: compact records for photos kept on the library drive.

Photos already inside the library root are referenced in place; others are copied into
<library root>/<aesthetic>/photos/<bank name>/. Originals are never changed here.
"""
from contextlib import contextmanager
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import uuid

import cv2

import clipper

import frame_config

LIBRARY_ROOT = frame_config.LIBRARY_ROOT
IMAGE_SUFFIXES = frozenset({'.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif'})
MIN_SHORT_SIDE = 320
# thumb: long side; preview/render: smallest size that still covers that 9:16 frame (no upscaling later).
SIZES = {'thumb': 240, 'preview': (720, 1280), 'render': (1080, 1920)}
HEIC_SUFFIXES = ('.heic', '.heif')
RESERVED = ('clips', '_clips', 'output', 'work', 'frame exports')


def photo_id(path):
    return hashlib.sha256(str(Path(path).resolve()).encode()).hexdigest()


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def folder_name(value, label):
    value = value.strip() if isinstance(value, str) else ''
    if (not 1 <= len(value) <= 80 or value.startswith('.') or value.lstrip('!').lower() in RESERVED
            or any(char in '/\\:' or ord(char) < 32 for char in value)):
        raise ValueError(f'Use a {label} without slashes, colons, or leading dots.')
    return value


class PhotoStore:
    def __init__(self, root, library_root=LIBRARY_ROOT):
        self.root = Path(root)
        self.library_root = Path(library_root)

    @contextmanager
    def locked(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / '.photos.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _read(self, name, key, default):
        path = self.root / name
        return json.loads(path.read_text())[key] if path.exists() else default

    def _records(self):
        return self._read('photos.json', 'photos', {})

    def banks(self):
        return self._read('banks.json', 'banks', [])

    def ids_in_banks(self, bank_ids):
        """The current photo IDs in these banks, so recipes pick up photos added later."""
        chosen = set(bank_ids)
        return [key for key, record in self._records().items() if record.get('bank_id') in chosen]

    def photo(self, key):
        record = self._records().get(key) if isinstance(key, str) else None
        if record is None:
            raise ValueError('Photo unavailable.')
        return {'id': key, **record}

    @staticmethod
    def _snapshot(key, record):
        """Snapshot one photo record, or None when its file is missing or changed."""
        path = Path(record['path'])
        try:
            identity = clipper.signature(path)
        except OSError:
            return None
        if identity['bytes'] != record['bytes'] or identity['mtime_ns'] != record['mtime_ns']:
            return None
        return {'id': key, 'bank_id': record['bank_id'], 'name': path.name, 'source': identity,
                'width': record['width'], 'height': record['height']}

    def snapshots(self, keys):
        """Snapshots of the available photos among keys (records read once) and how many were unavailable."""
        records = self._records()
        available = [snap for key in keys if key in records and (snap := self._snapshot(key, records[key]))]
        return available, len(keys) - len(available)

    def snapshot(self, key):
        record = self.photo(key)
        path = Path(record['path'])
        name = path.name
        try:
            identity = clipper.signature(path)
        except OSError:
            identity = None
        if not identity or identity['bytes'] != record['bytes'] or identity['mtime_ns'] != record['mtime_ns']:
            raise ValueError(f'Photo unavailable: {name}. Reconnect the drive or reroll this block.')
        return {'id': key, 'bank_id': record['bank_id'], 'name': name, 'source': identity,
                'width': record['width'], 'height': record['height']}

    def aesthetics(self):
        if not self.library_root.is_dir():
            return []
        return sorted((p.name for p in self.library_root.iterdir() if p.is_dir() and p.name.startswith('!')), key=str.casefold)

    def _inside(self, path):
        try:
            Path(path).resolve().relative_to(self.library_root.resolve())
            return True
        except ValueError:
            return False

    def plan_import(self, paths):
        plan = {'in_place': [], 'copy': [], 'skipped': []}
        for value in paths:
            path = Path(value)
            files = sorted(p for p in path.rglob('*') if p.is_file()) if path.is_dir() else [path]
            for file in files:
                if any(part.startswith('.') for part in file.relative_to(path).parts) if path.is_dir() else file.name.startswith('.'):
                    plan['skipped'].append({'name': file.name, 'reason': 'hidden'})
                elif file.suffix.lower() not in IMAGE_SUFFIXES:
                    plan['skipped'].append({'name': file.name, 'reason': 'unsupported'})
                else:
                    plan['in_place' if self._inside(file) else 'copy'].append(file)
        return plan

    @staticmethod
    def _decode(path):
        """Upright BGR pixels (EXIF orientation applied); HEIC/HEIF go through macOS sips first."""
        path = Path(path)
        if path.suffix.lower() not in HEIC_SUFFIXES:
            return cv2.imread(str(path), cv2.IMREAD_COLOR)
        with tempfile.TemporaryDirectory(prefix='frame-heic-') as folder:
            converted = Path(folder) / 'photo.jpg'
            result = subprocess.run(['sips', '-s', 'format', 'jpeg', str(path), '--out', str(converted)], capture_output=True)
            return cv2.imread(str(converted), cv2.IMREAD_COLOR) if result.returncode == 0 else None

    def dimensions(self, path):
        """Upright pixel size, or None when unreadable."""
        picture = self._decode(path)
        if picture is None:
            return None
        height, width = picture.shape[:2]
        return width, height

    def image(self, key, size):
        """Cached upright JPEG of a photo: 'thumb', 'preview' or 'render' (long side 240/720/1920)."""
        if size not in SIZES:
            raise ValueError('Unknown photo size.')
        record = self.snapshot(key)
        target = self.root / 'cache' / size / f'{key}-{record["source"]["mtime_ns"]}.jpg'
        if target.is_file():
            return target
        picture = self._decode(record['source']['path'])
        if picture is None:
            raise ValueError(f'Photo unavailable: {record["name"]}. Reconnect the drive or reroll this block.')
        height, width = picture.shape[:2]
        limit = SIZES[size]
        scale = min(1, limit / max(height, width) if isinstance(limit, int) else max(limit[0] / width, limit[1] / height))
        if scale < 1:
            picture = cv2.resize(picture, (max(1, round(width * scale)), max(1, round(height * scale))), interpolation=cv2.INTER_AREA)
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(f'.{target.stem}-{uuid.uuid4().hex}.jpg')
        try:
            if not cv2.imwrite(str(partial), picture, [cv2.IMWRITE_JPEG_QUALITY, 88]):
                raise OSError('Frame could not write the photo cache.')
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
        return target

    def cache_bytes(self):
        folder = self.root / 'cache'
        return sum(p.stat().st_size for p in folder.rglob('*.jpg') if p.is_file()) if folder.is_dir() else 0

    def clear_cache(self):
        """Delete regenerable cached images only; records and originals stay."""
        folder = self.root / 'cache'
        files = size = 0
        if folder.is_dir() and not folder.is_symlink():
            for path in folder.rglob('*.jpg'):
                if path.is_file() and not path.is_symlink():
                    size += path.stat().st_size
                    path.unlink()
                    files += 1
        return {'files': files, 'bytes': size}

    def _copy(self, source, folder, digest):
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / source.name
        index = 2
        while target.exists():
            target = folder / f'{source.stem}-{index}{source.suffix}'
            index += 1
        partial = folder / f'.frame-{uuid.uuid4().hex}.partial'
        try:
            with source.open('rb') as reader, partial.open('wb') as writer:
                shutil.copyfileobj(reader, writer)
            if partial.stat().st_size != source.stat().st_size or file_hash(partial) != digest:
                raise OSError(f'Copy of {source.name} did not verify.')
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
        return target

    def import_paths(self, paths, aesthetic, name, progress, cancelled):
        if not self.library_root.is_dir():
            raise ValueError(f'The library folder {self.library_root} is not available. Connect its drive or set "library" in frame.json.')
        plan = self.plan_import(paths)
        name = folder_name(name, 'bank name')
        if plan['copy']:
            aesthetic = folder_name(aesthetic, 'aesthetic name')
            aesthetic = aesthetic if aesthetic.startswith('!') else '!' + aesthetic
            folder = self.library_root / aesthetic / 'photos' / name
        elif plan['in_place']:
            first = plan['in_place'][0].resolve().relative_to(self.library_root.resolve())
            aesthetic = first.parts[0]
            chosen = Path(paths[0]).resolve()
            folder = chosen if chosen.is_dir() else chosen.parent
        else:
            raise ValueError('No supported photos were found.')
        work = [(p, False) for p in plan['in_place']] + [(p, True) for p in plan['copy']]
        stage = 'Copying photos' if plan['copy'] else 'Reading photos'
        result = {'imported': 0, 'duplicates': 0, 'skipped': list(plan['skipped']), 'copied_sources': []}
        with self.locked():
            records = self._records()
            banks = self.banks()
            bank = next((b for b in banks if b['aesthetic'] == aesthetic and b['name'] == name), None)
            if bank is None:
                bank = {'id': uuid.uuid4().hex, 'name': name, 'aesthetic': aesthetic, 'folder': str(folder),
                        'photo_ids': [], 'created': time.time()}
                banks.append(bank)
            known = {records[k]['sha256'] for k in bank['photo_ids'] if k in records}

            def save():
                clipper.save(self.root / 'photos.json', {'version': 1, 'photos': records})
                clipper.save(self.root / 'banks.json', {'version': 1, 'banks': banks})

            try:
                for done, (source, copy) in enumerate(work):
                    if cancelled():
                        raise InterruptedError(f'Import cancelled. {result["imported"]} photos imported.')
                    progress(stage, done, len(work))
                    size = self.dimensions(source)
                    if size is None:
                        result['skipped'].append({'name': source.name, 'reason': 'unreadable'})
                        continue
                    if min(size) < MIN_SHORT_SIDE:
                        result['skipped'].append({'name': source.name, 'reason': 'too small'})
                        continue
                    digest = file_hash(source)
                    if digest in known:
                        result['duplicates'] += 1
                        continue
                    path = self._copy(source, folder, digest) if copy else source.resolve()
                    identity = clipper.signature(path)
                    key = photo_id(path)
                    records[key] = {'path': identity['path'], 'bytes': identity['bytes'], 'mtime_ns': identity['mtime_ns'],
                                    'width': size[0], 'height': size[1], 'bank_id': bank['id'], 'sha256': digest}
                    if key not in bank['photo_ids']:
                        bank['photo_ids'].append(key)
                    known.add(digest)
                    result['imported'] += 1
                    if copy:
                        result['copied_sources'].append(source)
            except InterruptedError:
                save()
                raise
            except Exception as error:
                save()
                count = result['imported']
                raise ValueError(f'{count} photo{"" if count == 1 else "s"} imported before an error: {error}') from error
            save()
        progress(stage, len(work), len(work))
        result['bank'] = bank
        return result
