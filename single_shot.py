"""Single-shot posts: image drafts (one photo + hook, posted as a TikTok Photo) and GIFTok helpers.

Kept apart from photo moments (flash/stack blocks inside videos)."""
from collections import Counter
import copy
import html
from pathlib import Path
import re
import random
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit
import uuid

import assembly

IMAGE_FITS = ('blur', 'crop', 'stretch')


def is_image(draft):
    return draft.get('mode') == 'image'


def check_image(draft):
    """Image-draft rules shared by create and save."""
    if draft.get('image_fit') not in IMAGE_FITS:raise ValueError('Choose blur, crop or stretch for the image.')
    photos = draft.get('photo_assets')
    if not isinstance(photos, list) or len(photos) != 1 or not isinstance(photos[0], dict) or not photos[0].get('id'):
        raise ValueError('An image draft needs exactly one image.')


def clean_hooks(hooks):
    if not isinstance(hooks, list) or not 1 <= len(hooks) <= 10:raise ValueError('Choose 1–10 hooks.')
    if any(not isinstance(h, str) or len(h) > 500 or (len(hooks) > 1 and not h.strip()) for h in hooks):
        raise ValueError('Each hook must be text of at most 500 characters.')
    if len({h.strip().casefold() for h in hooks}) != len(hooks):raise ValueError('Choose enough distinct hooks for the batch.')
    return hooks


def build_image_drafts(studio, photo_ids, hooks, *, title, aesthetic, image_fit='blur', look=None, rng=random):
    """One image draft per hook; images rotate least-used first so a batch repeats none while unused ones remain."""
    hooks = clean_hooks(hooks)
    if image_fit not in IMAGE_FITS:raise ValueError('Choose blur, crop or stretch for the image.')
    if not isinstance(photo_ids, list) or not photo_ids or any(not isinstance(k, str) for k in photo_ids) or len(set(photo_ids)) != len(photo_ids):
        raise ValueError('Choose saved images for the image drafts.')
    photos, _ = studio.photo_store.snapshots(photo_ids)
    if not photos:raise ValueError('None of the chosen images are available. Reconnect the drive or re-import the photo bank.')
    base = assembly.validate_look({**(look or {}), 'format': 'portrait', 'reframe': 'original', 'stretch': False})
    usage = Counter()
    drafts = []
    for index, hook in enumerate(hooks, 1):
        order = photos[:];rng.shuffle(order)
        chosen = min(order, key=lambda p: usage[p['id']])
        usage[chosen['id']] += 1
        data = {**copy.deepcopy(base), 'mode': 'image', 'image_fit': image_fit, 'hook': hook, 'aesthetic': aesthetic,
                'title': title + (f' · {index:02}' if len(hooks) > 1 else ''), 'photo_assets': [chosen],
                'frames': 30, 'hook_end': 1.0, 'sequence': [], 'assets': [], 'photo_sets': []}
        drafts.append(studio.assembly_store.create(data))
    return drafts


def replace_photo(studio, data):
    store = studio.assembly_store
    draft = store.detail(data.get('id'))
    if not is_image(draft):raise ValueError('Only image drafts can swap their image.')
    if draft['revision'] != data.get('revision'):raise ValueError('Draft changed in another window. Save or reload before swapping the image.')
    snapshot = studio.photo_store.snapshot(data.get('photo_id'))
    return store.update(draft['id'], data['revision'], {}, photo_assets=[snapshot])


def image_filter(fit, w, h):
    """Filtergraph from [0:v] to [out]: the image fitted into an exact w×h portrait frame."""
    if fit not in IMAGE_FITS:raise ValueError('Choose blur, crop or stretch for the image.')
    if fit == 'stretch':return f'[0:v]scale={w}:{h},setsar=1[out]'
    if fit == 'crop':return f'[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1[out]'
    return (f'[0:v]split[a][b];[a]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},'
            f'boxblur={max(2, w // 27)}:2,eq=brightness=-0.15[bg];'
            f'[b]scale={w}:{h}:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[out]')


