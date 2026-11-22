"""Photo moments: flash and stack timeline blocks.

One source of truth for block rules shared by draft generation, editing and export.
Timeline items without a 'type' are clips and are handled by assembly.py.
"""

BLOCK_TYPES = ('flash', 'stack')
STYLES = ('centered',)
FINISHES = ('flat', 'border', 'shadow')
FINISH_COLORS = ('white', 'black')
MAX_PHOTOS = 40


def _whole(value, low, high):
    return type(value) is int and low <= value <= high


def validate_block(item, photo_pool):
    """Return a normalized flash/stack block (without 'at'); raise ValueError with user-facing text."""
    kind = item.get('type')
    if kind not in BLOCK_TYPES:
        raise ValueError('Unknown timeline block.')
    photos = item.get('photos')
    if not isinstance(photos, list) or not 1 <= len(photos) <= MAX_PHOTOS:
        raise ValueError('Photo blocks need 1–40 photos.')
    if any(not isinstance(key, str) or key not in photo_pool for key in photos):
        raise ValueError('Choose photos from this draft.')
    frames, step = item.get('frames'), item.get('step')
    if not _whole(frames, 1, 108000) or not _whole(step, 1, frames):
        raise ValueError('Invalid photo timing.')
    block = {'type': kind, 'photos': list(photos), 'frames': frames, 'step': step}
    if kind == 'stack':
        style = item.get('style', 'centered')
        finish = item.get('finish', 'flat')
        color = item.get('finish_color', 'white')
        if style not in STYLES or finish not in FINISHES or color not in FINISH_COLORS:
            raise ValueError('Invalid stack finish.')
        block.update(style=style, finish=finish, finish_color=color)
    return block


FLASH_SHARE = 2 / 3          # photo spans that are flashes; the rest are stacks
CLIP_SECONDS = (1.0, 2.0)    # clip run length range
PHOTO_SECONDS = 1.0          # photo block target length
MIN_TAIL = 15                # a remainder shorter than this joins the previous span
SET_SIZE = 8


def _clamp(value, low, high):
    return max(low, min(high, value))


def layout(frames, times, rng, beats=None):
    """Spans (kind, start, end) covering 0..frames; clips alternate with flash/stack photo blocks.

    Times are seconds from the section start. Clip spans end on the draft's cut times; photo spans end on
    the first single beat (beats) at or after about one second, so a coarse cut grid can't stretch them.
    """
    def grid(values):
        return sorted({round(t * 30) for t in values if 0 < round(t * 30) < frames}) if values else None
    clip_grid, photo_grid = grid(times), grid(beats)
    spans, start = [], 0
    kind = 'clip' if rng.random() < .5 else 'flash'
    while start < frames:
        target = rng.uniform(*CLIP_SECONDS) if kind == 'clip' else PHOTO_SECONDS
        goal = start + max(1, round(target * 30))
        boundaries = clip_grid if kind == 'clip' else photo_grid
        end = next((b for b in boundaries if b >= goal), frames) if boundaries is not None else min(frames, goal)
        if frames - end < MIN_TAIL:
            end = frames
        spans.append((kind, start, end))
        start = end
        kind = ('flash' if rng.random() < FLASH_SHARE else 'stack') if kind == 'clip' else 'clip'
    return spans


