"""API keys are read server-side from the macOS Keychain, an environment variable, or a private .env.local; never logged."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import frame_secrets


def keychain(values):
    """A stand-in for `security find-generic-password` holding `values` (account -> secret)."""
    def run(args, **_):
        account = args[args.index('-a') + 1]
        if args[args.index('-s') + 1] == 'Frame' and account in values:
            return subprocess.CompletedProcess(args, 0, values[account] + '\n', '')
        return subprocess.CompletedProcess(args, 44, '', 'The specified item could not be found in the keychain.\n')
    return run


class SecretLookup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def store(self, run=keychain({}), env=None):
        return frame_secrets.Secrets(self.root, run=run, env=env or {})

    def test_keychain_wins(self):
        (self.root / '.env.local').write_text('FRAME_GIPHY_API_KEY=from-file\n');os.chmod(self.root / '.env.local', 0o600)
        store = self.store(keychain({'giphy': 'from-keychain'}), {'FRAME_GIPHY_API_KEY': 'from-env'})
        self.assertEqual(store.get('giphy'), 'from-keychain')
        self.assertEqual(store.source('giphy'), 'keychain')

    def test_environment_then_private_file(self):
        self.assertEqual(self.store(env={'FRAME_GIPHY_API_KEY': ' from-env '}).get('giphy'), 'from-env')
        (self.root / '.env.local').write_text('# comment\nexport FRAME_GIPHY_API_KEY="from-file"\nOTHER=x\n')
        os.chmod(self.root / '.env.local', 0o600)
        store = self.store()
        self.assertEqual(store.get('giphy'), 'from-file')
        self.assertEqual(store.source('giphy'), '.env.local')

    def test_missing_key_is_none(self):
        self.assertIsNone(self.store().get('giphy'))
        self.assertEqual(self.store().source('giphy'), None)

    def test_readable_env_file_is_refused(self):
        (self.root / '.env.local').write_text('FRAME_GIPHY_API_KEY=leaky\n');os.chmod(self.root / '.env.local', 0o644)
        with self.assertRaisesRegex(ValueError, 'chmod 600'):
            self.store().get('giphy')

    def test_atomic_chat_key_is_a_known_name(self):
        self.assertEqual(self.store(keychain({'atomic': 'local-key'})).get('atomic'), 'local-key')
        self.assertEqual(self.store(env={'FRAME_ATOMIC_API_KEY': 'k'}).get('atomic'), 'k')

    def test_unknown_names_are_rejected(self):
        with self.assertRaises(ValueError):
            self.store().get('giphy; rm -rf ~')

    def test_redact_hides_known_values_and_key_params(self):
        store = self.store(keychain({'giphy': 'abc123SECRET'}))
        store.get('giphy')
        text = store.redact('GET https://api.giphy.com/v1/gifs/search?api_key=abc123SECRET&q=kd failed: abc123SECRET')
        self.assertNotIn('abc123SECRET', text)
        self.assertIn('api_key=', text)
        self.assertEqual(store.redact('https://api.giphy.com/v1/gifs/search?q=a&api_key=zzz&limit=2'),
                         'https://api.giphy.com/v1/gifs/search?q=a&api_key=[redacted]&limit=2')


class RepositoryGuard(unittest.TestCase):
    def test_env_files_are_ignored_by_git(self):
        root = Path(__file__).resolve().parent
        for name in ('.env', '.env.local'):
            result = subprocess.run(['git', 'check-ignore', '-q', name], cwd=root)
            self.assertEqual(result.returncode, 0, f'{name} must be gitignored')


if __name__ == '__main__':
    unittest.main()