def render_image(draft, image_path, destination, *, width, height, hide_hook, workspace, run=subprocess.run):
    """Write one JPG of the image draft: the fitted image, plus the hook unless hide_hook (the phone copy)."""
    import assembly_worker
    workspace = Path(workspace)
    graph = image_filter(draft['image_fit'], width, height)
    if hide_hook or not (draft.get('hook') or '').strip() or draft.get('hook_position') == 'hidden':
        graph = graph[:-len('[out]')]
    else:
        fonts = workspace / 'fonts'
        if not fonts.exists():fonts.symlink_to(Path(__file__).resolve().parent / 'ui' / 'fonts', target_is_directory=True)
        (workspace / 'captions.ass').write_text(assembly_worker.captions(draft, width, height))
        inverted = bool(draft.get('hook_style', {}).get('invert'))
        if inverted:(workspace / 'invert.ass').write_text(assembly_worker.captions(draft, width, height, matte=True))
        graph += ';[out]' + assembly_worker.caption_filter(inverted)
    destination = Path(destination)
    result = run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', str(Path(image_path).resolve()), '-filter_complex', graph,
                  '-frames:v', '1', '-q:v', '2', str(destination.resolve())], cwd=workspace, capture_output=True, text=True)
    if result.returncode or not destination.is_file():
        raise ValueError('Image render failed: ' + (result.stderr or '')[-800:])
    return destination


def run_image_job(store, key, job, draft, update, check, photos, export_folder):
    """Preview, export or phone copy of an image draft (called from assembly_worker.run)."""
    import clipper
    import phone_handoff
    folder = store.folder(key);kind = job['kind'];full = kind in ('export', 'phone');review = kind == 'review'
    update(phase='running', stage='Checking source files', done=0, total=1)
    photo_key = draft['photo_assets'][0]['id']
    image = photos.image(photo_key, 'render')
    width, height = (1080, 1920) if full or review else (360, 640)
    title = clipper.slug(draft.get('title', 'Frame image')).replace('_', ' ')
    stamp = int(time.time())
    with tempfile.TemporaryDirectory(prefix='render-', dir=folder) as tmp:
        partial = Path(tmp) / 'finished.jpg'
        update(phase='running', stage='Rendering image', done=0, total=1)
        render_image(draft, image, partial, width=width, height=height, hide_hook=kind == 'phone', workspace=Path(tmp))
        check();photos.snapshot(photo_key)
        if kind == 'phone':
            destination = phone_handoff.OUTBOX / f'{title} - no hook - r{draft["revision"]}-{stamp}.jpg'
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(partial, destination)
            update(phase='running', stage='Sending to phone', done=1, total=1)
            sent = phone_handoff.deliver(destination, job.get('phone', {}))
            if job.get('phone', {}).get('export'):
                from schedule import Calendar
                Calendar(store).phone_sent(job['phone']['export'], str(destination))
            update(phase='complete', stage='Sent to phone', done=1, total=1, message='Check Messages on your phone: image, then hook, then caption.',
                   file=str(destination), sent_to=sent['handle'], finished_at=time.time())
            return
        if full:
            destination = Path(export_folder) / f'{title} - {key}-r{draft["revision"]}-{stamp}.jpg'
            if not destination.parent.parent.is_dir():raise ValueError(f'The library folder {destination.parent.parent} is not available. Connect its drive and retry the export.')
            destination.parent.mkdir(exist_ok=True)
            if destination.parent.is_symlink():raise ValueError('Frame Exports must be a real folder inside the library, not a link.')
            pending = None
            try:
                with tempfile.NamedTemporaryFile(dir=destination.parent, prefix='.frame-', suffix='.partial', delete=False) as copied:
                    pending = Path(copied.name)
                    with partial.open('rb') as rendered:shutil.copyfileobj(rendered, copied)
                check();pending.replace(destination)
            finally:
                if pending is not None:pending.unlink(missing_ok=True)
        else:
            destination = folder / ('review.jpg' if review else 'preview.jpg')
            partial.replace(destination)
    manifest = {'revision': draft['revision'], 'file': str(destination), 'created': time.time(), 'kind': 'image'}
    with store.locked():clipper.save(folder / ('export.json' if full else 'review.json' if review else 'preview.json'), manifest)
    if full:
        from schedule import Calendar
        try:Calendar(store).remember(destination.name, draft)
        except (ValueError, OSError) as error:print(f'Schedule metadata could not be saved: {error}', file=sys.stderr)
    update(phase='complete', stage='Export ready' if full else 'Preview ready', done=1, total=1,
           message=f'Saved in {destination.parent}.' if full else 'Saved locally.', finished_at=time.time())


