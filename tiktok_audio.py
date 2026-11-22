"""Resolve the exact public TikTok sound and store one compact audio file."""
from contextlib import contextmanager
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.error import URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from processing_slot import processing_slot

PAGE_HOSTS = {'tiktok.com', 'www.tiktok.com', 'm.tiktok.com', 'vm.tiktok.com', 'vt.tiktok.com'}
CDNS = ('tiktokcdn.com', 'tiktokcdn-us.com', 'tiktokv.com', 'byteoversea.com', 'tiktok.com', 'ibyteimg.com')
SOUND_PATH = re.compile(r'/music/[^/]+-(\d{12,25})/?')
POST_PATH = re.compile(r'/@[^/]+/(video|photo)/(\d{12,25})/?')
USER_AGENT = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36'
MAX_PAGE = 12 * 1024 * 1024
MAX_AUDIO = 100 * 1024 * 1024


def allowed_url(url, media=False):
    if not isinstance(url, str) or len(url) > 4096:
        return False
    try:
        parts = urlsplit(url)
        if parts.scheme != 'https' or parts.netloc != parts.hostname:
            return False
        host = parts.hostname or ''
        return (any(host == domain or host.endswith('.' + domain) for domain in CDNS)
                if media else host in PAGE_HOSTS)
    except ValueError:
        return False


def validate_url(value):
    if not isinstance(value, str):
        raise ValueError('Paste a TikTok post or sound link.')
    value = value.strip()
    if not allowed_url(value):
        raise ValueError('Paste an HTTPS TikTok post or sound link.')
    url = urlsplit(value)
    if not (POST_PATH.fullmatch(url.path) or SOUND_PATH.fullmatch(url.path) or
            re.fullmatch(r'/t/[\w-]+/?', url.path) or
            (url.hostname in ('vm.tiktok.com', 'vt.tiktok.com') and re.fullmatch(r'/[\w-]+/?', url.path))):
        raise ValueError('Paste the link to a specific TikTok video, photo post, or sound.')
    return f'https://{url.hostname}{url.path}'


