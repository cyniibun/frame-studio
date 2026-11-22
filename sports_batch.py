"""Resume analysis and exports for the organized sports source folders."""
from pathlib import Path
from types import SimpleNamespace
import json
import traceback

import clipper
import library

import frame_config
SOURCE = frame_config.LIBRARY_ROOT / '!sports'
OUTPUT = clipper.ROOT / 'output' / 'sports'
OUTPUT.mkdir(parents=True, exist_ok=True)
STATE = OUTPUT / 'run.json'
if STATE.exists():
    state = json.loads(STATE.read_text())
else:
    videos = sorted(p for p in SOURCE.rglob('*')
                    if p.is_file() and p.suffix.lower() in {'.mp4', '.mov', '.mkv', '.webm'}
                    and not p.name.startswith('._') and 'clips' not in p.relative_to(SOURCE).parts
                    and not any(t in p.name for t in ('.partial.', '.converting.', '.part')))
    state = {'batch_id': library.new_id(), 'records': [
        {'video': str(p.relative_to(SOURCE)), 'source': str(p), 'status': 'pending'} for p in videos]}

def publish():
    clipper.save(STATE, state)
    library.update(state['batch_id'], 'Sports · organized folders · November 13', SOURCE, state['records'])

publish()
for index, record in enumerate(state['records'], 1):
    if record.get('export_status') == 'complete':
        continue
    source = Path(record['source'])
    category = source.parent.relative_to(SOURCE)
    args = SimpleNamespace(source=source, output=OUTPUT / category, model='qwen3.5:latest',
                           confidence=.65, regroup=False, retranscribe=False, language='auto',
                           pilot=False, profile='sports')
    record['status'] = 'processing'
    publish()
    clipper.log(f'SPORTS SOURCE {index}/{len(state["records"])}: {record["video"]}')
    try:
        folder = clipper.analyze(args)
        destination = source.parent / 'clips' / folder.name
        plan_path = folder / 'scenes.json'
        plan = json.loads(plan_path.read_text())
        plan['export_directory'] = str(destination)
        clipper.save(plan_path, plan)
        record.update(status='complete', review=str(folder / 'review.html'),
                      clips=str(destination), scenes=len(plan['scenes']), export_status='processing')
        publish()
        clipper.export(SimpleNamespace(manifest=plan_path, output=destination, jobs=2,
                                       encoder='h264_videotoolbox', mute=False, limit=0))
        record['export_status'] = 'complete'
        record.pop('error', None)
    except Exception as error:
        traceback.print_exc()
        record.update(status='failed', export_status='failed', error=str(error))
    publish()
clipper.log('SPORTS BATCH FINISHED: ' + str(STATE))
if any(r.get('export_status') != 'complete' for r in state['records']):
    raise SystemExit(1)