GIF_SUFFIXES = ('.gif', '.mp4', '.webm', '.mov', '.webp')
GIF_HOSTS = ('giphy.com', 'tenor.com')
MAX_GIF_BYTES = 60 * 1024 * 1024
LINK_ERROR = 'Paste a Giphy or Tenor link, or drop GIF files.'


def _gif_host(host):
    host = (host or '').lower()
    return any(host == base or host.endswith('.' + base) for base in GIF_HOSTS)


def _open(url, fetch):
    request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Macintosh) Frame'})
    try:
        return fetch(request, timeout=30)
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise ValueError(f'Could not open {url}: {getattr(error, "reason", error)}') from error


def resolve_gif_link(url, fetch=urllib.request.urlopen):
    """A direct media URL for a Giphy/Tenor page or media link (MP4 preferred, then GIF)."""
    if not isinstance(url, str):raise ValueError(LINK_ERROR)
    parts = urlsplit(url.strip())
    if parts.scheme != 'https' or not _gif_host(parts.hostname):raise ValueError(LINK_ERROR)
    if Path(parts.path).suffix.lower() in GIF_SUFFIXES and not parts.hostname.lower() in GIF_HOSTS:
        return url.strip()
    with _open(url.strip(), fetch) as response:
        page = response.read(2_000_000).decode('utf-8', 'replace')
    found = {}
    for prop, content in re.findall(r'<meta[^>]+property="(og:[a-z:_]+)"[^>]+content="([^"]+)"', page):
        found.setdefault(prop, html.unescape(content))
    for prop in ('og:video:secure_url', 'og:video', 'og:video:url', 'og:image'):
        media = found.get(prop, '')
        if Path(urlsplit(media).path).suffix.lower() in ('.mp4', '.gif', '.webm') and _gif_host(urlsplit(media).hostname):
            return media
    raise ValueError(f'Could not find the GIF on {url}. Open it and copy the GIF or MP4 link instead.')


def _frames(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_entries', 'stream=nb_read_frames',
                          '-of', 'csv=p=0', str(path)], capture_output=True, text=True).stdout.strip()
    try:return int(out.split(',')[0])
    except ValueError:return 0


def _webp_frames(src, folder):
    """Expand an animated WebP into a 30 fps PNG sequence, each frame repeated for its own duration.

    FFmpeg can't decode animated WebP; Pillow can. Returns (sequence pattern, frame count, total seconds)."""
    import os
    from PIL import Image, ImageSequence
    folder = Path(folder)
    written, total, count = 0, 0.0, 0
    with Image.open(src) as image:
        for frame in ImageSequence.Iterator(image):
            count += 1
            picture = frame.convert('RGBA')   # loads the frame; Pillow fills info['duration'] on load
            total += max(0.02, (frame.info.get('duration') or 100) / 1000)
            first = folder / f'{written:06}.png'
            picture.save(first)
            # Frames up to this frame's end at 30 fps; at least one so short frames still show.
            end = max(written + 1, round(total * 30))
            for index in range(written + 1, end):os.link(first, folder / f'{index:06}.png')
            written = end
    return str(folder / '%06d.png'), count, written / 30


