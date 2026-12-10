"""API keys for Frame, read on the server only and never sent to the browser or written to logs.

Lookup order for a key named e.g. 'giphy':
  1. macOS Keychain, service "Frame", account "giphy" (encrypted at rest, unlocked with your login).
     Store it with a hidden prompt:  security add-generic-password -U -s Frame -a giphy -w
  2. Environment variable FRAME_GIPHY_API_KEY.
  3. FRAME_GIPHY_API_KEY=... in .env.local beside this file. It must be chmod 600 and is gitignored.
"""
import os
import re
import subprocess
from pathlib import Path

SERVICE = 'Frame'
NAMES = ('giphy', 'tenor', 'atomic')
REDACTED = '[redacted]'
_KEY_PARAMS = re.compile(r'((?:api_key|key|apikey|token)=)[^&\s"\']+', re.I)


def _variable(name):
    return f'FRAME_{name.upper()}_API_KEY'


class Secrets:
    def __init__(self, root, run=subprocess.run, env=os.environ):
        self.root, self.run, self.env = Path(root), run, env
        self.seen = set()

    def _check(self, name):
        if name not in NAMES:
            raise ValueError('Unknown API key name.')

    def _keychain(self, name):
        try:
            result = self.run(['security', 'find-generic-password', '-s', SERVICE, '-a', name, '-w'],
                              capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            return None
        value = result.stdout.strip() if result.returncode == 0 else ''
        return value or None

    def _file(self, name):
        path = self.root / '.env.local'
        if not path.is_file():
            return None
        if path.stat().st_mode & 0o077:
            raise ValueError(f'{path.name} is readable by other users. Run: chmod 600 "{path}"')
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            key, _, value = line.removeprefix('export ').partition('=')
            if key.strip() == _variable(name):
                return value.strip().strip('"\'') or None
        return None

    def lookup(self, name):
        """(value, source) for a key, or (None, None)."""
        self._check(name)
        for source, read in (('keychain', self._keychain), ('environment', lambda n: (self.env.get(_variable(n)) or '').strip() or None),
                             ('.env.local', self._file)):
            value = read(name)
            if value:
                self.seen.add(value)
                return value, source
        return None, None

    def get(self, name):
        return self.lookup(name)[0]

    def source(self, name):
        """Where a key comes from, safe to show in the UI; never the value."""
        return self.lookup(name)[1]

    def redact(self, text):
        """Strip key values and key= URL parameters from anything headed for a log, job record or error message."""
        text = _KEY_PARAMS.sub(lambda m: m.group(1) + REDACTED, str(text))
        for value in self.seen:
            text = text.replace(value, REDACTED)
        return text
