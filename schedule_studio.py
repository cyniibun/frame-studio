"""Local TikTok Studio adapter. Successful sends are verified against the Posts list."""
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import re
from time import monotonic
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


EASTERN = ZoneInfo('America/New_York')
ORIGIN = 'https://www.tiktok.com'
import frame_config

ACCOUNT = frame_config.TIKTOK_ACCOUNT
UPLOAD = ORIGIN + '/tiktokstudio/upload'
POSTS = ORIGIN + '/tiktokstudio/content'
ACCOUNT_BUTTON = 'button[data-tt="Header_NewHeader_Clickable"][aria-haspopup="dialog"]'
POST_COLUMNS = '[data-tt="components_PostInfoCell_FlexColumn"]'
POST_LINK = 'a[data-tt="components_PostInfoCell_a"]'
MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July',
          'August', 'September', 'October', 'November', 'December')
POST_DATE = re.compile(
    r'([A-Za-z]{3}) (\d{1,2})(?:, (\d{4}))?, (\d{1,2}):(\d\d) (AM|PM)'
    r'(?: \(GMT([+-]\d{1,2})\) New York)?'
)
POST_PATH = re.compile(r'/@([^/]+)/video/(\d{16,22})/?')
FAILED = re.compile(r'Failed to publish|Re-upload your video', re.IGNORECASE)
CLOCK = re.compile(r'\b(?:GMT|UTC)\s*([+-]\s*\d{1,2})(?:\s*:\s*00)?\b')


class StudioError(ValueError):
    """Studio stopped before Frame attempted final submission."""


class AmbiguousSubmission(StudioError):
    """Studio may have accepted the submission. Reconcile before retrying."""


def normalized(text):
    return ' '.join(text.split())


def eastern_slot(slot):
    try:
        value = datetime.fromisoformat(slot) if isinstance(slot, str) else slot
        if not isinstance(value, datetime) or value.utcoffset() is None:
            raise ValueError
        if value.second or value.microsecond:
            raise ValueError
        return value.astimezone(EASTERN)
    except (TypeError, ValueError) as error:
        raise StudioError('Choose an exact Eastern time for this upload.') from error


def enforce_cutoff(when, now=None):
    now = now or datetime.now(timezone.utc)
    if when.astimezone(timezone.utc) <= now + timedelta(hours=3):
        raise StudioError('This slot is closed. Choose an upload time more than three hours away.')


def parse_post_date(label, now=None, timezone_verified=False):
    """Studio omits the year from upcoming slots in the Posts table."""
    match = POST_DATE.fullmatch(normalized(label))
    if not match:
        raise StudioError('Studio showed a scheduled time Frame could not verify.')
    month, day, year, hour, minute, period, offset = match.groups()
    now = (now or datetime.now(timezone.utc)).astimezone(EASTERN)
    try:
        month = [m[:3] for m in MONTHS].index(month) + 1
        hour = int(hour)
        if not 1 <= hour <= 12:
            raise ValueError
        hour = (hour % 12) + (12 if period == 'PM' else 0)
        year_value = int(year) if year else now.year
        when = datetime(year_value, month, int(day), hour, int(minute), tzinfo=EASTERN)
        # Year rollovers can only occur for upcoming slots, not recent past slots.
        if not year and when < now - timedelta(days=30):
            when = when.replace(year=year_value + 1)
        if offset is None:
            if not timezone_verified or when.utcoffset()!=when.replace(fold=1).utcoffset():
                raise ValueError
        else:
            candidates = (when, when.replace(fold=1))
            when = next(value for value in candidates if value.utcoffset() == timedelta(hours=int(offset)))
    except (ValueError, StopIteration) as error:
        raise StudioError('Studio’s scheduled time does not match Eastern time.') from error
    return when


def parse_scheduled_rows(rows, now=None, timezone_verified=False):
    posts = {}
    for row in rows:
        captions = row.get('label', '').splitlines()
        # Published rows use a creation date. A GMT label denotes a scheduled row.
        times = [s for s in captions if re.search(r'\(GMT[+-]\d', s)]
        if row.get('scheduled'):
            times = [row.get('scheduled_time', '')]
        elif not times:
            continue
        if len(times) != 1:
            raise StudioError('Studio returned an ambiguous scheduled post row.')
        url = urlsplit(row.get('url', ''))
        match = POST_PATH.fullmatch(url.path)
        if url.scheme != 'https' or url.netloc != 'www.tiktok.com' or not match or match[1] != ACCOUNT:
            raise StudioError('Studio returned a scheduled post for an unverified account.')
        post = {'slot': parse_post_date(times[0], now, timezone_verified).isoformat(), 'post_id': match[2],
                'caption': row.get('caption', '').strip(), 'url': ORIGIN + url.path.rstrip('/')}
        posts[post['post_id']] = post
    return list(posts.values())