def convert_gif(src, dst, run=subprocess.run):
    """Convert a GIF/short video to an opaque H.264 MP4 at its own size and timing; returns its duration."""
    if Path(src).suffix.lower() == '.webp':
        with tempfile.TemporaryDirectory(prefix='frame-webp-') as folder:
            pattern, count, total = _webp_frames(src, folder)
            if count == 1:raise ValueError(f'{Path(src).name} is a still image, not an animation. Add it to a photo bank to use it in an image post.')
            return _encode(['-framerate', '30', '-i', pattern], Path(src).name, dst, run, timing=['-fps_mode', 'cfr', '-r', '30'])
    frames = _frames(src)
    if frames == 1:raise ValueError(f'{Path(src).name} is a still image, not an animation. Add it to a photo bank to use it in an image post.')
    if frames < 2:raise ValueError(f'{Path(src).name} has no animation Frame can read. Save it as a GIF or MP4 and try again.')
    return _encode(['-i', str(src)], Path(src).name, dst, run)


def _encode(inputs, name, dst, run, timing=('-fps_mode', 'vfr')):
    graph = ('[0:v]format=rgba,scale=trunc(iw/2)*2:trunc(ih/2)*2[f];[f]split[a][b];'
             '[a]drawbox=c=black@1:t=fill:replace=1[bg];[bg][b]overlay=format=auto,format=yuv420p[v]')
    result = run(['ffmpeg', '-v', 'error', '-nostdin', '-y', *inputs, '-filter_complex', graph, '-map', '[v]', '-an',
                  *timing, '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p',
                  '-movflags', '+faststart', str(dst)], capture_output=True, text=True)
    if result.returncode or not Path(dst).is_file():
        raise ValueError(f'Could not convert {name}: ' + (result.stderr or '')[-400:])
    probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(dst)], capture_output=True, text=True)
    return float(probe.stdout.strip() or 0)


def _download(url, folder, fetch):
    media = resolve_gif_link(url, fetch)
    suffix = Path(urlsplit(media).path).suffix.lower() or '.gif'
    name = re.sub(r'[^A-Za-z0-9]+', '_', Path(urlsplit(url).path).stem or 'gif').strip('_')[:60] or 'gif'
    target = Path(folder) / f'{name}{suffix}'
    with _open(media, fetch) as response, target.open('wb') as out:
        total = 0
        while chunk := response.read(1 << 16):
            total += len(chunk)
            if total > MAX_GIF_BYTES:raise ValueError(f'{url} is larger than 60 MB.')
            out.write(chunk)
    return target