class SafeRedirect(HTTPRedirectHandler):
    def __init__(self, media):
        self.media = media

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed_url(newurl, self.media):
            raise ValueError('The TikTok link redirected outside its supported hosts.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@contextmanager
def fetch(url, media=False):
    if not allowed_url(url, media):
        raise ValueError('TikTok did not provide a supported public audio source.')
    opener = build_opener(SafeRedirect(media))
    request = Request(url, headers={'User-Agent': USER_AGENT, 'Referer': 'https://www.tiktok.com/'})
    try:
        response = opener.open(request, timeout=12)
    except (URLError, TimeoutError, OSError) as error:
        raise ValueError('TikTok could not serve this link. Check that it opens publicly and try again.') from error
    with response:
        yield response


class TikTokPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.script = None
        self.chunks = []
        self.documents = []
        self.sound_links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'script' and attrs.get('id') in ('__UNIVERSAL_DATA_FOR_REHYDRATION__', 'SIGI_STATE', '__NEXT_DATA__'):
            self.script = attrs['id']
            self.chunks = []
        elif tag == 'a':
            href = attrs.get('href') or ''
            if href.startswith('/music/'):
                href = 'https://www.tiktok.com' + href
            if allowed_url(href) and SOUND_PATH.fullmatch(urlsplit(href).path):
                self.sound_links.append(href)

    def handle_data(self, data):
        if self.script:
            self.chunks.append(data)

    def handle_endtag(self, tag):
        if tag == 'script' and self.script:
            try:
                self.documents.append(json.loads(''.join(self.chunks)))
            except ValueError:
                pass
            self.script = None


def object_tree(value):
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from object_tree(item)
    elif isinstance(value, list):
        for item in value:
            yield from object_tree(item)


def playable_url(item):
    value = item.get('playUrl') or item.get('play_url')
    if isinstance(value, dict):
        value = value.get('urlList', value.get('url_list', []))
    if isinstance(value, list):
        return next((url for url in value if allowed_url(url, media=True)), None)
    return value if allowed_url(value, media=True) else None


def sound_info(html, resolved_url):
    page = TikTokPage()
    page.feed(html)
    url = urlsplit(resolved_url)
    sound_match = SOUND_PATH.fullmatch(url.path)
    post_match = POST_PATH.fullmatch(url.path)
    requested = sound_match[1] if sound_match else None
    candidates = []
    if requested:
        candidates = [item for document in page.documents for item in object_tree(document)
                      if str(item.get('id', item.get('musicId', ''))) == requested]
    elif post_match:
        for document in page.documents:
            for item in object_tree(document):
                if str(item.get('id', '')) != post_match[2] or not isinstance(item.get('music'), dict):
                    continue
                candidates.append(item['music'])
    for music in sorted(candidates, key=lambda item: not bool(playable_url(item))):
        ident = str(music.get('id') or music.get('musicId') or '')
        if not re.fullmatch(r'\d{12,25}', ident):
            continue
        title = music.get('title') or f'TikTok sound {ident}'
        author = music.get('authorName') or music.get('author') or ''
        canonical = url.path.rstrip('/') if sound_match else next(
            (urlsplit(link).path.rstrip('/') for link in page.sound_links if SOUND_PATH.fullmatch(urlsplit(link).path)[1] == ident),
            '/music/' + quote(re.sub(r'\s+', '-', str(title).strip()), safe='-') + '-' + ident,
        )
        return {'sound_id': ident, 'sound_url': 'https://www.tiktok.com' + canonical,
                'title': str(title)[:200], 'artist': str(author)[:200],
                'media': playable_url(music)}
    if requested:
        return {'sound_id': requested, 'sound_url': 'https://www.tiktok.com' + url.path.rstrip('/'),
                'title': f'TikTok sound {requested}', 'artist': '', 'media': None}
    raise ValueError('TikTok did not expose this post’s original sound. Open its sound page and paste that link instead.')


def read_page(url):
    with fetch(url) as response:
        html = response.read(MAX_PAGE + 1)
        if len(html) > MAX_PAGE:
            raise ValueError('TikTok returned an unusually large page. Try its sound link directly.')
        return sound_info(html.decode('utf-8', errors='replace'), response.geturl()), response.geturl()


def download_sound(url, destination, check, report):
    with fetch(url, media=True) as response, destination.open('wb') as output:
        length = response.headers.get('Content-Length', '')
        total = int(length) if length.isdecimal() and int(length) > 0 else 0
        if total > MAX_AUDIO:
            raise ValueError('The TikTok audio exceeds the import size limit.')
        size = 0
        while True:
            check()
            block = response.read(128 * 1024)
            if not block:
                break
            size += len(block)
            if size > MAX_AUDIO:
                raise ValueError('The TikTok audio exceeds the import size limit.')
            output.write(block)
            report(stage='Downloading original sound', percent=min(100, size * 100 / total) if total else None)
        if not size:
            raise ValueError('TikTok returned an empty audio file.')


def import_sound(library, url, slot, check, report):
    report(stage='Resolving TikTok sound', percent=None)
    info, resolved = read_page(url)
    check()
    folder = library.root / 'tiktok-media'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (info['sound_id'] + '.m4a')
    if target.is_file():
        return library.add(target, tiktok=info)
    if not allowed_url(info['media'], media=True) and not SOUND_PATH.fullmatch(urlsplit(resolved).path):
        original, _ = read_page(info['sound_url'])
        if original['sound_id'] == info['sound_id']:
            info = original
    if not allowed_url(info['media'], media=True):
        raise ValueError('TikTok does not make this sound file publicly downloadable. Try a public TikTok video that uses the sound, or import a local audio file.')
    with tempfile.TemporaryDirectory(prefix='.tiktok-', dir=folder) as temp:
        source = Path(temp) / 'download'
        result = Path(temp) / 'audio.m4a'
        download_sound(info['media'], source, check, report)
        report(stage='Waiting for audio processing slot', percent=None)
        with processing_slot(slot, priority='audio', check=check):
            if target.is_file():
                return library.add(target, tiktok=info)
            report(stage='Preparing compact audio', percent=None)
            with subprocess.Popen(['ffmpeg', '-v', 'error', '-nostdin', '-i', str(source),
                                  '-map', '0:a:0', '-vn', '-c:a', 'aac', '-b:a', '128k',
                                  '-movflags', '+faststart', str(result)], stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL) as proc:
                try:
                    while proc.poll() is None:
                        check()
                        try:
                            proc.wait(timeout=.2)
                        except subprocess.TimeoutExpired:
                            continue
                finally:
                    if proc.poll() is None:
                        proc.kill()
                if proc.returncode:
                    raise ValueError('The downloaded TikTok file did not contain usable audio.')
            check()
            result.replace(target)
            try:
                return library.add(target, tiktok=info)
            except Exception:
                target.unlink(missing_ok=True)
                raise
