"""The first-launch setup check must catch a grouping model that cannot see images."""
import unittest
from unittest.mock import patch

import clipping_app


class ModelCheckTests(unittest.TestCase):
    def checks(self, show):
        with patch.object(clipping_app, 'ollama_show', side_effect=show):
            return {c['name']: c for c in clipping_app.setup_checks()}

    def test_vision_model_passes(self):
        checks = self.checks(lambda model: {'capabilities': ['completion', 'vision', 'tools']})
        self.assertTrue(checks['Ollama running']['ok'])
        self.assertTrue(checks['Ollama model qwen3.5:latest']['ok'])
        self.assertTrue(checks['Model can see images (vision)']['ok'])

    def test_text_only_model_is_flagged(self):
        checks = self.checks(lambda model: {'capabilities': ['completion', 'tools']})
        self.assertTrue(checks['Ollama model qwen3.5:latest']['ok'])
        vision = checks['Model can see images (vision)']
        self.assertFalse(vision['ok'])
        self.assertTrue(vision['required'])
        self.assertIn('ollama pull qwen3.5:latest', vision['fix'])

    def test_missing_model_and_stopped_ollama(self):
        missing = self.checks(lambda model: None)
        self.assertTrue(missing['Ollama running']['ok'])
        self.assertFalse(missing['Ollama model qwen3.5:latest']['ok'])
        self.assertFalse(missing['Model can see images (vision)']['ok'])

        def stopped(model):
            raise OSError('connection refused')
        stopped_checks = self.checks(stopped)
        self.assertFalse(stopped_checks['Ollama running']['ok'])
        self.assertFalse(stopped_checks['Ollama model qwen3.5:latest']['ok'])


if __name__ == '__main__':
    unittest.main()