def import_gifs(studio, *, paths=(), urls=(), aesthetic, library_root=None, fetch=urllib.request.urlopen, progress=None):
    """Turn GIF files and Giphy/Tenor links into one-clip sources in the aesthetic's clip bank. Returns the new clip ids."""
    import clipper
    import clipping_app
    from photo_library import LIBRARY_ROOT, folder_name
    root = Path(clipping_app.ROOT)
    library_root = Path(library_root or LIBRARY_ROOT)
    aesthetic = folder_name(aesthetic, 'aesthetic name').lstrip('!')
    paths, urls = list(paths or []), list(urls or [])
    if not paths and not urls:raise ValueError(LINK_ERROR)
    if not library_root.is_dir():raise ValueError('The library folder is not available. Connect its drive before importing GIFs.')
    for path in paths:
        if Path(path).suffix.lower() not in GIF_SUFFIXES or not Path(path).is_file():raise ValueError(f'{Path(path).name} is not a GIF or short video.')
    sources = root / 'output' / 'gif-sources' / aesthetic
    records, made = [], []
    with tempfile.TemporaryDirectory(prefix='frame-gifs-') as staging:
        inputs = [Path(p) for p in paths] + [_download(u, staging, fetch) for u in urls]
        converted = []
        for index, item in enumerate(inputs):
            if progress:progress(index, len(inputs), item.name)
            stem = re.sub(r'[^A-Za-z0-9]+', '_', item.stem).strip('_')[:60] or 'gif'
            stem = f'{stem}_{uuid.uuid4().hex[:6]}'
            sources.mkdir(parents=True, exist_ok=True)
            source = sources / f'{stem}.mp4'
            try:
                duration = convert_gif(item, source)
            except ValueError:
                source.unlink(missing_ok=True)
                raise
            converted.append((stem, source, duration))
        for stem, source, duration in converted:
            clips = library_root / f'!{aesthetic}' / 'clips' / f'{stem}_gif'
            clips.mkdir(parents=True, exist_ok=True)
            clip = clips / f'001_{stem}.mp4'
            shutil.copy2(source, clip)
            identity = clipper.signature(source)
            review = sources / 'reviews' / stem
            review.mkdir(parents=True, exist_ok=True)
            plan = {'version': 1, 'source': identity, 'duration': duration, 'profile': 'scenic', 'kind': 'gif', 'status': 'proposed',
                    'scenes': [{'start': 0.0, 'end': duration, 'title': stem.rsplit('_', 1)[0].replace('_', ' '), 'reason': 'GIF',
                                'confidence': 1.0, 'content_type': 'footage', 'render': True}], 'export_directory': str(clips)}
            clipper.save(review / 'scenes.json', plan)
            (review / 'review.html').write_text('<!doctype html><title>GIF</title>')
            clipper.save(clips / 'export.json', {'files': [str(clip)], 'source': identity, 'excluded': 0})
            records.append({'source': str(source.parent / stem), 'video': source.name, 'status': 'complete', 'profile': 'scenic',
                            'review': str(review / 'review.html'), 'clips': str(clips), 'scenes': 1, 'export_status': 'complete', 'excluded': 0})
            made.append(clip)
    import library
    batch_id = library.new_id()
    batch = root / 'output' / 'batches' / batch_id
    batch.mkdir(parents=True, exist_ok=True)
    clipper.save(batch / 'batch.json', {'id': batch_id, 'label': f'{aesthetic} · GIFs', 'source': str(sources), 'status': 'complete',
                                        'completed': len(records), 'total': len(records), 'records': records})
    import hashlib
    return [hashlib.sha256(str(path.resolve()).encode()).hexdigest() for path in made]


def build_giftok_drafts(studio, pool, snapshot, hooks, *, title, aesthetic, look=None, aspect='9:16', clip_id=None, rng=random):
    """One GIFTok per hook: a GIF clip looped from its start under the whole song section, no clip audio.

    The GIF fits the frame's width with black bars above and below; it is never stretched or cropped to full screen.
    `aspect` is accepted for older callers and ignored."""
    assets, usage = pool['assets'], pool['usage']
    frames = round(snapshot['duration'] * 30)
    drafts = []
    for index, hook in enumerate(hooks, 1):
        if clip_id is not None:
            asset = next((a for a in assets if a['id'] == clip_id), None)
            if asset is None:raise ValueError('Choose a GIF for this GIFTok.')
        else:
            order = assets[:];rng.shuffle(order)
            asset = min(order, key=lambda a: usage[a['id']])
        usage[asset['id']] += 1
        cut = {'clip_id': asset['id'], 'in': 0, 'frames': frames, 'speed': 1, 'loop': True}
        variant = {**assembly.validate_look({**(look or {}), 'reframe': 'original', 'stretch': False, 'fit': 'fit', 'format': 'portrait'}), 'title': title + (f' · {index:02}' if len(hooks) > 1 else ''), 'aesthetic': aesthetic,
                   'audio': snapshot, 'frames': frames, 'assets': [asset], 'sequence': [cut], 'original_sequence': [copy.deepcopy(cut)],
                   'cut_times': [], 'reuse': True, 'hook': hook, 'mode': 'giftok', 'short_clip': 'loop', 'clip_audio': 0}
        drafts.append(studio.assembly_store.create(variant))
    return drafts
