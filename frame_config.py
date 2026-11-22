"""Per-machine settings: where the media library lives and which TikTok account the scheduler may use.

Frame reads `frame.json` beside this file (it is not tracked by git). Environment variables win over it:

    FRAME_LIBRARY          folder that holds your aesthetics (`!name` folders), photo banks and Frame Exports
    FRAME_TIKTOK_ACCOUNT   TikTok handle (without @) for the optional Studio scheduler; empty turns it off

Example frame.json:  {"library": "~/Movies/Frame Library", "tiktok_account": ""}
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SETTINGS_FILE = ROOT / 'frame.json'
DEFAULT_LIBRARY = Path.home() / 'Movies' / 'Frame Library'


def _settings():
    try:
        data = json.loads(SETTINGS_FILE.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _value(env, key, default):
    value = os.environ.get(env)
    if value is None:
        value = _settings().get(key)
    return default if value is None else value


LIBRARY_ROOT = Path(str(_value('FRAME_LIBRARY', 'library', DEFAULT_LIBRARY))).expanduser()
EXPORT_FOLDER = LIBRARY_ROOT / 'Frame Exports'
TIKTOK_ACCOUNT = str(_value('FRAME_TIKTOK_ACCOUNT', 'tiktok_account', '')).strip().lstrip('@')
# Optional research state written by an external TikTok monitor (hooks + caption ideas). Missing is fine.
RESEARCH_FOLDER = Path(str(_value('FRAME_RESEARCH', 'research_folder', ROOT / 'work' / 'tiktok-monitor'))).expanduser()


def library_label():
    """How the library is named in messages: 'Frame Library', 'Media', …"""
    return LIBRARY_ROOT.name or str(LIBRARY_ROOT)


def public():
    """What the UI needs to know about this machine's setup."""
    return {
        'library': str(LIBRARY_ROOT),
        'library_name': library_label(),
        'library_available': LIBRARY_ROOT.is_dir(),
        'exports': str(EXPORT_FOLDER),
        'tiktok_account': TIKTOK_ACCOUNT,
    }
