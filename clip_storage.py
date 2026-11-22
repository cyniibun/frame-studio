"""Opt-in cleanup of allowlisted generated assets after export verification."""
from pathlib import Path
import fcntl
import hashlib
import json
import clipper


def candidates(root, item, images=False):
    folders = set(item.get('folders', [item['folder']]))
    paths = set()
    for folder in folders:
        for base in (Path(folder), Path(folder) / 'analysis'):
            if not base.resolve().is_relative_to((root / 'output').resolve()):
                continue
            patterns = ['preview.mp4', 'preview.tmp.mp4', 'speech.wav', 'transcript.json', 'group_v*.json', 'board_*.response.json']
            if images:
                patterns += ['board_*.jpg']
            for pattern in patterns:
                for path in base.glob(pattern):
                    if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to((root / 'output').resolve()):
                        paths.add(path)
    # Never accept paths under the export directory, even if a record points there.
    export = Path(item['clips']).resolve() if item.get('clips') else None
    original = Path(item['plan']['source']['path']).resolve()
    return sorted(p for p in paths if p.resolve() != original and (not export or not p.resolve().is_relative_to(export)))


def verify(item):
    if item['status'] != 'complete' or not item.get('clips'):
        raise ValueError('Finish exporting this source before clearing its previews.')
    destination = Path(item['clips']).resolve(strict=True)
    exported = json.loads((destination / 'export.json').read_text())
    plan = item['plan']
    if exported.get('source') != plan['source']:
        raise ValueError('Export record does not match this source.')
    scenes = [s for s in plan['scenes'] if not clipper.excluded_scene(s)]
    files = exported.get('files', [])
    if not scenes or len(files) != len(scenes) or len(set(files)) != len(files):
        raise ValueError('All included scenes must have exported clips before cleanup.')
    for scene, filename in zip(scenes, files):
        path = Path(filename).resolve(strict=True)
        if path.parent != destination or path.suffix != '.mp4' or path.stat().st_size == 0:
            raise ValueError('An exported clip is missing or outside its export folder.')
        info = clipper.probe(path)
        expected = scene['end'] - scene.get('export_start', scene['start'])
        if not any(s['codec_type'] == 'video' for s in info['streams']) or abs(float(info['format']['duration']) - expected) > .5:
            raise ValueError('An exported clip failed playback/duration verification.')


def estimate(root, item, images=False):
    paths = candidates(root, item, images)
    fingerprint = [(str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in paths]
    token = hashlib.sha256(json.dumps([item['id'], images, fingerprint], sort_keys=True).encode()).hexdigest()
    # Count hard links once, and only when all links are included in this cleanup.
    inodes = {}
    for p in paths:
        stat = p.stat()
        key = stat.st_dev, stat.st_ino
        group = inodes.setdefault(key, [stat.st_size, stat.st_nlink, 0])
        group[2] += 1
    return {'id': item['id'], 'images': images, 'files': len(paths),
            'bytes': sum(size for size, links, count in inodes.values() if count >= links), 'token': token}


def clear(root, item, images, token):
    with (root / 'output' / '.clipping-worker.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Wait for the clipping queue to finish before clearing previews.')
        verify(item)
        report = estimate(root, item, images)
        if not token or token != report['token']:
            raise ValueError('Preview files changed. Review the cleanup again.')
        for path in candidates(root, item, images):
            path.unlink()
        return report


def prune_after_export(root, item):
    """Run right after a source's clips export: verify every clip, then delete the grouping leftovers
    (analysis preview, speech audio, transcript, model responses, grouping caches).

    Shot boards, shots.json, scenes.json and source.json stay: the clip library, clip banks and a
    rerun of the same source read them. The caller already holds the clipping slot, so this takes no
    lock of its own. Raises (and deletes nothing) if any export fails verification."""
    verify(item)
    paths = candidates(root, item)
    size = 0
    for path in paths:
        size += path.stat().st_size
        path.unlink()
    return {'files': len(paths), 'bytes': size}
