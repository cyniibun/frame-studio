"""Recursive, resumable local clipping queue shared by the desktop launcher."""
from pathlib import Path
from types import SimpleNamespace
import fcntl
import hashlib
import json
import subprocess
import traceback
import clip_storage
import clipper
import library
import clipping_modes as modes
from processing_slot import processing_slot

import frame_config

# Legacy sports folder: its queue keeps the older output/sports location.
SPORTS = frame_config.LIBRARY_ROOT / '!sports'
EXTENSIONS = {'.mp4', '.mov', '.mkv', '.webm', '.m4v', '.avi', '.mts', '.m2ts'}


def scan(root):
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError('Choose a folder.')
    return sorted(scan_candidates(root, root.rglob('*')))



def location(root, profile):
    root = Path(root).resolve()
    if root == SPORTS and profile == 'sports':
        return clipper.ROOT / 'output' / 'sports'
    key = hashlib.sha256(str(root).encode()).hexdigest()[:10]
    return clipper.ROOT / 'output' / 'queues' / f'{clipper.slug(root.name)}_{key}_{profile}'


def process(root, selected, profile='sports', device='cpu', overrides=None):
    assignments = modes.resolve([str(Path(p).resolve()) for p in selected], profile, overrides)
    if device not in ('cpu', 'mps'):
        raise ValueError('Choose cpu or mps transcription.')
    import os
    os.environ['CLIPPER_TRANSCRIPTION_DEVICE'] = device
    legacy = subprocess.run(['pgrep', '-f', 'sports_batch.py'], capture_output=True, text=True)
    if legacy.returncode == 0:
        raise RuntimeError('The original sports batch is still running. Wait for it to finish before starting another queue.')
    if legacy.returncode not in (0, 1):
        raise RuntimeError('Cannot check existing workers: ' + legacy.stderr)
    root = Path(root).resolve(strict=True)
    output = location(root, profile)
    output.mkdir(parents=True, exist_ok=True)
    # One source queue owns the manifests; grouping within it may use two workers.
    with (clipper.ROOT / 'output' / '.source-queue.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Another clipping queue is running. Finish or pause it, then resume.')
        state_path = output / 'run.json'
        state = json.loads(state_path.read_text()) if state_path.exists() else {
            'batch_id': library.new_id(), 'records': []}
        records = {(r['source'], r.get('profile', profile)): r for r in state['records']}
        selected = [Path(p).resolve(strict=True) for p in selected]
        if not selected:
            raise ValueError('Select at least one video.')
        for source in selected:
            source.relative_to(root)
            if source not in scan_candidates(root, [source]):
                raise ValueError(f'Not a source video: {source}')
            mode = assignments[str(source)]
            if (str(source), mode) not in records:
                record = {'source': str(source), 'video': str(source.relative_to(root)), 'status': 'pending', 'profile': mode}
                records[(str(source), mode)] = record
                state['records'].append(record)

        def publish():
            clipper.save(state_path, state)
            library.update(state['batch_id'], root.name + ' · ' + profile, root, state['records'])

        publish()
        failures = []
        for index, source in enumerate(selected, 1):
            mode = assignments[str(source)]
            record = records[(str(source), mode)]
            clipper.log('Waiting for processing slot…')
            with processing_slot(clipper.ROOT / 'output' / '.clipping-worker.lock', priority='clipping'):
                clipper.log(f'VIDEO {index}/{len(selected)}: {record["video"]}')
                record.update(status='processing')
                publish()
                try:
                    # Revalidate sources and exports on resume; the engine skips cached work.
                    folder = clipper.analyze(SimpleNamespace(source=source,
                        output=output / source.parent.relative_to(root), model='qwen3.5:latest',
                        confidence=.65, regroup=False, retranscribe=False, language='auto',
                        pilot=False, profile=mode))
                    destination = source.parent / 'clips' / folder.name
                    plan_path = folder / 'scenes.json'
                    plan = json.loads(plan_path.read_text())
                    plan['export_directory'] = str(destination)
                    clipper.save(plan_path, plan)
                    record.update(review=str(folder / 'review.html'), clips=str(destination),
                                  scenes=len(plan['scenes']), export_status='processing')
                    publish()
                    clipper.export(SimpleNamespace(manifest=plan_path, output=destination, jobs=2,
                        encoder='h264_videotoolbox', mute=False, limit=0))
                    record.update(status='complete', export_status='complete')
                    record.pop('error', None)
                    if not frame_config.KEEP_ANALYSIS:
                        prune(folder, plan_path, destination)
                except Exception as error:
                    traceback.print_exc()
                    record.update(status='failed', export_status='failed', error=str(error))
                    failures.append(record['video'])
                publish()
        clipper.log(f'Queue finished. {len(selected) - len(failures)}/{len(selected)} selected videos complete.')
        if failures:
            raise RuntimeError('Retry failed videos by selecting them again: ' + ', '.join(failures))


def prune(folder, plan_path, destination):
    """Keep the project folder light: once clips are exported and verified, drop grouping leftovers.
    A failed check keeps everything, and never fails the clip itself."""
    try:
        item = {'id': str(folder), 'status': 'complete', 'clips': str(destination), 'folder': folder,
                'plan': json.loads(plan_path.read_text())}
        removed = clip_storage.prune_after_export(clipper.ROOT, item)
        clipper.log(f'Cleaned up {removed["files"]} analysis files ({removed["bytes"] / 1e6:.1f} MB); clips and shot lists kept.')
    except Exception as error:  # cleanup is best effort; the clips are already done
        clipper.log(f'Kept analysis files: {error}')


def scan_candidates(root, candidates):
    return [p for p in candidates if p.is_file() and p.suffix.lower() in EXTENSIONS
            and not any(part.startswith('.') or part.lower() in {'clips', '_clips', 'output', 'work'}
                        for part in p.relative_to(root).parts)
            and not any(t in p.name.lower() for t in ('.partial.', '.converting.', '.part.'))]


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('request', type=Path)
    args = parser.parse_args()
    request = json.loads(args.request.read_text())
    process(request['root'], request['videos'], request['profile'], request.get('device', 'cpu'), request.get('modes'))
