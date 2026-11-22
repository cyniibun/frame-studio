"""Persistent local batch library; source-specific reviews and clip folders."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import fcntl
import html
import json
import os
import shutil
from pathlib import Path
import time
import uuid
from urllib.parse import quote

from clipper import ROOT, save, review, excluded_scene

HOME = ROOT / 'output'


def link(path, base):
    return quote(os.path.relpath(path, base), safe='/')


STYLE = '<style>body{font:16px system-ui;background:#141821;color:#eef2fa;max-width:1400px;margin:40px auto;padding:20px}td,th{padding:14px;text-align:left;border-bottom:1px solid #444}a{color:#9cf}table{border-collapse:collapse;width:100%}small{color:#adb5c5}</style>'


def snapshot(record, batch_dir):
    """Freeze the review/plan, reference existing preview assets without duplicating videos."""
    original = Path(record['review'])
    if not original.is_file():
        return record
    folder = original.parent
    plan = json.loads((folder / 'scenes.json').read_text())
    record['scenes'] = len(plan['scenes'])
    record['excluded'] = sum(excluded_scene(s) for s in plan['scenes'])
    record.setdefault('clips', str(folder / 'clips'))
    if record['clips'] == str(folder / 'clips'):
        (folder / 'clips').mkdir(exist_ok=True)
    plan['export_directory'] = record['clips']
    target = batch_dir / 'reviews' / folder.name
    target.mkdir(parents=True, exist_ok=True)
    # Small visual records survive pruning; hard links avoid duplicate image storage.
    for asset in [*folder.glob('board_*.jpg'), folder / 'shots.json']:
        archived = target / asset.name
        if asset.is_file() and not archived.exists():
            try:
                os.link(asset, archived)
            except OSError:
                shutil.copy2(asset, archived)
    if not (target / 'review.html').exists():
        # Update the live review to show the persistent export exclusions.
        review(folder, plan)
        document = original.read_text()
        for asset in [folder / 'preview.mp4', *folder.glob('board_*.jpg')]:
            document = document.replace(f'"{asset.name}"', f'"{asset.as_uri()}"')
        (target / 'review.html').write_text(document)
        save(target / 'scenes.json', plan)
    else:
        stored = json.loads((target / 'scenes.json').read_text())
        if stored.get('export_directory') != record['clips']:
            stored['export_directory'] = record['clips']
            save(target / 'scenes.json', stored)
    record['review_snapshot'] = str(target / 'review.html')
    return record


def update(batch_id, label, source, records):
    batch_dir = HOME / 'batches' / batch_id
    batch_dir.mkdir(parents=True, exist_ok=True)
    normalized = []
    for record in records:
        record = dict(record)
        if record.get('status') == 'complete' and record.get('review'):
            record = snapshot(record, batch_dir)
        normalized.append(record)
    completed = sum(r['status'] == 'complete' for r in normalized)
    failed = sum(r['status'] == 'failed' for r in normalized)
    status = 'complete' if completed == len(normalized) else 'finished with errors' if completed + failed == len(normalized) else 'processing'
    entry = {'id': batch_id, 'label': label, 'source': str(source), 'status': status,
             'completed': completed, 'total': len(normalized), 'records': normalized}
    save(batch_dir / 'batch.json', entry)
    rows = []
    for record in normalized:
        actions = []
        if record.get('review_snapshot'):
            actions.append(f'<a href="{link(record["review_snapshot"], batch_dir)}">Review</a>')
        clips = Path(record.get('clips', '/nonexistent'))
        if record.get('clips') and record.get('status') == 'complete':
            actions.append(f'<a href="{link(clips, batch_dir)}/">Export folder</a>')
        rows.append('<tr>' + ''.join(f'<td>{html.escape(str(v))}</td>' for v in
                    (record['video'], record['status'], record.get('scenes', ''), record.get('excluded', '')))
                    + f'<td>{" · ".join(actions)}</td><td>{html.escape(record.get("error", ""))}</td></tr>')
    (batch_dir / 'index.html').write_text('<!doctype html><meta charset="utf-8"><title>Batch reviews</title>' + STYLE
        + f'<a href="{link(HOME / "index.html", batch_dir)}">← All media batches</a><h1>{html.escape(label)}</h1>'
        + f'<p>{completed}/{len(normalized)} videos complete · {html.escape(status)}</p>'
        + '<p>Every source video has its own review and export folder. Export folders fill when that source is rendered. Labeled black text screens are excluded. Refresh for progress.</p>'
        + '<p><a href="batch.json">Batch export plan</a> · After reviewing all sources, drag this file into the export launcher to render the batch into separate folders.</p>'
        + '<table><tr><th>Source video</th><th>Status</th><th>Scenes</th><th>Excluded</th><th>Open</th><th>Details</th></tr>' + ''.join(rows) + '</table>')
    HOME.mkdir(exist_ok=True)
    with (HOME / '.library.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        registry = HOME / 'library.json'
        entries = json.loads(registry.read_text()) if registry.exists() else {}
        entries[batch_id] = {k: v for k, v in entry.items() if k != 'records'}
        save(registry, entries)
        rows = []
        for item in reversed(list(entries.values())):
            href = link(HOME / 'batches' / item['id'] / 'index.html', HOME)
            rows.append(f'<tr><td><a href="{href}">{html.escape(item["label"])}</a></td>'
                        f'<td>{html.escape(item["status"])}</td><td>{item["completed"]}/{item["total"]}</td>'
                        f'<td><small>{html.escape(item["id"])}</small></td></tr>')
        (HOME / 'index.html').write_text('<!doctype html><meta charset="utf-8"><title>Media scene library</title>' + STYLE
            + '<h1>Media scene library</h1><p>Separate batches, source reviews, and clip folders. Earlier batches stay available.</p>'
            + '<table><tr><th>Media / batch</th><th>Status</th><th>Videos</th><th>Batch ID</th></tr>' + ''.join(rows) + '</table>')
    return batch_dir / 'index.html'


def new_id():
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '_' + uuid.uuid4().hex[:6]


def sync_legacy(path, batch_id, label):
    data = json.loads(path.read_text())
    output = path.parent.resolve()
    records = []
    for record in data['videos']:
        record = dict(record)
        if record.get('review'):
            record['review'] = str(output / record['review'])
        records.append(record)
    return update(batch_id, label, data['source'], records), records


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_batch', type=Path)
    parser.add_argument('--label', required=True)
    parser.add_argument('--id', default=None)
    parser.add_argument('--follow', action='store_true')
    args = parser.parse_args()
    batch_id = args.id or new_id()
    print(f'Batch ID: {batch_id}', flush=True)
    last_status = None
    while True:
        page, records = sync_legacy(args.legacy_batch, batch_id, args.label)
        status = [(r['video'], r['status']) for r in records]
        if status != last_status:
            print(page, flush=True)
            print(f'{sum(r["status"] == "complete" for r in records)}/{len(records)} videos complete', flush=True)
            last_status = status
        if not args.follow or all(r['status'] in ('complete', 'failed') for r in records):
            break
        time.sleep(15)