def stack_count(frames, bpm):
    eighth = round(1800 / bpm / 2) if bpm else 7
    return _clamp(frames // max(1, eighth), 3, 5)


def steps(kind, frames, bpm):
    """Frames per photo: flash = one per sixteenth note; stack spreads 3–5 photos over the block."""
    if kind == 'flash':
        return _clamp(round(1800 / bpm / 4), 2, 6) if bpm else 3
    return max(1, frames // stack_count(frames, bpm))


def pick_sets(photo_assets, usage, rng):
    """Two small photo sets for one draft, least-used photos first."""
    ids = [p['id'] for p in photo_assets]
    if len(ids) == 1:
        return [ids[:], ids[:]]
    rng.shuffle(ids)
    ids.sort(key=lambda key: usage[key])
    size = min(SET_SIZE, max(1, len(ids) // 2))
    return [ids[:size], ids[size:2 * size]]


def fill_photo_block(kind, start, end, sets, flash_index, bpm, rng):
    frames = end - start
    step = steps(kind, frames, bpm)
    if kind == 'flash':
        return {'type': 'flash', 'photos': list(sets[flash_index % 2]), 'frames': frames, 'step': step}
    union = list(dict.fromkeys(sets[0] + sets[1]))
    count = stack_count(frames, bpm)
    photos = rng.sample(union, count) if len(union) >= count else [union[i % len(union)] for i in range(count)]
    return {'type': 'stack', 'photos': photos, 'frames': frames, 'step': step,
            'style': 'centered', 'finish': 'flat', 'finish_color': 'white'}


def reroll_photos(block, sets, all_ids, rng):
    """New photos for a block: a flash switches to the draft's other set; a stack resamples its sets."""
    current = block['photos']
    if block['type'] == 'flash':
        others = [list(s) for s in sets if s and list(s) != current]
        if others:
            return rng.choice(others)
        pool = list(all_ids)
    else:
        pool = list(dict.fromkeys(key for s in sets for key in s))
        if len(pool) <= len(current):
            pool = list(all_ids)
    count = len(current)
    pick = current
    for _ in range(8):
        pick = rng.sample(pool, count) if len(pool) >= count else [rng.choice(pool) for _ in range(count)]
        if pick != current:
            break
    return pick


def stack_scale(k):
    """Fraction of the frame the k-th stacked photo may fill (photo 0 is full frame)."""
    return max(0.40, 1 - 0.15 * k)


def _even(value):
    return max(2, int(round(value)) // 2 * 2)


def segment_args(block, image_paths, width, height, canvas=None):
    """FFmpeg inputs and filter graph rendering one photo block as exactly block['frames'] frames at 30 fps.

    image_paths align with block['photos'] and must be upright images (PhotoStore.image(..., 'render')).
    The block fills width×height; with canvas=(W, H) it is centred on black bars at that output size.
    """
    # JPEG photos decode as full-range; clips are standard video range. Mixed ranges lift clip blacks once joined.
    tail = 'fps=30,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[out]'   # HD matrix, like clips
    pad = f'pad={canvas[0]}:{canvas[1]}:(ow-iw)/2:(oh-ih)/2:black,' if canvas and tuple(canvas) != (width, height) else ''
    cover = f'scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1'
    frames, step = block['frames'], block['step']
    inputs, graph = [], []
    if block['type'] == 'flash':
        paths = [str(p) for p in image_paths]
        slots = [(paths[(t // step) % len(paths)], min(step, frames - t)) for t in range(0, frames, step)]
        for i, path in enumerate(dict.fromkeys(paths)):
            inputs += ['-loop', '1', '-framerate', '30', '-i', path]
            uses = [j for j, (p, _) in enumerate(slots) if p == path]
            if uses:
                graph.append(f'[{i}:v]{cover},split={len(uses)}' + ''.join(f'[u{j}]' for j in uses))
            else:
                graph.append(f'[{i}:v]nullsink')
        graph += [f'[u{j}]trim=end_frame={count},setpts=PTS-STARTPTS[s{j}]' for j, (_, count) in enumerate(slots)]
        graph.append(''.join(f'[s{j}]' for j in range(len(slots))) + f'concat=n={len(slots)}:v=1:a=0,{pad}{tail}')
    else:
        border, offset, blur = round(.015 * width), round(.01 * width), max(1, round(.02 * width))
        finish = block.get('finish', 'flat')
        colour = 'white' if block.get('finish_color', 'white') == 'white' else 'black'
        for path in image_paths:
            inputs += ['-loop', '1', '-framerate', '30', '-i', str(path)]
        graph.append(f'[0:v]{cover},trim=end_frame={frames},setpts=PTS-STARTPTS[l0]')
        for k in range(1, len(image_paths)):
            box = f'{_even(width * stack_scale(k))}:{_even(height * stack_scale(k))}'
            fit = f'scale={box}:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1'
            enable = f"enable='gte(n,{k * step})'"
            below = f'l{k - 1}'
            if finish == 'border':
                graph.append(f'[{k}:v]{fit},pad=iw+{2 * border}:ih+{2 * border}:{border}:{border}:color={colour}[p{k}]')
            elif finish == 'shadow':
                spread = 2 * blur
                graph.append(f'[{k}:v]{fit},format=rgba,split[p{k}][q{k}]')
                graph.append(f'[q{k}]drawbox=c=black@0.55:t=fill:replace=1,pad=iw+{2 * spread}:ih+{2 * spread}:{spread}:{spread}:color=black@0,boxblur={blur}:1[h{k}]')
                graph.append(f'[{below}][h{k}]overlay=x=(W-w)/2+{offset}:y=(H-h)/2+{offset}:{enable}[m{k}]')
                below = f'm{k}'
            else:
                graph.append(f'[{k}:v]{fit}[p{k}]')
            graph.append(f'[{below}][p{k}]overlay=x=(W-w)/2:y=(H-h)/2:{enable}[l{k}]')
        graph.append(f'[l{len(image_paths) - 1}]{pad}{tail}')
    return [*inputs, '-filter_complex', ';'.join(graph), '-map', '[out]']
