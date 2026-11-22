"""Local-only checks for studio_capture; no TikTok page is opened."""
import unittest

try:
    from playwright.sync_api import sync_playwright
    from studio_capture import run_checks, snapshot
except ModuleNotFoundError:  # optional scheduler dependency (requirements-schedule.txt)
    raise unittest.SkipTest('playwright is not installed (optional scheduler)')

PAGE = '''<body>
<script>window.secret = 1</script><style>.x{color:red}</style>
<button data-tt="Header_NewHeader_Clickable" aria-haspopup="dialog" style="color:red" onclick="x()">me</button>
<button>Select video</button>
<div style="display:none"><button>Hidden prompt</button></div>
<img src="https://p16.tiktokcdn.com/a.jpeg?x-expires=1&x-signature=abc" srcset="b 2x">
<a href="https://www.tiktok.com/@example_account/video/7709266933543226637?lang=en">post</a>
</body>'''


class StudioCaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(channel='chromium', headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.page = self.browser.new_page()
        self.page.set_content(PAGE)
        self.addCleanup(self.page.close)

    def test_snapshot_keeps_selectors_and_drops_scripts_hidden_nodes_and_signed_urls(self):
        html = snapshot(self.page)
        self.assertIn('data-tt="Header_NewHeader_Clickable"', html)
        self.assertIn('Select video', html)
        for removed in ('secret', 'color:red', 'onclick', 'Hidden prompt', 'x-signature', 'srcset', 'lang=en'):
            self.assertNotIn(removed, html)
        self.assertIn('href="https://www.tiktok.com/@example_account/video/7709266933543226637"', html)

    def test_snapshot_reloads_and_still_satisfies_upload_checks(self):
        self.page.set_content(snapshot(self.page))
        self.assertTrue(all(result['ok'] for result in run_checks(self.page, 'upload')))

    def test_missing_selector_is_reported_not_raised(self):
        self.page.set_content('<body><p>Studio changed</p></body>')
        results = run_checks(self.page, 'upload')
        self.assertEqual([result['ok'] for result in results], [False, False])


if __name__ == '__main__':
    unittest.main()
