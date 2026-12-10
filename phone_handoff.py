"""Hand a hook-free export to the phone over iMessage, so posts go up from the TikTok app by hand.

The video goes to the Mac's own iMessage address (a note-to-self thread), followed by the hook
and the caption as separate bubbles so each can be copied exactly. Nothing here touches TikTok.
"""
from datetime import datetime
from pathlib import Path
import shutil
import subprocess

from schedule import EASTERN

# Messages on recent macOS only delivers AppleScript attachments it can read from the user's Pictures.
OUTBOX = Path.home() / 'Pictures' / 'Frame Phone'

SEND = '''on run argv
  set theTarget to item 1 of argv
  set theMode to item 2 of argv
  set thePayload to item 3 of argv
  tell application "Messages"
    set theService to 1st account whose service type = iMessage
    set theRecipient to participant theTarget of theService
    if theMode is "file" then
      -- A plain POSIX file reference leaves an empty bubble on macOS 15; an alias attaches the video.
      send ((POSIX file thePayload) as alias) to theRecipient
    else
      send thePayload to theRecipient
    end if
  end tell
end run'''


class PhoneError(ValueError):
    pass


def osascript(script, *args, timeout=60):
    try:
        result = subprocess.run(['osascript', '-e', script, *map(str, args)], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as error:
        raise PhoneError('Messages did not respond. Open Messages on this Mac and retry.') from error
    if result.returncode:
        detail = result.stderr.strip()
        if '-1743' in detail:
            raise PhoneError('Allow Frame to control Messages in System Settings › Privacy & Security › Automation, then retry.')
        raise PhoneError('Messages could not send: ' + (detail[-300:] or 'unknown error'))
    return result.stdout.strip()


def own_handle():
    """The iMessage address this Mac is signed in with; sending there reaches the owner's iPhone."""
    value = osascript('tell application "Messages" to get description of 1st account whose service type = iMessage')
    handle = value.split(':', 1)[-1].strip() if value else ''
    if not handle or handle == 'missing value':
        raise PhoneError('Sign in to iMessage in Messages on this Mac, then retry.')
    return handle


def slot_label(slot):
    if not slot:
        return ''
    at = datetime.fromisoformat(slot).astimezone(EASTERN)
    return at.strftime('%a %b %-d · %-I %p ET')


def notes(info):
    """The bubbles that follow the video: an overview, then the hook, then the caption."""
    lines = ['🎬 ' + (info.get('title') or 'Frame post')]
    if info.get('slot'):
        lines.append('Post: ' + slot_label(info['slot']))
    if info.get('sound_url'):
        start = info.get('sound_start')
        lines.append('Sound: ' + info['sound_url'] + (f' · start at {start:.1f}s' if isinstance(start, (int, float)) else ''))
    elif info.get('original_audio'):
        lines.append('Sound: keep the video’s original audio')
    if info.get('kind') == 'image':
        lines.append('Post as a Photo · add a sound in TikTok')
    order = [label for label, key in (('hook (add with TikTok text)', 'hook'), ('caption', 'caption')) if (info.get(key) or '').strip()]
    lines.append('Next: ' + (' then '.join(order) if order else 'no hook or caption saved'))
    bubbles = ['\n'.join(lines)]
    bubbles += [info[key].strip() for key in ('hook', 'caption') if (info.get(key) or '').strip()]
    return bubbles


def deliver(video, info, *, handle=None, run=osascript):
    """Send the video and its notes. Returns where it went; raises PhoneError on any failure."""
    video = Path(video)
    if not video.is_file():
        raise PhoneError('The phone copy is missing. Retry Send to phone.')
    OUTBOX.mkdir(parents=True, exist_ok=True)
    staged = OUTBOX / video.name
    if staged.resolve() != video.resolve():
        shutil.copy2(video, staged)
    handle = handle or own_handle()
    run(SEND, handle, 'file', staged, timeout=120)
    for text in notes(info):
        run(SEND, handle, 'text', text)
    return {'handle': handle, 'file': str(staged)}
