"""Compare grouping formats using saved shot images, without editing existing plans."""
import argparse
import json
from pathlib import Path
import shutil
import time

import clipper


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('analysis', type=Path)
    parser.add_argument('--batches', type=int, nargs='+', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--model', default='qwen3.5:latest')
    parser.add_argument('--profile', choices=['sports', 'narrative'], default='sports')
    args = parser.parse_args()
    shots = json.loads((args.analysis / 'shots.json').read_text())
    transcript = json.loads((args.analysis / 'transcript.json').read_text())
    args.output.mkdir(parents=True, exist_ok=True)
    reports = []
    for position, batch in enumerate(args.batches):
        start = batch * 12
        visible = shots[max(0, start - 2):min(len(shots), start + 14)]
        ids = [s['id'] for s in shots[start:start + 12]]
        if not ids:
            raise ValueError(f'No shots in batch {batch}')
        dialogue = [s for s in transcript['segments'] if s['end'] >= visible[0]['start'] and s['start'] < visible[-1]['end']]
        results = {}
        # Alternate order to reduce a consistent cache/order advantage.
        formats = ('legacy', 'compact') if position % 2 == 0 else ('compact', 'legacy')
        for response_format in formats:
            folder = args.output / f'batch_{batch:03}_{response_format}'
            folder.mkdir(exist_ok=True)
            board = folder / f'board_{batch:03}.jpg'
            if not board.exists():
                shutil.copyfile(args.analysis / board.name, board)
            clipper.log(f'BENCHMARK batch {batch}: {response_format}')
            wall = time.monotonic()
            boundaries = clipper.group_batch(visible, dialogue, board, args.model, ids, args.profile, response_format)
            wall = time.monotonic() - wall
            raw = json.loads(board.with_suffix('.response.json').read_text())
            decisions = clipper.parse_grouping_decisions(json.loads(raw['message']['content']), ids, response_format)
            results[response_format] = {'wall_seconds': round(wall, 3),
                'total_seconds': raw.get('total_duration', 0) / 1e9,
                'input_seconds': raw.get('prompt_eval_duration', 0) / 1e9,
                'generation_seconds': raw.get('eval_duration', 0) / 1e9,
                'tokens': raw.get('eval_count'), 'input_tokens': raw.get('prompt_eval_count'),
                'boundaries': boundaries, 'decisions': decisions}
        old, new = results['legacy'], results['compact']
        report = {'batch': batch, 'target_shots': ids, 'formats': results,
                  'same_boundaries': [r['shot_id'] for r in old['boundaries']] == [r['shot_id'] for r in new['boundaries']],
                  'same_content_types': [r['content_type'] for r in old['decisions']] == [r['content_type'] for r in new['decisions']],
                  'same_boundary_flags': [r['new_scene'] for r in old['decisions']] == [r['new_scene'] for r in new['decisions']]}
        reports.append(report)
        clipper.save(args.output / 'results.json', {'analysis': str(args.analysis), 'model': args.model, 'samples': reports})
        clipper.log(f'Batch {batch}: boundaries match={report["same_boundaries"]}, '
                    f'content types match={report["same_content_types"]}')
    for fmt in ('legacy', 'compact'):
        rows = [r['formats'][fmt] for r in reports]
        clipper.log(f'{fmt}: {sum(r["total_seconds"] for r in rows):.1f}s total; '
                    f'{sum(r["input_seconds"] + r["generation_seconds"] for r in rows):.1f}s input+generation; '
                    f'{sum(r["tokens"] for r in rows)} output tokens')


if __name__ == '__main__':
    main()