def date_button(when):
    day = when.day
    suffix = 'th' if 11 <= day % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(day % 10, 'th')
    weekday = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')[when.weekday()]
    return f'{weekday}, {MONTHS[when.month - 1]} {day}{suffix}, {when.year}'


def clip_seconds(label):
    """Studio's editor labels clips as mm:ss:ff at 30 fps."""
    match = re.fullmatch(r'(\d{2}):(\d{2}):(\d{2})', (label or '').strip())
    return int(match[1]) * 60 + int(match[2]) + int(match[3]) / 30 if match else None


def content_eligible(text):
    text = normalized(text)
    return bool(re.search(r'\bNo issues(?: found| detected)?\b', text, re.IGNORECASE)) and not bool(
        re.search(r'\b(?:Checking in progress|Checks in progress|Checking your video)\b', text, re.IGNORECASE)
    )


class Studio:
    def __init__(self, profile):
        self.profile = Path(profile)
        self.driver = self.context = None
        self.posts_page = None
        self.last_posts = None
        self.last_raw = []
        self.on_event = lambda stage, **details: None

    def __enter__(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as error:
            raise StudioError('Install the Frame Studio browser dependencies before connecting TikTok.') from error
        try:
            self.profile.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.driver = sync_playwright().start()
            self.context = self.driver.chromium.launch_persistent_context(
                str(self.profile), headless=False, timezone_id='America/New_York',
                locale='en-US', viewport={'width': 1460, 'height': 960},
            )
            self.context.set_default_timeout(12000)
            self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        except Exception as error:
            self.__exit__(None, None, None)
            raise StudioError('Frame could not open its Studio browser. Install Chromium and close any other Frame Studio window.') from error
        return self

    def __exit__(self, exc_type, exc, trace):
        if self.context is not None:
            with suppress(Exception):
                self.context.close()
        if self.driver is not None:
            with suppress(Exception):
                self.driver.stop()

    def _verify_account(self, page):
        url = urlsplit(page.url)
        if url.scheme != 'https' or url.netloc != 'www.tiktok.com' or not url.path.startswith('/tiktokstudio/'):
            raise StudioError(f'Sign in to @{ACCOUNT} in the dedicated Frame Studio browser.')
        menu = page.locator(ACCOUNT_BUTTON)
        try:
            menu.wait_for(state='visible', timeout=12000)
            if menu.get_attribute('aria-expanded') != 'true':
                menu.click()
            profile = page.get_by_role('link', name='Profile', exact=True)
            profile.wait_for(state='visible', timeout=6000)
            address = urlsplit(profile.get_attribute('href') or '')
        except Exception as error:
            raise StudioError('Frame could not verify the signed-in Studio account. Open Studio sign-in and check for prompts.') from error
        if address.scheme != 'https' or address.netloc != 'www.tiktok.com' or address.path.rstrip('/') != '/@' + ACCOUNT:
            raise StudioError(f'Frame Studio is signed in to a different account. Switch to @{ACCOUNT}.')
        try:
            menu.click()
            profile.wait_for(state='hidden', timeout=6000)
        except Exception as error:
            raise StudioError('Studio’s account menu stayed open after verification. Close it and retry.') from error

    def event(self, stage, **details):
        self.on_event(stage, url=getattr(self.page, 'url', ''), **details)

    def _read_posts(self, page):
        self.event('Checking scheduled posts')
        page.goto(POSTS, wait_until='domcontentloaded')
        self._verify_account(page)
        timezone_verified = page.evaluate("Intl.DateTimeFormat().resolvedOptions().timeZone") == 'America/New_York'
        page.get_by_role('button', name='Posts (Created on)', exact=True).wait_for(state='visible')
        rows = page.locator(POST_COLUMNS).filter(has=page.locator(POST_LINK))
        empty = page.get_by_text(re.compile(r'^(?:No posts yet|No posts|No results)$', re.IGNORECASE))
        deadline = monotonic() + 12
        while not rows.first.is_visible() and not empty.first.is_visible():
            if monotonic() >= deadline:
                raise StudioError('Studio’s Posts list did not load.')
            page.wait_for_timeout(250)
        observed = {}
        seen = 0
        for _ in range(40):
            entries = rows.evaluate_all(
                """(columns, linkSelector) => columns.map(column => {
                  const link = column.querySelector(linkSelector);
                  const scheduled = Boolean(column.querySelector('[data-icon="Alarm"]'));
                  const badge = column.querySelector('[data-tt="components_PublishStageLabel_FlexCenter"]');
                  return {url: link.href, caption: link.innerText, label: column.innerText,
                    scheduled, scheduled_time: scheduled ? badge?.innerText : null};
                })""", POST_LINK,
            )
            observed.update((entry['url'], entry) for entry in entries)
            more = page.get_by_role('button', name=re.compile(r'^(?:Next|Next page|Load more|Show more)$', re.IGNORECASE))
            if more.count() == 1 and more.is_visible() and more.is_enabled():
                old = tuple(entry['url'] for entry in entries)
                more.click()
                page.wait_for_function(
                    """([selector, urls]) => {
                      const current = [...document.querySelectorAll(selector)].map(link => link.href);
                      return current.length > 0 && JSON.stringify(current) !== JSON.stringify(urls);
                    }""", arg=[POST_LINK, old], timeout=12000,
                )
                continue
            if more.count() > 1:
                raise StudioError('Frame could not establish the complete Studio post list.')
            # Studio also loads further rows as the list scrolls; keep scrolling until no new rows appear.
            if entries and len(observed) > seen:
                seen = len(observed)
                rows.last.scroll_into_view_if_needed()
                page.mouse.wheel(0, 4000)
                page.wait_for_timeout(1500)
                continue
            self.last_raw = list(observed.values())
            with suppress(Exception):
                # Keep the raw rows so rows Frame skips (for example, still processing) can be inspected.
                self.profile.parent.joinpath('studio-posts-last.json').write_text(
                    json.dumps(list(observed.values()), ensure_ascii=False, indent=1))
            return parse_scheduled_rows(observed.values(), timezone_verified=timezone_verified)
        raise StudioError('The Studio post list was larger than Frame could verify in one run.')

    def list_scheduled(self):
        if self.posts_page is None or self.posts_page.is_closed():
            self.posts_page = self.context.new_page()
        # Foreground the upload tab before navigating the reusable verification tab.
        self.page.bring_to_front()
        try:
            self.last_posts = self._read_posts(self.posts_page)
            return self.last_posts
        except StudioError:
            raise
        except Exception as error:
            raise StudioError('Frame could not verify Studio’s scheduled posts. Check the Posts page before retrying.') from error
        finally:
            self.page.bring_to_front()

    def failed_rows(self, caption, prior):
        """New posts with this exact caption that Studio marks as failed to publish."""
        rows = []
        for row in self.last_raw:
            match = POST_PATH.search(row.get('url', ''))
            if not match or match[2] in prior or normalized(row.get('caption', '')) != normalized(caption):
                continue
            if FAILED.search(row.get('label', '')):
                rows.append(match[2])
        return rows

    def retry_failed(self, post_id):
        """Press Studio's own Retry on one failed post (the manual fix, done once per send)."""
        page = self.posts_page
        column = page.locator(POST_COLUMNS).filter(has=page.locator(f'a[href*="/video/{post_id}"]'))
        if column.count() != 1:
            raise StudioError('Frame could not find the failed post in Studio to retry it.')
        button = column.get_by_text('Retry', exact=True)
        if button.count() != 1:
            raise StudioError('Studio showed no Retry control for the failed post.')
        self.event('Pressing Retry on failed post', post_id=post_id)
        button.click()
        page.wait_for_timeout(3000)
        self.event('Retry pressed', post_id=post_id)

    def return_to_upload(self):
        self.event('Returning to Upload')
        self.page.goto(UPLOAD, wait_until='domcontentloaded')
        self._verify_account(self.page)
        self.page.get_by_role('button', name='Select video', exact=True).wait_for(state='visible')
        self.event('Ready for next export')


    def _dialog(self):
        dialogs = self.page.locator('[role="dialog"]:visible, dialog[open]:visible')
        if not dialogs.count():
            return
        known = self.page.get_by_role('dialog', name='Continue to post?', exact=True)
        if dialogs.count() == 1 and known.is_visible() and known.get_by_role('button', name='Cancel', exact=True).is_visible():
            known.get_by_role('button', name='Cancel', exact=True).click()
            return
        raise StudioError('TikTok Studio is showing a prompt that needs your attention. Check the browser and retry.')

    def _dismiss_tutorial(self, page):
        portal = page.locator('#react-joyride-portal')
        overlay = portal.locator('[data-test-id="overlay"]:visible')
        if not overlay.count():
            return
        dismiss = portal.locator('button[data-action="skip"]:visible, button[data-action="close"]:visible').first
        if not dismiss.count():
            raise StudioError('Close the Studio tutorial in the open browser, then retry.')
        dismiss.click()
        overlay.wait_for(state='hidden', timeout=6000)

    def _write_caption(self, caption):
        page = self.page
        self._dismiss_tutorial(page)
        field = page.locator('[contenteditable=true]')
        field.click()
        field.press('ControlOrMeta+A')
        page.keyboard.insert_text(caption)
        field.press('Escape')
        field.press('Tab')
        self._dismiss_tutorial(page)
        if normalized(field.inner_text()) != normalized(caption):
            raise StudioError('Studio changed the caption during entry. Review it in the open browser.')

    def wait_for_review(self, stop):
        try:
            self.page.bring_to_front()
            while not stop.is_set() and not self.page.is_closed():
                self.page.wait_for_timeout(500)
        except Exception:
            return

    def _apply_sound(self, sound):
        page = self.page
        title = str(sound.get('title', '')).strip()
        creator = str(sound.get('creator', '')).strip().lstrip('@')
        if not title or not creator or not sound.get('url'):
            raise StudioError('The TikTok sound needs its title, creator, and source link.')
        offset = float(sound.get('offset') or 0)
        if offset < 0:
            raise StudioError('The sound section starts before the song. Fix the section in Frame.')
        self._dismiss_tutorial(page)
        page.get_by_role('button', name='Sounds', exact=True).click()
        page.get_by_role('tab', name='Favorites', exact=True).click()
        rows = page.locator('.MusicPanelMusicItem__container')
        match = rows.filter(has=page.get_by_text(title, exact=True)).filter(has_text=creator)
        self._find_favorite(rows, match)
        if match.count() != 1:
            raise StudioError('Several Favorites sounds match. Select the exact sound in Studio.')
        text = normalized(match.inner_text())
        length = re.search(r'(\d+):(\d{2})', text)
        expected_length = sound.get('duration')
        if expected_length and (not length or abs(int(length[1]) * 60 + int(length[2]) - expected_length) > 1):
            raise StudioError('The Favorites sound duration does not match the linked audio.')
        clips = page.locator('.AudioClip__root')
        if not clips.count():
            match.get_by_role('button').click()
        clips.filter(has_text=title).wait_for(state='visible', timeout=30000)
        aligned = self._align_sound(offset, sound.get('duration')) if offset else None
        fitted = self._fit_video_to_sound()
        if fitted:
            aligned = {**(aligned or {}), 'video_trimmed': fitted}
        self._verify_sound_tracks(title, set_volumes=True)
        page.get_by_role('button', name='Save', exact=True).click()
        page.locator('.VideoClip__root').wait_for(state='hidden', timeout=30000)
        page.get_by_role('button', name='Edit', exact=True).click()
        self._verify_sound_tracks(title)
        page.locator('.VideoClip__root').click()
        with suppress(Exception):
            page.screenshot(path=str(self.profile.parent / 'studio-sound-verified.jpg'))
        page.get_by_role('button', name='Save', exact=True).click()
        page.locator('.VideoClip__root').wait_for(state='hidden', timeout=30000)
        return dict(sound, verified=True, original_muted=True, **({'aligned': aligned} if aligned else {}))

    def _find_favorite(self, rows, match):
        """Favorites lists load as they scroll; scroll until the sound appears."""
        page = self.page
        deadline = monotonic() + 30
        while monotonic() < deadline:
            if match.count() and match.first.is_visible():
                return
            if rows.count():
                rows.last.scroll_into_view_if_needed()
            page.wait_for_timeout(700)
        raise StudioError('The linked sound is not in Studio Favorites. Add it to Favorites in TikTok first.')

    def _clip(self, kind):
        root = self.page.locator('.BaseClip__root').filter(has=self.page.locator(f'.{kind}Clip__root')).first
        geometry = root.evaluate("""e => {const m = /translate3d\\(([-\\d.]+)px/.exec(e.style.transform);
            return {x: m ? parseFloat(m[1]) : null, w: parseFloat(e.style.width),
                    label: e.querySelector('[class*=hoverText]')?.innerText || ''}}""")
        return root, geometry

    def _drag(self, target, dx, handle=False):
        page = self.page
        box = target.bounding_box()
        if not box:
            raise StudioError('Studio’s sound timeline is not visible.')
        y = box['y'] + box['height'] / 2
        x = box['x'] + box['width'] / 2
        if handle:
            # The trim handle sits under the clip layer except at its own edge pixels.
            hits = page.evaluate("""([x0, w, y]) => { const out = [];
                for (let x = Math.floor(x0); x <= x0 + w; x++) {
                  const e = document.elementFromPoint(x, y);
                  if (e && (e.closest('[data-mov-timeline-el-type$="trim-handler"]'))) out.push(x); }
                return out; }""", [box['x'], box['width'], y])
            if not hits:
                raise StudioError('Frame could not reach the sound’s trim handle in Studio.')
            x = sum(hits) / len(hits)
        page.mouse.move(x, y)
        page.mouse.down()
        steps = max(10, int(abs(dx) / 8))
        for step in range(1, steps + 1):
            page.mouse.move(x + dx * step / steps, y)
            page.wait_for_timeout(15)
        page.mouse.up()
        page.wait_for_timeout(600)

    def _fit_video_to_sound(self, limit=1.0):
        """TikTok's copy of a sound can be slightly shorter than Frame's audio file.
        Trim up to `limit` seconds off the video's end so the post ends with the music."""
        page = self.page
        video_root, video = self._clip('Video')
        _, audio = self._clip('Audio')
        seconds = clip_seconds(video['label'])
        if not seconds or not video['w']:
            raise StudioError('Frame could not read the video length in Studio’s editor.')
        pps = video['w'] / seconds
        gap = (video['w'] - ((audio['x'] or 0) + audio['w'])) / pps
        if gap <= 2 / 30:
            return None
        if gap > limit:
            raise StudioError(f'The TikTok sound is {gap:.2f}s shorter than the video. Shorten the edit in Frame.')
        video_root.click()
        page.wait_for_timeout(300)
        self._drag(video_root.locator('.BaseClip__rightTrimHandler'), -gap * pps, handle=True)
        _, trimmed = self._clip('Video')
        _, audio = self._clip('Audio')
        if abs(trimmed['w'] - ((audio['x'] or 0) + audio['w'])) > 1.5 * pps / 30:
            raise StudioError('Studio did not trim the video to the end of the sound.')
        cut = round((video['w'] - trimmed['w']) / pps, 3)
        # Studio redraws the trimmed video; let it settle before volumes are set.
        page.wait_for_timeout(2500)
        self.event('Video end trimmed to sound', seconds=cut)
        return cut

    def _align_sound(self, offset, song_seconds=None):
        """Start the added sound `offset` seconds into the song, at 0:00 of the video, ending with the video.

        Studio caps a new sound at the video length, so: zoom out until song + offset fit on screen,
        stretch the sound's right edge by `offset`, trim its left edge by `offset`, slide it to 0:00."""
        page = self.page
        _, video = self._clip('Video')
        seconds = clip_seconds(video['label'])
        if not seconds or not video['w']:
            raise StudioError('Frame could not read the video length in Studio’s editor.')
        if song_seconds and song_seconds - offset < seconds - 2 / 30:
            raise StudioError('The sound is too short to cover the video from the chosen section start.')
        root, _ = self._clip('Audio')
        root.click()
        slider = page.locator('.ZoomControl__slider').first.bounding_box()
        if not slider:
            raise StudioError('Frame could not find Studio’s timeline zoom.')
        for _ in range(15):
            _, video = self._clip('Video')
            if video['w'] / seconds * (offset + seconds) < 1000:
                break
            page.mouse.click(slider['x'] - 18, slider['y'] + slider['height'] / 2)  # zoom out
            page.wait_for_timeout(300)
        else:
            raise StudioError('Studio’s timeline could not zoom out far enough to align the sound.')
        pps = video['w'] / seconds
        frame = pps / 30
        root, start = self._clip('Audio')
        # Park the playhead past the clips so it does not cover a trim handle.
        page.mouse.click(root.bounding_box()['x'] + (offset + seconds) * pps + 40, root.bounding_box()['y'] - 105)
        page.wait_for_timeout(400)
        self._drag(root.locator('.BaseClip__rightTrimHandler'), offset * pps, handle=True)
        root, longer = self._clip('Audio')
        if abs((longer['w'] - start['w']) - offset * pps) > 1.5 * frame:
            raise StudioError('Studio did not extend the sound far enough to reach the section start.')
        self._drag(root.locator('.BaseClip__leftTrimHandler'), offset * pps, handle=True)
        root, trimmed = self._clip('Audio')
        error = (longer['w'] - trimmed['w']) - offset * pps
        if abs(error) > 1.5 * frame:
            self._drag(root.locator('.BaseClip__leftTrimHandler'), -error, handle=True)
            root, trimmed = self._clip('Audio')
        cut = (longer['w'] - trimmed['w']) / pps
        if abs(cut - offset) > 1.5 / 30:
            raise StudioError(f'Studio trimmed {cut:.2f}s from the sound instead of {offset:.2f}s.')
        if trimmed['x']:
            self._drag(root.locator('.AudioClip__titleContainer'), -trimmed['x'])
        root, final = self._clip('Audio')
        if abs(final['x'] or 0) > 1 or abs(final['w'] - video['w']) > 1.5 * frame:
            raise StudioError('Studio did not place the aligned sound over the whole video.')
        result = {'offset': round(cut, 3), 'length': round(final['w'] / pps, 3)}
        self.event('Sound aligned', **result)
        return result

    def _use_original_audio(self):
        from playwright.sync_api import expect
        page = self.page
        page.get_by_role('button', name='Edit', exact=True).click()
        video = page.locator('.VideoClip__root')
        video.wait_for(state='visible', timeout=20000)
        audio = page.locator('.AudioClip__root')
        # A resumed upload can retain the sound from a previous test.
        for _ in range(audio.count()):
            audio.first.click()
            page.keyboard.press('Backspace')
        expect(audio).to_have_count(0, timeout=5000)
        if video.count() != 1:
            raise StudioError('Studio did not retain exactly one original video.')
        video.click()
        page.locator('.BaseClip__content--isSelected-true').filter(has=video).wait_for(state='visible')
        volume = page.get_by_role('textbox', name='dB', exact=True)
        volume.fill('0')
        volume.press('Enter')
        volume.press('Tab')
        expect(volume).to_have_value('0', timeout=5000)
        page.get_by_role('button', name='Save', exact=True).click()
        video.wait_for(state='hidden', timeout=30000)
        page.get_by_role('button', name='Edit', exact=True).click()
        video.wait_for(state='visible', timeout=20000)
        expect(audio).to_have_count(0, timeout=5000)
        video.click()
        page.locator('.BaseClip__content--isSelected-true').filter(has=video).wait_for(state='visible')
        expect(volume).to_have_value('0', timeout=5000)
        page.get_by_role('button', name='Save', exact=True).click()
        video.wait_for(state='hidden', timeout=30000)

    def _set_volume(self, volume, value, shown):
        """Studio can redraw a clip after an edit and drop a just-typed volume; set it until it holds."""
        for _ in range(4):
            volume.fill(value)
            volume.press('Enter')
            volume.press('Tab')
            self.page.wait_for_timeout(1200)
            if volume.input_value() == shown:
                return
        raise StudioError('Studio did not keep the requested track volume.')

    def _verify_sound_tracks(self, title, set_volumes=False):
        from playwright.sync_api import expect
        page = self.page
        video = page.locator('.VideoClip__root')
        audio = page.locator('.AudioClip__root')
        video.wait_for(state='visible', timeout=20000)
        with suppress(Exception):
            controls = page.locator('.Timeline__viewport button').evaluate_all('es => es.map(e => ({label:e.getAttribute("aria-label"), title:e.title, pressed:e.getAttribute("aria-pressed"), icons:[...e.querySelectorAll("[data-icon]")].map(x => x.getAttribute("data-icon")), html:e.outerHTML.slice(0,1800)}))')
            self.profile.parent.joinpath('studio-track-controls.json').write_text(json.dumps(controls))
        if video.count() != 1 or audio.count() != 1 or title not in audio.inner_text():
            raise StudioError('Studio did not retain exactly one video and the requested sound.')
        video.click()
        page.locator('.BaseClip__content--isSelected-true').filter(has=video).wait_for(state='visible')
        volume = page.get_by_role('textbox', name='dB', exact=True)
        if set_volumes:
            self._set_volume(volume, '-60', '-∞')
        if volume.input_value() != '-∞':
            raise StudioError('The original video is still audible in Studio.')
        audio.click()
        page.locator('.BaseClip__content--isSelected-true').filter(has=audio).wait_for(state='visible')
        if set_volumes:
            self._set_volume(volume, '0', '0')
        if volume.input_value() != '0':
            raise StudioError('The added sound volume could not be verified.')
        video_time = re.search(r'\d{2}:\d{2}:\d{2}', video.text_content() or '')
        audio_time = re.search(r'\d{2}:\d{2}:\d{2}', audio.text_content() or '')
        # Pixel-precise trims can land a frame apart; allow two frames, no more.
        if not video_time or not audio_time or abs(clip_seconds(video_time[0]) - clip_seconds(audio_time[0])) > 2 / 30 + 1e-6:
            raise StudioError('The added sound does not cover the full video duration.')

    def _pick_slot(self, when):
        page = self.page
        schedule = page.get_by_role('radio', name='Schedule', exact=True)
        self._dismiss_tutorial(page)
        schedule.locator('..').click()
        if not schedule.is_checked():
            raise StudioError('Studio did not select scheduled posting. Review the open browser.')
        self._dialog()
        date = page.get_by_role('combobox', name='Select date', exact=True)
        time = page.get_by_role('combobox', name='Select time', exact=True)
        date.click()
        target = page.get_by_role('button', name=date_button(when), exact=True)
        if not target.is_visible():
            following = page.get_by_role('button', name='Next month', exact=True)
            if following.count() == 1 and following.is_visible() and following.is_enabled():
                following.click()
        target.click()
        time.click()
        page.get_by_role('option', name=f'Hours {when.hour:02}', exact=True).click()
        page.locator(f'[role="option"][aria-label="Hours {when.hour:02}"][aria-selected="true"]').wait_for(state='visible')
        page.get_by_role('option', name=f'Minutes {when.minute:02}', exact=True).click()
        page.locator(f'[role="option"][aria-label="Minutes {when.minute:02}"][aria-selected="true"]').wait_for(state='visible')
        page.get_by_text('Who can see this post', exact=True).click()
        page.get_by_role('group', name='Time selection', exact=True).wait_for(state='hidden', timeout=6000)

    def _slot_values(self):
        def value(name):
            return normalized(self.page.get_by_role('combobox', name=name, exact=True).evaluate(
                "(field) => field.value || field.querySelector('input')?.value || field.innerText || field.getAttribute('aria-valuetext') || ''"
            ))
        return {'date': value('Select date'), 'time': value('Select time')}

    @staticmethod
    def _slot_matches(when, shown):
        month = MONTHS[when.month - 1]
        date_values = {f'{month[:3]} {when.day}, {when.year}', f'{month} {when.day}, {when.year}',
                       when.strftime('%Y-%m-%d'), f'{when.month}/{when.day}/{when.year}'}
        return shown['date'] in date_values, shown['time'] == when.strftime('%H:%M')

    def _confirm_slot(self, when):
        """Studio can move the scheduled time after the editor saves. Re-select it before verification."""
        shown = self._slot_values()
        self.event('Checking scheduled time', shown=shown)
        if all(self._slot_matches(when, shown)):
            return
        self.event('Re-selecting scheduled time', shown=shown)
        self._pick_slot(when)
        self.event('Scheduled time re-selected', shown=self._slot_values())

    def _verify_form(self, when, caption):
        page = self.page
        self._dialog()
        if not page.get_by_role('radio', name='Schedule', exact=True).is_checked():
            raise StudioError('Studio is not in scheduled mode.')
        actual_caption = page.locator('[contenteditable=true]').inner_text()
        date_ok, time_ok = self._slot_matches(when, self._slot_values())
        page_text = self._form_status()
        clocks = [re.sub(r'\s+', '', offset) for offset in CLOCK.findall(page_text.replace('−', '-'))]
        offset_hours = int(when.utcoffset().total_seconds() // 3600)
        zone_ok = bool(clocks) and all(int(offset) == offset_hours for offset in clocks)
        if not clocks:
            local = page.evaluate('(stamp) => ({zone: Intl.DateTimeFormat().resolvedOptions().timeZone, offset: -new Date(stamp).getTimezoneOffset() / 60})', when.isoformat())
            zone_ok = local.get('zone') == 'America/New_York' and local.get('offset') == offset_hours
        if normalized(actual_caption) != normalized(caption) or not date_ok or not time_ok or not zone_ok:
            raise StudioError(f'Studio verification mismatch: caption={normalized(actual_caption) == normalized(caption)}, date={date_ok}, time={time_ok}, timezone={zone_ok}.')
        if not content_eligible(page_text):
            raise StudioError('Studio has not cleared its content checks.')
        submit = page.get_by_role('button', name='Schedule', exact=True)
        if not submit.is_visible() or not submit.is_enabled() or submit.get_attribute('aria-disabled') == 'true':
            raise StudioError('Studio’s Schedule button is not ready.')
        return submit

    def _form_status(self):
        return normalized(self.page.locator('body').evaluate(
            '''body => {
              const caption = body.querySelector('[contenteditable=true]');
              if (!caption) return body.innerText;
              const text = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
              const values = [];
              while (text.nextNode()) {
                const node = text.currentNode;
                if (!caption.contains(node) && node.parentElement?.getClientRects().length &&
                    !node.parentElement.closest('script, style, [hidden]')) values.push(node.textContent);
              }
              return values.join(' ');
            }'''
        ))

    def _prepare(self, path, caption, when):
        page = self.page
        page.goto(UPLOAD, wait_until='domcontentloaded')
        self._verify_account(page)
        self._dialog()
        self.event('Uploading selected export', filename=path.name)
        # Every new/retried pre-submission item selects its file; never resume a browser draft by banner alone.
        select = page.get_by_role('button', name='Select video', exact=True)
        select.wait_for(state='visible', timeout=15000)
        with page.expect_file_chooser() as chooser:
            select.click()
        chooser.value.set_files(str(path))
        self._dialog()
        page.get_by_text(path.name, exact=True).wait_for(state='visible', timeout=30000)
        self.event('Selected export loaded', filename=path.name)
        self._write_caption(caption)
        self._pick_slot(when)
        self.event('Scheduled time selected', shown=self._slot_values())
        self.event('Waiting for upload checks')
        deadline = monotonic() + 180
        while monotonic() < deadline:
            self._dialog()
            if content_eligible(self._form_status()):
                return
            page.wait_for_timeout(3000)
        raise StudioError('Studio’s content checks did not clear in time. Check the upload in Studio.')

    def submit(self, path, caption, slot, dry_run=False, sound=None, original_audio=False):
        path = Path(path)
        when = eastern_slot(slot)
        enforce_cutoff(when)
        if path.suffix.lower() == '.jpg':
            raise StudioError('Image posts go through Send to phone.')
        if path.suffix.lower() != '.mp4' or not path.is_file() or not caption.strip():
            raise StudioError('Choose an available Frame MP4 export and a caption.')
        before = self.last_posts if self.last_posts is not None else self.list_scheduled()
        if any(eastern_slot(post['slot']) == when for post in before):
            raise StudioError('This slot is already occupied in Studio.')
        try:
            self._prepare(path, caption.strip(), when)
            if original_audio:
                self.event('Saving original video audio')
                self._use_original_audio()
            if sound and not original_audio:
                self.event('Saving Favorites sound', sound=sound['title'])
            applied_sound = self._apply_sound(sound) if sound and not original_audio else None
            self._confirm_slot(when)
            self.event('Editor saved; checking slot')
            current = self.list_scheduled()
            if any(eastern_slot(post['slot']) == when for post in current):
                raise StudioError('This slot became occupied while the video uploaded.')
            self._verify_account(self.page)
            enforce_cutoff(when)
            self.page.bring_to_front()
            schedule = self._verify_form(when, caption)
        except Exception as error:
            import traceback
            with suppress(Exception):
                self.profile.parent.joinpath('studio-last-error.txt').write_text(traceback.format_exc())
                self.page.screenshot(path=str(self.profile.parent / 'studio-last-error.jpg'))
            if isinstance(error, StudioError):
                raise
            detail = str(error).split('Call log:')[-1].strip().replace('\n', ' ')[:160]
            raise StudioError('Studio control verification failed. ' + detail) from error
        if dry_run:
            self.event('Upload staged; not scheduled')
            return {'slot': when.isoformat(), 'post_id': None, 'caption': caption, 'url': None,
                    'state': 'dry_run', 'sound': applied_sound}
        try:
            self.event('Submitting to TikTok')
            schedule.click()
            self.event('Waiting for TikTok confirmation')
            # Let Studio finish its own processing before checking the separate Posts tab.
            self.page.wait_for_timeout(10000)
            deadline = monotonic() + 120
            prior = {post['post_id'] for post in current} | {POST_PATH.search(row.get('url', ''))[2]
                     for row in self.last_raw if POST_PATH.search(row.get('url', ''))}
            retried = False
            while monotonic() < deadline:
                self._dialog()
                if urlsplit(self.page.url).path.rstrip('/') in ('/tiktokstudio/content', '/tiktokstudio/upload'):
                    matches = [post for post in self.list_scheduled()
                               if post['post_id'] not in prior and eastern_slot(post['slot']) == when
                               and normalized(post['caption']) == normalized(caption)]
                    if len(matches) == 1:
                        if applied_sound:
                            matches[0]['sound'] = applied_sound
                        self.event('Scheduled post confirmed', post=matches[0])
                        try:
                            self.return_to_upload()
                        except Exception as error:
                            matches[0]['navigation_warning'] = 'Post is scheduled; could not return to Upload. Use Sync to recover the window.'
                            self.event('Scheduled; Upload navigation needs attention', message=str(error)[:180])
                        return matches[0]
                    if len(matches) > 1:
                        break
                    failed = self.failed_rows(caption, prior)
                    if failed and not retried:
                        self.retry_failed(failed[0])
                        retried = True
                        deadline = max(deadline, monotonic() + 150)
                self.page.wait_for_timeout(10000)
        except Exception as error:
            import traceback
            with suppress(Exception):
                self.profile.parent.joinpath('studio-after-submit-error.txt').write_text(traceback.format_exc())
                self.page.screenshot(path=str(self.profile.parent / 'studio-after-submit-error.jpg'))
            raise AmbiguousSubmission('Studio may have accepted the upload. Reconcile its Posts list before retrying.') from error
        raise AmbiguousSubmission('Studio did not confirm this scheduled post. Check the Posts list before retrying.')


def open_sign_in(profile):
    """Open the dedicated profile for a manual sign-in. Return after its window closes."""
    with Studio(profile) as studio:
        page = studio.page
        try:
            page.goto(UPLOAD, wait_until='domcontentloaded')
            while not page.is_closed():
                page.wait_for_timeout(500)
        except Exception:
            if not page.is_closed():
                raise
