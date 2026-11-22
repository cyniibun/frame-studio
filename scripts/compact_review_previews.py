#!/usr/bin/env python3
"""Shrink exported sources' silent review videos in place, retaining their shotlists."""
import argparse
import fcntl
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipping_app import Studio, ROOT
from clipper import probe, excluded_scene


def video_timing(path):
    result = probe(path)
    video = next(stream for stream in result['streams'] if stream['codec_type'] == 'video')
    return (video['width'], video['height'], int(video['nb_frames']),
            float(result['format']['duration']))


def compact(path):
    before = path.stat().st_size
    with path.open('rb') as source:
        header = source.read(256 * 1024)
    # Existing ultrafast x264 previews carry this encoder setting. Restrict
    # the rewrite to those files so reruns never re-encode compact previews.
    if b'cabac=0' not in header or b'x264' not in header:
        return 0
    original = video_timing(path)
    temporary = path.with_name('preview.compact.tmp.mp4')
    try:
        subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', str(path),
                        '-map', '0:v:0', '-an', '-fps_mode', 'passthrough',
                        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '29',
                        '-threads', '2', '-movflags', '+faststart', str(temporary)], check=True)
        result = video_timing(temporary)
        if original[:3] != result[:3] or abs(original[3] - result[3]) > 0.025:
            raise ValueError('Re-encode changed the preview geometry or timing.')
        after = temporary.stat().st_size
        if after >= before * 0.95:
            return 0
        temporary.replace(path)
        return before - after
    finally:
        temporary.unlink(missing_ok=True)


def candidates(studio, minimum_bytes):
    output = (ROOT / 'output').resolve()
    paths = set()
    for item in studio.items.values():
        expected = sum(not excluded_scene(scene) for scene in item['plan']['scenes'])
        if item['status'] != 'complete' or not expected or len(studio.exported_clips(item)) != expected:
            continue
        for folder in item['folders']:
            path = folder / 'preview.mp4'
            if (not path.is_symlink() and path.resolve().is_relative_to(output)
                    and path.is_file() and path.stat().st_size >= minimum_bytes):
                paths.add(path)
    return sorted(paths, key=lambda path: path.stat().st_size, reverse=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Replace verified previews with smaller copies.')
    parser.add_argument('--limit', type=int, help='Process only this many previews, starting with the largest.')
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error('--limit must be at least 1')
    started = time.monotonic()
    with (ROOT / 'output' / '.clipping-worker.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(1, 'Frame is processing. Finish or stop the active job first.\n')
        paths = candidates(Studio(), 10_000_000)[:args.limit]
        print(f'Eligible review previews: {len(paths)} · {sum(p.stat().st_size for p in paths)/1e6:,.1f} MB', flush=True)
        if not args.apply:
            print('Run again with --apply to compact these videos. Stop with Ctrl+C between previews or during encoding.')
            return
        saved = failures = 0
        for index, path in enumerate(paths, 1):
            print(f'Compacting preview {index}/{len(paths)} · {time.monotonic()-started:.0f}s elapsed · {path.parent.name}', flush=True)
            try:
                size = compact(path)
                saved += size
                print(f'Saved {size/1e6:,.1f} MB · {saved/1e6:,.1f} MB total', flush=True)
            except (OSError, ValueError, RuntimeError, KeyError, StopIteration, subprocess.SubprocessError) as error:
                failures += 1
                print(f'Kept original preview: {error}', file=sys.stderr, flush=True)
        print(f'Finished · {saved/1e6:,.1f} MB reclaimed · {failures} previews could not be compacted · {time.monotonic()-started:.0f}s elapsed')
        return bool(failures)


if __name__ == '__main__':
    raise SystemExit(main())
